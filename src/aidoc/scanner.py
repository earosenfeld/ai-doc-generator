"""Language-agnostic project scanner."""

from __future__ import annotations

import os
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

import pathspec

from aidoc.config import AidocConfig, DEFAULT_IGNORE_PATTERNS
from aidoc.languages import (
    ALL_ANALYZERS,
    EXTENSION_MAP,
    FILENAME_ANALYZERS,
    LanguageInfo,
    detect_project_type,
)


# ---------------------------------------------------------------------------
# Binary-file heuristic
# ---------------------------------------------------------------------------

BINARY_EXTENSIONS: set[str] = {
    ".png", ".jpg", ".jpeg", ".gif", ".bmp", ".ico", ".svg", ".webp",
    ".pdf", ".doc", ".docx", ".xls", ".xlsx", ".ppt", ".pptx",
    ".zip", ".tar", ".gz", ".bz2", ".xz", ".7z", ".rar",
    ".exe", ".dll", ".so", ".dylib", ".o", ".a", ".lib",
    ".wasm", ".pyc", ".pyo", ".class",
    ".ttf", ".otf", ".woff", ".woff2", ".eot",
    ".mp3", ".mp4", ".wav", ".avi", ".mov", ".mkv",
    ".sqlite", ".db", ".sqlite3",
    ".lock",  # lock files can be huge
}

MAX_SOURCE_SIZE = 2 * 1024 * 1024  # 2 MB — skip files larger than this


def _is_binary(path: Path) -> bool:
    """Quick check: skip known binary extensions or overly large files."""
    if path.suffix.lower() in BINARY_EXTENSIONS:
        return True
    try:
        size = path.stat().st_size
        if size > MAX_SOURCE_SIZE:
            return True
        if size == 0:
            return False
        # Read a small chunk and look for null bytes
        with open(path, "rb") as f:
            chunk = f.read(8192)
        if b"\x00" in chunk:
            return True
    except OSError:
        return True
    return False


# ---------------------------------------------------------------------------
# Gitignore loading
# ---------------------------------------------------------------------------

def _load_gitignore(root: Path) -> pathspec.PathSpec | None:
    """Load .gitignore as a pathspec matcher, or None if absent."""
    gitignore = root / ".gitignore"
    if not gitignore.exists():
        return None
    try:
        text = gitignore.read_text(errors="ignore")
        return pathspec.PathSpec.from_lines("gitwildmatch", text.splitlines())
    except Exception:
        return None


# ---------------------------------------------------------------------------
# Scan result
# ---------------------------------------------------------------------------

