"""Language-specific analyzers for source code detection and metadata extraction."""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from pathlib import Path
from typing import Protocol


# ---------------------------------------------------------------------------
# Data model
# ---------------------------------------------------------------------------

@dataclass
class LanguageInfo:
    """Metadata about a detected language in the project."""

    name: str
    extensions: list[str]
    files: list[Path] = field(default_factory=list)
    entry_points: list[Path] = field(default_factory=list)
    config_files: list[Path] = field(default_factory=list)
    framework: str = ""

    @property
    def file_count(self) -> int:
        return len(self.files)


# ---------------------------------------------------------------------------
# Analyzer protocol
# ---------------------------------------------------------------------------

class LanguageAnalyzer(Protocol):
    """Interface every language analyzer satisfies."""

    name: str
    extensions: list[str]

    def detect_entry_points(self, files: list[Path], root: Path) -> list[Path]: ...
    def detect_framework(self, files: list[Path], root: Path) -> str: ...


# ---------------------------------------------------------------------------
# Concrete analyzers
# ---------------------------------------------------------------------------

class PythonAnalyzer:
    name = "Python"
    extensions = [".py"]

    def detect_entry_points(self, files: list[Path], root: Path) -> list[Path]:
        entries: list[Path] = []
        for f in files:
            fname = f.name
            if fname in ("main.py", "app.py", "cli.py", "__main__.py", "manage.py", "wsgi.py", "asgi.py"):
                entries.append(f)
                continue
            try:
                text = f.read_text(errors="ignore")[:4096]
                if re.search(r'if\s+__name__\s*==\s*["\']__main__["\']', text):
                    entries.append(f)
            except OSError:
                pass
        return entries

    def detect_framework(self, files: list[Path], root: Path) -> str:
        if (root / "pyproject.toml").exists():
            try:
                text = (root / "pyproject.toml").read_text(errors="ignore").lower()
                if "fastapi" in text:
                    return "FastAPI"
                if "django" in text:
                    return "Django"
                if "flask" in text:
                    return "Flask"
                if "streamlit" in text:
                    return "Streamlit"
            except OSError:
                pass
        if (root / "requirements.txt").exists():
            try:
                text = (root / "requirements.txt").read_text(errors="ignore").lower()
                if "fastapi" in text:
                    return "FastAPI"
                if "django" in text:
                    return "Django"
                if "flask" in text:
                    return "Flask"
            except OSError:
                pass
        names = {f.name for f in files}
        if "manage.py" in names:
            return "Django"
        return ""


class TypeScriptAnalyzer:
    name = "TypeScript"
    extensions = [".ts", ".tsx"]

    def detect_entry_points(self, files: list[Path], root: Path) -> list[Path]:
        entries: list[Path] = []
        priority = ("index.ts", "index.tsx", "main.ts", "app.ts", "app.tsx", "server.ts")
        for f in files:
            if f.name in priority:
                entries.append(f)
        return entries

    def detect_framework(self, files: list[Path], root: Path) -> str:
        pkg = root / "package.json"
        if not pkg.exists():
            return ""
        try:
            text = pkg.read_text(errors="ignore")
            if '"next"' in text:
                return "Next.js"
            if '"nuxt"' in text or '"@nuxt"' in text:
                return "Nuxt"
            if '"@angular/core"' in text:
                return "Angular"
            if '"react"' in text:
                return "React"
            if '"svelte"' in text:
                return "Svelte"
            if '"express"' in text:
                return "Express"
        except OSError:
            pass
        return ""


class JavaScriptAnalyzer:
    name = "JavaScript"
    extensions = [".js", ".jsx", ".mjs", ".cjs"]

    def detect_entry_points(self, files: list[Path], root: Path) -> list[Path]:
        entries: list[Path] = []
        priority = ("index.js", "index.jsx", "main.js", "app.js", "server.js")
        for f in files:
            if f.name in priority:
                entries.append(f)
        return entries

    def detect_framework(self, files: list[Path], root: Path) -> str:
        pkg = root / "package.json"
        if not pkg.exists():
            return ""
        try:
            text = pkg.read_text(errors="ignore")
            if '"next"' in text:
                return "Next.js"
            if '"react"' in text:
                return "React"
            if '"vue"' in text:
                return "Vue.js"
            if '"express"' in text:
                return "Express"
        except OSError:
            pass
        return ""


