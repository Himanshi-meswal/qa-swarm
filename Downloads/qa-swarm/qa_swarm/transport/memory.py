"""Two MessageBus implementations.

InMemoryBus  — asyncio queues; single process; what the MVP uses.
RedisBus     — Redis Streams + pub/sub; survives across containers; what you
               deploy in a real Docker Swarm. Requires `redis` (async client).

Both honour the same interface, so the orchestrator/worker code is identical.
"""
from __future__ import annotations

import asyncio
import json
from collections import defaultdict

from ..config import settings
from ..schemas import Result, Task
from .base import MessageBus


class InMemoryBus(MessageBus):
    def __init__(self):
        self._queues: dict[str, asyncio.Queue] = defaultdict(asyncio.Queue)
        self._results: dict[str, asyncio.Future] = {}
        self._loop = asyncio.get_event_loop()

    async def publish(self, task: Task) -> None:
        await self._queues[task.topic].put(task)

    async def consume(self, topic: str) -> Task:
        return await self._queues[topic].get()

    async def publish_result(self, result: Result) -> None:
        fut = self._results.get(result.task_id)
        if fut and not fut.done():
            fut.set_result(result)

    async def wait_result(self, task_id: str) -> Result:
        fut = self._results.get(task_id)
        if fut is None:
            fut = self._loop.create_future()
            self._results[task_id] = fut
        return await fut


class RedisBus(MessageBus):
    """Redis Streams for task fan-out, a key per result for fan-in.

    Stream-per-topic with a consumer group means multiple replicas of the same
    worker share the load — exactly the swarm behaviour you want.
    """

    def __init__(self, url: str | None = None, group: str = "qa"):
        import redis.asyncio as redis  # lazy: only needed in distributed mode

        self._r = redis.from_url(url or settings.redis_url,
                                 decode_responses=True)
        self._group = group
        self._ensured: set[str] = set()

    async def _ensure_group(self, topic: str) -> None:
        if topic in self._ensured:
            return
        try:
            await self._r.xgroup_create(topic, self._group, id="0",
                                        mkstream=True)
        except Exception:
            pass  # group already exists
        self._ensured.add(topic)

    async def publish(self, task: Task) -> None:
        await self._r.xadd(task.topic, {"data": task.model_dump_json()})

    async def consume(self, topic: str) -> Task:
        await self._ensure_group(topic)
        while True:
            resp = await self._r.xreadgroup(
                self._group, "c", {topic: ">"}, count=1, block=5000
            )
            if resp:
                _, entries = resp[0]
                msg_id, fields = entries[0]
                await self._r.xack(topic, self._group, msg_id)
                return Task.model_validate_json(fields["data"])

    async def publish_result(self, result: Result) -> None:
        await self._r.set(f"result:{result.task_id}", result.model_dump_json(),
                          ex=3600)

    async def wait_result(self, task_id: str, timeout: float = 120.0) -> Result:
        key = f"result:{task_id}"
        waited = 0.0
        while waited < timeout:
            raw = await self._r.get(key)
            if raw:
                return Result.model_validate_json(raw)
            await asyncio.sleep(0.25)
            waited += 0.25
        raise TimeoutError(f"No result for {task_id} within {timeout}s")


def get_bus() -> MessageBus:
    if settings.transport.lower() == "redis":
        return RedisBus()
    return InMemoryBus()
