"""PS-C: nav dead-link crawler (the IA-pass DoD, executable).

Parses every static href the grouped nav and the ⌘K palette emit, and asserts
each resolves to a real `apps/web/app/**/page.tsx` (or a documented drill-in
dynamic route). Guards against a nav entry pointing at a route that doesn't
exist — and against a page being renamed out from under the nav.
"""

import pathlib
import re

REPO = pathlib.Path(__file__).resolve().parents[3]
WEB_APP = REPO / "apps" / "web" / "app"
NAV = REPO / "apps" / "web" / "app" / "nav.tsx"
PALETTE = REPO / "apps" / "web" / "components" / "CommandPalette.tsx"

# Drill-in / non-page destinations the nav is allowed to reference. Each is a
# real dynamic route (has a page.tsx under a [param] dir) or a pre-auth page.
DRILL_IN = {"/research", "/command-center", "/mission-control", "/validation"}
_HREF_RE = re.compile(r'href[:=]\s*["\'](/[a-z0-9\-/]*)["\']')


def _static_hrefs(path: pathlib.Path) -> set[str]:
    text = path.read_text()
    return {m.group(1) for m in _HREF_RE.finditer(text)}


def _route_exists(href: str) -> bool:
    # "/" → app/page.tsx ; "/foo/bar" → app/foo/bar/page.tsx
    rel = "page.tsx" if href == "/" else f"{href.strip('/')}/page.tsx"
    if (WEB_APP / rel).exists():
        return True
    # allow a documented drill-in prefix (dynamic [param] route)
    return href in DRILL_IN or any(href.startswith(p + "/") for p in DRILL_IN)


def test_every_nav_href_resolves_to_a_real_page():
    hrefs = _static_hrefs(NAV) | _static_hrefs(PALETTE)
    assert hrefs, "no hrefs parsed — did the nav format change?"
    dead = sorted(h for h in hrefs if not _route_exists(h))
    assert not dead, f"nav points at non-existent routes: {dead}"


def test_no_nav_group_is_empty_and_markets_is_flag_gated():
    nav = NAV.read_text()
    # the six groups must all be present (regroup didn't drop one)
    for group in ("Trade Desk", "Pipeline", "Research", "Insight", "Terminal", "Operate"):
        assert f'label: "{group}"' in nav, f"missing nav group: {group}"
    # /markets must never be an ungated nav entry — it carries the flag gate
    markets_line = next((ln for ln in nav.splitlines() if '"/markets"' in ln), "")
    assert 'flag: "markets"' in markets_line, "/markets nav entry must be flag-gated"


def test_palette_covers_every_top_level_group():
    """The ⌘K palette must be able to reach all six groups (DoD)."""
    palette = PALETTE.read_text()
    for group in ("Trade Desk", "Pipeline", "Research", "Insight", "Terminal", "Operate"):
        assert f'"{group}"' in palette, f"palette can't reach group: {group}"
