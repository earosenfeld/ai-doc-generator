"""YAML configuration loader for aidoc."""

from __future__ import annotations

import os
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

import yaml
from dotenv import load_dotenv

CONFIG_FILENAME = "aidoc.yaml"

DEFAULT_OUTPUT_DIR = "docs-output"

DEFAULT_IGNORE_PATTERNS: list[str] = [
    "node_modules",
    ".git",
    "__pycache__",
    ".venv",
    "venv",
    "env",
    "dist",
    "build",
    ".eggs",
    "*.egg-info",
    ".tox",
    ".mypy_cache",
    ".pytest_cache",
    "target",         # Rust / Java
    "vendor",         # Go
    ".next",          # Next.js
    ".nuxt",          # Nuxt.js
    "coverage",
    ".cache",
]

DOC_TYPES: list[str] = [
    "index",
    "function-reference",
    "architecture",
]

MODEL_ALIASES: dict[str, str] = {
    "sonnet": "claude-sonnet-4-20250514",
    "opus": "claude-opus-4-20250514",
    "haiku": "claude-haiku-4-20250414",
}


@dataclass
class AidocConfig:
    """Resolved configuration for a single run."""

    output_dir: str = DEFAULT_OUTPUT_DIR
    ignore_patterns: list[str] = field(default_factory=lambda: list(DEFAULT_IGNORE_PATTERNS))
    doc_types: list[str] = field(default_factory=lambda: list(DOC_TYPES))
    model: str = "sonnet"
    max_tokens: int = 8192
    api_delay: float = 2.0
    architecture_threshold: float = 3.0
    max_file_lines: int = 300
    max_files: int = 0  # 0 = unlimited
    exclude: list[str] = field(default_factory=list)

    # Resolved at runtime
    api_key: str = ""

    @property
    def resolved_model(self) -> str:
        """Return the full Claude model identifier."""
        return MODEL_ALIASES.get(self.model, self.model)

    def resolve_api_key(self) -> None:
        """Load API key from environment or .env file."""
        load_dotenv()
        self.api_key = os.environ.get("ANTHROPIC_API_KEY", "")


def load_config(project_path: Path, overrides: dict[str, Any] | None = None) -> AidocConfig:
    """
    Load configuration from aidoc.yaml in the project root, with CLI overrides.

    Args:
        project_path: Root directory of the project being documented.
        overrides: Dict of CLI-provided overrides (non-None values win).

    Returns:
        Fully-resolved AidocConfig.
    """
    overrides = overrides or {}
    cfg = AidocConfig()

    config_file = project_path / CONFIG_FILENAME
    if config_file.exists():
        with open(config_file) as f:
            data: dict[str, Any] = yaml.safe_load(f) or {}

        if "output_dir" in data:
            cfg.output_dir = data["output_dir"]
        if "ignore" in data and isinstance(data["ignore"], list):
            cfg.ignore_patterns = list(DEFAULT_IGNORE_PATTERNS) + data["ignore"]
        if "doc_types" in data and isinstance(data["doc_types"], list):
            cfg.doc_types = data["doc_types"]
        if "model" in data:
            cfg.model = data["model"]
        if "max_tokens" in data:
            cfg.max_tokens = int(data["max_tokens"])
        if "api_delay" in data:
            cfg.api_delay = float(data["api_delay"])
        if "architecture_threshold" in data:
            cfg.architecture_threshold = float(data["architecture_threshold"])
        if "max_file_lines" in data:
            cfg.max_file_lines = int(data["max_file_lines"])

    # CLI overrides
    if overrides.get("model"):
        cfg.model = overrides["model"]
    if overrides.get("max_files"):
        cfg.max_files = overrides["max_files"]
    if overrides.get("exclude"):
        cfg.exclude = overrides["exclude"]
    if overrides.get("output_dir"):
        cfg.output_dir = overrides["output_dir"]

    cfg.resolve_api_key()
    return cfg


def generate_default_config() -> str:
    """Return a default aidoc.yaml as a string."""
    return """\
# aidoc configuration
# https://github.com/earosenfeld/ai-doc-generator

# Directory where generated docs are written (relative to project root)
output_dir: docs-output

# Additional paths/patterns to ignore (on top of built-in defaults)
ignore:
  # - my-custom-dir
  # - "*.generated.ts"

# Which doc types to generate: index, function-reference, architecture
doc_types:
  - index
  - function-reference
  - architecture

# Claude model alias: sonnet | opus | haiku  (or a full model ID)
model: sonnet

# Max tokens per API response
max_tokens: 8192

# Seconds between API calls (rate limiting)
api_delay: 2.0

# Minimum complexity score to generate architecture.md
architecture_threshold: 3.0

# Max lines to read per source file when building prompts
max_file_lines: 300
"""
