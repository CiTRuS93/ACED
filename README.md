# ACED

**Agentic Continuous Experimentation and Development**

ACED is an open-source Python library for running product experiments with
coding agents. It saves progress in SQLite so an agent can exit while it waits
for approval or results. The next task picks up the accepted code and findings.

**[Run the Python-only example](https://github.com/CiTRuS93/ACED/blob/main/docs/examples/synthetic-experiment.md)** ·
[How Codex ran a 72-hour A/B test on a simulated store](https://github.com/CiTRuS93/ACED/blob/main/docs/playground-example.md)

## Run product experiments with coding agents

Try two simulated cycles on Linux with Python 3.12+. See the canary close
before the main experiment starts and check what the second cycle learned.
No agent account, credentials, Node or product connection required.

[Get the source](https://github.com/CiTRuS93/ACED) with Git or download the ZIP
([setup help](https://github.com/CiTRuS93/ACED/blob/main/docs/README.md#first-run-checklist)).
From the ACED folder:

```bash
python3 -m venv .venv
.venv/bin/python -m pip install -e .
.venv/bin/python examples/synthetic_experiment.py
```

Look for `Completed: 2 cycles; 12 fixture tasks; 2 retained learning records`.
This offline example uses deterministic fixtures, not live agents or a real
product experiment. For a compact CLI check, run
`.venv/bin/aced --database :memory: conformance`.

> Hypothesize → Implement → Experiment → Decide → Repeat

ACED implements Continuous Data-Driven AI Development using your existing
product tools and **Codex, Claude Code, Cursor, or OpenCode** per step.

**Development preview:** no production credentials, real-user exposure, or unattended
operation are qualified. Fixture tests do not establish live integration safety.

[Documentation website](https://citrus93.github.io/ACED/) ·
[GitHub repository](https://github.com/CiTRuS93/ACED)

## Prepare your product

After installing ACED, point it at your product checkout. The first command
previews a local scan. The second walks you through the goal, metric, constraints
and optional planning assistant.

```bash
.venv/bin/aced init /path/to/product --dry-run
.venv/bin/aced init /path/to/product
```

Choose `none` for local setup or select `codex`, `claude`, `cursor` or `opencode`.
ACED creates a checklist, a draft plan and a Python host starter outside the
checkout. The scan runs no product scripts. An assistant receives labels and your
inputs by default. Share reviewed files only with explicit `--include-source` flags.

See [guided setup and verification](https://github.com/CiTRuS93/ACED/blob/main/docs/integrations.md#prepare-a-product-with-aced-init)
for CLI requirements, automation and the remaining staging checks.

## Choose your first check

- **A launch response was lost:** [recover the original task](https://github.com/CiTRuS93/ACED/blob/main/docs/examples/resume-workflow.md) without launching it twice.
- **An approval must survive a restart:** [preserve a pending approval](https://github.com/CiTRuS93/ACED/blob/main/docs/examples/persist-approval.md) and recheck it with the host.
- **A new goal needs one previous result:** [pass context between coding agent runs](https://github.com/CiTRuS93/ACED/blob/main/docs/examples/run-continuation.md) without replaying a chat.
- **You want to embed ACED:** see the [complete offline Python example](https://github.com/CiTRuS93/ACED/blob/main/docs/runtime.md#run-an-offline-example).
- **When can an agent read the result?** [Replay the 72-hour A/B test](https://citrus93.github.io/ACED/docs/experiments/replay/), [check the timing in Python](https://citrus93.github.io/ACED/docs/experiments/python-kit/) or [download the timeline](https://citrus93.github.io/ACED/docs/experiments/timeline/).
- **You prefer a browser:** try the optional offline manager demo below.

## Try the offline demo

![Offline manager fixture: a completed cycle with zero exposure and an inconclusive synthetic readout.](https://raw.githubusercontent.com/CiTRuS93/ACED/main/docs/images/manager-offline-demo.png)

[Full-size screenshot](https://raw.githubusercontent.com/CiTRuS93/ACED/main/docs/images/manager-offline-demo.png) ·
[Watch the offline recording (animated GIF, about 3.7 MB)](https://raw.githubusercontent.com/CiTRuS93/ACED/main/docs/images/manager-offline-demo.gif) ·
[Recording details](https://github.com/CiTRuS93/ACED/blob/main/docs/assets.md)

Explore approvals, experiment observations, and learning in the local browser
console. This demo uses deterministic agents and synthetic metrics; it needs no
agent account, credentials, or product connection.

Requires Python 3.12+. For a source checkout, also install Node 22.12+ and a current
npm. Download or clone this repository and open a terminal in its root directory
(the directory containing `pyproject.toml`). The commands below use POSIX
virtual-environment paths. Current CI exercises the demo on Linux, not Windows.
See the [manager guide](https://github.com/CiTRuS93/ACED/blob/main/docs/manager.md#offline-demonstration)
for the complete setup, then run:

```bash
python -m venv .venv
.venv/bin/python -m pip install -e '.[manager]'
npm --prefix frontend ci
npm --prefix frontend run build
.venv/bin/aced-manager-demo
```

Open the printed local URL, select the welcome run, and review tasks under
**Approvals**. Follow the canary and main observations under **Experiment**, then
inspect **Cycle history** and continue with retained learning. The fixture ends
with an inconclusive readout and retains its baseline. Restarting the demo resets
its in-memory state. Nothing is deployed and no product traffic is sent.

The [manager guide](https://github.com/CiTRuS93/ACED/blob/main/docs/manager.md) also covers installing a built wheel, which
includes the browser assets and does not need Node at runtime.

## What it does

- Resumes from durable task records after interruptions; uncertain work is observed before another launch is allowed.
- Waits for host-enforced approvals and authoritative evidence, without keeping an agent running during the wait.
- Separates a bounded safety canary from the product experiment, requiring confirmed zero exposure between them and before readout.
- Retains checked source, experiment outcomes, and learning for later cycles, with an audited SQLite history.

## Practical examples

Run these credential-free examples from a source checkout with the core installed.
Each uses a fresh temporary database and checks its result:

| Learn how to | Run | Walkthrough |
| --- | --- | --- |
| Resume an interrupted agent workflow without a duplicate launch | `.venv/bin/python examples/resume_workflow.py` | [Recovery](https://github.com/CiTRuS93/ACED/blob/main/docs/examples/resume-workflow.md) |
| Preserve an approval wait across process restarts | `.venv/bin/python examples/persist_approval.py` | [Approvals](https://github.com/CiTRuS93/ACED/blob/main/docs/examples/persist-approval.md) |
| Complete a synthetic product experiment and retain learning | `.venv/bin/python examples/synthetic_experiment.py` | [Experiment](https://github.com/CiTRuS93/ACED/blob/main/docs/examples/synthetic-experiment.md) |
| Pass a selected result to a new coding agent run | `.venv/bin/python examples/run_continuation.py` | [Context handoff](https://github.com/CiTRuS93/ACED/blob/main/docs/examples/run-continuation.md) |

These are deterministic fixtures. For real agent execution against a dummy product,
read the [72-hour storefront experiment](https://github.com/CiTRuS93/ACED/blob/main/docs/playground-example.md):
an interrupted attempt, a completed repair cycle, native readout, and retained
learning. Its traffic and outcomes are synthetic; the companion playground is
maintained separately.

## What you integrate

This preview is for developers exploring agent-driven experiments on products that
already have testing, deployment, measurement, and exposure controls. Supply a
repository, measurable goal, experiment plan, isolated agent environment,
and access to those existing tools.
Agents perform the recurring work with those tools. Your host authorizes each task
and verifies returned references against actual source, checks, deployments, and
experiment outcomes.

Your infrastructure owns tool permissions, approval gates, external action
idempotency, statistical validity, and an independently available emergency stop
executor. ACED does not intercept every tool call or replace those systems.
Every gate can use human approval, scoped preauthorization, or denial.
The separate playground host supplies its own approval and check helpers; that
checkout is not included here. The offline demo above is included in this repository.

A scheduling hold and a runtime shutdown do not stop exposure. Product stopping
and rollback need confirmed outcomes; an agent's statement is insufficient.
The [integration guide](https://github.com/CiTRuS93/ACED/blob/main/docs/integrations.md) gives the complete host contract.

## Compatibility

The package and commands are now `aced`, with `aced-manager-demo` for the offline
manager. The previous `cddai` imports and CLI commands remain compatibility aliases.
Existing `cddai-four-stage-1` databases keep their format and history unchanged.

This implementation replaces the earlier preview's Framework and provider APIs.
**Use a fresh database for earlier formats.** Those databases require the earlier
package; their history is not migrated or silently rewritten. Vendor adapters,
alternate stores, and the former generic provider platform are no longer maintained.

## Documentation

- [Documentation starting points](https://github.com/CiTRuS93/ACED/blob/main/docs/README.md)
- [Design and rendered charts](https://github.com/CiTRuS93/ACED/blob/main/docs/design.md)
- [Product integration](https://github.com/CiTRuS93/ACED/blob/main/docs/integrations.md)
- [Runtime](https://github.com/CiTRuS93/ACED/blob/main/docs/runtime.md) and [coding agent CLIs](https://github.com/CiTRuS93/ACED/blob/main/docs/agent-clis.md)
- [Qualification roadmap](https://github.com/CiTRuS93/ACED/blob/main/docs/roadmap.md)
- [Contributing](https://github.com/CiTRuS93/ACED/blob/main/CONTRIBUTING.md)
