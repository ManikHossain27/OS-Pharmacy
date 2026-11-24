"""Open the Playwright trace of a failed test in the trace viewer.

Traces are written by conftest.py to reports/traces/<test node id>.zip for a failed or errored test (TRACE=failed, the default) or for every
test (TRACE=all).

Usage:
    python tools/show_trace.py              # list the traces, newest first
    python tools/show_trace.py <text>       # open the newest trace whose file name contains <text> (case-insensitive)
    python tools/show_trace.py --last       # open the newest trace
    python tools/show_trace.py --list <text>  # only list the matches
"""
from __future__ import annotations

import subprocess
import sys
import time
from pathlib import Path

TRACES = Path(__file__).resolve().parent.parent / "reports" / "traces"


def _traces(text: str = "") -> list[Path]:
    files = sorted(TRACES.glob("*.zip"), key=lambda p: p.stat().st_mtime, reverse=True) if TRACES.is_dir() else []
    return [f for f in files if text.lower() in f.name.lower()]


def _show(files: list[Path]) -> None:
    for i, f in enumerate(files, 1):
        age = int((time.time() - f.stat().st_mtime) / 60)
        print(f"{i:>3}  {age:>5} min ago  {f.stat().st_size // 1024:>6} KB  {f.name}")


def main(argv: list[str]) -> int:
    only_list = "--list" in argv
    args = [a for a in argv if a != "--list"]
    if args == ["--last"]:
        text = ""
    elif args:
        text = " ".join(args)
    else:
        files = _traces()
        if not files:
            print(f"No traces in {TRACES}. A trace is kept for a failed test that uses the main 'context' fixture (TRACE=failed).")
            return 1
        _show(files)
        return 0
    files = _traces(text)
    if not files:
        print(f"No trace matches {text!r} in {TRACES}.")
        return 1
    if only_list or (len(files) > 1 and args != ["--last"]):
        _show(files)
        if only_list:
            return 0
        print(f"\n{len(files)} match; opening the newest ({files[0].name}). Narrow the text to pick another.")
    print(f"Opening {files[0]}")
    return subprocess.call([sys.executable, "-m", "playwright", "show-trace", str(files[0])])


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
