"""Runtime feature flags (PS-B dedupe).

A retired surface is gated by a flag that defaults OFF in personal mode; its
code and route stay intact (the route serves a pointer page when off), and an
admin can flip it back on at runtime with no deploy. `effective` merges stored
overrides onto the defaults so a fresh tenant gets sane behavior.
"""

# name -> default-enabled. False = retired-by-default in personal mode.
FLAG_DEFAULTS: dict[str, bool] = {
    "markets": False,  # /markets: Fincept's free data/charts/news cover it
}


def effective(stored: dict | None) -> dict[str, bool]:
    stored = stored or {}
    return {name: bool(stored.get(name, default))
            for name, default in FLAG_DEFAULTS.items()}
