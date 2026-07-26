"""Harmony OS: nav dead-link crawler (executable IA contract).

Parses every static href the rail and the ⌘K palette can emit and asserts each
resolves to a real `apps/web/app/**/page.tsx` or a documented drill-in route.
Guards against a rail entry pointing at a route that does not exist, and
against a page being renamed out from under the nav.
"""

import pathlib
import re

REPO = pathlib.Path(__file__).resolve().parents[3]
WEB_APP = REPO / "apps" / "web" / "app"
NAV = REPO / "apps" / "web" / "components" / "harmony" / "nav-config.tsx"
PALETTE = REPO / "apps" / "web" / "components" / "harmony" / "CommandPalette.tsx"

# Drill-in destinations reached from cards and search, never from the rail.
# Each is a real dynamic route with a page.tsx under a [param] directory.
DRILL_IN = {"/research", "/command-center", "/mission-control", "/validation"}

_HREF_RE = re.compile(r'href[:=]\s*["\'](/[a-z0-9\-/]*)["\']')

GROUPS = ("Workspace", "Intelligence", "Pipeline", "Planning", "Operate")


def _static_hrefs(path: pathlib.Path) -> set[str]:
    return {m.group(1) for m in _HREF_RE.finditer(path.read_text())}


def _route_exists(href: str) -> bool:
    rel = "page.tsx" if href == "/" else f"{href.strip('/')}/page.tsx"
    if (WEB_APP / rel).exists():
        return True
    return href in DRILL_IN or any(href.startswith(p + "/") for p in DRILL_IN)


def test_every_nav_href_resolves_to_a_real_page():
    hrefs = _static_hrefs(NAV) | _static_hrefs(PALETTE)
    assert hrefs, "no hrefs parsed — did the nav format change?"
    dead = sorted(h for h in hrefs if not _route_exists(h))
    assert not dead, f"nav points at non-existent routes: {dead}"


def test_all_five_groups_present_and_markets_is_flag_gated():
    nav = NAV.read_text()
    for group in GROUPS:
        assert f'label: "{group}"' in nav, f"missing rail group: {group}"
    # /markets stays retired behind its runtime flag — never an ungated entry.
    # Check the surrounding entry, not the line: href and flag are separate
    # keys and a formatter is free to put them on different lines.
    at = nav.find('href: "/markets"')
    assert at != -1, "/markets entry missing from the rail — PS-B's contract is "
    "that flipping the flag restores it without a deploy, so it must exist gated"
    entry = nav[max(0, at - 400): at + 400]
    assert 'flag: "markets"' in entry, "/markets must stay flag-gated"


def test_palette_reads_its_destinations_from_the_rail():
    """The palette must not keep a second, drifting copy of the nav."""
    palette = PALETTE.read_text()
    assert "visibleGroups" in palette and "nav-config" in palette, (
        "the palette should derive destinations from nav-config, not redeclare them"
    )


def test_absorbed_surfaces_still_resolve():
    """Surfaces folded into a sibling keep a route so bookmarks do not 404."""
    for absorbed in ("ideas", "portfolio", "watchlist", "shadow", "lab"):
        page = WEB_APP / absorbed / "page.tsx"
        assert page.exists(), f"/{absorbed} should still resolve"
        assert "redirect(" in page.read_text(), f"/{absorbed} should redirect to its new home"
