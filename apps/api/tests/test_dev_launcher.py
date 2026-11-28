from __future__ import annotations

import argparse
from contextlib import ExitStack
from pathlib import Path
from unittest.mock import patch
from urllib.error import URLError
from urllib.request import ProxyHandler

from scripts import dev


class _RunningProcess:
    def poll(self) -> None:
        return None


class _StoppedProcess:
    def poll(self) -> int:
        return 1


class _HealthyResponse:
    status = 200

    def __enter__(self) -> _HealthyResponse:
        return self

    def __exit__(self, *_args: object) -> None:
        return None


class _Paths:
    def ensure(self) -> _Paths:
        return self


def test_wait_for_api_returns_when_health_endpoint_is_ready() -> None:
    with patch.object(dev, "urlopen", return_value=_HealthyResponse()) as open_url:
        assert dev._wait_for_api(_RunningProcess(), "127.0.0.1", 8000)

    open_url.assert_called_once_with("http://127.0.0.1:8000/api/health", timeout=0.5)


def test_wait_for_api_retries_connection_errors_until_healthy() -> None:
    with (
        patch.object(
            dev,
            "urlopen",
            side_effect=[URLError("not ready"), _HealthyResponse()],
        ) as open_url,
        patch.object(dev.time, "sleep"),
    ):
        assert dev._wait_for_api(_RunningProcess(), "127.0.0.1", 8000)

    assert open_url.call_count == 2


def test_wait_for_api_stops_polling_when_process_exits() -> None:
    with patch.object(dev, "urlopen") as open_url:
        assert not dev._wait_for_api(_StoppedProcess(), "127.0.0.1", 8000)

    open_url.assert_not_called()


def test_wait_for_api_times_out_after_retries() -> None:
    with (
        patch.object(dev, "urlopen", side_effect=URLError("not ready")) as open_url,
        patch.object(dev.time, "monotonic", side_effect=[10.0, 10.0, 10.2]),
        patch.object(dev.time, "sleep"),
    ):
        assert not dev._wait_for_api(_RunningProcess(), "127.0.0.1", 8000, timeout=0.1)

    open_url.assert_called_once()


def _dev_args() -> argparse.Namespace:
    return argparse.Namespace(
        host="127.0.0.1",
        api_port=8000,
        web_port=5173,
        open=False,
        polling=False,
        sync=False,
    )


def _patch_dev_prerequisites() -> ExitStack:
    stack = ExitStack()
    stack.enter_context(patch.dict(dev.os.environ, {}))
    patches = (
        patch.object(dev, "get_paths", return_value=_Paths()),
        patch.object(dev, "_require_repo", return_value=Path(".")),
        patch.object(dev.cli, "_app_env", return_value={"LOG_LEVEL": "info"}),
        patch.object(dev, "_ensure_python", return_value=Path("python")),
        patch.object(dev.cli, "_ensure_web", return_value=["npm"]),
        patch.object(dev, "migrate"),
    )
    for patcher in patches:
        stack.enter_context(patcher)
    return stack


def test_dev_does_not_start_vite_if_api_never_becomes_ready() -> None:
    with _patch_dev_prerequisites():
        with (
            patch.object(dev, "_spawn", return_value=_RunningProcess()) as spawn,
            patch.object(dev, "_wait_for_api", return_value=False),
            patch.object(dev, "_terminate") as terminate,
        ):
            assert dev._dev(_dev_args()) == 1

        assert spawn.call_count == 1
        assert "uvicorn" in spawn.call_args.args[0]
        terminate.assert_called_once()


def test_dev_starts_vite_only_after_api_is_ready() -> None:
    events: list[str] = []

    def spawn(command: list[str], **_kwargs: object) -> _RunningProcess:
        events.append("api" if "uvicorn" in command else "web")
        return _RunningProcess()

    def wait_for_api(*_args: object) -> bool:
        events.append("ready")
        return True

    with (
        _patch_dev_prerequisites(),
        patch.object(dev, "_spawn", side_effect=spawn),
        patch.object(dev, "_wait_for_api", side_effect=wait_for_api),
        patch.object(dev, "_wait", return_value=0),
    ):
        assert dev._dev(_dev_args()) == 0

    assert events == ["api", "ready", "web"]


def test_wait_for_api_uses_localhost_for_wildcard_bind_address() -> None:
    with patch.object(dev, "urlopen", return_value=_HealthyResponse()) as open_url:
        assert dev._wait_for_api(_RunningProcess(), "0.0.0.0", 8000)

    open_url.assert_called_once_with("http://127.0.0.1:8000/api/health", timeout=0.5)


def test_wait_for_api_uses_ipv6_loopback_for_ipv6_wildcard() -> None:
    with patch.object(dev, "urlopen", return_value=_HealthyResponse()) as open_url:
        assert dev._wait_for_api(_RunningProcess(), "::", 8000)

    open_url.assert_called_once_with("http://[::1]:8000/api/health", timeout=0.5)


def test_health_check_ignores_environment_proxies() -> None:
    handlers = vars(dev._health_opener).get("handlers", [])
    assert not any(isinstance(handler, ProxyHandler) for handler in handlers)
