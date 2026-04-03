"""Click CLI for aidoc — scan, generate, list, init."""

from __future__ import annotations

import sys
from pathlib import Path

import click
from rich.console import Console
from rich.panel import Panel
from rich.table import Table

from aidoc import __version__
from aidoc.config import AidocConfig, generate_default_config, load_config, CONFIG_FILENAME
from aidoc.scanner import scan_project, ScanResult
from aidoc.generator import generate_docs

console = Console()


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

def _resolve_path(path_str: str) -> Path:
    """Resolve a user-supplied path to an absolute directory."""
    p = Path(path_str).resolve()
    if not p.is_dir():
        console.print(f"[bold red]Error:[/bold red] '{p}' is not a directory.")
        sys.exit(1)
    return p


def _print_scan_table(result: ScanResult) -> None:
    """Print a Rich table summarising the scan."""
    # Primary language badge
    primary = result.primary_language or "Unknown"

    table = Table(title="Scan Results", border_style="cyan", show_lines=False)
    table.add_column("Metric", style="bold")
    table.add_column("Value", justify="right")

    table.add_row("Root", str(result.root))
    table.add_row("Project Types", ", ".join(result.project_types) or "Unknown")
    table.add_row("Primary Language", f"[bold cyan]{primary}[/bold cyan]")
    table.add_row("Total Files", f"{result.total_files:,}")
    table.add_row("Skipped Files", f"{result.skipped_files:,}")
    table.add_row("Lines of Code", f"{result.total_lines:,}")
    table.add_row("Complexity", f"{result.complexity:.1f}")
    table.add_row("Threading", "[green]Yes[/green]" if result.has_threading else "[dim]No[/dim]")

    console.print()
    console.print(table)

    # Language breakdown
    if result.languages:
        lang_table = Table(title="Languages", border_style="green", show_lines=False)
        lang_table.add_column("Language", style="bold")
        lang_table.add_column("Files", justify="right")
        lang_table.add_column("Entry Points", justify="right")
        lang_table.add_column("Framework")

        for lang in sorted(result.languages.values(), key=lambda l: -l.file_count):
            fw = f"[magenta]{lang.framework}[/magenta]" if lang.framework else "[dim]-[/dim]"
            lang_table.add_row(
                lang.name,
                str(lang.file_count),
                str(len(lang.entry_points)),
                fw,
            )

        console.print()
        console.print(lang_table)

    # Entry points
    all_entries: list[Path] = []
    for lang in result.languages.values():
        all_entries.extend(lang.entry_points)
    if all_entries:
        console.print()
        console.print("[bold]Entry points:[/bold]")
        for ep in all_entries[:15]:
            try:
                rel = ep.relative_to(result.root)
            except ValueError:
                rel = ep
            console.print(f"  [green]{rel}[/green]")

    # Config files
    if result.config_files:
        console.print()
        console.print("[bold]Config files:[/bold]")
        for cf in result.config_files:
            try:
                rel = cf.relative_to(result.root)
            except ValueError:
                rel = cf
            console.print(f"  {rel}")


# ---------------------------------------------------------------------------
# CLI group
# ---------------------------------------------------------------------------

@click.group()
@click.version_option(__version__, prog_name="aidoc")
def main() -> None:
    """aidoc -- AI-powered documentation generator for any codebase."""


# ---------------------------------------------------------------------------
# scan
# ---------------------------------------------------------------------------

@main.command()
@click.argument("path", default=".")
@click.option("--max-files", type=int, default=0, help="Limit number of files scanned (0 = unlimited).")
@click.option("--exclude", multiple=True, help="Additional glob patterns to exclude.")
def scan(path: str, max_files: int, exclude: tuple[str, ...]) -> None:
    """Scan a project directory and display structure analysis."""
    root = _resolve_path(path)
    config = load_config(root, overrides={"max_files": max_files, "exclude": list(exclude)})
    config.max_files = max_files

    console.print(Panel(f"[bold]Scanning[/bold] {root}", border_style="blue"))

    result = scan_project(root, config)
    _print_scan_table(result)


# ---------------------------------------------------------------------------
# generate
# ---------------------------------------------------------------------------

@main.command()
@click.argument("path", default=".")
@click.option("--dry-run", is_flag=True, help="Show what would be generated without calling the API.")
@click.option("--model", type=click.Choice(["sonnet", "opus", "haiku"]), default=None, help="Claude model to use.")
@click.option("--max-files", type=int, default=0, help="Limit number of files scanned (0 = unlimited).")
@click.option("--exclude", multiple=True, help="Additional glob patterns to exclude.")
@click.option("--output-dir", type=str, default=None, help="Output directory for generated docs.")
def generate(
    path: str,
    dry_run: bool,
    model: str | None,
    max_files: int,
    exclude: tuple[str, ...],
    output_dir: str | None,
) -> None:
    """Generate documentation for a project using Claude AI."""
    root = _resolve_path(path)
    config = load_config(root, overrides={
        "model": model,
        "max_files": max_files,
        "exclude": list(exclude),
        "output_dir": output_dir,
    })
    config.max_files = max_files

    console.print(Panel(f"[bold]Generating docs for[/bold] {root}", border_style="blue"))

    result = scan_project(root, config)
    _print_scan_table(result)

    if result.total_files == 0:
        console.print("[yellow]No source files found. Nothing to document.[/yellow]")
        return

    pkg_info = result.to_package_info()
    generated = generate_docs(pkg_info, config, dry_run=dry_run)

    if generated:
        console.print()
        console.print(Panel(
            "\n".join(f"  {p}" for p in generated),
            title="Generated Files",
            border_style="green",
        ))


# ---------------------------------------------------------------------------
# list
# ---------------------------------------------------------------------------

@main.command(name="list")
@click.argument("path", default=".")
@click.option("--max-files", type=int, default=0, help="Limit number of files scanned (0 = unlimited).")
@click.option("--exclude", multiple=True, help="Additional glob patterns to exclude.")
def list_cmd(path: str, max_files: int, exclude: tuple[str, ...]) -> None:
    """List detected languages and project metadata."""
    root = _resolve_path(path)
    config = load_config(root, overrides={"max_files": max_files, "exclude": list(exclude)})
    config.max_files = max_files

    result = scan_project(root, config)

    console.print()
    console.print(f"[bold]Project:[/bold] {root.name}")
    console.print(f"[bold]Types:[/bold]  {', '.join(result.project_types) or 'Unknown'}")
    console.print(f"[bold]Files:[/bold]  {result.total_files:,}")
    console.print(f"[bold]LOC:[/bold]    {result.total_lines:,}")
    console.print()

    if result.languages:
        for lang in sorted(result.languages.values(), key=lambda l: -l.file_count):
            console.print(
                f"  [cyan]{lang.name:<15}[/cyan] "
                f"{lang.file_count:>5} files  "
                f"{len(lang.entry_points):>3} entry points  "
                f"{lang.framework or ''}"
            )
    else:
        console.print("  [dim]No recognized source files.[/dim]")


# ---------------------------------------------------------------------------
# init
# ---------------------------------------------------------------------------

@main.command()
@click.argument("path", default=".")
def init(path: str) -> None:
    """Create a default aidoc.yaml configuration file."""
    root = _resolve_path(path)
    config_path = root / CONFIG_FILENAME

    if config_path.exists():
        console.print(f"[yellow]{CONFIG_FILENAME} already exists at {config_path}[/yellow]")
        if not click.confirm("Overwrite?", default=False):
            return

    config_path.write_text(generate_default_config())
    console.print(f"[green]Created {config_path}[/green]")


if __name__ == "__main__":
    main()
