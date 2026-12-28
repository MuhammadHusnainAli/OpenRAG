"""Celery application configured against RabbitMQ (the Redis replacement broker).

Task results are ignored — ingestion progress is tracked in the ``documents``
table (status column), not in a result backend, so no extra store is needed.
"""

from __future__ import annotations

import asyncio

from celery import Celery

from app.config import get_settings
from app.core.logging import get_logger

_settings = get_settings()
log = get_logger("celery")

celery_app = Celery(
    "openrag",
    broker=_settings.rabbitmq_url,
    backend=None,
    include=[
        "app.services.ingestion", "app.services.maintenance", "app.services.eval_service"
    ],
)

celery_app.conf.update(
    task_ignore_result=True,
    task_acks_late=True,                 # redeliver if a worker dies mid-task
    task_reject_on_worker_lost=True,
    worker_prefetch_multiplier=1,        # fair dispatch for long ingestion jobs
    task_default_queue="ingestion",
    task_time_limit=600,                 # hard 10-min ceiling per document
    task_soft_time_limit=540,
    broker_connection_retry_on_startup=True,
    # bulk imports have workers of their own, so they never delay an upload in a chat
    task_routes={"app.services.ingestion.ingest_library_document": {"queue": "bulk"}},
    beat_schedule={
        "dispatch-library": {
            "task": "app.services.ingestion.dispatch_library",
            "schedule": 10.0,
            "options": {"expires": 10},
        },
        "prune-expired": {
            "task": "app.services.maintenance.prune_expired",
            "schedule": 3600.0,
            "options": {"expires": 3000},  # don't pile up while workers are down
        },
    },
)


async def enqueue(task: str, *args: str) -> bool:
    """Publish a task off the event loop. Returns False if the broker is unreachable,
    so callers can surface a retryable state instead of hanging or losing the job."""
    try:
        await asyncio.wait_for(
            asyncio.to_thread(
                celery_app.send_task,
                task,
                args=list(args),
                retry=True,
                retry_policy={"max_retries": 2, "interval_start": 0.2, "interval_max": 1.0},
            ),
            timeout=10,
        )
        return True
    except Exception as exc:  # noqa: BLE001
        log.error("celery.enqueue_failed", task=task, error=str(exc))
        return False
