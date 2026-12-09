"""Bounded HTTP access to the running Studio instance."""

from __future__ import annotations

import json
from ipaddress import ip_address
from urllib.parse import urlsplit

import httpx
from mcp.server.fastmcp.exceptions import ToolError
from pydantic import BaseModel, TypeAdapter, ValidationError

from operad_studio.api.schemas import MCP_BRIDGE_PROTOCOL, StartedRun

MAX_API_BYTES = 2 * 1024 * 1024


def local_origin(value: str) -> str:
    try:
        url = urlsplit(value)
        host = url.hostname
        port = url.port
        if not (
            url.scheme == "http"
            and host
            and url.username is None
            and url.password is None
            and url.path in ("", "/")
            and not url.query
            and not url.fragment
            and port != 0
        ):
            raise ValueError
        address = ip_address("127.0.0.1" if host == "localhost" else host)
        if not address.is_loopback:
            raise ValueError
    except ValueError:
        raise ValueError(
            "--url must be a loopback HTTP origin, e.g. http://127.0.0.1:8000"
        ) from None
    authority = f"[{address}]" if address.version == 6 else str(address)
    return f"http://{authority}" + (f":{port}" if port is not None else "")


class StudioClient:
    def __init__(self, http: httpx.AsyncClient) -> None:
        self.http = http

    async def check_protocol(self) -> None:
        status = await self.get(TypeAdapter(dict[str, int]), "mcp/status")
        if status.get("protocol") != MCP_BRIDGE_PROTOCOL:
            raise ToolError("incompatible_studio: Restart Studio with a compatible version.")

    async def submit_run(
        self, path: str, request_key: str, body: BaseModel | None = None
    ) -> StartedRun:
        # An older API could accept the same POST but ignore Idempotency-Key.
        await self.check_protocol()
        return await self.get(
            TypeAdapter(StartedRun),
            path,
            method="POST",
            body=body,
            headers={"Idempotency-Key": request_key},
        )

    async def read(
        self,
        path: str,
        *,
        method: str = "GET",
        body: BaseModel | dict | None = None,
        params: dict | None = None,
        headers: dict[str, str] | None = None,
    ) -> tuple[bytearray, str]:
        if isinstance(body, BaseModel):
            body = body.model_dump(mode="json", exclude_none=True)
        try:
            async with self.http.stream(
                method, path, json=body, params=params, headers=headers
            ) as response:
                content = bytearray()
                async for data in response.aiter_bytes():
                    if len(content) + len(data) > MAX_API_BYTES:
                        raise ToolError("response_too_large: Studio's response exceeds 2 MiB.")
                    content.extend(data)
                if not response.is_success:
                    self._raise_api_error(response.status_code, content)
                return content, response.headers.get("content-type", "").split(";")[0]
        except httpx.RequestError:
            raise ToolError(
                "studio_unavailable: Start Operad Studio and check the configured --url. "
                "Retry a run submission with the same request key."
            ) from None

    async def get[T](self, adapter: TypeAdapter[T], path: str, **kwargs) -> T:
        content, _ = await self.read(path, **kwargs)
        try:
            return adapter.validate_json(content)
        except ValidationError:
            raise ToolError(
                "incompatible_studio: Studio returned an unexpected response."
            ) from None

    @staticmethod
    def _raise_api_error(status: int, content: bytearray) -> None:
        code, message = {
            404: ("not_found", "Studio could not find the requested item."),
            409: ("conflict", "The operation conflicts with current Studio state."),
            410: ("artifact_pruned", "The artifact was pruned."),
            412: ("stale_revision", "The pipeline changed. Fetch it again before updating."),
            422: ("invalid_request", "Studio rejected the input."),
        }.get(status, ("studio_error", f"Studio returned HTTP {status}."))
        if status in (409, 422):
            try:
                detail = json.loads(content).get("detail")
            except (ValueError, AttributeError):
                detail = None
            if isinstance(detail, str):
                message = detail[:2000]
            elif isinstance(detail, dict):
                if isinstance(detail.get("code"), str):
                    code = detail["code"]
                if isinstance(detail.get("message"), str):
                    message = detail["message"][:2000]
                if "issues" in detail:
                    message = json.dumps(detail, ensure_ascii=False)[:4000]
        raise ToolError(f"{code}: {message}")
