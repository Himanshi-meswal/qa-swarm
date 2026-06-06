"""The transport seam.

Today the orchestrator runs agents in-process with asyncio (fast, simple, one
container). To turn this into a *real* Docker Swarm you don't rewrite the agents
— you run each one as a Worker that consumes Tasks from a MessageBus and
publishes Results back. Swapping InMemoryBus for RedisBus is the only change
needed to go from one container to N replicated services.

    +-----------+   publish(task)   +-----------+   consume   +-----------+
    | orchestr. | ----------------> |   bus     | <---------- |  worker   |
    +-----------+ <---------------- +-----------+ ----------> +-----------+
                     Result                          Task
"""
from __future__ import annotations

import asyncio
from abc import ABC, abstractmethod
from typing import Awaitable, Callable

from ..schemas import Result, Task

Handler = Callable[[Task], Awaitable[Result]]


class MessageBus(ABC):
    @abstractmethod
    async def publish(self, task: Task) -> None: ...

    @abstractmethod
    async def consume(self, topic: str) -> Task:
        """Block until a task is available on `topic`."""

    @abstractmethod
    async def publish_result(self, result: Result) -> None: ...

    @abstractmethod
    async def wait_result(self, task_id: str) -> Result: ...


class Worker:
    """Wraps a handler so an agent can run as a standalone service that pulls
    work off a topic forever. This is the unit you replicate in the swarm."""

    def __init__(self, bus: MessageBus, topic: str, handler: Handler,
                 name: str = "worker"):
        self.bus, self.topic, self.handler, self.name = bus, topic, handler, name
        self._running = False

    async def serve(self) -> None:
        self._running = True
        while self._running:
            task = await self.bus.consume(self.topic)
            try:
                result = await self.handler(task)
            except Exception as exc:  # never let one bad task kill the worker
                result = Result(task_id=task.task_id, agent=self.name,
                                ok=False, error=str(exc))
            await self.bus.publish_result(result)

    def stop(self) -> None:
        self._running = False


async def serve_forever(*workers: Worker) -> None:
    await asyncio.gather(*(w.serve() for w in workers))
