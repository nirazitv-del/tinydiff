"""CLI for TinyDiff — output-token cutter and forgiving fuzzy patch applier."""

from __future__ import annotations

import argparse
import json
import pathlib
import sys
from typing import List, Optional

from . import __version__
from .patcher import apply_patch
from .prompt import build_patch_prompt


def _cmd_prompt(args: argparse.Namespace) -> int:
    path = pathlib.Path(args.file)
    code = path.read_text(encoding="utf-8", errors="replace")
    task = " ".join(args.task).strip()
    if not task:
        print("Error: provide a task description.", file=sys.stderr)
        return 2
    print(build_patch_prompt(code, task, filename=path.name, include_line_numbers=args.line_numbers))
    return 0


def _cmd_apply(args: argparse.Namespace) -> int:
    target = pathlib.Path(args.file)
    orig = target.read_text(encoding="utf-8", errors="replace")
    if args.patch:
        patch_text = pathlib.Path(args.patch).read_text(encoding="utf-8", errors="replace")
    else:
        patch_text = sys.stdin.read().lstrip("\ufeff")

    res = apply_patch(orig, patch_text, filename=target.name, fuzzy_threshold=args.threshold)
    if args.format == "json":
        print(json.dumps(res.to_dict(), indent=2))
        return 0 if res.ok else 1

    for r in res.reports:
        tag = "OK" if r.status == "applied" else "FAIL"
        loc = f"L{r.line_start}-L{r.line_end} " if r.line_start else ""
        print(f"[Hunk {r.index} {tag}] {loc}{r.message}")

    if res.unified_diff:
        print("\n" + res.unified_diff.rstrip())

    print(
        f"\nTinyDiff: est. full rewrite ~{res.full_file_tokens_est:,} tok vs patch ~{res.patch_tokens_est:,} tok "
        f"(~{res.output_tokens_saved_est:,} output tokens saved, {res.savings_pct:.1f}% smaller)"
    )

    if not res.ok:
        return 1

    if not args.dry_run:
        if args.backup:
            target.with_suffix(target.suffix + ".bak").write_text(orig, encoding="utf-8")
        target.write_text(res.patched_text, encoding="utf-8")
        print(f"Updated {target}" + (" (backup saved)" if args.backup else ""))
    else:
        print("(dry-run: file not modified)")
    return 0


def build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(
        prog="tinydiff",
        description="Cut LLM output tokens 70-90%: generate minimal patch prompts and apply messy diffs safely.",
    )
    p.add_argument("--version", action="version", version=f"tinydiff {__version__}")
    sub = p.add_subparsers(dest="cmd")

    p_prompt = sub.add_parser("prompt", help="Emit an ultra-compact SEARCH/REPLACE prompt for any web LLM.")
    p_prompt.add_argument("file")
    p_prompt.add_argument("task", nargs="+")
    p_prompt.add_argument("-n", "--line-numbers", action="store_true")
    p_prompt.set_defaults(func=_cmd_prompt)

    p_apply = sub.add_parser("apply", help="Apply an LLM SEARCH/REPLACE or unified diff reply safely.")
    p_apply.add_argument("file")
    p_apply.add_argument("patch", nargs="?", help="Patch file path (defaults to stdin).")
    p_apply.add_argument("--dry-run", action="store_true")
    p_apply.add_argument("--backup", action="store_true", help="Write <file>.bak before modifying.")
    p_apply.add_argument("--threshold", type=float, default=0.80, help="Fuzzy match threshold (default 0.80).")
    p_apply.add_argument("--format", choices=["text", "json"], default="text")
    p_apply.set_defaults(func=_cmd_apply)

    p_ver = sub.add_parser("version", help="Print TinyDiff version.")
    p_ver.set_defaults(func=lambda _a: (print(f"tinydiff {__version__}"), 0)[1])
    return p


def main(argv: Optional[List[str]] = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    if not hasattr(args, "func"):
        parser.print_help()
        return 0
    return int(args.func(args))
