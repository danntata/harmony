"use client";

import { useRouter } from "next/navigation";
import { useEffect, useState } from "react";
import { authFetch, getToken } from "../../../lib/auth";
import { isPushSubscribed, subscribeToPush, unsubscribeFromPush } from "../../../lib/push";

/* Notifications. The matrix is the substance — six event types against three
   channels — so it is a real table, not a stack of toggles: the question a
   principal actually asks ("which of these reach my phone") is a column read. */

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
  execution: "Demo fills & stops",
  digest: "Daily market brief",
};

const TYPE_BLURBS: Record<string, string> = {
  analysis_complete: "A run reached its verdict.",
  analysis_failed: "A run stopped before reaching one.",
  signal: "A verdict became a tradeable idea.",
  price_alert: "An idea reached entry, or neared its stop.",
  execution: "The demo book opened or closed a position.",
  digest: "One summary a day instead of each event.",
};

const CHANNEL_LABELS: Record<string, string> = {
  in_app: "In-app",
  push: "Push",
  email: "Email",
};

/* Quiet hours and the daily cap never suppress these — a failure or a stop is
   the entire reason the channel exists. Said out loud so it isn't a surprise. */
const ALWAYS = new Set(["analysis_failed", "price_alert", "execution"]);

export default function NotificationSettingsPage() {
  const router = useRouter();
  const [matrix, setMatrix] = useState<MatrixRow[] | null>(null);
  const [settings, setSettings] = useState<Settings | null>(null);
  const [pushState, setPushState] = useState<"on" | "off" | "unsupported">("off");
  const [saved, setSaved] = useState(false);

  useEffect(() => {
    if (!getToken()) {
      router.push("/login");
      return;
    }
    authFetch("/v1/notification-preferences")
      .then((r) => (r.ok ? r.json() : null))
      .then((d) => {
        if (!d) return;
        setMatrix(d.matrix ?? []);
        setSettings(d.settings ?? null);
      })
      .catch(() => {});
    isPushSubscribed().then((on) => setPushState(on ? "on" : "off"));
  }, [router]);

  function flash() {
    setSaved(true);
    setTimeout(() => setSaved(false), 1800);
  }

  async function toggle(row: MatrixRow) {
    setMatrix((m) =>
      (m ?? []).map((x) =>
        x.notif_type === row.notif_type && x.channel === row.channel
          ? { ...x, enabled: !x.enabled }
          : x,
      ),
    );
    await authFetch("/v1/notification-preferences", {
      method: "PUT",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ ...row, enabled: !row.enabled }),
    });
    flash();
  }

  async function saveSettings(patch: Partial<Settings>) {
    const next = { ...(settings as Settings), ...patch };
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

  const types = [...new Set((matrix ?? []).map((m) => m.notif_type))];
  const channels = [...new Set((matrix ?? []).map((m) => m.channel))];

  return (
    <>
      <div className="page-head">
        <div>
          <p className="label">Settings</p>
          <h1 className="page-head__title mt-1">Notifications</h1>
          <p className="page-head__sub">
            What reaches you, on which channel, and when the desk stays quiet.
          </p>
        </div>
        <div className="page-head__actions">
          {saved ? <span className="pill pill--gain">Saved</span> : null}
        </div>
      </div>

      <section className="grid g-12 gap-4">
        <div className="col-8 col">
          <div className="card card--flush">
            <div className="card__head">
              <h2 className="card__title">What reaches you, and where</h2>
              <span className="t-2xs dim">saved as you change them</span>
            </div>
            {matrix === null ? (
              <p className="dim" style={{ padding: "1rem 1.25rem" }}>Loading…</p>
            ) : (
              <div className="table-wrap">
                <table className="table">
                  <thead>
                    <tr>
                      <th scope="col">Event</th>
                      {channels.map((c) => (
                        <th scope="col" className="tc" key={c}>
                          {CHANNEL_LABELS[c] ?? c}
                        </th>
                      ))}
                    </tr>
                  </thead>
                  <tbody>
                    {types.map((t) => (
                      <tr key={t}>
                        <td>
                          <span className="table__sym">{TYPE_LABELS[t] ?? t}</span>{" "}
                          {ALWAYS.has(t) ? (
                            <span className="table__sub">always delivered</span>
                          ) : null}
                          <p className="t-2xs dim mt-1">{TYPE_BLURBS[t] ?? ""}</p>
                        </td>
                        {channels.map((c) => {
                          const row = (matrix ?? []).find(
                            (m) => m.notif_type === t && m.channel === c,
                          );
                          if (!row) return <td className="tc dim" key={c}>—</td>;
                          return (
                            <td className="tc" key={c}>
                              <input
                                type="checkbox"
                                checked={row.enabled}
                                onChange={() => toggle(row)}
                                aria-label={`${TYPE_LABELS[t] ?? t} via ${CHANNEL_LABELS[c] ?? c}`}
                              />
                            </td>
                          );
                        })}
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            )}
          </div>

          {settings ? (
            <div className="card mt-4">
              <div className="card__head">
                <h2 className="card__title">Quiet hours & volume</h2>
                <span className="t-2xs dim">your account timezone</span>
              </div>
              <div className="grid g-3 gap-4">
                <div className="col gap-2">
                  <label className="label" htmlFor="qs">Quiet from</label>
                  <div className="field">
                    <select
                      id="qs" className="field__input"
                      value={settings.quiet_hours_start ?? ""}
                      onChange={(e) =>
                        saveSettings({
                          quiet_hours_start:
                            e.target.value === "" ? null : Number(e.target.value),
                        })
                      }
                    >
                      <option value="">off</option>
                      {Array.from({ length: 24 }, (_, h) => (
                        <option key={h} value={h}>{String(h).padStart(2, "0")}:00</option>
                      ))}
                    </select>
                  </div>
                </div>
                <div className="col gap-2">
                  <label className="label" htmlFor="qe">Until</label>
                  <div className="field">
                    <select
                      id="qe" className="field__input"
                      value={settings.quiet_hours_end ?? ""}
                      onChange={(e) =>
                        saveSettings({
                          quiet_hours_end:
                            e.target.value === "" ? null : Number(e.target.value),
                        })
                      }
                    >
                      <option value="">off</option>
                      {Array.from({ length: 24 }, (_, h) => (
                        <option key={h} value={h}>{String(h).padStart(2, "0")}:00</option>
                      ))}
                    </select>
                  </div>
                </div>
                <div className="col gap-2">
                  <label className="label" htmlFor="cap">Most per day</label>
                  <div className="field">
                    <input
                      id="cap" className="field__input" type="number" min={1} max={200}
                      value={settings.max_per_day}
                      onChange={(e) => saveSettings({ max_per_day: Number(e.target.value) })}
                    />
                  </div>
                </div>
              </div>
              <p className="t-2xs dim mt-3">
                Past the cap, routine notifications are dropped for the rest of the
                day. Failures, price alerts and demo fills are never held back and
                never counted against it.
              </p>
            </div>
          ) : null}
        </div>

        <aside className="col-4 col gap-4">
          <div className="card">
            <div className="card__head">
              <h2 className="card__title">Browser push</h2>
              <span className={`live${pushState === "on" ? "" : " live--off"}`}>
                {pushState === "on" ? "On" : "Off"}
              </span>
            </div>
            <p className="t-sm muted">
              An operating-system notification when a run finishes — even with the
              tab closed. Granted per device, so enable it on each one you use.
            </p>
            <button
              type="button"
              onClick={togglePush}
              className={`btn ${pushState === "on" ? "btn--ghost" : "btn--primary"} btn--block mt-3`}
            >
              {pushState === "on" ? "Disable on this device" : "Enable on this device"}
            </button>
            {pushState === "unsupported" ? (
              <p className="t-2xs mt-2 loss">This browser doesn&apos;t support Web Push.</p>
            ) : null}
          </div>

          <div className="card card--inset">
            <h3 className="label">A note on quiet hours</h3>
            <p className="t-sm muted mt-2">
              Quiet hours shape the routine traffic — completions, signals, the
              daily brief. They never sit between you and a failed run or a
              position closing against you.
            </p>
          </div>
        </aside>
      </section>
    </>
  );
}
