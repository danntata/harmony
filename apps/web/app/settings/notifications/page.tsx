"use client";

import { useRouter } from "next/navigation";
import { useEffect, useState } from "react";
import { authFetch, getToken } from "../../../lib/auth";
import { isPushSubscribed, subscribeToPush, unsubscribeFromPush } from "../../../lib/push";

type MatrixRow = { notif_type: string; channel: string; enabled: boolean };
type Settings = {
  quiet_hours_start: number | null;
  quiet_hours_end: number | null;
  max_per_day: number;
};

const TYPE_LABELS: Record<string, string> = {
  analysis_complete: "Analysis complete",
  analysis_failed: "Analysis failed",
  signal: "Watchlist signals",
  price_alert: "Price & stop alerts",
  digest: "Daily AI market brief (opt-in)",
};
const CHANNEL_LABELS: Record<string, string> = {
  in_app: "In-app",
  push: "Push",
  email: "Email",
};

export default function NotificationSettingsPage() {
  const router = useRouter();
  const [matrix, setMatrix] = useState<MatrixRow[]>([]);
  const [settings, setSettings] = useState<Settings | null>(null);
  const [pushState, setPushState] = useState<"on" | "off" | "unsupported">("off");
  const [saved, setSaved] = useState(false);

  useEffect(() => {
    if (!getToken()) {
      router.push("/login");
      return;
    }
    authFetch("/v1/notification-preferences")
      .then((r) => r.json())
      .then((d) => {
        setMatrix(d.matrix ?? []);
        setSettings(d.settings ?? null);
      })
      .catch(() => {});
    isPushSubscribed().then((on) => setPushState(on ? "on" : "off"));
  }, [router]);

  function flash() {
    setSaved(true);
    setTimeout(() => setSaved(false), 1500);
  }

  async function toggle(row: MatrixRow) {
    const next = matrix.map((m) =>
      m.notif_type === row.notif_type && m.channel === row.channel
        ? { ...m, enabled: !m.enabled }
        : m,
    );
    setMatrix(next);
    await authFetch("/v1/notification-preferences", {
      method: "PUT",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ ...row, enabled: !row.enabled }),
    });
    flash();
  }

  async function saveSettings(patch: Partial<Settings>) {
    const next = { ...settings!, ...patch };
    setSettings(next);
    await authFetch("/v1/notification-settings", {
      method: "PUT",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(next),
    });
    flash();
  }

  async function togglePush() {
    if (pushState === "on") {
      await unsubscribeFromPush();
      setPushState("off");
    } else {
      const result = await subscribeToPush();
      setPushState(result === "subscribed" ? "on" : result === "denied" ? "off" : "unsupported");
    }
  }

  const types = [...new Set(matrix.map((m) => m.notif_type))];
  const channels = [...new Set(matrix.map((m) => m.channel))];

  return (
    <div className="flex flex-col gap-5">
      <div className="glass flex items-center gap-4 px-5 py-3">
        <h1 className="font-display text-2xl">Notification settings</h1>
        {saved && (
          <span className="text-xs" style={{ color: "var(--gain)" }}>
            saved ✓
          </span>
        )}
      </div>

      <section className="glass p-5">
        <h2 className="mb-1 font-display text-lg font-semibold">Browser push</h2>
        <p className="mb-3 text-sm" style={{ color: "var(--ink-2)" }}>
          Get an OS notification when an analysis finishes — even with the tab
          closed.
        </p>
        <button
          type="button"
          onClick={togglePush}
          className="rounded-xl px-4 py-1.5 text-sm font-semibold"
          style={{ background: "var(--steel)", color: "var(--ground)" }}
        >
          {pushState === "on" ? "Disable push on this device" : "Enable push on this device"}
        </button>
        {pushState === "unsupported" && (
          <p className="mt-2 text-xs" style={{ color: "var(--loss)" }}>
            This browser doesn't support Web Push.
          </p>
        )}
      </section>

      <section className="glass p-5 overflow-x-auto">
        <h2 className="mb-3 font-display text-lg font-semibold">What & where</h2>
        <table className="w-full text-sm">
          <thead>
            <tr>
              <th className="pb-2 text-left font-normal" style={{ color: "var(--ink-3)" }}>
                Type
              </th>
              {channels.map((c) => (
                <th key={c} className="pb-2 text-center font-normal" style={{ color: "var(--ink-3)" }}>
                  {CHANNEL_LABELS[c] ?? c}
                </th>
              ))}
            </tr>
          </thead>
          <tbody>
            {types.map((t) => (
              <tr key={t} className="border-t" style={{ borderColor: "var(--border)" }}>
                <td className="py-2.5">{TYPE_LABELS[t] ?? t}</td>
                {channels.map((c) => {
                  const row = matrix.find((m) => m.notif_type === t && m.channel === c)!;
                  return (
                    <td key={c} className="py-2.5 text-center">
                      <button
                        type="button"
                        role="switch"
                        aria-checked={row.enabled}
                        aria-label={`${TYPE_LABELS[t]} via ${CHANNEL_LABELS[c]}`}
                        onClick={() => toggle(row)}
                        className="h-5 w-9 rounded-full transition-colors"
                        style={{
                          background: row.enabled ? "var(--gain)" : "var(--border)",
                        }}
                      >
                        <span
                          className="block h-4 w-4 rounded-full bg-white transition-transform"
                          style={{
                            transform: row.enabled ? "translateX(18px)" : "translateX(2px)",
                          }}
                        />
                      </button>
                    </td>
                  );
                })}
              </tr>
            ))}
          </tbody>
        </table>
      </section>

      {settings && (
        <section className="glass p-5">
          <h2 className="mb-3 font-display text-lg font-semibold">Quiet hours & caps</h2>
          <div className="flex flex-wrap items-center gap-3 text-sm">
            <label className="flex items-center gap-2">
              From
              <select
                value={settings.quiet_hours_start ?? ""}
                onChange={(e) =>
                  saveSettings({
                    quiet_hours_start: e.target.value === "" ? null : Number(e.target.value),
                  })
                }
                className="glass px-2 py-1"
              >
                <option value="">off</option>
                {Array.from({ length: 24 }, (_, h) => (
                  <option key={h} value={h}>{h}:00</option>
                ))}
              </select>
            </label>
            <label className="flex items-center gap-2">
              to
              <select
                value={settings.quiet_hours_end ?? ""}
                onChange={(e) =>
                  saveSettings({
                    quiet_hours_end: e.target.value === "" ? null : Number(e.target.value),
                  })
                }
                className="glass px-2 py-1"
              >
                <option value="">off</option>
                {Array.from({ length: 24 }, (_, h) => (
                  <option key={h} value={h}>{h}:00</option>
                ))}
              </select>
            </label>
            <label className="flex items-center gap-2">
              · Max per day
              <input
                type="number"
                min={1}
                max={200}
                value={settings.max_per_day}
                onChange={(e) => saveSettings({ max_per_day: Number(e.target.value) })}
                className="glass w-20 px-2 py-1"
              />
            </label>
          </div>
          <p className="mt-2 text-xs" style={{ color: "var(--ink-3)" }}>
            Quiet hours use your account timezone. Failure alerts ignore quiet
            hours.
          </p>
        </section>
      )}
    </div>
  );
}
