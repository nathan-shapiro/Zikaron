"""Instrumentation for `m35_commit_path_margin.py`: stamp the event writer's claiming check.

On `PYTHONPATH`, with `ZIKARON_MARGIN_STAMPS` naming a file and `ZIKARON_MARGIN_DB` the store's
`memory.db`, the spawned service records, for every batch the event writer runs: the instant its
claiming check ended — its first row's insert, which follows the claim with no `await` between —
the instant its inserts returned, the instant its transaction returned — so the `COMMIT` is told
from the inserts — the `op_id` of each `surface_call` it inserted, so a client's
answer pairs with its claim, and the WAL header's salt as the batch began, which changes only when
the WAL restarts after a checkpoint. Held in memory and written as JSON lines when the service
exits, so the recording adds a clock read to the path it measures and nothing else. Nothing else
about the service changes.
"""

import atexit
import json
import os
import time

_STAMPS = os.environ.get("ZIKARON_MARGIN_STAMPS")
_DB = os.environ.get("ZIKARON_MARGIN_DB", "")

if _STAMPS:
    from zikaron.core.events import EventKind
    from zikaron.service import event_writer

    _batches: list[dict[str, object]] = []
    _real_transaction = event_writer.in_one_transaction
    _real_insert = event_writer.insert_events

    def _salt() -> str:
        try:
            with open(f"{_DB}-wal", "rb") as wal:
                return wal.read(24)[16:24].hex()
        except OSError:
            return ""

    async def _stamped_transaction(db, work, **options):  # type: ignore[no-untyped-def]
        batch: dict[str, object] = {"salt_before": _salt(), "claimed_at": None, "op_ids": []}
        _batches.append(batch)
        try:
            return await _real_transaction(db, work, **options)
        finally:
            batch["returned_at"] = time.time()

    async def _stamped_insert(db, rows):  # type: ignore[no-untyped-def]
        batch = _batches[-1]
        batch["claimed_at"] = time.time()
        batch["op_ids"] = [
            row.origin.op_id for row in rows if row.detail.kind is EventKind.SURFACE_CALL
        ]
        await _real_insert(db, rows)
        batch["inserted_at"] = time.time()

    def _dump() -> None:
        with open(_STAMPS, "w", encoding="utf-8") as stamps:
            for batch in _batches:
                stamps.write(json.dumps(batch) + "\n")

    event_writer.in_one_transaction = _stamped_transaction
    event_writer.insert_events = _stamped_insert
    atexit.register(_dump)
