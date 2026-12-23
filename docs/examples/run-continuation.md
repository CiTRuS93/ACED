---
title: How to pass context between coding agent runs in Python
description: Reopen SQLite and pass one experiment result and its accepted code revision to a new coding agent task. Run the ACED example offline with Python 3.12+.
---

# How to pass context between coding agent runs in Python

Your agent finished two experiments on signup. Now you want to study repeat
use. Which code should the next agent start from, and which result should it
see?

In ACED, use `RunContinuation` to start a new goal from the accepted code
revision and a selection of stored results. You supply their references.
ACED reads the records from SQLite, checks their origin and includes them in
the first research task. You can close the old runtime and start with a fresh
runner, without replaying a chat transcript.

## Run the example

On Linux with Python 3.12+, get the [ACED source on GitHub](https://github.com/CiTRuS93/ACED)
and open the folder containing `pyproject.toml`. See the
[first-run checklist](../README.md#first-run-checklist) for setup help.

```bash
python3 -m venv .venv
.venv/bin/python -m pip install -e .
.venv/bin/python examples/run_continuation.py
```

Expected output:

```text
Closed run retained two results and source-2
New goal started at cycle 1 with no tasks launched
Research received source-2 and the result from cycle 2
```

The [complete Python script](../../examples/run_continuation.py) runs two
simulated cycles, closes the runtime, then opens the same temporary SQLite
database with a fresh runner. It checks the actual context of the first new
task and exits before implementation. The script removes the database on exit.
It uses deterministic fixtures and needs no credentials, live agents or traffic.

## Choose what crosses the boundary

The first run kept two results. Here the new goal needs only the second one.
Use the reference stored with that result. Each new run starts at cycle 1,
so the fixture includes the run ID and cycle number in each reference.

```python
latest = run.data["learning"][-1]
handoff = RunContinuation(
    previous_run_id=run.id,
    accepted_source=current.source_revision,
    learning_references=(latest["reference"],),
)
goal = Goal(current.project_id, "Improve repeat use")
follow_up = await runtime.start(goal, key="repeat-use", continuation=handoff)
```

| Input | What the new task receives |
| --- | --- |
| Accepted revision `source-2` | The baseline for its own first cycle |
| Selected reference `latest["reference"]` | A copy of the second stored result, with the prior run's identity available for inspection |
| Unselected first result | No copy in this task's learning list. The original stays in the prior run. |
| No `candidate_ids` supplied | An empty initial research backlog |

Calling `start` creates the new run. The example then calls `advance` until
the fixture runner receives the research task. It checks that exactly one
learning record arrived and verifies the audit history. It makes no claim
about what a live model would do with that result.

## When to resume and when to start a new run

- **The launch response disappeared.** [Recover the original task](resume-workflow.md).
  Starting a new goal could repeat work that already happened.
- **The same experiment program has another cycle.** Keep the same run.
  The [two-cycle example](synthetic-experiment.md) checks the next cycle's
  source and prior learning.
- **The previous run closed and the product has a new goal.** Use a fresh
  key and an explicit continuation. Reusing the key with a different goal
  or a different explicit handoff raises `ConflictError`.

## Why a handoff can fail

Check the previous run's status and whether its effects have settled. A
completed or stopped run can supply a handoff. A stopped run without retained
learning needs a recorded explanation for the gap.

For a real integration, the host must verify the actual checkout first.
The product resource must match, and the configured revision, the accepted
revision in the handoff and the prior retained source must agree. Never
change the configured revision just to satisfy this check.

Select at most 32 unique learning references and 32 unique candidate IDs.
Each must resolve to exactly one retained record of its kind. The caller
needs permission to create the new run and inspect the prior run and its
evidence. The [host contract](../integrations.md#consequential-handoffs)
and [runtime guide](../runtime.md#public-operations) describe those duties.

ACED is a development preview. This offline check covers the handoff only.
