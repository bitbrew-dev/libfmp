# fmp-py-fp

Typed `Result` values for [`fmp-py-sdk`](https://pypi.org/project/fmp-py-sdk/):
handle failures as `Ok` / `Err` values instead of exceptions. Pure Python, with
no dependency besides the SDK. Install it through the SDK's `fp` extra:

```console
python -m pip install "fmp-py-sdk[fp]"
```

```python
from fmp import FmpClient, FmpStatusError
from fmp_fp import Err, Ok, safe

client = FmpClient()
get_quote = safe(client.quote.short)

match get_quote("AAPL"):
    case Ok(rows):
        print(rows[0].symbol, rows[0].price)
    case Err(FmpStatusError() as error):
        print(error.status, error.retry_after)
    case Err(error):
        print(error.category)
```

`safe` keeps the wrapped method's parameters and return type, so the call above
is a `Result[list[QuoteShort], FmpError]`. Only `FmpError` and its subclasses
become an `Err`; any other exception still raises. `FmpClient()` is not wrapped
here, so a missing key still raises `FmpConfigError`.

## Asyncio

Use `safe_async` with `AsyncFmpClient`:

```python
import asyncio

from fmp import AsyncFmpClient
from fmp_fp import safe_async


async def main() -> None:
    client = AsyncFmpClient()
    result = await safe_async(client.quote.short)("AAPL")
    print(result.map(len).unwrap_or(0))


asyncio.run(main())
```

## Methods

| Method | On `Ok(value)` | On `Err(error)` |
|--------|----------------|-----------------|
| `map(fn)` | `Ok(fn(value))` | unchanged |
| `map_err(fn)` | unchanged | `Err(fn(error))` |
| `and_then(fn)` | `fn(value)`, which returns a `Result` | unchanged |
| `unwrap()` | `value` | raises `error` itself |
| `unwrap_or(default)` | `value` | `default` |

Functions you pass to these methods are not guarded: an exception they raise
propagates.

For `Maybe`, `IO`, pipelines, or do-notation, use
[`returns`](https://github.com/dry-python/returns) with the plain SDK instead.
