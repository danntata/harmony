"""Architectural invariants, enforced rather than documented.

Ported in spirit from DanOS. These are rules that are easy to state, easy to
agree with, and easy to break at 1am while making something work. PICKUP §3
calls them "load-bearing"; until now they were load-bearing prose. A comment
does not stop a regression. A failing test does.

These live in `packages/core/tests` on purpose, so `make test-py` runs them
with no stack, no Docker and no network. The equivalent runtime checks sit in
`apps/api/tests/test_operator_flow.py`, which needs the compose stack — and so
did not run at all on the day operator-api was crashlooping, which is exactly
when an invariant about operator-api most wanted checking.

Every test here asserts it actually inspected something. An invariant test that
silently matches nothing after a rename is worse than no test: it reports
success for a rule it never evaluated.
"""

from __future__ import annotations

import ast
import json
import pathlib
import re

import pytest
import yaml

REPO = pathlib.Path(__file__).resolve().parents[3]


def _python_files(*bases: str) -> list[pathlib.Path]:
    out: list[pathlib.Path] = []
    for base in bases:
        root = REPO / base
        if not root.exists():
            continue
        out.extend(
            p for p in root.rglob("*.py")
            if not {".venv", "node_modules", "__pycache__"} & set(p.parts)
        )
    return out


def _imports(path: pathlib.Path) -> set[str]:
    try:
        tree = ast.parse(path.read_text(errors="ignore"))
    except SyntaxError:
        return set()
    names: set[str] = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            names.update(a.name for a in node.names)
        elif isinstance(node, ast.ImportFrom) and node.module:
            names.add(node.module)
    return names


class TestEngineIsolation:
    """PICKUP §3.1: TradingAgents imports live only in `packages/engine`.

    Everything else reaches the engine through the event taxonomy. The moment a
    router or a worker imports it directly, swapping the engine stops being a
    package-level change and the stub/real split stops being honest.
    """

    def test_only_the_engine_package_imports_tradingagents(self) -> None:
        offenders = []
        for path in _python_files("apps", "packages"):
            if "engine" in path.relative_to(REPO).parts[:2]:
                continue
            bad = {i for i in _imports(path) if i == "tradingagents"
                   or i.startswith("tradingagents.")}
            if bad:
                offenders.append(f"{path.relative_to(REPO)} imports {sorted(bad)}")
        assert not offenders, (
            "only packages/engine may import tradingagents:\n" + "\n".join(offenders)
        )

    def test_the_engine_package_really_does_import_it(self) -> None:
        """Guards the test above from becoming vacuous.

        If `tradingagents` were renamed or the bridge deleted, the isolation
        test would pass by matching nothing at all and go on reporting success
        for a rule it no longer checks.
        """
        found = any(
            any(i == "tradingagents" or i.startswith("tradingagents.")
                for i in _imports(p))
            for p in _python_files("packages/engine")
        )
        assert found, (
            "no file under packages/engine imports tradingagents — either the "
            "bridge moved (update this test) or the isolation test above is "
            "now checking nothing"
        )


@pytest.fixture(scope="module")
def services() -> dict:
    return yaml.safe_load((REPO / "compose.yaml").read_text())["services"]


class TestNothingIsPubliclyBound:
    """No service may publish on 0.0.0.0.

    This replaces an earlier "operator-api and vibetrading publish no ports"
    rule. That was the right invariant while the deck's only client sat on the
    compose network, but it blocked the two things a single operator actually
    wants — MCP clients reaching the read-only surface, and an Engines page
    that can link to a service's own docs.

    "Nothing binds 0.0.0.0" is the invariant that was always doing the real
    work, and it is strictly broader: api, web, postgres and mailhog published
    on every interface with no test covering them at all. Docker binds to
    0.0.0.0 unless told otherwise, so on a VPS that was the whole internet in
    front of a system that can place trades.

    Reaching any of it from another machine should be a deliberate act — an SSH
    tunnel, or HARMONY_BIND set to a Tailscale address.
    """

    def test_services_exist(self, services: dict) -> None:
        """Guards against passing by vacuity if the file is restructured."""
        assert len(services) >= 8, f"only {len(services)} services parsed"

    def test_no_service_publishes_on_all_interfaces(self, services: dict) -> None:
        offenders = []
        for name, cfg in services.items():
            for entry in (cfg.get("ports") or []):
                # Long form: {published, host_ip}. Short form: "IP:HOST:CONT"
                # or "HOST:CONT" — the latter means every interface.
                if isinstance(entry, dict):
                    host_ip = entry.get("host_ip") or "0.0.0.0"
                else:
                    parts = str(entry).split(":")
                    host_ip = parts[0] if len(parts) >= 3 else "0.0.0.0"
                if not host_ip.startswith(("127.", "localhost", "${")):
                    offenders.append(f"{name}: {entry} (binds {host_ip})")
        assert not offenders, (
            "these publish on every interface; bind them to "
            "${HARMONY_BIND:-127.0.0.1} instead:\n  " + "\n  ".join(offenders)
        )


