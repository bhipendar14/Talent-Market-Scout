"""LangGraph workflow definition and in-memory runtime services."""

from langgraph.checkpoint.memory import MemorySaver
from langgraph.graph import END, START, StateGraph
from langgraph.store.memory import InMemoryStore
from langgraph.types import Send

from src.nodes import (
    analyze_batch,
    confirm_preferences,
    prepare_batches,
    route_after_confirmation,
    search_jobs,
    synthesize,
    validate_preferences,
)
from src.state import ScoutState


def _dispatch_batches(state: ScoutState) -> list[Send] | str:
    batches = state.get("batches", [])
    if not batches:
        return "synthesize"
    return [
        Send(
            "analyze_batch",
            {"batch_jobs": batch, "preferences": state["preferences"]},
        )
        for batch in batches
    ]


def build_graph():
    builder = StateGraph(ScoutState)
    builder.add_node("validate_preferences", validate_preferences)
    builder.add_node("confirm_preferences", confirm_preferences)
    builder.add_node("search_jobs", search_jobs)
    builder.add_node("prepare_batches", prepare_batches)
    builder.add_node("analyze_batch", analyze_batch)
    builder.add_node("synthesize", synthesize)
    builder.add_node("finish", lambda state: {"status": "cancelled"})

    builder.add_edge(START, "validate_preferences")
    builder.add_edge("validate_preferences", "confirm_preferences")
    builder.add_conditional_edges(
        "confirm_preferences",
        route_after_confirmation,
        {"search_jobs": "search_jobs", "finish": "finish"},
    )
    builder.add_edge("search_jobs", "prepare_batches")
    builder.add_conditional_edges(
        "prepare_batches",
        _dispatch_batches,
        {"synthesize": "synthesize"},
    )
    builder.add_edge("analyze_batch", "synthesize")
    builder.add_edge("synthesize", END)
    builder.add_edge("finish", END)
    return builder.compile(checkpointer=MemorySaver(), store=InMemoryStore())


graph = build_graph()
