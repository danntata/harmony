"""Contract tests against the pinned tradingagents version (docs/08 §8.6).

NODE_AGENTS is our only coupling to upstream graph topology; these tests make
an upstream node rename a loud CI failure instead of a silent dead UI lane.
Skipped when the real extra isn't installed (default CI matrix runs them via
the `real` job once keys/caching make that cheap; locally: pip install
"./packages/engine[real]").
"""

import pytest

pytest.importorskip("tradingagents")

from harmony_engine.real import INTERNAL_NODE_PREFIXES, NODE_AGENTS


@pytest.fixture(scope="module")
def compiled_graph():
    import os

    # Constructor builds LLM clients but never calls them — dummy keys suffice.
    # Assign unconditionally when falsy: the repo .env ships empty key lines
    # and dotenv loads those as empty strings, which setdefault won't replace.
    for key in ("OPENAI_API_KEY", "ANTHROPIC_API_KEY", "ALPHA_VANTAGE_API_KEY"):
        os.environ[key] = os.environ.get(key) or "dummy"

    from tradingagents.default_config import DEFAULT_CONFIG
    from tradingagents.graph.trading_graph import TradingAgentsGraph

    cfg = DEFAULT_CONFIG.copy()
    cfg["llm_provider"] = "openai"
    return TradingAgentsGraph(config=cfg)


def test_every_graph_node_is_mapped_or_internal(compiled_graph):
    unmapped = [
        node
        for node in compiled_graph.graph.nodes
        if not node.startswith(INTERNAL_NODE_PREFIXES) and node not in NODE_AGENTS
    ]
    assert not unmapped, f"upstream added/renamed nodes we don't map: {unmapped}"


def test_no_stale_mappings(compiled_graph):
    stale = [node for node in NODE_AGENTS if node not in compiled_graph.graph.nodes]
    assert not stale, f"NODE_AGENTS references nodes gone upstream: {stale}"


def test_fx_profile_graph_omits_fundamentals():
    """FX-A: the fx analyst profile must build a graph with no Fundamentals
    nodes, and every node it does have must be in our event map."""
    from tradingagents.default_config import DEFAULT_CONFIG
    from tradingagents.graph.trading_graph import TradingAgentsGraph

    cfg = DEFAULT_CONFIG.copy()
    cfg["llm_provider"] = "openai"
    cfg["benchmark_ticker"] = "DX-Y.NYB"
    g = TradingAgentsGraph(selected_analysts=("market", "news", "social"), config=cfg)
    nodes = list(g.graph.nodes)
    assert not any("Fundamentals" in n for n in nodes)
    unmapped = [
        n for n in nodes
        if not n.startswith(INTERNAL_NODE_PREFIXES) and n not in NODE_AGENTS
    ]
    assert not unmapped, f"fx-profile nodes missing from NODE_AGENTS: {unmapped}"


def test_precision_patch_contract():
    """PATCH 1 (docs/engine-patches.md): the patched fetch must exist and the
    class-decimal logic must match harmony_core.instruments."""
    from tradingagents.dataflows import y_finance

    assert hasattr(y_finance, "get_YFin_data_online"), (
        "upstream renamed get_YFin_data_online — revisit PATCH 1"
    )

    from harmony_engine.patches import _class_decimals

    assert _class_decimals("EURUSD") == 5
    assert _class_decimals("USDJPY") == 3
    assert _class_decimals("EURUSD=X") == 5
    assert _class_decimals("XAUUSD") == 2
    assert _class_decimals("AAPL") == 2

    # keep the engine-local copy in lockstep with the core module
    from harmony_core.instruments import decimals_for

    for sym in ("EURUSD", "USDJPY", "GBPJPY", "XAUUSD", "AAPL"):
        assert _class_decimals(sym) == decimals_for(sym), f"drift on {sym}"


def test_propagate_private_api_still_exists(compiled_graph):
    """RealRunner replicates propagate()'s pre/post steps; fail fast if they move."""
    for attr in ("_resolve_pending_entries", "memory_log", "propagator", "_log_state",
                 "resolve_instrument_context"):
        assert hasattr(compiled_graph, attr), f"upstream removed {attr}"
    assert hasattr(compiled_graph.memory_log, "get_past_context")
    assert hasattr(compiled_graph.memory_log, "store_decision")
    assert hasattr(compiled_graph.propagator, "create_initial_state")
    assert hasattr(compiled_graph.propagator, "get_graph_args")
