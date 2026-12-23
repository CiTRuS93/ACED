"""Recompute the two published point estimates from synthetic session counts."""

import csv
from decimal import Decimal
from pathlib import Path


def calculate(path: Path) -> None:
    with path.open(encoding="utf-8", newline="") as stream:
        rows = list(csv.DictReader(stream))
    if [row["arm"] for row in rows] != ["control", "in_stock_first"]:
        raise ValueError("Expected the control and in_stock_first rows, in that order")
    for name, field in (
        ("Conversion", "paid_orders"),
        ("Checkout error rate", "sessions_with_checkout_error"),
    ):
        rates = []
        for row in rows:
            n, count = int(row["eligible_sessions"]), int(row[field])
            if n <= 0 or count < 0 or (field == "sessions_with_checkout_error" and count > n):
                raise ValueError(f"Invalid {field} or session count for {row['arm']}")
            rates.append(Decimal(count) * 100 / n)
        control, treatment = rates
        delta = treatment - control
        print(f"{name}: {control:.2f}% -> {treatment:.2f}% ({delta:+.2f} pp)")
    print("Synthetic session rates only. Shopper-level confidence intervals require raw data.")


if __name__ == "__main__":
    calculate(Path(__file__).with_name("metrics.csv"))
