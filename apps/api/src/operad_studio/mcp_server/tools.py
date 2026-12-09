"""The agent-facing tool catalog, backed by the Studio API."""

from __future__ import annotations

import base64
from codecs import getincrementaldecoder
from typing import Annotated, Literal

from mcp.server.fastmcp import FastMCP, Image
from mcp.server.fastmcp.exceptions import ToolError
from mcp.types import ToolAnnotations
from pydantic import AwareDatetime, BaseModel, Field, TypeAdapter

from operad_studio.api.routers.blocks import CatalogBlock
from operad_studio.api.schemas import (
    ArtifactCleanupPreview,
    ArtifactCleanupRequest,
    ArtifactInfo,
    CreateDataFileRequest,
    CreatePipelineRequest,
    CreateProjectRequest,
    DataFileInfo,
    PipelineDetail,
    PipelineInfo,
    ProjectInfo,
    ProjectSummary,
    RunDetail,
    RunEventPage,
    RunSummary,
    StartedRun,
    StartRunRequest,
    ValidatePipelineRequest,
)
from operad_studio.blocks.contracts import BlockDefinition
from operad_studio.mcp_server.client import StudioClient
from operad_studio.pipelines.models import PipelineDefinition
from operad_studio.pipelines.validation import ValidationReport
from operad_studio.runs.snapshots import RunSnapshot

ItemId = Annotated[str, Field(pattern=r"^[a-zA-Z0-9][a-zA-Z0-9_.-]{0,127}$")]
RequestKey = Annotated[
    ItemId, Field(description="A unique key for this submission. Reuse it only to retry this call.")
]
PageSize = Annotated[int, Field(ge=1, le=100)]
Offset = Annotated[int, Field(ge=0, le=2**31 - 1)]
EventCursor = Annotated[int, Field(ge=0, le=2**63 - 1)]
TableFormat = Literal["csv", "tsv"]
_READ = ToolAnnotations(readOnlyHint=True, openWorldHint=False)
_WRITE = ToolAnnotations(readOnlyHint=False, destructiveHint=False, openWorldHint=False)
_REPLACE = ToolAnnotations(readOnlyHint=False, destructiveHint=True, openWorldHint=False)
_PREVIEW_BYTES = 64 * 1024
_IMPORT_BYTES = 256 * 1024


class Page[T](BaseModel):
    items: list[T]
    next_offset: int | None


class BlockSummary(BaseModel):
    id: str
    name: str
    category: str | None
    description: str
    version: str


class TableColumn(BaseModel):
    index: int
    name: str


class TableRow(BaseModel):
    number: int
    values: list[str]


class TablePreview(BaseModel):
    columns: list[TableColumn]
    rows: list[TableRow]
    column_count: int = Field(alias="columnCount")
    row_count: int = Field(alias="rowCount")
    complete: bool = Field(description="False when the row count and tail only cover the sample.")


class ContentPreview(BaseModel):
    text: str
    truncated: bool


class Changed(BaseModel):
    changed: Literal[True] = True


def _page[T](items: list[T], offset: int, limit: int) -> Page[T]:
    end = offset + limit
    return Page[T](items=items[offset:end], next_offset=end if end < len(items) else None)


async def _remote_page[T](
    api: StudioClient,
    adapter: TypeAdapter[list[T]],
    path: str,
    limit: int,
    offset: int,
    **filters: str,
) -> Page[T]:
    items = await api.get(adapter, path, params={"limit": limit + 1, "offset": offset, **filters})
    return Page[T](items=items[:limit], next_offset=offset + limit if len(items) > limit else None)


async def _preview(
    api: StudioClient, path: str, table: TableFormat | None
) -> TablePreview | ContentPreview:
    if table is not None:
        return await api.get(
            TypeAdapter(TablePreview), path, params={"table": table, "bounded": True}
        )
    content, _ = await api.read(path, params={"preview": "true"})
    truncated = len(content) > _PREVIEW_BYTES
    try:
        # Decode complete UTF-8 characters even if the byte cap split the last one.
        text = getincrementaldecoder("utf-8-sig")().decode(
            content[:_PREVIEW_BYTES], final=not truncated
        )
        if "\x00" in text:
            raise UnicodeError
    except UnicodeError:
        raise ToolError("unsupported_preview: Open this binary file in Studio.") from None
    return ContentPreview(text=text, truncated=truncated)