class VueAnalyzer:
    name = "Vue"
    extensions = [".vue"]

    def detect_entry_points(self, files: list[Path], root: Path) -> list[Path]:
        return [f for f in files if f.name in ("App.vue", "app.vue")]

    def detect_framework(self, files: list[Path], root: Path) -> str:
        pkg = root / "package.json"
        if pkg.exists():
            try:
                text = pkg.read_text(errors="ignore")
                if '"nuxt"' in text:
                    return "Nuxt"
            except OSError:
                pass
        return "Vue.js"


class CppAnalyzer:
    name = "C++"
    extensions = [".cpp", ".cc", ".cxx", ".c", ".h", ".hpp", ".hxx"]

    def detect_entry_points(self, files: list[Path], root: Path) -> list[Path]:
        entries: list[Path] = []
        for f in files:
            if f.name in ("main.cpp", "main.c"):
                entries.append(f)
                continue
            if f.suffix in (".h", ".hpp", ".hxx"):
                continue
            try:
                text = f.read_text(errors="ignore")[:4096]
                if re.search(r'int\s+main\s*\(', text):
                    entries.append(f)
            except OSError:
                pass
        return entries

    def detect_framework(self, files: list[Path], root: Path) -> str:
        if (root / "CMakeLists.txt").exists():
            try:
                text = (root / "CMakeLists.txt").read_text(errors="ignore")
                if "Qt" in text or "qt" in text.lower():
                    return "Qt"
            except OSError:
                pass
            return "CMake"
        if (root / "Makefile").exists():
            return "Make"
        return ""


class GoAnalyzer:
    name = "Go"
    extensions = [".go"]

    def detect_entry_points(self, files: list[Path], root: Path) -> list[Path]:
        entries: list[Path] = []
        for f in files:
            if f.name == "main.go":
                entries.append(f)
                continue
            try:
                text = f.read_text(errors="ignore")[:2048]
                if re.search(r'func\s+main\s*\(', text) and "package main" in text:
                    entries.append(f)
            except OSError:
                pass
        return entries

    def detect_framework(self, files: list[Path], root: Path) -> str:
        go_mod = root / "go.mod"
        if not go_mod.exists():
            return ""
        try:
            text = go_mod.read_text(errors="ignore")
            if "gin-gonic" in text:
                return "Gin"
            if "echo" in text:
                return "Echo"
            if "fiber" in text:
                return "Fiber"
        except OSError:
            pass
        return ""


class RustAnalyzer:
    name = "Rust"
    extensions = [".rs"]

    def detect_entry_points(self, files: list[Path], root: Path) -> list[Path]:
        return [f for f in files if f.name in ("main.rs", "lib.rs")]

    def detect_framework(self, files: list[Path], root: Path) -> str:
        cargo = root / "Cargo.toml"
        if not cargo.exists():
            return ""
        try:
            text = cargo.read_text(errors="ignore")
            if "actix" in text:
                return "Actix"
            if "rocket" in text:
                return "Rocket"
            if "axum" in text:
                return "Axum"
            if "tokio" in text:
                return "Tokio"
        except OSError:
            pass
        return ""


class JavaAnalyzer:
    name = "Java"
    extensions = [".java"]

    def detect_entry_points(self, files: list[Path], root: Path) -> list[Path]:
        entries: list[Path] = []
        for f in files:
            try:
                text = f.read_text(errors="ignore")[:4096]
                if re.search(r'public\s+static\s+void\s+main\s*\(', text):
                    entries.append(f)
            except OSError:
                pass
        return entries

    def detect_framework(self, files: list[Path], root: Path) -> str:
        if (root / "pom.xml").exists():
            try:
                text = (root / "pom.xml").read_text(errors="ignore")
                if "spring" in text.lower():
                    return "Spring"
            except OSError:
                pass
            return "Maven"
        if (root / "build.gradle").exists() or (root / "build.gradle.kts").exists():
            return "Gradle"
        return ""


