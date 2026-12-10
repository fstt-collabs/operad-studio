from __future__ import annotations

import threading
from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import FastAPI, HTTPException
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles

from operad_studio import __version__
from operad_studio.api.artifact_retention import ArtifactRetention
from operad_studio.api.config import get_settings
from operad_studio.api.data_file_store import DataFileStore
from operad_studio.api.db import SessionLocal
from operad_studio.api.pipeline_store import PipelineStore
from operad_studio.api.project_archive import ProjectArchiveStore
from operad_studio.api.project_store import ProjectStore
from operad_studio.api.routers import (
    artifacts,
    blocks,
    data_files,
    health,
    mcp_status,
    pipelines,
    projects,
    runs,
    updates,
)
from operad_studio.api.routers import (
    settings as settings_router,
)
from operad_studio.api.run_store import RunStore
from operad_studio.api.schemas import RuntimeSettings
from operad_studio.api.settings_store import SettingsStore
from operad_studio.artifacts.cleanup import (
    clean_artifact_rows,
    clean_orphans,
    discard_run_artifacts,
)
from operad_studio.artifacts.store import ArtifactStore
from operad_studio.blocks import builtin_registry, builtin_runner_registry
from operad_studio.blocks.context import BlockContext
from operad_studio.paths import get_paths
from operad_studio.pipelines import PipelineExecutor
from operad_studio.runs.pids import reap_orphans
from operad_studio.runs.pipeline_process import prime_worker_process
from operad_studio.runs.supervisor import RunSupervisor


def create_app() -> FastAPI:
    settings = get_settings()

    @asynccontextmanager
    async def lifespan(app: FastAPI):
        get_paths().ensure()
        # Stop workers orphaned by a dead parent before they write more events.
        reap_orphans()
        # No run can still be writing artifacts at startup.
        clean_orphans(get_paths().artifacts)
        clean_artifact_rows(get_paths().artifacts, SessionLocal)
        store = RunStore()
        for recovered_run_id in store.recover_interrupted():
            # Interrupted runs are aborted: their artifacts feed no later
            # block, matching the worker-crash and cancel cleanup paths.
            discard_run_artifacts(get_paths().artifacts, SessionLocal, recovered_run_id)
        settings_store = SettingsStore(RuntimeSettings(max_run_workers=settings.max_run_workers))
        runtime_settings = settings_store.load()
        registry = builtin_registry()
        data_files = DataFileStore()
        artifacts = ArtifactStore(session_factory=SessionLocal)
        retention = ArtifactRetention(artifacts)
        retention.remove_pruned_files()
        executor = PipelineExecutor(
            builtin_runner_registry(),
            max_block_workers=runtime_settings.max_block_workers,
        )
        supervisor = RunSupervisor(
            executor=executor,
            store=store,
            context=BlockContext(
                run_id="", block_id="", data_files=data_files, artifacts=artifacts
            ),
            max_workers=runtime_settings.max_run_workers,
            max_block_workers=runtime_settings.max_block_workers,
        )
        app.state.block_registry = registry
        app.state.supervisor = supervisor
        app.state.project_store = ProjectStore(data_files=data_files, artifacts=artifacts)
        app.state.project_archives = ProjectArchiveStore(registry, data_files)
        app.state.pipeline_store = PipelineStore(registry=registry)
        app.state.data_file_store = data_files
        app.state.artifact_store = artifacts
        app.state.artifact_retention = retention
        app.state.settings_store = settings_store
        app.state.mcp_connections = mcp_status.BridgeConnections()
        # Warm the worker machinery off the request path: the first run should
        # not wait for the block libraries to import inside a fresh process.
        threading.Thread(target=prime_worker_process, name="pipeline-prime", daemon=True).start()
        try:
            yield
        finally:
            supervisor.shutdown()
            executor.close()

    app = FastAPI(
        title="Operad Studio API",
        version=__version__,
        description="Scaffold API for the local-first Operad Studio app.",
        docs_url="/api/docs",
        redoc_url=None,
        openapi_url="/api/openapi.json",
        lifespan=lifespan,
    )

    if settings.cors_origins:
        app.add_middleware(
            CORSMiddleware,
            allow_origins=settings.cors_origins,
            allow_credentials=True,
            allow_methods=["*"],
            allow_headers=["*"],
        )

    @app.get("/api", include_in_schema=False)
    def api_root() -> dict[str, str]:
        return {"app": "Operad Studio", "version": __version__}

    app.include_router(health.router, prefix="/api")
    app.include_router(blocks.router, prefix="/api")
    app.include_router(projects.router, prefix="/api")
    app.include_router(pipelines.router, prefix="/api")
    app.include_router(data_files.router, prefix="/api")
    app.include_router(artifacts.router, prefix="/api")
    app.include_router(runs.router, prefix="/api")
    app.include_router(settings_router.router, prefix="/api")
    app.include_router(updates.router, prefix="/api")
    app.include_router(mcp_status.router, prefix="/api")

    _mount_spa(app, settings.resolved_static_dir)
    return app


def _mount_spa(app: FastAPI, static_dir: Path | None) -> None:
    """Serve the built SPA. During development Vite serves it instead."""

    if static_dir is None:
        return

    root = static_dir.resolve()
    assets = root / "assets"
    if assets.is_dir():
        app.mount("/assets", StaticFiles(directory=assets), name="assets")

    @app.get("/{path:path}", include_in_schema=False)
    def spa(path: str) -> FileResponse:
        if path == "api" or path.startswith("api/"):
            raise HTTPException(status_code=404, detail="Not found")

        candidate = (root / path).resolve()
        if path and candidate.is_file() and candidate.is_relative_to(root):
            return FileResponse(candidate)

        return FileResponse(root / "index.html", headers={"Cache-Control": "no-cache"})


app = create_app()
