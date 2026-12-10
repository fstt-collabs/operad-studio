import asyncio
import json
import socket
import sys
import time
from collections.abc import AsyncIterator, Iterator
from contextlib import asynccontextmanager
from io import StringIO
from threading import Thread
from uuid import uuid4

import httpx
import pytest
import uvicorn
from mcp import ClientSession, StdioServerParameters
from mcp.client.stdio import stdio_client
from mcp.server.fastmcp import FastMCP
from mcp.server.fastmcp.exceptions import ToolError
from mcp.types import ImageContent, TextResourceContents
from pydantic import AnyUrl
from scripts.showcase.iris import classify, csv_bytes

from operad_studio.api.main import create_app
from operad_studio.api.routers.mcp_status import BridgeConnections, BridgeHeartbeat
from operad_studio.api.table_preview import table_preview
from operad_studio.mcp_server.client import StudioClient, local_origin
from operad_studio.mcp_server.tools import register_write_tools
from operad_studio.migrations.runner import migrate


@pytest.fixture
def running_studio(monkeypatch: pytest.MonkeyPatch) -> Iterator[str]:
    migrate()
    monkeypatch.setattr("operad_studio.api.main.prime_worker_process", lambda: None)
    with socket.socket() as listener:
        listener.bind(("127.0.0.1", 0))
        origin = f"http://127.0.0.1:{listener.getsockname()[1]}"
        server = uvicorn.Server(uvicorn.Config(create_app(), log_level="error"))
        thread = Thread(target=server.run, kwargs={"sockets": [listener]}, daemon=True)
        thread.start()
        try:
            deadline = time.monotonic() + 10
            while not server.started and thread.is_alive() and time.monotonic() < deadline:
                time.sleep(0.02)
            assert server.started
            yield origin
        finally:
            server.should_exit = True
            thread.join(timeout=15)
            assert not thread.is_alive()


@asynccontextmanager
async def _agent(
    origin: str, *, write: bool = False, destructive: bool = False
) -> AsyncIterator[ClientSession]:
    arguments = ["-m", "operad_studio", "mcp", "--url", origin]
    if write:
        arguments.append("--allow-write")
    if destructive:
        arguments.append("--allow-destructive")
    params = StdioServerParameters(command=sys.executable, args=arguments)
    async with stdio_client(params) as (reader, writer), ClientSession(reader, writer) as session:
        await session.initialize()
        yield session


async def _call(session: ClientSession, tool: str, **kwargs) -> dict:
    result = await session.call_tool(tool, kwargs)
    assert not result.isError, result.content
    assert result.structuredContent is not None
    return result.structuredContent


async def _wait_for_run(session: ClientSession, run_id: str) -> dict:
    async with asyncio.timeout(45):
        while True:
            run = await _call(session, "get_run", run_id=run_id)
            if run["status"] not in ("pending", "running"):
                return run
            await asyncio.sleep(0.1)


def test_stdio_agent_workflow(running_studio: str) -> None:
    async def exercise() -> None:
        async with httpx.AsyncClient(base_url=f"{running_studio}/api/") as http:
            async with (
                _agent(running_studio) as reader,
                _agent(running_studio, write=True) as agent,
            ):
                reader_tools = {tool.name for tool in (await reader.list_tools()).tools}
                writer_tools = {tool.name for tool in (await agent.list_tools()).tools}
                assert {"create_project", "start_saved_run"} <= writer_tools - reader_tools
                assert "delete_project" not in writer_tools
                assert not (await _call(reader, "get_studio_status"))["write_enabled"]
                assert (await _call(agent, "get_studio_status"))["write_enabled"]
                assert (
                    await reader.call_tool("create_project", {"project": {"name": "No"}})
                ).isError
                async with asyncio.timeout(5):
                    while True:
                        status = (await http.get("mcp/status")).json()
                        if status["read_only"] == status["write"] == 1 and status["recent"] == 2:
                            break
                        await asyncio.sleep(0.05)
                catalog = await _call(reader, "list_blocks", query="load csv")
                assert any(item["id"] == "data.load_csv" for item in catalog["items"])
                block = await _call(reader, "get_block", block_id="data.load_csv")
                assert "file_id" in block["config_schema"]["properties"]
                project = await _call(agent, "create_project", project={"name": f"MCP {uuid4()}"})
                project_id = project["id"]
                try:
                    run_id, plot_id = await _exercise_project(reader, agent, http, project_id)
                    async with _agent(running_studio, write=True, destructive=True) as admin:
                        await _exercise_cleanup(admin, project_id, run_id, plot_id)
                finally:
                    response = await http.delete(f"projects/{project_id}")
                    assert response.status_code == 204, response.text
            async with asyncio.timeout(18):
                while True:
                    status = (await http.get("mcp/status")).json()
                    if status["read_only"] == status["write"] == status["destructive"] == 0:
                        break
                    await asyncio.sleep(0.1)

    asyncio.run(exercise())


