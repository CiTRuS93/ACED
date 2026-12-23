---
title: Check A/B test timing and conversion rates with Python
description: Download an offline Python kit to catch an early A/B test readout and recompute two rates from synthetic session counts.
---

# Check A/B test timing and conversion rates with Python

Can an analysis be too early even after the host confirms that an experiment
has stopped? In [ACED’s simulated storefront](../playground-example.md), eligible
sessions had another 30 minutes to produce outcomes. Try moving the analysis
one microsecond ahead of the cutoff to see which check catches it.

[Download the experiment kit (ZIP)](https://citrus93.github.io/ACED/docs/experiments/ACED-experiment-kit.zip) and extract it.
Open a terminal in the folder containing `timeline.json`. The scripts run
offline with Python 3.12+ and its standard library. On Windows, you can use
`py -3.12` in place of `python3`.

The ZIP includes an offline copy of the replay, the figure in PNG and SVG,
and the [Python source and sample data](https://github.com/CiTRuS93/ACED/tree/main/examples/experiment_kit).
You can run the checks without installing ACED.

## Check the recorded timeline

```bash
python3 -I check_timeline.py timeline.json
```

```text
canary_deadline to canary_zero: 0.258324 s
canary_zero to main_start: 61.903594 s
main_deadline to main_zero: 0.352106 s
outcome_cutoff to readout: 13.362668 s
readout to disposition: 212.679389 s
The supplied timeline is consistent and the two phase IDs differ.
Receipt authenticity, cohort separation, statistical results and safety remain unchecked.
```

The host recorded the analysis **13.362668 seconds after the cutoff**.
The [timeline figure](timeline.md) shows how that cutoff relates to the
72-hour deadline and the receipt confirming zero experimental allocation.

## Make the check fail by one microsecond

Copy `timeline.json` to `early.json`. In the copy, change only `readout` to
`2026-10-27T05:57:41.057221Z`. Run the checker again.

```bash
python3 -I check_timeline.py early.json
```

```text
Mismatch: readout must be at or after both main_zero and outcome_cutoff
```

The command exits with code 1. Change the last digit before `Z` from `1` to
`2` and rerun it. The time now matches the cutoff exactly. The zero receipt
had already arrived, so the timing check passes.

To check your own completed, fixed-duration attempt, use the same JSON keys
and UTC timestamps. The bundled README explains each field. Keep the original
deadlines and use recorded receipts. Leave missing evidence unresolved.
Exit code 0 means the checks passed, 1 indicates a mismatch and 2 indicates
an unreadable or malformed input.

## Recompute the rates

```bash
python3 -I recompute_rates.py
```

```text
Conversion: 5.30% -> 30.25% (+24.95 pp)
Checkout error rate: 55.61% -> 29.41% (-26.20 pp)
Synthetic session rates only. Shopper-level confidence intervals require raw data.
```

For each group, the script divides paid orders and sessions with checkout
errors by eligible sessions. It reads the counts from `metrics.csv` and
subtracts control from treatment before rounding. The differences
are in percentage points. The original analysis resampled whole synthetic
shoppers, so aggregate counts alone cannot reproduce its confidence intervals.

Run the included tests from the same folder with
`python3 -m unittest -v test_timeline.py`. They exercise valid timelines,
inconsistent records and malformed input.

[Explore the interactive replay](replay.md) to try a different outcome window
without changing the recorded events.
