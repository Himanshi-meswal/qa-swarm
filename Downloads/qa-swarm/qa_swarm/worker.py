"""Distributed job worker — the unit you replicate in a true Docker Swarm.

Each worker pulls a QA job (a set of document paths / blobs) off the shared bus,
runs the full agent swarm on it, and publishes the report back. Scaling
throughput is then just `--scale worker=N` (compose) or `replicas: N` (swarm):
the Redis consumer group hands each job to exactly one worker.

    docker compose --profile distributed up --scale worker=4

The in-process asyncio swarm (orchestrator.run_qa) still does the per-agent
fan-out inside each job; this layer adds horizontal scale *across* jobs.
"""
from __future__ import annotations

import asyncio
import logging

from .knowledge_base import KnowledgeBase
from .orchestrator import run_qa
from .schemas import Result, Task
from .transport.base import Worker
from .transport.memory import get_bus

log = logging.getLogger("qa_swarm.worker")
JOB_TOPIC = "qa.jobs"

# Load the documentation KB once at worker start; every job reuses it.
_KB = KnowledgeBase()


async def handle_job(task: Task) -> Result:
    paths = task.payload.get("paths", [])
    log.info("job %s: %d report(s)", task.task_id, len(paths))
    report = await run_qa(paths, kb=_KB)
    return Result(task_id=task.task_id, agent="qa-worker",
                  payload=report.model_dump())


async def main() -> None:
    logging.basicConfig(level=logging.INFO,
                        format="%(levelname)s %(name)s: %(message)s")
    bus = get_bus()
    worker = Worker(bus, topic=JOB_TOPIC, handler=handle_job, name="qa-worker")
    log.info("worker up, consuming %r", JOB_TOPIC)
    await worker.serve()


if __name__ == "__main__":
    asyncio.run(main())