def register_resources(server: FastMCP, api: StudioClient) -> None:
    @server.resource("operad://pipelines/{pipeline_id}", mime_type="application/json")
    async def saved_pipeline(pipeline_id: ItemId) -> str:
        """A saved pipeline graph, including its name and revision."""
        item = await api.get(TypeAdapter(PipelineDetail), f"pipelines/{pipeline_id}")
        return item.model_dump_json()

    @server.resource("operad://runs/{run_id}/snapshot", mime_type="application/json")
    async def run_snapshot(run_id: ItemId) -> str:
        """The recorded definition, block versions, and external inputs for a run."""
        item = await api.get(TypeAdapter(RunSnapshot), f"runs/{run_id}/snapshot")
        return item.model_dump_json()

    @server.resource("operad://artifacts/{artifact_id}", mime_type="application/json")
    async def artifact_metadata(artifact_id: ItemId) -> str:
        """Artifact metadata, including pin and pruning state."""
        item = await api.get(TypeAdapter(ArtifactInfo), f"artifacts/{artifact_id}")
        return item.model_dump_json()

    @server.resource("operad://artifacts/{artifact_id}/text", mime_type="application/json")
    async def artifact_text(artifact_id: ItemId) -> str:
        """A bounded text preview with an explicit truncation flag."""
        item = await _preview(api, f"artifacts/{artifact_id}/content", table=None)
        return item.model_dump_json()