class TestTailwindStaysGone:
    """Bug-log item F. The app is one design system, and it is not Tailwind.

    No stylesheet ever imported Tailwind, so every utility class in the app was
    a dead string and the surfaces carrying them rendered unstyled. The
    dependency being present without being wired is what made that possible for
    months, so the dependency is what this guards.
    """

    def test_tailwind_is_not_a_web_dependency(self) -> None:
        pkg = json.loads((REPO / "apps/web/package.json").read_text())
        declared = {**pkg.get("dependencies", {}), **pkg.get("devDependencies", {})}
        offenders = [n for n in declared if "tailwind" in n.lower()]
        assert not offenders, (
            f"{offenders} back in apps/web/package.json. Harmony's design system "
            "is harmony.css; a Tailwind dep that nothing imports produces "
            "utility classes that silently resolve to nothing."
        )

    def test_no_stylesheet_pulls_tailwind_in(self) -> None:
        """Matches directives, not the word.

        globals.css and harmony.css both mention Tailwind in comments that
        explain why it is gone — which is worth keeping, and which a substring
        search flags as a violation.
        """
        sheets = list((REPO / "apps/web/app").glob("*.css"))
        assert sheets, "no stylesheets found under apps/web/app — did they move?"
        directive = re.compile(
            r'@import\s+["\']?tailwind|@tailwind\b|@apply\b|@config\s+["\']?.*tailwind',
            re.IGNORECASE,
        )
        offenders = [
            str(s.relative_to(REPO)) for s in sheets
            if directive.search(s.read_text(errors="ignore"))
        ]
        assert not offenders, f"stylesheet pulls Tailwind in: {offenders}"


class TestDependenciesHaveCeilings:
    """Every dependency must have an upper bound.

    `mcp>=1.2` was unbounded, so a clean build resolved 2.1.1 — the release
    that renamed FastMCP — and the operator deck crashlooped on import having
    never started. That was not a slip: at the time every dependency in the
    repo was an unbounded `>=`, about thirty of them, any of which could float
    a major on any rebuild.

    This is a ratchet. It does not care which ceiling you picked; it cares that
    you picked one, so that taking a new major is a deliberate act with a diff
    attached rather than a side effect of rebuilding on a Tuesday.
    """

    PYPROJECTS = (
        "packages/core/pyproject.toml",
        "packages/engine/pyproject.toml",
        "apps/api/pyproject.toml",
        "apps/worker/pyproject.toml",
        "apps/operator-api/pyproject.toml",
    )
    # Workspace siblings are version-locked by living in this repo.
    LOCAL = ("harmony-core", "harmony-engine", "harmony-api", "harmony-worker")

    def _deps(self, rel: str) -> list[str]:
        import tomllib
        data = tomllib.loads((REPO / rel).read_text())
        return data.get("project", {}).get("dependencies", [])

    def test_every_pyproject_is_covered(self) -> None:
        """Guards the test below from going vacuous if a file moves."""
        for rel in self.PYPROJECTS:
            assert (REPO / rel).exists(), f"{rel} missing — update this list"
        assert sum(len(self._deps(r)) for r in self.PYPROJECTS) > 20

    def test_no_dependency_is_unbounded(self) -> None:
        offenders = []
        for rel in self.PYPROJECTS:
            for spec in self._deps(rel):
                name = re.split(r"[><=!~\[]", spec, maxsplit=1)[0].strip()
                if name in self.LOCAL:
                    continue
                if not any(m in spec for m in ("<", "==", "~=")):
                    offenders.append(f"{rel}: {spec}")
        assert not offenders, (
            "these dependencies can float to a new major on any rebuild:\n  "
            + "\n  ".join(offenders)
        )
