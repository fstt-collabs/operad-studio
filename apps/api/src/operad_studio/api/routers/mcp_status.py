"""Short-lived connection status for the local stdio MCP bridges."""

from time import monotonic
from typing import Literal
from uuid import UUID

from fastapi import APIRouter, Request, Response
from pydantic import BaseModel

from operad_studio.api.schemas import McpBridgeStatus

router = APIRouter(prefix="/mcp", tags=["mcp"])
LEASE_SECONDS = 15
ConnectionMode = Literal["read_only", "write", "destructive"]


class BridgeHeartbeat(BaseModel):
    mode: ConnectionMode


class BridgeConnections:
    def __init__(self) -> None:
        self._active: dict[UUID, tuple[ConnectionMode, float]] = {}

    def status(self) -> McpBridgeStatus:
        now = monotonic()
        self._active = {key: value for key, value in self._active.items() if value[1] > now}
        modes = [mode for mode, _ in self._active.values()]
        return McpBridgeStatus(
            read_only=modes.count("read_only"),
            write=modes.count("write"),
            destructive=modes.count("destructive"),
        )

    def renew(self, connection_id: UUID, mode: ConnectionMode) -> McpBridgeStatus:
        self._active[connection_id] = (mode, monotonic() + LEASE_SECONDS)
        return self.status()

    def remove(self, connection_id: UUID) -> None:
        self._active.pop(connection_id, None)


@router.get("/status")
async def get_status(request: Request, response: Response) -> McpBridgeStatus:
    response.headers["Cache-Control"] = "no-store"
    connections: BridgeConnections = request.app.state.mcp_connections
    return connections.status()


@router.put("/connections/{connection_id}")
async def heartbeat(
    connection_id: UUID, body: BridgeHeartbeat, request: Request
) -> McpBridgeStatus:
    connections: BridgeConnections = request.app.state.mcp_connections
    return connections.renew(connection_id, body.mode)


@router.delete("/connections/{connection_id}", status_code=204)
async def disconnect(connection_id: UUID, request: Request) -> None:
    connections: BridgeConnections = request.app.state.mcp_connections
    connections.remove(connection_id)
