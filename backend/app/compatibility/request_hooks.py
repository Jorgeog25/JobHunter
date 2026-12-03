from collections.abc import Awaitable, Callable
from contextvars import ContextVar
from dataclasses import dataclass

from httpx import Request, Response


@dataclass(frozen=True)
class ModelRequestHooks:
    before_send: Callable[[Request], Awaitable[None]]
    after_receive: Callable[[Response], Awaitable[None]]


active_model_hooks: ContextVar[ModelRequestHooks | None] = ContextVar(
    "active_model_hooks", default=None,
)
