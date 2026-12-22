"""Generate ultra-compact patch prompts so any LLM skips rewriting whole files."""

from __future__ import annotations

import pathlib
from typing import Optional


def build_patch_prompt(
    code: str,
    task: str,
    filename: Optional[str] = None,
    include_line_numbers: bool = False,
) -> str:
    """Wrap code + task with a minimal SEARCH/REPLACE output contract."""
    label = filename or "target_file"
    body = code.replace("\r\n", "\n")
    if include_line_numbers:
        lines = body.splitlines()
        width = len(str(max(1, len(lines))))
        body = "\n".join(f"{i:>{width}}| {ln}" for i, ln in enumerate(lines, 1))

    ext = pathlib.Path(label).suffix.lstrip(".")
    return (
        f"Edit `{label}` for this task:\n"
        f"{task.strip()}\n\n"
        "OUTPUT CONTRACT (strict — saves output tokens):\n"
        "- Do NOT rewrite the full file.\n"
        "- Reply ONLY with minimal SEARCH/REPLACE blocks matching existing lines:\n"
        "<<<<<<< SEARCH\n"
        "<exact unchanged lines>\n"
        "=======\n"
        "<replacement lines>\n"
        ">>>>>>> REPLACE\n"
        "- Include 1-2 unchanged context lines per block. No prose or apologies.\n\n"
        f"File `{label}`:\n"
        f"```{ext}\n"
        f"{body.rstrip()}\n"
        "```\n"
    )
