---
title: A/B test timeline from the deadline to the analysis
description: A downloadable timeline shows why a 72-hour synthetic A/B test took another 30 minutes and 13 seconds to reach its recorded analysis.
---

# A/B test timeline from the deadline to the analysis

In ACED’s simulated storefront, the host recorded the analysis **30 minutes
and 13.362668 seconds after the 72-hour deadline**. The plan gave eligible
sessions 30 minutes to produce outcomes. Codex could exit during the test
and a later task could use the saved result.

![Four checkpoints in ACED’s synthetic A/B test. The host confirmed zero allocation 352.106 milliseconds after the deadline. The outcome window closed at 30 minutes and the host recorded the analysis 13.362668 seconds later.](ACED-timeline.png)

[Download PNG](ACED-timeline.png) · [Download editable SVG](ACED-timeline.svg) ·
[Get the data and Python scripts (ZIP)](https://citrus93.github.io/ACED/docs/experiments/ACED-experiment-kit.zip)

## Read the four checkpoints

All times are UTC on **27 October 2026**. The rows show event order.
Use the timestamps to measure elapsed time.

| Time | Event | What it tells you |
| --- | --- | --- |
| 05:27:41.057222 | Planned deadline | The scheduled 72 hours ended and the 30-minute outcome window began. |
| 05:27:41.409328 | Zero allocation confirmed | The host recorded that experimental allocation had stopped. |
| 05:57:41.057222 | Outcome cutoff | The last eligible outcomes were due under the plan. |
| 05:57:54.419890 | Analysis recorded | The host saved the result for a later decision. |

The **352.106 ms** between the deadline and the stop receipt measures the
time to confirmation. Those timestamps alone cannot tell us whether anyone
received extra exposure.

Under this plan, the earliest possible analysis time was the later of the
outcome cutoff and the zero receipt. To test a late receipt, set **Zero receipt (s)** to `2100` in the
[interactive replay](replay.md). With confirmation delayed to 35 minutes,
the recorded analysis would be too early. You can also
[check the timing with Python](python-kit.md).

## Cite the figure

ACED, [*How Codex ran a 72-hour A/B test on a simulated store*](../playground-example.md),
cycle 2, completed 27 October 2026. Records reviewed 5 November 2026.
[View the source at a fixed revision](https://github.com/CiTRuS93/ACED/blob/7d872e272757577454bcc9dba764ee4defbd8f55/docs/playground-example.md).

Keep the source and synthetic traffic label with the figure. The experiment
used a real coding agent and simulated shoppers. Its results cannot predict
the effect on real customers.
