"""Command line interface for project coordinators."""

import argparse
import json
import sqlite3
from contextlib import closing
from pathlib import Path

from jsonschema import ValidationError
from tqdm import tqdm

from .contract import decode
from .ledger import Ledger


def parser():
    """Expose the same transactions as the Python API."""
    root = argparse.ArgumentParser(prog="stoneburner")
    root.add_argument("--db", required=True, help="project SQLite ledger")
    commands = root.add_subparsers(dest="command", required=True)
    register = commands.add_parser("register", help="freeze a development plan")
    register.add_argument("path")
    register.add_argument("baseline")
    ingest = commands.add_parser("import", help="record completed comparisons")
    ingest.add_argument("directories", nargs="+", type=Path)
    ingest.add_argument("--token")
    commands.add_parser(
        "show", help="inspect exploration and nominations"
    ).add_argument("study")
    commands.add_parser("history", help="list development attempts").add_argument(
        "study"
    )
    explain = commands.add_parser(
        "explain", help="inspect development verdict evidence"
    )
    explain.add_argument("study")
    explain.add_argument("arm")
    explain.add_argument("--revision", type=int)
    select = explain.add_mutually_exclusive_group(required=True)
    select.add_argument("--coordinate", nargs=2, metavar=("GROUP", "KEY"))
    select.add_argument("--gate")
    ask = commands.add_parser("ask", help="reserve the next proposal")
    ask.add_argument("study")
    ask.add_argument("proposals", type=Path)
    ask.add_argument("--ttl", type=int, default=3600)
    lock = commands.add_parser("lock", help="freeze a confirmation plan")
    for key in ("study", "arm", "primary", "path"):
        lock.add_argument(key)
    commands.add_parser("confirm", help="consume a locked look").add_argument(
        "directory"
    )
    accept = commands.add_parser("accept", help="record project acceptance")
    accept.add_argument("revision", type=int)
    accept.add_argument("arm")
    return root


def main(argv=None):
    """Emit JSON on stdout and progress on stderr."""
    root = parser()
    args = vars(root.parse_args(argv))
    command = args.pop("command")
    try:
        ledger = Ledger(args.pop("db"))
        with closing(ledger.db):
            if command == "import":
                if args["token"] and len(args["directories"]) != 1:
                    raise ValueError("one lease requires one directory")
                result = [
                    ledger.ingest(path, args["token"])
                    for path in tqdm(args["directories"], unit="bundle")
                ]
            else:
                if command == "ask":
                    args["proposals"] = decode(args["proposals"].read_bytes())
                result = getattr(ledger, command)(**args)
            print(json.dumps(result, sort_keys=True))
    except (
        OSError,
        ValueError,
        KeyError,
        TypeError,
        sqlite3.Error,
        ValidationError,
    ) as exc:
        if command == "confirm" and isinstance(exc, ValidationError):
            root.error("invalid sealed comparison or plan")
        root.error(str(exc))


if __name__ == "__main__":
    main()
