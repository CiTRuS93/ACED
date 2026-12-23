"""Offline regressions for experiment safety, handoff and operator controls."""

import asyncio
import unittest
from dataclasses import replace
from datetime import timedelta
from pathlib import Path
from tempfile import TemporaryDirectory

from aced import (
    ApprovalStatus,
    Goal,
    RunContinuation,
    Runtime,
    Step,
    VerificationStatus,
)
from aced.reference import DemoClock, DemoIdentity, DemoInfrastructure, DemoRunner, demo_project
from aced.workflow import timestamp


class ReviewChecks(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        # CI speed varies. Keep asyncio diagnostics focused on long stalls.
        asyncio.get_running_loop().slow_callback_duration = 5
        temp = self.enterContext(TemporaryDirectory())
        self.clock = DemoClock()
        self.identity = DemoIdentity()
        self.host = DemoInfrastructure(self.clock)
        self.host.continue_cycles = 1
        self.runner = DemoRunner(self.host)
        self.rt = await self.enterAsyncContext(
            Runtime(
                ":memory:",
                projects={"demo": demo_project(Path(temp))},
                runners={"demo": self.runner},
                infrastructure=self.host,
                identity_provider=self.identity,
                auth_context=None,
                clock=self.clock,
            )
        )
        run = await self.rt.start(Goal("demo", "Improve activation"), key="first")
        self.rid = run.id

    async def until(self, predicate):
        """Advance one synthetic second per tick, including native waits."""
        for _ in range(90):
            view = await self.rt.inspect(self.rid)
            if predicate(view):
                return view
            if view.status in {"completed", "stopped"}:
                break
            self.clock.tick()
            await self.rt.advance(self.rid)
        self.fail(f"Setup stalled at {view.step}, {view.status}, {view.blocker}")

    async def test_no_work_after_operator_stop(self):
        authenticate = self.identity.authenticate
        entered, resume = asyncio.Event(), asyncio.Event()

        async def pause_once(context):
            if not entered.is_set():
                entered.set()
                await resume.wait()
            return await authenticate(context)

        self.identity.authenticate = pause_once
        pending = asyncio.create_task(self.rt.advance(self.rid))
        try:
            await asyncio.wait_for(entered.wait(), 3)
            closed = await self.rt.stop(self.rid)
            self.assertEqual(closed.status, "stopped")
            self.assertFalse(self.runner.starts)
        finally:
            resume.set()
            final = await asyncio.wait_for(pending, 3)
        self.assertEqual(final.status, "stopped")
        self.assertFalse(self.runner.starts, "A new task launched after stop() had returned")
        self.assertEqual(final.revision, closed.revision)

    async def test_reopened_canary_blocks_main_launch(self):
        view = await self.until(lambda v: v.data["scope"] == "main_exposure")
        canary = self.host.exposures[view.data["canary_id"]]
        self.assertTrue(view.data["canary_zero"] and canary["zero"])
        authorize = self.host.authorize

        async def reopen_during_approval(task, principal, *, purpose="dispatch"):
            answer = await authorize(task, principal, purpose=purpose)
            if task.scope == "main_exposure" and purpose == "dispatch":
                # The next safety report now contradicts the earlier zero receipt.
                self.host.monitor_first = False
                canary["zero"] = False
            return answer

        self.host.authorize = reopen_during_approval
        await self.rt.advance(self.rid)
        active = [e["kind"] for e in self.host.exposures.values() if not e["zero"]]
        self.assertTrue(self.host.stop_requests)
        self.assertNotIn("main", active, f"Simultaneous simulated exposures: {active}")
        self.assertFalse(any(t.scope == "main_exposure" for t in self.runner.tasks.values()))

    async def test_fresh_exposure_sampled_during_safety_call_triggers_stop(self):
        view = await self.until(lambda v: bool(v.data.get("experiment_deadline")))
        self.clock.value = timestamp(view.data["experiment_deadline"])
        closed = await self.rt.advance(self.rid)
        self.assertTrue(closed.data["experiment_zero"])
        self.assertEqual(closed.step, Step.EXPERIMENT)
        safety = self.host.safety

        async def observed_after_io(*args):
            self.clock.value += timedelta(microseconds=1)
            return replace(
                await safety(*args),
                exposure_active=True,
                zero_confirmed=False,
                experiment_id=closed.data["experiment_id"],
                plan_fingerprint=closed.data["plan_fingerprint"],
                candidate=closed.data["candidate"],
            )

        self.host.safety = observed_after_io
        await self.rt.advance(self.rid)
        self.assertTrue(self.host.stop_requests, "Fresh re-exposure was ignored during readout")

    async def test_hold_during_launch_does_not_kill_worker(self):
        start = self.runner.start
        launched, reply, shutdown = asyncio.Event(), asyncio.Event(), asyncio.Event()

        async def slow_reply(task):
            ref = await start(task)
            launched.set()
            await reply.wait()
            return ref

        self.runner.start = slow_reply
        worker = asyncio.create_task(self.rt.run_worker(shutdown, interval=0.01))
        try:
            await asyncio.wait_for(launched.wait(), 3)
            self.assertEqual((await self.rt.hold(self.rid)).status, "held")
            reply.set()
            done, _ = await asyncio.wait({worker}, timeout=0.25)
            if done:
                self.fail(f"Worker exited before shutdown with {worker.exception()!r}")
            self.assertEqual(len(self.runner.starts), 1)
        finally:
            reply.set()
            shutdown.set()
            if not worker.done():
                await asyncio.wait_for(worker, 3)

    async def test_refresh_expired_evidence_after_handoff_wait(self):
        read, authorize = self.host.read_evidence, self.host.authorize
        reads = 0

        async def short_lived(*args):
            nonlocal reads
            evidence = await read(*args)
            reads += 1
            return replace(evidence, valid_until=self.clock.now() + timedelta(seconds=1))

        async def slow_handoff(task, principal, *, purpose="dispatch"):
            if purpose == "handoff" and reads == 1:
                self.clock.tick(2)
            return await authorize(task, principal, purpose=purpose)

        self.host.read_evidence, self.host.authorize = short_lived, slow_handoff
        await self.rt.advance(self.rid)
        view = await self.rt.advance(self.rid)
        self.assertEqual(len(self.runner.starts), 1)
        self.assertEqual(view.step, Step.HYPOTHESIZE)
        self.assertEqual((await self.rt.advance(self.rid)).step, Step.IMPLEMENT)
        self.assertEqual(reads, 2)
        self.assertEqual(len(self.runner.starts), 1)

    async def test_repropose_correction_keeps_rejected_output(self):
        await self.rt.advance(self.rid)
        self.host.verification = VerificationStatus.REJECTED
        await self.rt.advance(self.rid)
        self.host.approval = ApprovalStatus.WAITING
        prepared = await self.rt.advance(self.rid)
        proposal = prepared.data["task"]["task"]
        self.assertEqual(proposal["scope"], "correction")
        original_output = proposal["context"]["previous_output"]
        self.assertTrue(original_output)
        await self.rt.repropose(self.rid)
        try:
            replacement = await self.rt.advance(self.rid)
        except AttributeError as exc:
            self.fail(f"Preparing a replacement correction crashed: {exc}")
        task = replacement.data["task"]["task"]
        self.assertNotEqual(task["id"], proposal["id"])
        self.assertEqual(task["context"]["previous_output"], original_output)
        self.assertEqual(len(self.runner.starts), 1)

    async def test_decision_receives_native_readout_reference(self):
        ready = await self.until(lambda v: v.step is Step.DECIDE)
        self.assertTrue(ready.data["readout_reference"])
        view = await self.rt.advance(self.rid)
        task = self.runner.tasks[view.data["current"]]
        self.assertEqual(task.context.get("readout_reference"), ready.data["readout_reference"])
        self.assertEqual(task.context.get("experiment_ended_at"), ready.data["experiment_ended_at"])
        self.assertIs(task.context.get("main_started"), True)

    async def test_decision_receives_unsuccessful_attempt_reason(self):
        self.host.unsuccessful = True
        ready = await self.until(lambda v: v.step is Step.DECIDE)
        self.assertFalse(ready.data["main_started"])
        view = await self.rt.advance(self.rid)
        task = self.runner.tasks[view.data["current"]]
        self.assertEqual(task.context.get("attempt_reason"), ready.data["attempt_reason"])
        self.assertIs(task.context.get("main_started"), False)

    async def test_learning_can_be_selected_across_three_goals(self):
        # As in the manager demo, keep the original checkout after a non-win.
        self.host.outcome = "revert"
        for key in ("second", "third"):
            prior = await self.until(lambda v: v.status == "completed")
            latest = prior.data["learning"][-1]
            continuation = RunContinuation(
                previous_run_id=prior.id,
                accepted_source=prior.data["retained_source"],
                learning_references=(latest["reference"],),
            )
            try:
                new = await self.rt.start(Goal("demo", key), key=key, continuation=continuation)
            except ValueError as exc:
                self.fail(f"Cannot select the latest finding for goal {key}: {exc}")
            self.assertEqual(new.data["learning"][0]["experiment_id"], latest["experiment_id"])
            self.rid = new.id

    async def test_stale_manager_confirmation_cannot_replace_another_task(self):
        try:
            import httpx

            from aced.manager import create_manager_app
        except ModuleNotFoundError as exc:
            self.skipTest(f"Optional manager test needs {exc.name}")

        self.host.approval = ApprovalStatus.WAITING
        first = await self.rt.advance(self.rid)
        app = create_manager_app(self.rt)
        origin = "http://127.0.0.1:8765"
        async with httpx.AsyncClient(
            transport=httpx.ASGITransport(app=app), base_url=origin, headers={"Origin": origin}
        ) as client:
            response = await client.post("/api/session", json={"token": app.state.bootstrap_token})
            response.raise_for_status()
            client.headers["X-ACED-CSRF"] = response.json()["csrf"]
            url = f"/api/runs/{self.rid}/actions/repropose"
            # Another operator replaces A while the original dialog remains open.
            await self.rt.repropose(self.rid)
            second = await self.rt.advance(self.rid)
            self.assertNotEqual(first.data["current"], second.data["current"])
            response = await client.post(url, json={})  # Original console payload
            latest = await self.rt.inspect(self.rid)
            self.assertEqual(
                latest.data["current"],
                second.data["current"],
                f"An unbound confirmation cancelled the newer task (HTTP {response.status_code})",
            )
            self.assertEqual(response.status_code, 422)


if __name__ == "__main__":
    unittest.main()
