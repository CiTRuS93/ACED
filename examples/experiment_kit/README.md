# When can a coding agent read an A/B test?

The planned end of a test, the moment the host confirms zero experimental allocation, and the time outcomes are ready to analyze can all differ. In [ACED's simulated storefront](https://citrus93.github.io/ACED/docs/playground-example/), the coding agent could exit during the test. The host preserved the original deadline and collected the evidence needed by a later task.

Open `ACED-replay.html` from the [downloadable kit](https://citrus93.github.io/ACED/docs/experiments/python-kit/) in a browser to step through the completed attempt. It runs offline. Use the calculator to try a missing receipt or a longer outcome window. The recorded events stay fixed.

## A reproducible check

Use Python 3.12 or later from the extracted folder. The scripts use only the standard library. They make no network calls and never launch an experiment.

```bash
python3 -I check_timeline.py timeline.json
python3 -I recompute_rates.py
python3 -m unittest -v test_timeline.py
```

On Windows, substitute `py -3.12` for `python3`. The scripts are standalone. Installing the ACED runtime is unnecessary.

The checker reports the following elapsed times between the publicly documented events.

| From | To | Elapsed seconds |
| --- | --- | ---: |
| Canary deadline | Canary zero receipt | 0.258324 |
| Canary zero receipt | Main test starts | 61.903594 |
| Main deadline | Main zero receipt | 0.352106 |
| Outcome cutoff | Analysis recorded | 13.362668 |
| Analysis recorded | Authorized disposition | 212.679389 |

The first and third rows measure confirmation latency. The gap alone cannot establish extra exposure.

## Run a negative test

Copy [timeline.json](timeline.json) to `early.json`. Change only `readout` to `2026-10-27T05:57:41.057221Z`. Then run the following command.

```bash
python3 -I check_timeline.py early.json
```

The checker returns exit code 1. That timestamp is just one microsecond before the outcome cutoff. Moving the analysis to the cutoff itself satisfies the timing condition in this example because the zero receipt has already arrived. This exercise does not establish whether a real analysis was ready at that instant.

## Check a different timeline

The checker covers one completed attempt under the fixed-horizon policy illustrated here. Supply a flat JSON object with the same keys as the example. Keep the actual planned deadlines even if a receipt arrives late.

| Fields | Meaning and expected format |
| --- | --- |
| `canary_id`, `main_id` | Two different, nonempty and trimmed strings |
| `canary_seconds`, `main_seconds` | Positive whole seconds between each start and its planned deadline |
| `canary_start`, `canary_deadline`, `canary_zero` | UTC start, planned end and receipt confirming zero canary allocation |
| `main_start`, `main_deadline`, `main_zero` | UTC start, planned end and receipt confirming zero main allocation |
| `maturity_seconds`, `outcome_cutoff` | Nonnegative whole seconds added to the main deadline and the resulting UTC cutoff |
| `readout`, `disposition` | UTC times when the analysis was recorded and the separate disposition followed |

Use timestamps such as `2026-10-27T05:57:41.057222Z`, with up to six fractional digits. A UTC offset of `+00:00` is also accepted.

The canary must close before the main test starts. The checker requires the zero receipt for each phase at or after its planned deadline. It also checks the following ordering.

```python
outcome_cutoff = main_deadline + maturity_delay
earliest_readout = max(main_zero, outcome_cutoff)
timing_ok = earliest_readout <= readout <= disposition
```

Exit code 0 means the supplied timing and identity checks passed. Code 1 means a timing or identity rule failed. Code 2 means the input could not be read or parsed as required. Missing evidence should remain missing. Never replace it with an estimated stop time. Early safety stops, including the interrupted first attempt, need their own investigation.

## Verify the aggregate rates

[metrics.csv](metrics.csv) contains counts from the main test only. Each arm uses its own eligible sessions as the denominator. The Python script computes treatment minus control before rounding.

| Metric | Control | In-stock first | Difference |
| --- | ---: | ---: | ---: |
| Paid orders per eligible session | 5.30% | 30.25% | +24.95 percentage points |
| Sessions with a checkout error | 55.61% | 29.41% | −26.20 percentage points |

The host's intervals used 2,000 bootstrap draws of whole synthetic shoppers. The aggregate CSV cannot reproduce those intervals. The two rates can overlap because the data describes orders and sessions with errors separately.

## What to cite

[ACED, “How Codex ran a 72-hour A/B test on a simulated store,” cycle 2](https://github.com/CiTRuS93/ACED/blob/7d872e272757577454bcc9dba764ee4defbd8f55/docs/playground-example.md). The run completed on 27 October 2026 and the public summary reports a review on 5 November 2026. This kit transcribes the published timestamps and counts. The host, raw records and shopper assignments are separate. The experiment used a real coding agent with synthetic traffic. It provides no estimate of lift for real customers.

The [timeline graphic](https://citrus93.github.io/ACED/docs/experiments/timeline/) ships as `ACED-timeline.png` and `ACED-timeline.svg`. Both versions show the same four end-of-test checkpoints. Keep the synthetic label and source visible when using the figure. See [ACED on GitHub](https://github.com/CiTRuS93/ACED) for the Python library and its development-preview limits.
