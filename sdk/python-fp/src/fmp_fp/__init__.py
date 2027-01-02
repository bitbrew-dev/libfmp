"""Typed ``Result`` values for ``fmp-py-sdk``.

``safe`` and ``safe_async`` wrap a callable so an ``FmpError`` comes back as
``Err(error)`` and a normal return as ``Ok(value)``. Every other exception
propagates unchanged.
"""

# standard library
import functools
import inspect
from collections.abc import Awaitable, Callable, Coroutine
from dataclasses import dataclass
from typing import Any, Generic, NoReturn, ParamSpec, TypeVar, Union

# fmp library
from fmp import FmpError

__all__ = ["Err", "Ok", "Result", "safe", "safe_async"]

P = ParamSpec("P")
T = TypeVar("T")
U = TypeVar("U")
F = TypeVar("F", bound=Exception)
T_co = TypeVar("T_co", covariant=True)
E_co = TypeVar("E_co", bound=Exception, covariant=True)


@dataclass(frozen=True)
class Ok(Generic[T_co]):
    """A successful outcome holding ``value``."""

    value: T_co

    def map(self, fn: Callable[[T_co], U]) -> "Ok[U]":
        """Applies ``fn`` to the value and wraps what it returns in ``Ok``."""
        return Ok(fn(self.value))

    def map_err(self, fn: Callable[..., object]) -> "Ok[T_co]":
        """Returns ``self``; there is no error to transform."""
        return self

    def and_then(self, fn: Callable[[T_co], U]) -> U:
        """Returns ``fn(value)``, where ``fn`` returns a ``Result`` itself."""
        return fn(self.value)

    def unwrap(self) -> T_co:
        """Returns the value."""
        return self.value

    def unwrap_or(self, default: object) -> T_co:
        """Returns the value and ignores ``default``."""
        return self.value


@dataclass(frozen=True)
class Err(Generic[E_co]):
    """A failed outcome holding the exception ``error``."""

    error: E_co

    def map(self, fn: Callable[..., object]) -> "Err[E_co]":
        """Returns ``self``; there is no value to transform."""
        return self

    def map_err(self, fn: Callable[[E_co], F]) -> "Err[F]":
        """Applies ``fn`` to the error and wraps what it returns in ``Err``."""
        return Err(fn(self.error))

    def and_then(self, fn: Callable[..., object]) -> "Err[E_co]":
        """Returns ``self`` without calling ``fn``."""
        return self

    def unwrap(self) -> NoReturn:
        """Raises the original error."""
        raise self.error

    def unwrap_or(self, default: U) -> U:
        """Returns ``default``."""
        return default


Result = Union[Ok[T_co], Err[E_co]]
"""``Result[T, E]`` is ``Ok[T] | Err[E]``, so ``match`` over both is exhaustive."""


def safe(fn: Callable[P, T]) -> Callable[P, Result[T, FmpError]]:
    """Wraps a synchronous callable so ``FmpError`` is returned as ``Err``.

    Calling the wrapper raises ``TypeError`` when ``fn`` returns an awaitable:
    its errors would surface at the ``await``, outside the ``Result``.
    """

    @functools.wraps(fn)
    def wrapper(*args: P.args, **kwargs: P.kwargs) -> Result[T, FmpError]:
        try:
            value = fn(*args, **kwargs)
        except FmpError as error:
            return Err(error)
        if inspect.isawaitable(value):
            close = getattr(value, "close", None)
            if close is not None:
                close()
            raise TypeError("safe() wraps synchronous callables; use safe_async() for this one")
        return Ok(value)

    return wrapper


def safe_async(fn: Callable[P, Awaitable[T]]) -> Callable[P, Coroutine[Any, Any, Result[T, FmpError]]]:
    """Wraps an async callable so awaiting it returns ``FmpError`` as ``Err``."""

    @functools.wraps(fn)
    async def wrapper(*args: P.args, **kwargs: P.kwargs) -> Result[T, FmpError]:
        try:
            return Ok(await fn(*args, **kwargs))
        except FmpError as error:
            return Err(error)

    return wrapper
