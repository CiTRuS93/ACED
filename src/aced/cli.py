"""Command-line checks and product integration setup."""

import argparse
import asyncio

from ._json import canonical_text
from .onboarding import configure, initialize
from .reference import conformance


def main() -> int:
    parser = argparse.ArgumentParser(prog="aced")
    parser.add_argument("--database", default=":memory:", help="conformance database")
    commands = parser.add_subparsers(dest="command", required=True)
    check = commands.add_parser("conformance", help="exercise the offline reference cycle")
    check.add_argument("--database", default=argparse.SUPPRESS, help="conformance database")
    configure(commands.add_parser("init", help="scan a product and prepare its integration"))
    args = parser.parse_args()
    if args.command == "init":
        return initialize(args)
    print(canonical_text(asyncio.run(conformance(args.database))))
    return 0
