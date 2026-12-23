"""Pass a selected experiment result to a new coding-agent run through SQLite."""

import asyncio
from dataclasses import replace
from pathlib import Path
from tempfile import TemporaryDirectory

from aced import Goal, ProjectConfig, RunContinuation, Runtime
from aced.reference import DemoClock, DemoIdentity, DemoInfrastructure, DemoRunner, demo_project


async def demonstrate(directory: Path) -> None:
    clock = DemoClock()
    project = demo_project(directory)

    def setup(config: ProjectConfig) -> tuple[Runtime, DemoRunner]:
        infrastructure = DemoInfrastructure(clock)
        runner = DemoRunner(infrastructure)
        runtime = Runtime(
            directory / "runtime.sqlite3",
            projects={config.project_id: config},
            runners={"demo": runner},
            infrastructure=infrastructure,
            identity_provider=DemoIdentity(),
            auth_context=None,
            clock=clock,
        )
        return runtime, runner

    first, _ = setup(project)
    async with first as runtime:
        run = await runtime.start(Goal(project.project_id, "Improve activation"), key="activation")
        for _ in range(300):
            if run.status in {"completed", "stopped"}:
                break
            run = await runtime.advance(run.id)
            clock.tick()
        if run.status != "completed":
            raise RuntimeError(f"Fixture did not complete: {run.status}, {run.blocker}")
        assert len(run.data["learning"]) == 2
        assert run.data["retained_source"] == "source-2"
        print("Closed run retained two results and source-2")

    # The fixture's accepted checkout is known. A real host must verify its checkout.
    current = replace(project, source_revision="source-2")
    latest = run.data["learning"][-1]
    handoff = RunContinuation(
        previous_run_id=run.id,
        accepted_source=current.source_revision,
        learning_references=(latest["reference"],),
    )
    second, runner = setup(current)
    async with second as runtime:
        goal = Goal(current.project_id, "Improve repeat use")
        follow_up = await runtime.start(goal, key="repeat-use", continuation=handoff)
        assert follow_up.id != run.id and follow_up.cycle == 1
        assert not runner.starts
        print("New goal started at cycle 1 with no tasks launched")

        # Stop the demonstration at the first research task, before implementation.
        for _ in range(10):
            await runtime.advance(follow_up.id)
            clock.tick()
            if runner.starts:
                break
        (task,) = runner.tasks.values()
        assert task.run_id == follow_up.id and task.scope == "research"
        assert task.context["source_baseline"] == "source-2"
        (result,) = task.context["learning"]
        assert result == latest
        assert task.context["continuity_source"]["run_id"] == run.id
        assert not task.context["research_candidates"]
        assert await runtime.store.verify_audit()
        print(
            f"Research received {task.context['source_baseline']} "
            f"and the result from cycle {result['cycle']}"
        )


if __name__ == "__main__":
    with TemporaryDirectory(prefix="aced-handoff-") as temporary:
        asyncio.run(demonstrate(Path(temporary)))
