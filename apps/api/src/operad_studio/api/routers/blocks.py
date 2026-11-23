"""HTTP routes for the block catalog available to pipelines."""

from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, Request

from operad_studio.blocks import BlockDefinition, BlockRegistry, UnknownBlockError

router = APIRouter(tags=["blocks"])


def _get_registry(request: Request) -> BlockRegistry:
    registry: BlockRegistry = request.app.state.block_registry
    return registry


BlockRegistryDep = Annotated[BlockRegistry, Depends(_get_registry)]


@router.get("/blocks")
def list_blocks(registry: BlockRegistryDep) -> list[BlockDefinition]:
    """List the registered blocks, sorted by id."""
    return list(registry.list())


@router.get("/blocks/{block_id}")
def get_block(block_id: str, registry: BlockRegistryDep) -> BlockDefinition:
    """Return one registered block definition."""
    try:
        return registry.get(block_id)
    except UnknownBlockError:
        raise HTTPException(status_code=404, detail=f"unknown block {block_id!r}") from None
