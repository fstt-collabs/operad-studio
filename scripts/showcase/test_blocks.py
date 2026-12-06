"""Repeatable ports and cancellable timers for exercising the editor."""

from scripts.showcase.examples import Example
from scripts.showcase.graphs import node, pipeline, wire

NAME = "Seed: Test blocks"


def ordered_numbers() -> Example:
    return Example(
        pipeline(
            "Collect ordered numbers",
            (
                node("first", "test.number", 0, value=2),
                node("second", "test.number", 0, 1, value=7),
                node("prefix", "test.number", 0, 2, value=100),
                node("collector", "test.collect_numbers", 1, 1),
            ),
            wire("second.value", "collector.values", slot="slot_a"),
            wire("first.value", "collector.values", slot="slot_b"),
            wire("prefix.value", "collector.prefix"),
        ),
    )


def quick_timer() -> Example:
    return Example(
        pipeline(
            "Quick pass-through timer",
            (
                node("number", "test.number", 0, value=42),
                node("timer", "test.sleep", 1, seconds=0.1),
            ),
            wire("number.value", "timer.value"),
        ),
    )


def manual_timer() -> Example:
    return Example(
        pipeline(
            "Long timer for cancellation",
            (
                node("number", "test.number", 0, value=7),
                node("timer", "test.sleep", 1, seconds=30),
            ),
            wire("number.value", "timer.value"),
        ),
        status=None,
    )
