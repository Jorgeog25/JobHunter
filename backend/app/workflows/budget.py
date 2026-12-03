import asyncio
from collections.abc import Iterator
from contextlib import contextmanager
from dataclasses import dataclass

from httpx import Request, Response

from ..compatibility.request_hooks import ModelRequestHooks, active_model_hooks
from ..compatibility.schemas import Provider
from ..jobs.adapters import retry_delay
from .schemas import StopReason


class ModelCallBlocked(Exception):
    pass


class ModelRateGate:
    def __init__(self, hosted_interval: float = 3) -> None:
        self.hosted_interval = hosted_interval
        self.lock = asyncio.Lock()
        self.next_start: dict[Provider, float] = {}
        self.cooldown: dict[Provider, float] = {}


@dataclass
class ModelBudget:
    limit: int
    deadline: float
    provider: Provider
    gate: ModelRateGate
    used: int = 0
    stopped: StopReason | None = None

    def reason(self) -> StopReason | None:
        now = asyncio.get_running_loop().time()
        if self.stopped is not None:
            return self.stopped
        if now >= self.deadline:
            return "deadline_exceeded"
        if now < self.gate.cooldown.get(self.provider, 0):
            return "model_rate_limited"
        if self.used >= self.limit:
            return "model_budget_exhausted"
        return None

    def stop_for_rate_limit(self, retry_after: str = "") -> None:
        self.stopped = "model_rate_limited"
        until = asyncio.get_running_loop().time() + retry_delay(retry_after)
        self.gate.cooldown[self.provider] = max(until, self.gate.cooldown.get(self.provider, 0))

    @contextmanager
    def track_call(self) -> Iterator["ModelCall"]:
        call = ModelCall(self)
        token = active_model_hooks.set(ModelRequestHooks(call.before_send, call.after_receive))
        try:
            yield call
        finally:
            active_model_hooks.reset(token)


@dataclass
class ModelCall:
    budget: ModelBudget
    sent: int = 0
    blocked: StopReason | None = None

    async def before_send(self, _request: Request) -> None:
        budget = self.budget
        loop = asyncio.get_running_loop()
        async with budget.gate.lock:
            self.blocked = budget.reason()
            if self.blocked is not None:
                budget.stopped = self.blocked
                raise ModelCallBlocked(self.blocked)
            delay = budget.gate.next_start.get(budget.provider, 0) - loop.time()
            if delay > 0:
                await asyncio.sleep(delay)
            self.blocked = budget.reason()
            if self.blocked is not None:
                budget.stopped = self.blocked
                raise ModelCallBlocked(self.blocked)
            interval = 0 if budget.provider == "ollama" else budget.gate.hosted_interval
            budget.gate.next_start[budget.provider] = loop.time() + interval
            budget.used += 1
            self.sent += 1

    async def after_receive(self, response: Response) -> None:
        if response.status_code == 429:
            self.budget.stop_for_rate_limit(response.headers.get("Retry-After", ""))