async def _exercise_project(
    reader: ClientSession, agent: ClientSession, http: httpx.AsyncClient, project_id: str
) -> tuple[str, str]:
    data = await _call(
        agent,
        "import_data_file",
        project_id=project_id,
        name="iris.csv",
        content=csv_bytes().decode(),
    )
    file_id = data["id"]
    columns = await _call(reader, "get_data_file_columns", file_id=file_id)
    assert "target" in columns["result"]
    sample = (await _call(reader, "preview_data_file", file_id=file_id, table="csv"))["result"]
    assert sample["rowCount"] == 150 and sample["complete"]

    graph = classify(file_id).definition.model_dump(mode="json")
    invalid = await _call(reader, "validate_pipeline", draft={"name": "", "blocks": []})
    assert not invalid["valid"] and invalid["issues"]
    rejected = await agent.call_tool(
        "start_draft_run",
        {
            "definition": {"name": "Invalid", "blocks": [{"id": "bad", "block": "unknown.block"}]},
            "project_id": project_id,
            "request_key": uuid4().hex,
        },
    )
    assert rejected.isError and "invalid_request" in str(rejected.content)
    assert (await _call(reader, "validate_pipeline", draft=graph))["valid"]
    payload = {"name": graph["name"], "definition": graph}
    pipeline = await _call(agent, "create_pipeline", project_id=project_id, pipeline=payload)
    pipeline_id = pipeline["id"]
    updated = await _call(
        agent,
        "update_pipeline",
        pipeline_id=pipeline_id,
        pipeline=payload,
        expected_updated_at=pipeline["updated_at"],
    )
    assert updated["updated_at"] != pipeline["updated_at"]
    response = await http.put(f"pipelines/{pipeline_id}", json=payload)
    assert response.status_code == 200
    stale = await agent.call_tool(
        "update_pipeline",
        {
            "pipeline_id": pipeline_id,
            "pipeline": payload,
            "expected_updated_at": updated["updated_at"],
        },
    )
    assert stale.isError and "stale_revision" in str(stale.content)

    key = uuid4().hex
    args = {"pipeline_id": pipeline_id, "request_key": key}
    run, duplicate = await asyncio.gather(
        _call(agent, "start_saved_run", **args),
        _call(agent, "start_saved_run", **args),
    )
    run_id = run["run_id"]
    assert duplicate["run_id"] == run_id
    rejected = await agent.call_tool("rerun_snapshot", {"run_id": run_id, "request_key": key})
    assert rejected.isError and "request_key_conflict" in str(rejected.content)
    finished = await _wait_for_run(reader, run_id)
    assert finished["status"] == "succeeded", finished
    assert next(block for block in finished["blocks"] if block["block"] == "metrics")["outputs"]
    events = await _call(reader, "get_run_events", run_id=run_id, limit=1)
    assert events["has_more"] and len(events["items"]) == 1
    next_page = await _call(reader, "get_run_events", run_id=run_id, after=events["next_cursor"])
    assert next_page["items"][0]["seq"] > events["next_cursor"]
    logs = await _call(reader, "get_run_logs", run_id=run_id)
    assert all(item["event"]["kind"] == "log" for item in logs["items"])

    artifacts = await _call(reader, "list_artifacts", run_id=run_id)
    plot_id = next(item["id"] for item in artifacts["items"] if item["kind"] == "plot")
    plot = await reader.call_tool("preview_plot", {"artifact_id": plot_id})
    assert not plot.isError and isinstance(plot.content[0], ImageContent), plot.content
    snapshot = await _call(reader, "get_run_snapshot", run_id=run_id)
    assert snapshot["definition"]["name"] == graph["name"]
    rerun_key = uuid4().hex
    rerun = await _call(agent, "rerun_snapshot", run_id=run_id, request_key=rerun_key)
    assert rerun["run_id"] != run_id
    assert (await _wait_for_run(reader, rerun["run_id"]))["status"] == "succeeded"
    again = await _call(agent, "rerun_snapshot", run_id=run_id, request_key=rerun_key)
    assert again == {"run_id": rerun["run_id"], "status": "succeeded"}
    first_page = await _call(reader, "list_runs", project_id=project_id, limit=1)
    assert [item["id"] for item in first_page["items"]] == [rerun["run_id"]]
    last_page = await _call(
        reader, "list_runs", project_id=project_id, limit=1, offset=first_page["next_offset"]
    )
    assert [item["id"] for item in last_page["items"]] == [run_id]
    assert last_page["next_offset"] is None
    artifact_page = await _call(reader, "list_artifacts", project_id=project_id, limit=1)
    assert len(artifact_page["items"]) == artifact_page["next_offset"] == 1
    uri = AnyUrl(f"operad://runs/{run_id}/snapshot")
    resource = await reader.read_resource(uri)
    content = resource.contents[0]
    assert isinstance(content, TextResourceContents)
    assert content.mimeType == "application/json"
    assert json.loads(content.text) == snapshot
    return run_id, plot_id


