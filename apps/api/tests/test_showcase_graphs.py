from scripts.showcase.graphs import node


def test_node_keeps_layout_parameters_out_of_block_config() -> None:
    histogram = node("histogram", "viz.histogram", 2, 1, column="energy")
    assert histogram.config == {"column": "energy"}
    assert histogram.position is not None
    assert histogram.position.x == 640
    assert histogram.position.y == 200