class ShellAnalyzer:
    name = "Shell"
    extensions = [".sh", ".bash", ".zsh"]

    def detect_entry_points(self, files: list[Path], root: Path) -> list[Path]:
        return list(files)

    def detect_framework(self, files: list[Path], root: Path) -> str:
        return ""


class DockerAnalyzer:
    name = "Docker"
    extensions: list[str] = []

    DOCKER_FILENAMES = {"Dockerfile", "docker-compose.yml", "docker-compose.yaml", "compose.yml", "compose.yaml"}

    def detect_entry_points(self, files: list[Path], root: Path) -> list[Path]:
        return [f for f in files if f.name in self.DOCKER_FILENAMES]

    def detect_framework(self, files: list[Path], root: Path) -> str:
        names = {f.name for f in files}
        if names & {"docker-compose.yml", "docker-compose.yaml", "compose.yml", "compose.yaml"}:
            return "Docker Compose"
        return ""


class MakefileAnalyzer:
    name = "Makefile"
    extensions: list[str] = []

    MAKE_FILENAMES = {"Makefile", "makefile", "GNUmakefile"}

    def detect_entry_points(self, files: list[Path], root: Path) -> list[Path]:
        return [f for f in files if f.name in self.MAKE_FILENAMES]

    def detect_framework(self, files: list[Path], root: Path) -> str:
        return ""


# ---------------------------------------------------------------------------
# Registry
# ---------------------------------------------------------------------------

ALL_ANALYZERS: list[LanguageAnalyzer] = [
    PythonAnalyzer(),
    TypeScriptAnalyzer(),
    JavaScriptAnalyzer(),
    VueAnalyzer(),
    CppAnalyzer(),
    GoAnalyzer(),
    RustAnalyzer(),
    JavaAnalyzer(),
    ShellAnalyzer(),
    DockerAnalyzer(),
    MakefileAnalyzer(),
]

EXTENSION_MAP: dict[str, LanguageAnalyzer] = {}
for _analyzer in ALL_ANALYZERS:
    for _ext in _analyzer.extensions:
        EXTENSION_MAP[_ext] = _analyzer

# Special filename-based detection
FILENAME_ANALYZERS: dict[str, LanguageAnalyzer] = {}
for _analyzer in ALL_ANALYZERS:
    if hasattr(_analyzer, "DOCKER_FILENAMES"):
        for _fn in _analyzer.DOCKER_FILENAMES:  # type: ignore[attr-defined]
            FILENAME_ANALYZERS[_fn] = _analyzer
    if hasattr(_analyzer, "MAKE_FILENAMES"):
        for _fn in _analyzer.MAKE_FILENAMES:  # type: ignore[attr-defined]
            FILENAME_ANALYZERS[_fn] = _analyzer


# ---------------------------------------------------------------------------
# Project type detection
# ---------------------------------------------------------------------------

PROJECT_TYPE_FILES: dict[str, str] = {
    "package.json": "Node.js",
    "setup.py": "Python",
    "pyproject.toml": "Python",
    "setup.cfg": "Python",
    "CMakeLists.txt": "C++/CMake",
    "go.mod": "Go",
    "Cargo.toml": "Rust",
    "pom.xml": "Java/Maven",
    "build.gradle": "Java/Gradle",
    "build.gradle.kts": "Java/Gradle",
    "Gemfile": "Ruby",
    "mix.exs": "Elixir",
    "composer.json": "PHP",
    "Makefile": "Make",
    "Dockerfile": "Docker",
    "docker-compose.yml": "Docker Compose",
}


def detect_project_type(root: Path) -> list[str]:
    """Return list of detected project types based on config files present."""
    types: list[str] = []
    seen: set[str] = set()
    for filename, ptype in PROJECT_TYPE_FILES.items():
        if (root / filename).exists() and ptype not in seen:
            types.append(ptype)
            seen.add(ptype)
    return types