async def _exercise_cleanup(
    admin: ClientSession, project_id: str, run_id: str, plot_id: str
) -> None:
    assert (await _call(admin, "get_studio_status"))["destructive_enabled"]
    rejected = await admin.call_tool(
        "delete_project", {"project_id": project_id, "confirm_id": "other-project"}
    )
    assert rejected.isError and "confirmation_required" in str(rejected.content)
    await _call(admin, "get_project", project_id=project_id)
    preview_args = {"project_id": project_id, "keep": 1}
    preview = await _call(admin, "preview_artifact_cleanup", **preview_args)
    assert preview["count"] > 1
    await _call(admin, "set_artifact_pin", project_id=project_id, artifact_id=plot_id, pinned=True)
    stale = await admin.call_tool("prune_artifacts", {**preview_args, "token": preview["token"]})
    assert stale.isError and "conflict" in str(stale.content)
    preview = await _call(admin, "preview_artifact_cleanup", **preview_args)
    cleanup = await _call(admin, "prune_artifacts", token=preview["token"], **preview_args)
    assert cleanup["count"] == preview["count"]
    artifacts = (await _call(admin, "list_artifacts", run_id=run_id))["items"]
    assert sum(artifact["pruned_at"] is not None for artifact in artifacts) == cleanup["count"]
    pinned = await _call(admin, "get_artifact", artifact_id=plot_id, project_id=project_id)
    assert pinned["pinned"] and pinned["pruned_at"] is None
    mismatch = await admin.call_tool(
        "get_artifact", {"artifact_id": plot_id, "project_id": "other-project"}
    )
    assert mismatch.isError and "not_found" in str(mismatch.content)
    disposable = await _call(
        admin, "import_data_file", project_id=project_id, name="disposable.txt", content="test"
    )
    disposable_id = disposable["id"]
    await _call(admin, "delete_data_file", file_id=disposable_id, confirm_id=disposable_id)
    assert (await admin.call_tool("get_data_file", {"file_id": disposable_id})).isError


@pytest.mark.parametrize(
    "url",
    [
        "https://127.0.0.1",
        "http://localhost.example.net",
        "http://user@localhost",
        "http://127.0.0.1/api",
        "http://127.0.0.1?url=x",
        "http://[::]",
    ],
)
def test_rejects_non_loopback_origins(url: str) -> None:
    with pytest.raises(ValueError, match="loopback"):
        local_origin(url)


def test_bridge_activity_and_lease_expire(monkeypatch: pytest.MonkeyPatch) -> None:
    monotonic = 0
    monkeypatch.setattr("operad_studio.api.routers.mcp_status.monotonic", lambda: monotonic)
    connections = BridgeConnections()
    first, second = uuid4(), uuid4()
    busy = BridgeHeartbeat(mode="read_only", busy=True)
    assert connections.renew(first, busy).active == 1
    monotonic = 2
    recent = BridgeHeartbeat(mode="read_only", recent_seconds=6)
    finished = connections.renew(first, recent)
    assert finished.active == 0 and finished.recent == 1
    monotonic = 10
    idle = connections.renew(second, BridgeHeartbeat(mode="write"))
    assert idle.read_only == 1 and idle.recent == 0
    monotonic = 18
    assert connections.status().read_only == 0
    assert connections.status().write == 1
    connections.remove(second)
    assert connections.status().write == 0


def test_table_scan_discards_partial_record() -> None:
    data = 'name,value\nalpha,1\nbeta,"line one\nline two"\n'
    budget = data.index("\nline two") + 1
    payload = json.loads(bytes(table_preview(StringIO(data), "csv", scan_limit=budget).body))
    assert not payload["complete"]
    assert payload["rowCount"] == 1
    assert payload["rows"] == [{"number": 1, "values": ["alpha", "1"]}]


@pytest.mark.parametrize(
    ("tool", "arguments"),
    [
        ("start_saved_run", {"pipeline_id": "saved", "request_key": "retry-key"}),
        (
            "update_pipeline",
            {
                "pipeline_id": "saved",
                "pipeline": {
                    "name": "Saved",
                    "definition": {
                        "name": "Saved",
                        "blocks": [{"id": "source", "block": "data.load_csv"}],
                    },
                },
                "expected_updated_at": "2026-01-01T00:00:00Z",
            },
        ),
    ],
)
def test_write_preconditions_require_compatible_backend(tool: str, arguments: dict) -> None:
    def older_backend(request: httpx.Request) -> httpx.Response:
        assert request.method == "GET" and request.url.path == "/api/mcp/status"
        return httpx.Response(200, json={"protocol": 1, "read_only": 0, "write": 0})

    async def exercise() -> None:
        async with httpx.AsyncClient(
            base_url="http://127.0.0.1/api/", transport=httpx.MockTransport(older_backend)
        ) as http:
            server = FastMCP("Test Studio")
            register_write_tools(server, StudioClient(http))
            with pytest.raises(ToolError, match="incompatible_studio"):
                await server.call_tool(tool, arguments)

    asyncio.run(exercise())
