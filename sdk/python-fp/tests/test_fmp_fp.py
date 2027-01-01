"""Behaviour of ``fmp_fp`` against the real ``fmp`` client and a loopback server."""

import asyncio
import re
import subprocess
import sys
import threading
from collections.abc import Callable, Iterator
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from importlib.metadata import version
from pathlib import Path
from typing import Any

import pytest
from fmp import AsyncFmpClient, FmpClient, FmpDecodeError, FmpError, FmpStatusError, FmpValidationError
from fmp_fp import Err, Ok, Result, safe, safe_async

PACKAGE_ROOT = Path(__file__).resolve().parents[1]
REPO_ROOT = PACKAGE_ROOT.parents[1]
ROWS = b'[{"symbol": "AAPL", "price": 1.5, "change": 0.0, "volume": 1.0}]'
BAD_ROWS = b'[{"symbol": "AAPL", "price": "n/a", "change": 0.0, "volume": 1.0}]'

Serve = Callable[[int, bytes], dict[str, Any]]


@pytest.fixture
def serve() -> Iterator[Serve]:
    """Starts a server with one canned answer; returns the client options for it."""
    servers: list[ThreadingHTTPServer] = []

    def start(status: int, body: bytes) -> dict[str, Any]:
        class Handler(BaseHTTPRequestHandler):
            def do_GET(self) -> None:
                self.send_response(status)
                self.send_header("Content-Type", "application/json")
                self.send_header("Content-Length", str(len(body)))
                self.end_headers()
                self.wfile.write(body)

            def log_message(self, format: str, *args: Any) -> None:
                pass

        server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        servers.append(server)
        threading.Thread(target=server.serve_forever, daemon=True).start()
        return {"base_url": f"http://127.0.0.1:{server.server_port}", "path_prefix": "", "auth_mode": "none"}

    yield start
    for server in servers:
        server.shutdown()
        server.server_close()


def call_sync(options: dict[str, Any], symbol: str) -> Result[Any, FmpError]:
    """Calls the quote endpoint through ``safe``."""
    return safe(FmpClient(**options).quote.short)(symbol)


def call_async(options: dict[str, Any], symbol: str) -> Result[Any, FmpError]:
    """Calls the quote endpoint through ``safe_async``."""

    async def main() -> Result[Any, FmpError]:
        return await safe_async(AsyncFmpClient(**options).quote.short)(symbol)

    return asyncio.run(main())


@pytest.mark.parametrize("call", [call_sync, call_async])
def test_success_is_ok(serve: Serve, call: Callable[..., Result[Any, FmpError]]) -> None:
    """Rows come back unchanged inside ``Ok``."""
    result = call(serve(200, ROWS), "AAPL")
    assert isinstance(result, Ok)
    assert [(row.symbol, row.price) for row in result.value] == [("AAPL", 1.5)]


@pytest.mark.parametrize("call", [call_sync, call_async])
@pytest.mark.parametrize(
    ("status", "body", "symbol", "expected"),
    [
        (401, b"{}", "AAPL", FmpStatusError),
        (200, BAD_ROWS, "AAPL", FmpDecodeError),
        (200, ROWS, "", FmpValidationError),
    ],
)
def test_sdk_errors_are_err(
    serve: Serve,
    call: Callable[..., Result[Any, FmpError]],
    status: int,
    body: bytes,
    symbol: str,
    expected: type[FmpError],
) -> None:
    """Each SDK failure keeps its class, and ``unwrap`` raises that same object."""
    result = call(serve(status, body), symbol)
    assert isinstance(result, Err)
    assert type(result.error) is expected
    with pytest.raises(expected) as raised:
        result.unwrap()
    assert raised.value is result.error


def test_status_error_keeps_its_attributes(serve: Serve) -> None:
    """The structured attributes survive the wrapping."""
    result = call_sync(serve(401, b"{}"), "AAPL")
    assert isinstance(result, Err)
    assert (result.error.status, result.error.category) == (401, "status")


def test_other_exceptions_propagate() -> None:
    """Only ``FmpError`` is captured, in both wrappers."""

    def fail() -> None:
        raise LookupError("not an SDK error")

    async def fail_async() -> None:
        raise LookupError("not an SDK error")

    with pytest.raises(LookupError):
        safe(fail)()
    with pytest.raises(LookupError):
        asyncio.run(safe_async(fail_async)())


def test_safe_async_propagates_cancellation() -> None:
    """Cancelling the task is not turned into a value."""

    async def main() -> None:
        task = asyncio.create_task(safe_async(asyncio.sleep)(60))
        await asyncio.sleep(0)
        task.cancel()
        with pytest.raises(asyncio.CancelledError):
            await task

    asyncio.run(main())


def test_safe_rejects_async_methods(serve: Serve) -> None:
    """Wrapping an async method with ``safe`` fails instead of returning ``Ok(coroutine)``."""
    options = serve(200, ROWS)

    async def main() -> None:
        with pytest.raises(TypeError, match="safe_async"):
            safe(AsyncFmpClient(**options).quote.short)("AAPL")

    asyncio.run(main())


def test_wrappers_keep_the_name_and_docstring() -> None:
    """``safe`` and ``safe_async`` also work as decorators."""

    @safe
    def load() -> int:
        """Loads."""
        return 1

    @safe_async
    async def load_async() -> int:
        """Loads later."""
        return 1

    assert (load.__name__, load.__doc__, load()) == ("load", "Loads.", Ok(1))
    assert (load_async.__name__, load_async.__doc__) == ("load_async", "Loads later.")
    assert asyncio.run(load_async()) == Ok(1)


def test_ok_methods() -> None:
    """``Ok`` transforms its value and ignores the error side."""
    ok = Ok(2)
    assert ok.map(lambda n: n + 1) == Ok(3)
    assert ok.map_err(str) is ok
    assert ok.and_then(lambda n: Ok(n * 10)) == Ok(20)
    assert ok.unwrap() == 2
    assert ok.unwrap_or(0) == 2


def test_err_methods() -> None:
    """``Err`` transforms its error and never calls the value functions."""
    err = Err(FmpError("boom"))
    assert err.map(pytest.fail) is err
    assert err.and_then(pytest.fail) is err
    assert err.unwrap_or(0) == 0
    renamed = err.map_err(lambda error: ValueError(str(error)))
    assert isinstance(renamed.error, ValueError)


def test_version_matches_the_workspace() -> None:
    """The release script keeps this package on the Cargo workspace version."""
    cargo = (REPO_ROOT / "Cargo.toml").read_text(encoding="utf-8")
    match = re.search(r'^\[workspace\.package\]\n(?:[^\[].*\n)*?version = "([^"]+)"', cargo, re.MULTILINE)
    assert match is not None
    assert version("fmp-py-fp") == match.group(1)


def test_types_pass_strict_mypy(tmp_path: Path) -> None:
    """The package and its static contract pass ``mypy --strict``."""
    pytest.importorskip("mypy")
    targets = [PACKAGE_ROOT / "src" / "fmp_fp", PACKAGE_ROOT / "tests" / "typecheck_contract.py"]
    result = subprocess.run(
        [sys.executable, "-m", "mypy", "--strict", "--cache-dir", str(tmp_path), *map(str, targets)],
        cwd=tmp_path,
        capture_output=True,
        text=True,
        check=False,
        timeout=600,
    )
    assert result.returncode == 0, result.stdout + result.stderr
