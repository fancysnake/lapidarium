"""The database port."""

from __future__ import annotations

from typing import TYPE_CHECKING, Protocol

if TYPE_CHECKING:
    from collections.abc import Callable
    from contextlib import AbstractContextManager


class TransactionProtocol(Protocol):
    def atomic(self) -> AbstractContextManager[None]: ...

    def on_commit(self, callback: Callable[[], None], *, robust: bool = False) -> None:
        """Run `callback` once the outermost transaction commits; never on rollback.

        A `robust` callback that raises is logged, and the later callbacks still run.
        """


class DatabaseProbeProtocol(Protocol):
    def reachable(self) -> bool:
        """Whether the database answers a query now."""