def register_read_tools(server: FastMCP, api: StudioClient) -> None:
    @server.tool(annotations=_READ)
    async def list_blocks(
        category: str | None = None,
        query: str | None = None,
        limit: PageSize = 25,
        offset: Offset = 0,
    ) -> Page[BlockSummary]:
        """Find visible blocks by category and text. Use get_block for ports and configuration."""
        blocks = await api.get(TypeAdapter(list[CatalogBlock]), "blocks")
        term = query.casefold() if query else ""
        items = [
            BlockSummary.model_validate(block, from_attributes=True)
            for block in blocks
            if (category is None or (block.category or "").casefold() == category.casefold())
            and term in f"{block.id} {block.name} {block.description}".casefold()
        ]
        return _page(items, offset, limit)

    @server.tool(annotations=_READ)
    async def get_block(block_id: ItemId) -> BlockDefinition:
        """Get a registered block's ports, version, and configuration JSON schema."""
        return await api.get(TypeAdapter(BlockDefinition), f"blocks/{block_id}")

    @server.tool(annotations=_READ)
    async def list_projects(limit: PageSize = 25, offset: Offset = 0) -> Page[ProjectSummary]:
        """List Studio projects, including counts and recent activity."""
        return await _remote_page(api, TypeAdapter(list[ProjectSummary]), "projects", limit, offset)

    @server.tool(annotations=_READ)
    async def get_project(project_id: ItemId) -> ProjectInfo:
        """Get a project by ID. List its pipelines, files, and runs with the scoped tools."""
        return await api.get(TypeAdapter(ProjectInfo), f"projects/{project_id}")

    @server.tool(annotations=_READ)
    async def list_data_files(
        project_id: ItemId, limit: PageSize = 25, offset: Offset = 0
    ) -> Page[DataFileInfo]:
        """List the project's inputs, including file IDs, sizes and checksums."""
        return await _remote_page(
            api, TypeAdapter(list[DataFileInfo]), f"projects/{project_id}/data-files", limit, offset
        )

    @server.tool(annotations=_READ)
    async def get_data_file(file_id: ItemId) -> DataFileInfo:
        """Get metadata for an existing project file."""
        return await api.get(TypeAdapter(DataFileInfo), f"data-files/{file_id}")

    @server.tool(annotations=_READ)
    async def get_data_file_columns(
        file_id: ItemId,
        loader: Literal["csv", "excel", "json"] = "csv",
        sheet_index: Annotated[int, Field(ge=0)] = 0,
        sheet_name: str | None = None,
        lines: bool = False,
    ) -> list[str]:
        """Inspect column names as Studio's loader sees them; lines selects NDJSON."""
        params = {"loader": loader, "sheet_index": sheet_index, "lines": lines}
        if sheet_name is not None:
            params["sheet_name"] = sheet_name
        return await api.get(TypeAdapter(list[str]), f"data-files/{file_id}/columns", params=params)

    @server.tool(annotations=_READ)
    async def preview_data_file(
        file_id: ItemId, table: TableFormat | None = None
    ) -> TablePreview | ContentPreview:
        """Preview up to 64 KiB of UTF-8 data or sample a CSV/TSV table."""
        return await _preview(api, f"data-files/{file_id}/content", table)

    @server.tool(annotations=_READ)
    async def list_pipelines(
        project_id: ItemId, limit: PageSize = 25, offset: Offset = 0
    ) -> Page[PipelineInfo]:
        """List saved pipelines without retrieving the full graph for each."""
        return await _remote_page(
            api, TypeAdapter(list[PipelineInfo]), f"projects/{project_id}/pipelines", limit, offset
        )

    @server.tool(annotations=_READ)
    async def get_pipeline(pipeline_id: ItemId) -> PipelineDetail:
        """Get the saved graph and its updated_at revision for conditional updates."""
        return await api.get(TypeAdapter(PipelineDetail), f"pipelines/{pipeline_id}")

    @server.tool(annotations=_READ)
    async def validate_pipeline(draft: ValidatePipelineRequest) -> ValidationReport:
        """Check an unsaved graph and return validation issues without running or saving it."""
        return await api.get(
            TypeAdapter(ValidationReport), "pipelines/validate", method="POST", body=draft
        )

    @server.tool(annotations=_READ)
    async def list_runs(
        limit: PageSize = 25,
        project_id: ItemId | None = None,
        pipeline_id: ItemId | None = None,
        offset: Offset = 0,
    ) -> Page[RunSummary]:
        """List recent runs newest first, optionally restricted to a project or pipeline."""
        filters: dict[str, str] = {}
        if project_id is not None:
            filters["project_id"] = project_id
        if pipeline_id is not None:
            filters["pipeline_id"] = pipeline_id
        return await _remote_page(
            api, TypeAdapter(list[RunSummary]), "runs", limit, offset, **filters
        )

    @server.tool(annotations=_READ)
    async def get_run(run_id: ItemId) -> RunDetail:
        """Get status, timings, block output summaries and failures without the log history."""
        return await api.get(TypeAdapter(RunDetail), f"runs/{run_id}/progress")

    @server.tool(annotations=_READ)
    async def get_run_events(
        run_id: ItemId, after: EventCursor = 0, limit: PageSize = 25
    ) -> RunEventPage:
        """Read events after an append cursor. Pass next_cursor to resume polling."""
        return await api.get(
            TypeAdapter(RunEventPage),
            f"runs/{run_id}/events",
            params={"after": after, "limit": limit},
        )

    @server.tool(annotations=_READ)
    async def get_run_logs(
        run_id: ItemId, after: EventCursor = 0, limit: PageSize = 25
    ) -> RunEventPage:
        """Read log events only. Pass next_cursor to retrieve later log lines."""
        return await api.get(
            TypeAdapter(RunEventPage),
            f"runs/{run_id}/events",
            params={"after": after, "limit": limit, "logs_only": True},
        )

    @server.tool(annotations=_READ)
    async def get_run_snapshot(run_id: ItemId) -> RunSnapshot:
        """Read the recorded graph, block versions and external input checksums."""
        return await api.get(TypeAdapter(RunSnapshot), f"runs/{run_id}/snapshot")

    @server.tool(annotations=_READ)
    async def list_artifacts(
        run_id: ItemId | None = None,
        limit: PageSize = 25,
        offset: Offset = 0,
        project_id: ItemId | None = None,
    ) -> Page[ArtifactInfo]:
        """List artifacts, including pins and pruning state. Specify a run or project ID."""
        if (run_id is None) == (project_id is None):
            raise ToolError("invalid_scope: Provide exactly one of run_id or project_id.")
        path = f"runs/{run_id}/artifacts" if run_id else f"projects/{project_id}/artifacts"
        return await _remote_page(api, TypeAdapter(list[ArtifactInfo]), path, limit, offset)

    @server.tool(annotations=_READ)
    async def get_artifact(artifact_id: ItemId, project_id: ItemId | None = None) -> ArtifactInfo:
        """Get artifact metadata, optionally checking that it belongs to a given project."""
        params = {"project_id": project_id} if project_id else None
        return await api.get(TypeAdapter(ArtifactInfo), f"artifacts/{artifact_id}", params=params)

    @server.tool(annotations=_READ)
    async def preview_artifact(
        artifact_id: ItemId, table: TableFormat | None = None
    ) -> TablePreview | ContentPreview:
        """Read bounded UTF-8 text (including JSON) or sample a CSV/TSV artifact."""
        return await _preview(api, f"artifacts/{artifact_id}/content", table)

    @server.tool(annotations=_READ)
    async def preview_plot(artifact_id: ItemId) -> Image:
        """Attach a PNG or JPEG plot up to 64 KiB. Open larger plots in Studio."""
        content, media_type = await api.read(
            f"artifacts/{artifact_id}/content", params={"preview": "true"}
        )
        if media_type not in ("image/png", "image/jpeg"):
            raise ToolError("unsupported_plot: This artifact is not a PNG or JPEG.")
        if len(content) > _PREVIEW_BYTES:
            raise ToolError("plot_too_large: Open plots larger than 64 KiB in Studio.")
        return Image(data=bytes(content), format=media_type.split("/")[1])

    @server.tool(annotations=_READ)
    async def preview_artifact_cleanup(
        project_id: ItemId, keep: Annotated[int, Field(ge=1, le=1000)] = 5
    ) -> ArtifactCleanupPreview:
        """Estimate how many artifacts and bytes Studio could reclaim without deleting them."""
        return await api.get(
            TypeAdapter(ArtifactCleanupPreview),
            f"projects/{project_id}/artifacts/cleanup",
            params={"keep": keep},
        )