@dataclass
class ScanResult:
    """Complete scan result for a project."""

    root: Path
    project_types: list[str] = field(default_factory=list)
    languages: dict[str, LanguageInfo] = field(default_factory=dict)
    total_files: int = 0
    total_lines: int = 0
    skipped_files: int = 0
    config_files: list[Path] = field(default_factory=list)
    has_threading: bool = False
    complexity: float = 0.0

    @property
    def primary_language(self) -> str | None:
        if not self.languages:
            return None
        return max(self.languages.values(), key=lambda li: li.file_count).name

    def to_package_info(self, module_name: str | None = None) -> dict[str, Any]:
        """
        Produce a dict compatible with the prompt builder interface.

        This bridges the scanner output to the prompt templates.
        """
        name = module_name or self.root.name
        all_files: list[Path] = []
        entry_points: list[Path] = []
        frameworks: list[str] = []

        py_files: list[Path] = []
        ts_files: list[Path] = []
        js_files: list[Path] = []
        cpp_files: list[Path] = []
        header_files: list[Path] = []
        go_files: list[Path] = []
        rust_files: list[Path] = []
        java_files: list[Path] = []
        vue_files: list[Path] = []
        shell_files: list[Path] = []
        other_files: list[Path] = []

        for lang in self.languages.values():
            all_files.extend(lang.files)
            entry_points.extend(lang.entry_points)
            if lang.framework:
                frameworks.append(lang.framework)
            for f in lang.files:
                ext = f.suffix.lower()
                if ext == ".py":
                    py_files.append(f)
                elif ext in (".ts", ".tsx"):
                    ts_files.append(f)
                elif ext in (".js", ".jsx", ".mjs", ".cjs"):
                    js_files.append(f)
                elif ext in (".cpp", ".cc", ".cxx", ".c"):
                    cpp_files.append(f)
                elif ext in (".h", ".hpp", ".hxx"):
                    header_files.append(f)
                elif ext == ".go":
                    go_files.append(f)
                elif ext == ".rs":
                    rust_files.append(f)
                elif ext == ".java":
                    java_files.append(f)
                elif ext == ".vue":
                    vue_files.append(f)
                elif ext in (".sh", ".bash", ".zsh"):
                    shell_files.append(f)
                else:
                    other_files.append(f)

        return {
            "name": name,
            "path": str(self.root),
            "project_types": self.project_types,
            "frameworks": frameworks,
            "languages": {lang_name: lang.file_count for lang_name, lang in self.languages.items()},
            "primary_language": self.primary_language,
            "total_files": self.total_files,
            "lines_of_code": self.total_lines,
            "complexity": self.complexity,
            "has_threading": self.has_threading,
            "entry_points": entry_points,
            "config_files": self.config_files,
            # Per-language file lists for prompt building
            "python_files": py_files,
            "typescript_files": ts_files,
            "javascript_files": js_files,
            "cpp_files": cpp_files,
            "header_files": header_files,
            "go_files": go_files,
            "rust_files": rust_files,
            "java_files": java_files,
            "vue_files": vue_files,
            "shell_files": shell_files,
            "other_files": other_files,
            "all_files": all_files,
            # Convenience booleans
            "has_python": len(py_files) > 0,
            "has_typescript": len(ts_files) > 0,
            "has_javascript": len(js_files) > 0,
            "has_cpp": len(cpp_files) > 0 or len(header_files) > 0,
            "has_go": len(go_files) > 0,
            "has_rust": len(rust_files) > 0,
            "has_java": len(java_files) > 0,
            "has_vue": len(vue_files) > 0,
            "has_shell": len(shell_files) > 0,
        }


# ---------------------------------------------------------------------------
# Main scanner
# ---------------------------------------------------------------------------

THREADING_KEYWORDS = [
    "pthread", "thread", "mutex", "lock", "asyncio",
    "goroutine", "tokio", "rayon", "multiprocessing",
    "concurrent.futures", "threading.Thread", "async def",
    "sync.WaitGroup", "sync.Mutex", "Arc<Mutex",
]


