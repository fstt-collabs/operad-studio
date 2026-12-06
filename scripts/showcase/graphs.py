"""Small helpers for declaring representative pipeline graphs."""

from operad_studio.pipelines.models import (
    BlockInstance,
    CanvasPosition,
    Link,
    PipelineDefinition,
    PortRef,
)


def node(
    instance: str, block: str, column: int, row: int = 0, /, **config: object
) -> BlockInstance:
    return BlockInstance(
        id=instance,
        block=block,
        config=config,
        position=CanvasPosition(x=column * 320, y=row * 200),
    )


def csv_source(file_id: str, *, row: int = 0) -> BlockInstance:
    return node("source", "data.load_csv", 0, row, file_id=file_id)


def pipeline(
    name: str,
    blocks: tuple[BlockInstance, ...],
    *links: Link,
) -> PipelineDefinition:
    return PipelineDefinition(name=name, blocks=blocks, links=links)


def wire(source: str, target: str, *, slot: str | None = None) -> Link:
    source_node, source_port = source.split(".", 1)
    target_node, target_port = target.split(".", 1)
    return Link(
        source=PortRef(block=source_node, port=source_port),
        target=PortRef(block=target_node, port=target_port, slot=slot),
    )