def register_write_tools(server: FastMCP, api: StudioClient) -> None:
    @server.tool(annotations=_WRITE)
    async def create_project(project: CreateProjectRequest) -> ProjectInfo:
        """Create a Studio project with a unique name."""
        return await api.get(TypeAdapter(ProjectInfo), "projects", method="POST", body=project)

    @server.tool(annotations=_REPLACE)
    async def rename_project(project_id: ItemId, project: CreateProjectRequest) -> ProjectInfo:
        """Change a project's name."""
        return await api.get(
            TypeAdapter(ProjectInfo), f"projects/{project_id}", method="PATCH", body=project
        )

    @server.tool(annotations=_WRITE)
    async def import_data_file(
        project_id: ItemId,
        name: Annotated[str, Field(min_length=1, max_length=200)],
        content: Annotated[str, Field(max_length=4 * ((_IMPORT_BYTES + 2) // 3))],
        encoding: Literal["text", "base64"] = "text",
    ) -> DataFileInfo:
        """Import inline text or standard base64 (256 KiB decoded) into a project."""
        try:
            data = (
                content.encode("utf-8")
                if encoding == "text"
                else base64.b64decode(content, validate=True)
            )
        except ValueError:
            raise ToolError("invalid_file_content: Supply UTF-8 text or valid base64.") from None
        if len(data) > _IMPORT_BYTES:
            raise ToolError("file_too_large: Upload files above 256 KiB in Studio.")
        body = CreateDataFileRequest(name=name, content=base64.b64encode(data))
        return await api.get(
            TypeAdapter(DataFileInfo), f"projects/{project_id}/data-files", method="POST", body=body
        )

    @server.tool(annotations=_WRITE)
    async def create_pipeline(
        project_id: ItemId, pipeline: CreatePipelineRequest
    ) -> PipelineDetail:
        """Save a pipeline draft in a project. Validate separately before running."""
        return await api.get(
            TypeAdapter(PipelineDetail),
            f"projects/{project_id}/pipelines",
            method="POST",
            body=pipeline,
        )

    @server.tool(annotations=_REPLACE)
    async def update_pipeline(
        pipeline_id: ItemId, pipeline: CreatePipelineRequest, expected_updated_at: AwareDatetime
    ) -> PipelineDetail:
        """Replace a saved graph using the updated_at from the last get_pipeline result."""
        # Older APIs ignore the revision query parameter and overwrite the graph.
        await api.check_protocol()
        return await api.get(
            TypeAdapter(PipelineDetail),
            f"pipelines/{pipeline_id}",
            method="PUT",
            body=pipeline,
            params={"expected_updated_at": expected_updated_at.isoformat()},
        )

    @server.tool(annotations=_WRITE)
    async def start_saved_run(pipeline_id: ItemId, request_key: RequestKey) -> StartedRun:
        """Submit a saved definition. Retry with the same request key to recover its run ID."""
        return await api.submit_run("runs", request_key, StartRunRequest(pipeline_id=pipeline_id))

    @server.tool(annotations=_WRITE)
    async def start_draft_run(
        definition: PipelineDefinition,
        request_key: RequestKey,
        project_id: ItemId | None = None,
        draft_pipeline_id: ItemId | None = None,
    ) -> StartedRun:
        """Run an inline graph without saving edits. Provide a project ID for its inputs."""
        body = StartRunRequest(
            definition=definition, project_id=project_id, draft_pipeline_id=draft_pipeline_id
        )
        return await api.submit_run("runs", request_key, body)

    @server.tool(annotations=_REPLACE)
    async def cancel_run(run_id: ItemId) -> RunSummary:
        """Request cancellation of an active run. Its outputs will be discarded."""
        return await api.get(TypeAdapter(RunSummary), f"runs/{run_id}/cancel", method="POST")

    @server.tool(annotations=_WRITE)
    async def rerun_snapshot(run_id: ItemId, request_key: RequestKey) -> StartedRun:
        """Submit a new run from a snapshot after Studio verifies its recorded dependencies."""
        return await api.submit_run(f"runs/{run_id}/rerun", request_key)

    @server.tool(annotations=_REPLACE)
    async def set_artifact_pin(project_id: ItemId, artifact_id: ItemId, pinned: bool) -> Changed:
        """Protect one artifact from cleanup or remove that protection."""
        await api.read(
            f"projects/{project_id}/artifacts/{artifact_id}/pin",
            method="PATCH",
            body={"pinned": pinned},
        )
        return Changed()

    @server.tool(annotations=_REPLACE)
    async def set_run_artifact_pin(project_id: ItemId, run_id: ItemId, pinned: bool) -> Changed:
        """Protect a run's artifacts from cleanup or remove that protection."""
        await api.read(
            f"projects/{project_id}/runs/{run_id}/artifact-pin",
            method="PATCH",
            body={"pinned": pinned},
        )
        return Changed()


def register_destructive_tools(server: FastMCP, api: StudioClient) -> None:
    async def delete(path: str, target_id: str, confirm_id: str) -> Changed:
        if confirm_id != target_id:
            raise ToolError("confirmation_required: confirm_id must match the exact target ID.")
        await api.read(path, method="DELETE")
        return Changed()

    @server.tool(annotations=_REPLACE)
    async def delete_project(project_id: ItemId, confirm_id: ItemId) -> Changed:
        """Permanently delete a project and its contents. Requires matching confirmation ID."""
        return await delete(f"projects/{project_id}", project_id, confirm_id)

    @server.tool(annotations=_REPLACE)
    async def delete_pipeline(pipeline_id: ItemId, confirm_id: ItemId) -> Changed:
        """Permanently delete a saved pipeline. Its past runs and snapshots are retained."""
        return await delete(f"pipelines/{pipeline_id}", pipeline_id, confirm_id)

    @server.tool(annotations=_REPLACE)
    async def delete_data_file(file_id: ItemId, confirm_id: ItemId) -> Changed:
        """Permanently delete a project data file. Pipelines that use it may fail."""
        return await delete(f"data-files/{file_id}", file_id, confirm_id)

    @server.tool(annotations=_REPLACE)
    async def prune_artifacts(
        project_id: ItemId,
        token: Annotated[str, Field(pattern=r"^[0-9a-f]{64}$")],
        keep: Annotated[int, Field(ge=1, le=1000)] = 5,
    ) -> ArtifactCleanupPreview:
        """Prune old unpinned artifact bytes using a fresh cleanup preview token."""
        return await api.get(
            TypeAdapter(ArtifactCleanupPreview),
            f"projects/{project_id}/artifacts/cleanup",
            method="POST",
            body=ArtifactCleanupRequest(keep=keep, token=token),
        )
