"""Forgiving fuzzy patch applier for imperfect LLM outputs (zero external deps).

Supports:
1. `<<<<<<< SEARCH` / `=======` / `>>>>>>> REPLACE` blocks (even wrapped in fences or prose).
2. Standard unified diffs (`@@ -a,b +c,d @@`) even when line numbers drift.

Match cascade (stops at first unambiguous match; rejects ambiguous multi-matches):
  exact -> rstrip-normalized -> common-indent-normalized -> fuzzy sliding window (>=0.80).
"""

from __future__ import annotations

from dataclasses import dataclass, field
import difflib
import re
from typing import Dict, List, Optional, Tuple

_SR_RE = re.compile(
    r"<{5,9}\s*SEARCH[^\n]*\n(.*?)\n={5,9}[^\n]*\n(.*?)\n>{5,9}\s*REPLACE[^\n]*",
    re.DOTALL,
)
_SR_EMPTY_REPLACE_RE = re.compile(
    r"<{5,9}\s*SEARCH[^\n]*\n(.*?)\n={5,9}[^\n]*\n>{5,9}\s*REPLACE[^\n]*",
    re.DOTALL,
)
_HUNK_HEADER_RE = re.compile(r"^@@\s*-(\d+)(?:,(\d+))?\s*\+(\d+)(?:,(\d+))?\s*@@")


@dataclass
class PatchHunk:
    search: str
    replace: str
    kind: str = "search-replace"  # "search-replace" | "unified"


@dataclass
class HunkReport:
    index: int
    status: str  # "applied" | "failed"
    strategy: str  # "exact" | "trailing-ws" | "indent-shift" | "fuzzy" | "none"
    line_start: int = 0
    line_end: int = 0
    similarity: float = 0.0
    message: str = ""


@dataclass
class PatchResult:
    patched_text: str
    unified_diff: str
    reports: List[HunkReport] = field(default_factory=list)
    full_file_tokens_est: int = 0
    patch_tokens_est: int = 0
    output_tokens_saved_est: int = 0
    savings_pct: float = 0.0

    @property
    def ok(self) -> bool:
        return bool(self.reports) and all(r.status == "applied" for r in self.reports)

    def to_dict(self) -> Dict[str, object]:
        return {
            "tool": "tinydiff",
            "ok": self.ok,
            "full_file_tokens_est": self.full_file_tokens_est,
            "patch_tokens_est": self.patch_tokens_est,
            "output_tokens_saved_est": self.output_tokens_saved_est,
            "savings_pct": round(self.savings_pct, 1),
            "hunks": [
                {
                    "index": r.index,
                    "status": r.status,
                    "strategy": r.strategy,
                    "line_start": r.line_start,
                    "line_end": r.line_end,
                    "similarity": round(r.similarity, 3),
                    "message": r.message,
                }
                for r in self.reports
            ],
            "unified_diff": self.unified_diff,
        }


def _est_tokens(text: str) -> int:
    return max(1, round(len(text) / 4)) if text else 0


