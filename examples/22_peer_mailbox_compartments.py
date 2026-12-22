"""Offline example: peer mailbox wake-up, compartments, blackboard, and view projection.

Standard library only — no network, no API key, no background threads.
Run with:

    python examples/22_peer_mailbox_compartments.py
"""

from __future__ import annotations

import asyncio
import json
import tempfile
from pathlib import Path

from yanxu_harness.context import (
    ActorViewProjector,
    CompartmentScope,
    CompartmentVisibilityPolicy,
    NoteSource,
    PrivateScratchpad,
    SqliteBlackboardStore,
    VisibilityScope,
    put_and_post_peer_message,
)
from yanxu_harness.events import Event, EventKind, EventVisibility, assert_public_event
from yanxu_harness.providers import CoreStreamBridge, ProviderEvent, ProviderEventKind
from yanxu_harness.runtime import DefaultHarness
from yanxu_harness.tasks import (
    REASON_AWAITING_MESSAGE,
    ActorSpec,
    GroupRecord,
    InputContent,
    InputKind,
    LocalWorker,
    MessageVisibility,
    SqliteControlStore,
    TaskAdmission,
    TaskRecord,
    TaskStatus,
)
from yanxu_harness.testing import ScriptedProvider, assert_no_scope_leak


async def main() -> None:
    with tempfile.TemporaryDirectory() as tmp:
        root = Path(tmp)
        control = SqliteControlStore(root / "control.db", enable_peer_messaging=True)
        # Attach blackboard to the same control.db connection so writes and wakes share one tx.
        board = SqliteBlackboardStore.attach(control)
        try:
            # 1. Create a collaboration group and register named actors
            await control.create_group(
                GroupRecord(
                    group_id="review-group",
                    namespace="demo",
                    coordinator_actor_id="lead",
                )
            )
            await control.register_actor(
                ActorSpec(
                    group_id="review-group",
                    actor_id="lead",
                    role="coordinator",
                    task_id="t-lead",
                    namespace="demo",
                )
            )
            await control.register_actor(
                ActorSpec(
                    group_id="review-group",
                    actor_id="reviewer",
                    role="reviewer",
                    task_id="t-reviewer",
                    namespace="demo",
                )
            )

            # 2. Park reviewer in WAITING_MESSAGE (wakeable, holds no execution slot)
            await control.admit_task(
                TaskAdmission(
                    namespace="demo",
                    session_id="s1",
                    task_id="t-reviewer",
                    run_id="r-reviewer",
                    initial_input=InputContent(
                        kind=InputKind.INITIAL, text="Wait for draft message"
                    ),
                )
            )
            claim = await control.claim_task("t-reviewer", holder="init", ttl_seconds=60.0, now=1.0)
            assert claim is not None
            task = await control.read_task("t-reviewer")
            assert task is not None
            await control.save_task(
                task.transition(
                    TaskStatus.WAITING_MESSAGE, reason=REASON_AWAITING_MESSAGE, at=1.5
                ),
                expected_status=TaskStatus.RUNNING,
            )

            # 3. Record causal v2 event and write private blackboard entry
            evt = Event(
                kind=EventKind.TURN_STARTED,
                payload={"phase": "draft_ready"},
                sequence=1,
                run_id="r-lead",
                group_id="review-group",
                actor_id="lead",
                visibility=EventVisibility.PUBLIC,
            )
            assert_public_event(evt)

            await board.put(
                "lead_private_note",
                {"note": "LEAD_INTERNAL_SENTINEL"},
                namespace="demo",
                group_id="review-group",
                author_actor_id="lead",
                visibility=VisibilityScope.PRIVATE,
            )

            # 4. Private scratchpad stays owner-only
            pad = PrivateScratchpad(
                CompartmentScope(
                    namespace="demo",
                    group_id="review-group",
                    actor_id="lead",
                    scope_kind="private",
                )
            )
            pad.record("next_steps", "Verify summary tone", actor_id="lead", source=NoteSource.USER)

            # 5. Atomically write shared blackboard entry AND wake reviewer in ONE transaction
            _entry, posted = await put_and_post_peer_message(
                board,
                control,
                namespace="demo",
                group_id="review-group",
                key="summary",
                value={"text": "Draft revision 1 ready for review"},
                from_actor_id="lead",
                to_actor_ids=("reviewer",),
                payload={"text": "Please review blackboard summary rev 1"},
                message_visibility=MessageVisibility.PUBLIC,
                idempotency_key="draft-1-notify",
                causation_event_id="evt-1",
                now=2.0,
            )

            # 6. LocalWorker drives the woken reviewer immediately (claim released on park)
            def harness_for(_task: TaskRecord, _attempt: str) -> DefaultHarness:
                provider = ScriptedProvider(
                    [
                        ProviderEvent(kind=ProviderEventKind.TEXT_DELTA, text="Review complete"),
                        ProviderEvent(kind=ProviderEventKind.TERMINAL, stop_reason="stop"),
                    ]
                )
                return DefaultHarness(
                    stream_fn=CoreStreamBridge(provider),
                    persistence=control,
                    system_prompt="You are a concise reviewer.",
                )

            worker = LocalWorker(control, harness_for, clock=lambda: 2.0)
            work = await worker.run_once(now=2.0)
            inbox = await control.consume_peer_messages("demo", "review-group", "reviewer", now=3.0)

            # 7. Visibility-projected view and leak assertion for reviewer
            projector = ActorViewProjector(CompartmentVisibilityPolicy())
            raw_messages = [
                {"role": "user", "content": "Shared task brief"},
                {
                    "role": "assistant",
                    "content": "LEAD_INTERNAL_SENTINEL",
                    "metadata": {
                        "namespace": "demo",
                        "group_id": "review-group",
                        "actor_id": "lead",
                        "visibility": "private",
                    },
                },
            ]
            reviewer_view = projector.project_messages(
                raw_messages,
                namespace="demo",
                group_id="review-group",
                reader_actor_id="reviewer",
            )
            reviewer_entries = await board.list_entries(
                namespace="demo", group_id="review-group", reader_actor_id="reviewer"
            )
            leak_report = assert_no_scope_leak(
                {"view": reviewer_view, "board": reviewer_entries, "inbox": [m.to_record() for m in inbox]},
                reader_actor_id="reviewer",
                sentinels={
                    "LEAD_INTERNAL_SENTINEL": {"owner": "lead", "visibility": "private"}
                },
            )

            print(
                json.dumps(
                    {
                        "event_schema_version": evt.schema_version,
                        "woken_task_ids": list(posted.woken_task_ids),
                        "worker_outcome": None if work is None else work.outcome,
                        "consumed_sequences": [m.sequence for m in inbox],
                        "reviewer_visible_board_keys": [e.key for e in reviewer_entries],
                        "projected_dropped_count": reviewer_view.dropped_count,
                        "scope_leak_clean": leak_report.clean,
                    },
                    ensure_ascii=False,
                    indent=2,
                )
            )
        finally:
            board.close()
            control.close()


if __name__ == "__main__":
    asyncio.run(main())
