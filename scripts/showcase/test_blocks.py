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


def mock_etl() -> Example:
    return Example(
        pipeline(
            "Mock source transform and sink",
            (
                node("source", "source", 0, path="sample.csv"),
                node(
                    "transform", "transform", 1, strategy="normalize", columns=["value"]
                ),
                node("sink", "sink", 2, path="normalized.csv"),
            ),
            wire("source.data", "transform.data"),
            wire("transform.data", "sink.data"),
        )
    )


def batch_numbers() -> Example:
    return Example(
        pipeline(
            "Collect a batch of measurements",
            (
                node("first", "test.number", 0, value=3),
                node("second", "test.number", 0, 1, value=5),
                node("third", "test.number", 0, 2, value=8),
                node("collector", "test.collect_numbers", 1),
            ),
            wire("first.value", "collector.values", slot="slot_a"),
            wire("second.value", "collector.values", slot="slot_b"),
            wire("third.value", "collector.values", slot="slot_c"),
        )
    )


def chained_timers() -> Example:
    return Example(
        pipeline(
            "Chain timer stages",
            (
                node("number", "test.number", 0, value=11),
                node("first", "test.sleep", 1, seconds=0.05),
                node("second", "test.sleep", 2, seconds=0.05),
                node("collector", "test.collect_numbers", 3),
            ),
            wire("number.value", "first.value"),
            wire("first.value", "second.value"),
            wire("second.value", "collector.values", slot="slot_a"),
        )
    )
