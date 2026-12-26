import sys
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import TYPE_CHECKING
from unittest.mock import MagicMock
from urllib.error import URLError

import pytest

sys.path.insert(0, str(Path(__file__).parent.parent / "validation"))

import smoke_test

if TYPE_CHECKING:
    from collections.abc import Callable


@pytest.mark.parametrize("error", [URLError("refused"), TimeoutError("timed out"), ConnectionResetError("reset")])
def test_get_reports_connection_errors_as_status_zero(monkeypatch: pytest.MonkeyPatch, error: Exception):
    opener = MagicMock()
    opener.open.side_effect = error
    monkeypatch.setattr(smoke_test, "build_opener", lambda: opener)

    assert smoke_test._get("https://example.test/health") == (0, None, b"")


@pytest.mark.parametrize(
    ("check", "status", "body", "passed"),
    [
        (smoke_test.check_health, 200, b'{"status": "healthy"}', True),
        (smoke_test.check_health, 200, b"not json", False),
        (smoke_test.check_health, 502, b"", False),
        (smoke_test.check_channels_requires_auth, 401, b"", True),
        (smoke_test.check_channels_requires_auth, 500, b"", False),
        (smoke_test.check_accepting_requests_db_read, 404, b"", True),
        (smoke_test.check_accepting_requests_db_read, 500, b"", False),
    ],
)
def test_api_checks_classify_status(
    monkeypatch: pytest.MonkeyPatch, check: Callable, status: int, body: bytes, passed: bool
):
    monkeypatch.setattr(smoke_test, "_get", lambda _url: (status, None, body))
    results = []

    check(results, "https://example.test")

    assert [ok for _, ok, _ in results] == [passed]


@pytest.mark.parametrize(("days", "passed", "warned"), [(90, True, False), (10, True, True), (-2, False, False)])
def test_tls_near_expiry_warns_without_failing(monkeypatch: pytest.MonkeyPatch, days: int, passed: bool, warned: bool):
    expires = datetime.now(tz=UTC) + timedelta(days=days, hours=1)
    context = MagicMock()
    tls = context.wrap_socket.return_value.__enter__.return_value
    tls.getpeercert.return_value = {"notAfter": expires.strftime("%b %d %H:%M:%S %Y GMT")}
    monkeypatch.setattr(smoke_test.ssl, "create_default_context", lambda: context)
    monkeypatch.setattr(smoke_test.socket, "create_connection", MagicMock())
    results = []

    smoke_test.check_tls(results, "https://example.test/prod")

    _, ok, detail = results[0]
    assert ok is passed
    assert ("WARNING" in detail) is warned
