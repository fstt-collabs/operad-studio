from __future__ import annotations

from unittest.mock import patch

from scripts import dev


class _RunningProcess:
    def poll(self) -> None:
        return None


class _HealthyResponse:
    status = 200

    def __enter__(self) -> _HealthyResponse:
        return self

    def __exit__(self, *_args: object) -> None:
        return None


def test_wait_for_api_returns_when_health_endpoint_is_ready() -> None:
    with patch.object(dev, "urlopen", return_value=_HealthyResponse()) as open_url:
        assert dev._wait_for_api(_RunningProcess(), "127.0.0.1", 8000)

    open_url.assert_called_once_with("http://127.0.0.1:8000/api/health", timeout=0.5)


def test_wait_for_api_uses_localhost_for_wildcard_bind_address() -> None:
    with patch.object(dev, "urlopen", return_value=_HealthyResponse()) as open_url:
        assert dev._wait_for_api(_RunningProcess(), "0.0.0.0", 8000)

    open_url.assert_called_once_with("http://127.0.0.1:8000/api/health", timeout=0.5)