def scan_project(root: Path, config: AidocConfig | None = None) -> ScanResult:
    """
    Scan a project directory and return structured metadata.

    Respects .gitignore, skips binary files, handles symlinks gracefully.
    Raises FileNotFoundError if root does not exist or is not a directory.
    """
    root = root.resolve()
    if not root.exists():
        raise FileNotFoundError(f"Path does not exist: {root}")
    if not root.is_dir():
        raise FileNotFoundError(f"Not a directory: {root}")

    config = config or AidocConfig()

    # Build combined ignore spec
    ignore_lines: list[str] = list(config.ignore_patterns)
    if config.exclude:
        ignore_lines.extend(config.exclude)

    gitignore_spec = _load_gitignore(root)
    builtin_spec = pathspec.PathSpec.from_lines("gitwildmatch", ignore_lines)

    result = ScanResult(root=root)
    result.project_types = detect_project_type(root)

    # Collect known config files
    config_names = {
        "package.json", "setup.py", "pyproject.toml", "setup.cfg",
        "CMakeLists.txt", "go.mod", "Cargo.toml", "pom.xml",
        "build.gradle", "build.gradle.kts", "tsconfig.json",
        "Makefile", "Dockerfile", "docker-compose.yml", "docker-compose.yaml",
        "compose.yml", "compose.yaml", ".eslintrc.json", ".prettierrc",
        "jest.config.js", "vite.config.ts", "webpack.config.js",
    }

    # File collection buckets per analyzer name
    lang_files: dict[str, list[Path]] = {}

    files_scanned = 0
    files_skipped = 0

    for dirpath_str, dirnames, filenames in os.walk(root, followlinks=False):
        dirpath = Path(dirpath_str)
        rel_dir = dirpath.relative_to(root)

        # Prune ignored directories in-place
        dirnames[:] = [
            d for d in dirnames
            if not d.startswith(".")
            and not builtin_spec.match_file(str(rel_dir / d) + "/")
            and (gitignore_spec is None or not gitignore_spec.match_file(str(rel_dir / d) + "/"))
        ]

        for fname in filenames:
            filepath = dirpath / fname
            rel_path = filepath.relative_to(root)
            rel_str = str(rel_path)

            # Gitignore check
            if gitignore_spec and gitignore_spec.match_file(rel_str):
                files_skipped += 1
                continue

            # Built-in ignore check
            if builtin_spec.match_file(rel_str):
                files_skipped += 1
                continue

            # Resolve symlinks safely
            if filepath.is_symlink():
                try:
                    real = filepath.resolve(strict=True)
                    if not real.exists():
                        files_skipped += 1
                        continue
                except (OSError, RuntimeError):
                    files_skipped += 1
                    continue

            # Skip binaries
            if _is_binary(filepath):
                files_skipped += 1
                continue

            # Max files cap
            if config.max_files > 0 and files_scanned >= config.max_files:
                files_skipped += 1
                continue

            files_scanned += 1

            # Detect config files
            if fname in config_names:
                result.config_files.append(filepath)

            # Match to language analyzer
            ext = filepath.suffix.lower()
            analyzer = EXTENSION_MAP.get(ext)
            if analyzer is None:
                analyzer = FILENAME_ANALYZERS.get(fname)
            if analyzer is not None:
                lang_files.setdefault(analyzer.name, []).append(filepath)

    # Build LanguageInfo objects
    for analyzer in ALL_ANALYZERS:
        files = lang_files.get(analyzer.name, [])
        if not files:
            continue
        info = LanguageInfo(
            name=analyzer.name,
            extensions=analyzer.extensions,
            files=files,
            entry_points=analyzer.detect_entry_points(files, root),
            framework=analyzer.detect_framework(files, root),
        )
        result.languages[analyzer.name] = info

    result.total_files = files_scanned
    result.skipped_files = files_skipped

    # Count lines of code
    total_lines = 0
    for lang in result.languages.values():
        for f in lang.files:
            try:
                size = f.stat().st_size
                if size > MAX_SOURCE_SIZE:
                    # Estimate for very large files rather than reading
                    total_lines += size // 40  # rough ~40 bytes per line
                else:
                    with open(f, "r", errors="ignore") as fh:
                        total_lines += sum(1 for _ in fh)
            except OSError:
                pass
    result.total_lines = total_lines

    # Threading heuristic
    for lang in result.languages.values():
        for f in lang.files[:10]:
            try:
                text = f.read_text(errors="ignore")[:8192].lower()
                if any(kw in text for kw in THREADING_KEYWORDS):
                    result.has_threading = True
                    break
            except OSError:
                pass
        if result.has_threading:
            break

    # Complexity score
    result.complexity = _calculate_complexity(result)

    return result


def _calculate_complexity(result: ScanResult) -> float:
    """
    Compute a complexity score for the project.

    Scoring heuristic:
    - 0.3 per source file
    - 0.0001 per line of code
    - 2.0 if threading detected
    - 1.0 per detected language beyond the first
    - 0.5 per detected framework
    """
    score = 0.0
    score += result.total_files * 0.3
    score += result.total_lines * 0.0001
    if result.has_threading:
        score += 2.0
    num_languages = len(result.languages)
    if num_languages > 1:
        score += (num_languages - 1) * 1.0
    frameworks = [lang.framework for lang in result.languages.values() if lang.framework]
    score += len(frameworks) * 0.5
    return round(score, 2)