def parse_patch_hunks(patch_text: str) -> List[PatchHunk]:
    """Extract SEARCH/REPLACE blocks or unified diff hunks from raw LLM reply text."""
    text = patch_text.lstrip("\ufeff").replace("\r\n", "\n").replace("\r", "\n")
    hunks: List[PatchHunk] = []

    # 1. SEARCH / REPLACE blocks (allow empty REPLACE too)
    spans: List[Tuple[int, int, PatchHunk]] = []
    for m in _SR_RE.finditer(text):
        spans.append((m.start(), m.end(), PatchHunk(search=m.group(1), replace=m.group(2), kind="search-replace")))
    used = [(s, e) for s, e, _ in spans]
    for m in _SR_EMPTY_REPLACE_RE.finditer(text):
        if any(not (m.end() <= s or m.start() >= e) for s, e in used):
            continue
        spans.append((m.start(), m.end(), PatchHunk(search=m.group(1), replace="", kind="search-replace")))
    if spans:
        spans.sort(key=lambda item: item[0])
        return [h for _, _, h in spans]

    # 2. Unified diff hunks
    lines = text.splitlines()
    i = 0
    while i < len(lines):
        if _HUNK_HEADER_RE.match(lines[i]):
            i += 1
            search_lines: List[str] = []
            replace_lines: List[str] = []
            while i < len(lines):
                ln = lines[i]
                if ln.startswith(("@@", "diff --git", "```")):
                    break
                if ln.startswith("---") or ln.startswith("+++"):
                    break
                if ln.startswith("-"):
                    search_lines.append(ln[1:])
                elif ln.startswith("+"):
                    replace_lines.append(ln[1:])
                elif ln.startswith(" "):
                    search_lines.append(ln[1:])
                    replace_lines.append(ln[1:])
                elif ln == "":
                    search_lines.append("")
                    replace_lines.append("")
                else:
                    break
                i += 1
            if search_lines:
                hunks.append(
                    PatchHunk(
                        search="\n".join(search_lines),
                        replace="\n".join(replace_lines),
                        kind="unified",
                    )
                )
            continue
        i += 1
    return hunks


def _common_indent(lines: List[str]) -> int:
    indents = [len(l) - len(l.lstrip(" \t")) for l in lines if l.strip()]
    return min(indents) if indents else 0


def _reindent_lines(lines: List[str], target_indent: int, source_indent: int) -> List[str]:
    delta = target_indent - source_indent
    out: List[str] = []
    for ln in lines:
        if not ln.strip():
            out.append("")
            continue
        if delta >= 0:
            out.append((" " * delta) + ln)
        else:
            strip_n = min(-delta, len(ln) - len(ln.lstrip(" ")))
            out.append(ln[strip_n:])
    return out


def _find_match(
    doc_lines: List[str],
    search_lines: List[str],
    fuzzy_threshold: float = 0.80,
) -> Tuple[Optional[int], int, str, float, str]:
    """Locate `search_lines` inside `doc_lines`.

    Returns (start_idx | None, span_len, strategy, similarity, error_message).
    """
    m = len(search_lines)
    n = len(doc_lines)
    if m == 0 or m > n + 2:
        return None, 0, "none", 0.0, "Search block is empty or larger than file."

    # 1. Exact line match
    if m <= n:
        hits = [i for i in range(n - m + 1) if doc_lines[i : i + m] == search_lines]
        if len(hits) == 1:
            return hits[0], m, "exact", 1.0, ""
        if len(hits) > 1:
            return None, 0, "none", 1.0, f"Ambiguous exact match ({len(hits)} occurrences). Add more context lines."

    # 2. Trailing-whitespace-normalized match
    s_rstrip = [l.rstrip() for l in search_lines]
    d_rstrip = [l.rstrip() for l in doc_lines]
    if m <= n:
        hits = [i for i in range(n - m + 1) if d_rstrip[i : i + m] == s_rstrip]
        if len(hits) == 1:
            return hits[0], m, "trailing-ws", 0.99, ""
        if len(hits) > 1:
            return None, 0, "none", 0.99, f"Ambiguous whitespace-normalized match ({len(hits)} occurrences)."

    # 3. Common-indent-normalized match (handles LLM shifting spaces/indentation!)
    s_strip = [l.strip() for l in search_lines]
    d_strip = [l.strip() for l in doc_lines]
    if m <= n:
        hits = [i for i in range(n - m + 1) if d_strip[i : i + m] == s_strip]
        if len(hits) == 1:
            return hits[0], m, "indent-shift", 0.96, ""
        if len(hits) > 1:
            return None, 0, "none", 0.96, f"Ambiguous indent-normalized match ({len(hits)} occurrences)."

    # 4. Fuzzy sliding-window match (handles minor typo or blank-line drift)
    search_norm = "\n".join(s_strip)
    best_score = 0.0
    second_score = 0.0
    best_pos = -1
    best_len = m
    for win_len in sorted({max(1, m - 1), m, min(n, m + 1)}):
        if win_len > n:
            continue
        for i in range(n - win_len + 1):
            cand_norm = "\n".join(d_strip[i : i + win_len])
            score = difflib.SequenceMatcher(None, search_norm, cand_norm).ratio()
            if score > best_score:
                second_score = best_score
                best_score = score
                best_pos = i
                best_len = win_len
            elif score > second_score and abs(i - best_pos) > 1:
                second_score = score

    if best_pos >= 0 and best_score >= fuzzy_threshold:
        if second_score >= fuzzy_threshold and (best_score - second_score) < 0.05:
            return (
                None,
                0,
                "none",
                best_score,
                f"Ambiguous fuzzy match (top scores {best_score:.2f} vs {second_score:.2f}). Add more context.",
            )
        return best_pos, best_len, "fuzzy", best_score, ""

    return None, 0, "none", best_score, f"No confident match found (best similarity {best_score:.2f} < {fuzzy_threshold:.2f})."


