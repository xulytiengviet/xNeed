"""Plan tool calls from one JSON object supplied on stdin or as a file."""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

from . import __version__, guard, plan, threshold

from .protocol import MAX_BYTES, handle, profile, read_json


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="xneed", description=__doc__)
    parser.add_argument("--version", action="version", version=__version__)
    parser.add_argument("mode", choices=("plan", "guard", "demo", "profile", "next"))
    parser.add_argument("file", nargs="?", default="-", help="profile name, JSON file or - for stdin")
    args = parser.parse_args(argv)
    try:
        if args.mode == "profile":
            result = {"request": profile(args.file, scope="demo", request_id="job-1",
                                         input_ref="item-1"), "history": []}
        elif args.mode == "demo":
            if args.file != "-":
                parser.error("demo takes no input")
            result = plan(threshold(3, 2), [1, 2, 3], [50, 90, 10], 6)
        else:
            if args.file == "-":
                data = sys.stdin.buffer.read(MAX_BYTES + 1)
            else:
                with Path(args.file).open("rb") as stream:
                    data = stream.read(MAX_BYTES + 1)
            request = read_json(data)
            if args.mode == "next":
                result = handle(request)
            else:
                result = (plan if args.mode == "plan" else guard)(**request)
        print(json.dumps(result, indent=2, allow_nan=False))
    except (ValueError, TypeError, OSError, RecursionError, OverflowError) as exc:
        print(f"xneed: {exc}", file=sys.stderr)
        return 2
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
