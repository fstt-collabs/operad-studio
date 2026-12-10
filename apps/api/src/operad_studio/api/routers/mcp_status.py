"""Short-lived connection status for the local stdio MCP bridges."""

from dataclasses import dataclass
from time import monotonic
from typing import Literal
from uuid import UUID

from fastapi import APIRouter, Request, Response
from pydantic import BaseModel, Field

from operad_studio.api.schemas import MCP_RECENT_SECONDS, McpBridgeStatus

router = APIRouter(prefix="/mcp", tags=["mcp"])
LEASE_SECONDS = 15
ConnectionMode = Literal["read_only", "write", "destructive"]


class BridgeHeartbeat(BaseModel):
    mode: ConnectionMode
    busy: bool = False
    recent_seconds: int = Field(default=0, ge=0, le=MCP_RECENT_SECONDS)


@dataclass(frozen=True)
class BridgeLease:
    mode: ConnectionMode
    expires_at: float
    busy: bool
    recent_until: float


class BridgeConnections:
    def __init__(self) -> None:
        self._active: dict[UUID, BridgeLease] = {}

    def status(self) -> McpBridgeStatus:
        now = monotonic()
        self._active = {key: lease for key, lease in self._active.items() if lease.expires_at > now}
        leases = self._active.values()
        modes = [lease.mode for lease in leases]
        return McpBridgeStatus(
            read_only=modes.count("read_only"),
            write=modes.count("write"),
            destructive=modes.count("destructive"),
            active=sum(lease.busy for lease in leases),
            recent=sum(not lease.busy and lease.recent_until > now for lease in leases),
        )

    def renew(self, connection_id: UUID, heartbeat: BridgeHeartbeat) -> McpBridgeStatus:
        now = monotonic()
        self._active[connection_id] = BridgeLease(
            mode=heartbeat.mode,
            expires_at=now + LEASE_SECONDS,
            busy=heartbeat.busy,
            recent_until=now + heartbeat.recent_seconds,
        )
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
    return connections.renew(connection_id, body)


@router.delete("/connections/{connection_id}", status_code=204)
async def disconnect(connection_id: UUID, request: Request) -> None:
    connections: BridgeConnections = request.app.state.mcp_connections
    connections.remove(connection_id)
