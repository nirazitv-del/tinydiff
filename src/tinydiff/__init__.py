"""TinyDiff — output-token cutter and forgiving fuzzy patch applier for any LLM."""

from .patcher import PatchResult, apply_patch
from .prompt import build_patch_prompt

__version__ = "0.1.0"
__all__ = ["__version__", "PatchResult", "apply_patch", "build_patch_prompt"]
