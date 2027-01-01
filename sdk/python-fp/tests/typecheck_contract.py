"""Static contract for ``fmp_fp``; checked by mypy, never executed."""

from typing import NoReturn

from fmp import AsyncFmpClient, FmpClient, FmpError, FmpStatusError
from fmp.quote import QuoteShort
from fmp_fp import Err, Ok, Result, safe, safe_async


def _unreachable(value: NoReturn) -> NoReturn:
    """Accepts only a value the checker has narrowed away."""
    raise AssertionError(value)


def check_sync(client: FmpClient) -> None:
    """The wrapper keeps the parameters and the row type."""
    get_quote = safe(client.quote.short)
    result: Result[list[QuoteShort], FmpError] = get_quote("AAPL")
    get_quote(1)  # type: ignore[arg-type]
    match result:
        case Ok(rows):
            symbol: str = rows[0].symbol
            _ = symbol
        case Err(FmpStatusError() as status_error):
            status: int | None = status_error.status
            _ = status
        case Err(error):
            category: str | None = error.category
            _ = category
        case _:
            _unreachable(result)
    count: int = result.map(len).unwrap_or(0)
    rows_or_raise: list[QuoteShort] = result.unwrap()
    _ = (count, rows_or_raise)


def first_row(rows: list[QuoteShort]) -> Result[QuoteShort, LookupError]:
    """A second step that can fail with its own error type."""
    return Ok(rows[0]) if rows else Err(LookupError("no rows"))


def check_chaining(client: FmpClient) -> None:
    """Chained steps accumulate their error types."""
    result = safe(client.quote.short)("AAPL")
    chained: Result[QuoteShort, FmpError | LookupError] = result.and_then(first_row)
    renamed: Result[list[QuoteShort], ValueError] = result.map_err(lambda error: ValueError(str(error)))
    _ = (chained, renamed)


async def check_async(client: AsyncFmpClient) -> None:
    """``safe_async`` keeps the parameters and the awaited row type."""
    result: Result[list[QuoteShort], FmpError] = await safe_async(client.quote.short)("AAPL")
    _ = result
