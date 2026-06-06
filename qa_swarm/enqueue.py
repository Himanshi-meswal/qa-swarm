"""Batch enqueue client — the distributed counterpart of `cli.py qa`.

Pushes one job per report onto the shared bus and waits for the worker swarm to
return results. With QA_TRANSPORT=redis and N worker replicas, the reports are
processed in parallel across containers; the consumer group guarantees each
report runs exactly once.

    QA_TRANSPORT=redis python -m qa_swarm.enqueue reports/*.pdf

Note: requires the workers and Redis to be running (see docker-compose
--profile distributed). With QA_TRANSPORT=memory this still works in-process if
a worker task is running in the same event loop, but the normal local path is
`cli.py qa`, which uses run_batch directly.
"""
from __future__ import annotations

import asyncio
import logging
import sys
import uuid
from pathlib import Path

from .schemas import Task
from .transport.memory import get_bus
from .worker import JOB_TOPIC

log = logging.getLogger("qa_swarm.enqueue")


async def submit(paths: list[str]) -> list[dict]:
    bus = get_bus()
    tasks = [Task(task_id=uuid.uuid4().hex[:12], topic=JOB_TOPIC,
                  payload={"paths": [p]}) for p in paths]
    for t in tasks:
        await bus.publish(t)
        log.info("enqueued %s -> %s", Path(t.payload["paths"][0]).name, t.task_id)

    results = await asyncio.gather(*[bus.wait_result(t.task_id) for t in tasks])
    return [r.payload for r in results]


def main() -> None:
    logging.basicConfig(level=logging.INFO,
                        format="%(levelname)s %(name)s: %(message)s")
    paths = sys.argv[1:]
    if not paths:
        print("usage: python -m qa_swarm.enqueue <report files...>")
        raise SystemExit(2)
    reports = asyncio.run(submit(paths))
    for r in reports:
        print(f"  {r.get('overall_score'):>5}/100  {r.get('report_name')}")


if __name__ == "__main__":
    main()
