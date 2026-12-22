"""Unit tests for TinyDiff prompt generator and forgiving fuzzy patch applier."""

from __future__ import annotations

import pathlib
import sys
import unittest

ROOT = pathlib.Path(__file__).resolve().parent.parent
SRC = ROOT / "src"
if str(SRC) not in sys.path:
    sys.path.insert(0, str(SRC))

from tinydiff.patcher import apply_patch, parse_patch_hunks  # noqa: E402
from tinydiff.prompt import build_patch_prompt  # noqa: E402


class TestTinyDiff(unittest.TestCase):
    def test_prompt_contract(self) -> None:
        p = build_patch_prompt("def f():\n    return 1\n", "Return 2", filename="a.py", include_line_numbers=True)
        self.assertIn("<<<<<<< SEARCH", p)
        self.assertIn("1| def f():", p)
        self.assertIn("Return 2", p)

    def test_exact_search_replace(self) -> None:
        orig = "def add(a, b):\n    return a + b\n"
        patch = "<<<<<<< SEARCH\n    return a + b\n=======\n    return a + b + 1\n>>>>>>> REPLACE"
        res = apply_patch(orig, patch, filename="math.py")
        self.assertTrue(res.ok)
        self.assertEqual(res.reports[0].strategy, "exact")
        self.assertEqual(res.patched_text, "def add(a, b):\n    return a + b + 1\n")

    def test_indent_shifted_llm_reply_preserves_file_indent(self) -> None:
        orig = (ROOT / "examples" / "app.py").read_text(encoding="utf-8")
        patch = (ROOT / "examples" / "messy-llm-reply.txt").read_text(encoding="utf-8")
        res = apply_patch(orig, patch, filename="app.py")
        self.assertTrue(res.ok)
        self.assertEqual(res.reports[0].strategy, "indent-shift")
        self.assertIn("    def calculate_discount(", res.patched_text)
        self.assertIn("        pct = min(", res.patched_text)
        self.assertGreater(res.savings_pct, 50.0)

    def test_fuzzy_match_handles_minor_drift(self) -> None:
        orig = "class Service:\n    def greet(self, name):\n        msg = f'Hello, {name}!'\n        return msg\n"
        patch = "<<<<<<< SEARCH\n    def greet(self, name):\n        msg = f'Helo, {name}'\n        return msg\n=======\n    def greet(self, name):\n        msg = f'Hi, {name}!'\n        return msg\n>>>>>>> REPLACE"
        res = apply_patch(orig, patch)
        self.assertTrue(res.ok)
        self.assertEqual(res.reports[0].strategy, "fuzzy")
        self.assertIn("Hi, {name}!", res.patched_text)

    def test_unified_diff_with_wrong_line_numbers(self) -> None:
        orig = "line1\nline2\nline3\nline4\nline5\n"
        udiff = "@@ -99,3 +99,3 @@\n line2\n-line3\n+LINE_THREE\n line4\n"
        hunks = parse_patch_hunks(udiff)
        self.assertEqual(len(hunks), 1)
        res = apply_patch(orig, udiff)
        self.assertTrue(res.ok)
        self.assertIn("LINE_THREE", res.patched_text)

    def test_ambiguous_match_refuses_corrupt_edit(self) -> None:
        orig = "return 0\nfoo()\nreturn 0\n"
        patch = "<<<<<<< SEARCH\nreturn 0\n=======\nreturn 1\n>>>>>>> REPLACE"
        res = apply_patch(orig, patch)
        self.assertFalse(res.ok)
        self.assertIn("Ambiguous", res.reports[0].message)


if __name__ == "__main__":
    unittest.main()
