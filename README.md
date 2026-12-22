# TinyDiff

**Cut LLM output tokens by 70–90% on any web chat — with a forgiving fuzzy patch applier that survives shifted indentation and drifted line numbers.**

[![Zero Dependencies](https://img.shields.io/badge/dependencies-0-34d399)](#)
[![LLM Tokens](https://img.shields.io/badge/LLM_tokens-0-fbbf24)](#)
[![Python 3.9+](https://img.shields.io/badge/python-3.9%2B-blue)](#)
[![License: MIT](https://img.shields.io/badge/license-MIT-yellow)](LICENSE)
[![Live Demo](https://img.shields.io/badge/demo-live-38bdf8)](https://nirazitv-del.github.io/tinydiff/)

Output tokens are the tightest limit on free-tier LLMs — and **3–5× pricier** than input tokens on paid APIs. Yet web chats love rewriting an entire 400-line file for a 1-line edit.

**TinyDiff** pairs an ultra-compact `SEARCH/REPLACE` prompt contract with a forgiving local patch applier (zero dependencies, zero API keys, works with ChatGPT, Claude, Gemini, DeepSeek, and Ollama).

> **[Try the interactive browser workbench →](https://nirazitv-del.github.io/tinydiff/)**

---

## Real Measured Output

```text
$ python bin/tinydiff.py apply examples/app.py examples/messy-llm-reply.txt --dry-run

[Hunk 1 OK] L33-L37 Matched via indent-shift (similarity 0.96).

--- a/app.py
+++ b/app.py
@@ -33,7 +33,7 @@
     def calculate_discount(self, subtotal_cents: int, coupon_code: str | None) -> int:
         if not coupon_code:
             return 0
-        pct = self._coupons.get(coupon_code.strip().upper(), 0.0)
+        pct = min(self._coupons.get(coupon_code.strip().upper(), 0.0), 50.0)
         return round(subtotal_cents * (pct / 100.0))

     def calculate_tax(self, taxable_cents: int) -> int:

TinyDiff: est. full rewrite ~484 tok vs patch ~164 tok (~320 output tokens saved, 66.1% smaller)
(dry-run: file not modified)
```

*Even on a tiny 56-line file, TinyDiff saved 66.1% of output tokens and repaired shifted indentation automatically. On 300–500 line files, savings typically reach 85–95%. Token counts use `len(text) / 4`.*

---

## Match Cascade (Safe & Forgiving)
1. **Exact line match**
2. **Trailing-whitespace-normalized match**
3. **Common-indent-normalized match** (auto-restores target file indentation!)
4. **Fuzzy sliding-window match** (`SequenceMatcher` ratio ≥ 0.80, configurable)
5. **Ambiguity guard:** refuses to guess when two locations tie — never silently corrupts your file.

Supports both `<<<<<<< SEARCH` / `=======` / `>>>>>>> REPLACE` blocks (even wrapped in prose/fences) and standard unified diffs (`@@ -a,b +c,d @@`) even when line numbers are wrong.

---

## Quick Start

```bash
git clone https://github.com/nirazitv-del/tinydiff.git
cd tinydiff

# 1. Generate a minimal patch prompt for any web chat
python bin/tinydiff.py prompt examples/app.py "Cap coupon discounts at 50%"

# 2. Preview a messy LLM reply safely
python bin/tinydiff.py apply examples/app.py examples/messy-llm-reply.txt --dry-run

# 3. Apply with .bak undo backup (or pipe from stdin)
python bin/tinydiff.py apply examples/app.py examples/messy-llm-reply.txt --backup
```

Or install globally with `pip install .`.

---

## Tests

```bash
python -m unittest discover -s tests -v
```

---

## License

[MIT](LICENSE)
