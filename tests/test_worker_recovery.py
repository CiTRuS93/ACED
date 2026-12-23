"""Recovery across changes between a durable intent and its next commit."""

import asyncio
from dataclasses import replace
from datetime import timedelta

import pytest

from aced import ConflictError, Goal, SQLiteStore, Step
from aced.reference import DemoClock
from tests.test_runtime import compose


@pytest.mark.parametrize("status", ["stopped", "completed"])
async def test_terminal_run_cannot_be_leased_after_reopen(tmp_path, status):
    path = tmp_path / "terminal.sqlite3"
    now = DemoClock().now()
    store = SQLiteStore(path)
    try:
        run = await store.create("run", "project", "key", "goal", {"status": "active"})
        closed = await store.save(run, {"status": status}, status, "worker", now)
    finally:
        await store.close()
    reopened = SQLiteStore(path)
    try:
        assert await reopened.acquire(run.id, "other-worker", now) is None
        assert await reopened.get(run.id) == closed
        assert await reopened.verify_audit()
    finally:
        await reopened.close()


@pytest.mark.parametrize("change", ["hold", "observation", "lease_expiry"])
async def test_worker_recovers_dispatched_task_once_after_lost_commit(change):
    runtime, clock, runner, _, _ = compose()
    async with runtime:
        run = await runtime.start(Goal("demo", "Learn"), key="worker")
        shutdown = asyncio.Event()
        start, observe = runner.start, runner.observe
        calls = []

        async def changed_before_reply(task):
            # Count calls as well as effects. The demo runner deduplicates task IDs.
            calls.append(task.id)
            ref = await start(task)
            if change == "hold":
                await runtime.hold(run.id)
            elif change == "observation":
                await runtime.record_observation(run.id, "native:update")
            else:
                clock.tick(runtime.lease_seconds)
            return ref

        async def recovered(ref):
            shutdown.set()
            return await observe(ref)

        runner.start, runner.observe = changed_before_reply, recovered
        await asyncio.wait_for(runtime.run_worker(shutdown, interval=0.001), timeout=3)
        view = await runtime.inspect(run.id)
        assert view.step == Step.IMPLEMENT
        assert view.status == ("held" if change == "hold" else "active")
        assert calls == runner.starts == [view.data["task"]["task"]["id"]]
        assert runner.observations == view.data["task_count"] == 1
        assert await runtime.store.verify_audit()


async def test_worker_surfaces_unrelated_conflicts():
    runtime, *_ = compose()
    async with runtime:
        await runtime.start(Goal("demo", "Learn"), key="worker")
        shutdown = asyncio.Event()

        async def immutable_result_changed(run_id):
            shutdown.set()
            raise ConflictError("retained task result is immutable")

        runtime.advance = immutable_result_changed
        with pytest.raises(ConflictError, match="immutable"):
            await runtime.run_worker(shutdown, interval=0.001)


@pytest.mark.parametrize("expires", ["evidence", "handoff"])
async def test_expiry_at_final_authentication_refreshes_evidence_without_relaunch(expires):
    runtime, clock, runner, infra, identity = compose()
    async with runtime:
        run = await runtime.start(Goal("demo", "Learn"), key="short-validity")
        await runtime.advance(run.id)
        read, authorize = infra.read_evidence, infra.authorize
        authenticate = identity.authenticate
        reads = 0
        deadline = clock.now() + timedelta(seconds=1)

        async def read_native(request, principal):
            nonlocal reads
            reads += 1
            evidence = await read(request, principal)
            if reads == 1 and expires == "evidence":
                return replace(evidence, valid_until=deadline)
            return evidence

        async def delayed_authentication(context):
            identity.authenticate = authenticate
            clock.tick()
            return await authenticate(context)

        async def handoff(task, principal, *, purpose="dispatch"):
            approval = await authorize(task, principal, purpose=purpose)
            if purpose == "handoff" and reads == 1:
                identity.authenticate = delayed_authentication
                if expires == "handoff":
                    return replace(approval, valid_until=deadline)
            return approval

        infra.read_evidence, infra.authorize = read_native, handoff
        view = await runtime.advance(run.id)
        if view.step == Step.HYPOTHESIZE:
            view = await runtime.advance(run.id)
        assert view.step == Step.IMPLEMENT and reads == 2
        assert len(runner.starts) == runner.observations == 1
        assert await runtime.store.verify_audit()