def apply_patch(
    original_text: str,
    patch_text: str,
    filename: str = "file",
    fuzzy_threshold: float = 0.80,
) -> PatchResult:
    """Apply forgiving SEARCH/REPLACE or unified-diff hunks to `original_text`."""
    use_crlf = "\r\n" in original_text
    norm_orig = original_text.replace("\r\n", "\n").replace("\r", "\n")
    had_trailing_nl = norm_orig.endswith("\n")
    doc_lines = norm_orig.split("\n")
    if had_trailing_nl:
        doc_lines = doc_lines[:-1]

    hunks = parse_patch_hunks(patch_text)
    reports: List[HunkReport] = []

    if not hunks:
        reports.append(
            HunkReport(
                index=1,
                status="failed",
                strategy="none",
                message="No SEARCH/REPLACE blocks or unified diff hunks found in patch text.",
            )
        )
        return PatchResult(
            patched_text=original_text,
            unified_diff="",
            reports=reports,
            full_file_tokens_est=_est_tokens(original_text),
            patch_tokens_est=_est_tokens(patch_text),
        )

    for idx, hunk in enumerate(hunks, 1):
        s_lines = hunk.search.split("\n")
        r_lines = hunk.replace.split("\n") if hunk.replace != "" else []
        start, span_len, strat, sim, err = _find_match(doc_lines, s_lines, fuzzy_threshold=fuzzy_threshold)
        if start is None:
            reports.append(
                HunkReport(index=idx, status="failed", strategy="none", similarity=sim, message=err)
            )
            continue

        # Preserve host file indentation when matched via indent-shift or fuzzy
        if strat in ("indent-shift", "fuzzy") and r_lines:
            src_ind = _common_indent(s_lines)
            tgt_ind = _common_indent(doc_lines[start : start + span_len])
            if tgt_ind != src_ind:
                r_lines = _reindent_lines(r_lines, target_indent=tgt_ind, source_indent=src_ind)

        doc_lines[start : start + span_len] = r_lines
        reports.append(
            HunkReport(
                index=idx,
                status="applied",
                strategy=strat,
                line_start=start + 1,
                line_end=start + max(1, span_len),
                similarity=sim,
                message=f"Matched via {strat} (similarity {sim:.2f}).",
            )
        )

    patched_norm = "\n".join(doc_lines) + ("\n" if had_trailing_nl else "")
    udiff = "".join(
        difflib.unified_diff(
            norm_orig.splitlines(keepends=True),
            patched_norm.splitlines(keepends=True),
            fromfile=f"a/{filename}",
            tofile=f"b/{filename}",
        )
    )
    final_text = patched_norm.replace("\n", "\r\n") if use_crlf else patched_norm

    full_tok = _est_tokens(original_text)
    patch_tok = _est_tokens(patch_text)
    saved = max(0, full_tok - patch_tok)
    pct = (saved / full_tok * 100.0) if full_tok else 0.0

    return PatchResult(
        patched_text=final_text,
        unified_diff=udiff,
        reports=reports,
        full_file_tokens_est=full_tok,
        patch_tokens_est=patch_tok,
        output_tokens_saved_est=saved,
        savings_pct=pct,
    )
