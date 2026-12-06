"""HTTP routes for the block catalog available to pipelines."""

from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, Request

from operad_studio.api.config import Settings, get_settings
from operad_studio.blocks import BlockDefinition, BlockRegistry, UnknownBlockError

router = APIRouter(tags=["blocks"])


def _get_registry(request: Request) -> BlockRegistry:
    registry: BlockRegistry = request.app.state.block_registry
    return registry


BlockRegistryDep = Annotated[BlockRegistry, Depends(_get_registry)]


class CatalogBlock(BlockDefinition):
    """Block definition with its visibility in the add-block catalog."""

    hidden_from_library: bool


@router.get("/blocks")
def list_blocks(
    registry: BlockRegistryDep,
    settings: Annotated[Settings, Depends(get_settings)],
    include_hidden: bool = False,
) -> list[CatalogBlock]:
    """List visible blocks by id, or include metadata for existing graphs."""
    catalog: list[CatalogBlock] = []
    for block in registry.list():
        hidden = block.category == "Test" and not settings.show_test_blocks
        if include_hidden or not hidden:
            catalog.append(CatalogBlock(**block.model_dump(), hidden_from_library=hidden))
    return catalog


@router.get("/blocks/{block_id}")
def get_block(block_id: str, registry: BlockRegistryDep) -> BlockDefinition:
    """Return one registered block definition."""
    try:
        return registry.get(block_id)
    except UnknownBlockError:
        raise HTTPException(status_code=404, detail=f"unknown block {block_id!r}") from None
