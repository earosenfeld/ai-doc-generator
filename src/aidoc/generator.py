"""Claude API caller with rate limiting and cost estimation."""

from __future__ import annotations

import time
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from rich.console import Console
from rich.panel import Panel
from rich.progress import Progress, SpinnerColumn, TextColumn

from aidoc.config import AidocConfig
from aidoc.prompts import PROMPT_BUILDERS, estimate_prompt_tokens

console = Console()


# ---------------------------------------------------------------------------
# Cost estimation
# ---------------------------------------------------------------------------

# Approximate per-million-token pricing (input / output) as of 2025
MODEL_PRICING: dict[str, tuple[float, float]] = {
    "sonnet": (3.0, 15.0),
    "opus": (15.0, 75.0),
    "haiku": (0.25, 1.25),
}


@dataclass
class CostEstimate:
    """Estimated API cost for a generation run."""

    model: str
    num_docs: int
    total_input_tokens: int
    total_output_tokens: int  # estimated

    @property
    def input_cost(self) -> float:
        rate = MODEL_PRICING.get(self.model, (3.0, 15.0))
        return (self.total_input_tokens / 1_000_000) * rate[0]

    @property
    def output_cost(self) -> float:
        rate = MODEL_PRICING.get(self.model, (3.0, 15.0))
        return (self.total_output_tokens / 1_000_000) * rate[1]

    @property
    def total_cost(self) -> float:
        return self.input_cost + self.output_cost


def estimate_cost(
    pkg_info: dict[str, Any],
    config: AidocConfig,
) -> CostEstimate:
    """
    Estimate token usage and cost before generating.

    Returns a CostEstimate with rough numbers.
    """
    total_input = 0
    docs_to_gen = _docs_to_generate(pkg_info, config)

    for doc_type, builder in docs_to_gen:
        prompt = builder(pkg_info)
        total_input += estimate_prompt_tokens(prompt)

    # Assume output is roughly 2000 tokens per doc on average
    estimated_output = len(docs_to_gen) * 2000

    return CostEstimate(
        model=config.model,
        num_docs=len(docs_to_gen),
        total_input_tokens=total_input,
        total_output_tokens=estimated_output,
    )


# ---------------------------------------------------------------------------
# Doc selection logic
# ---------------------------------------------------------------------------

def _docs_to_generate(
    pkg_info: dict[str, Any],
    config: AidocConfig,
) -> list[tuple[str, Any]]:
    """Determine which doc types to generate based on config and project traits."""
    docs: list[tuple[str, Any]] = []

    for doc_type in config.doc_types:
        builder = PROMPT_BUILDERS.get(doc_type)
        if builder is None:
            continue

        # Architecture only for complex projects
        if doc_type == "architecture" and pkg_info.get("complexity", 0) < config.architecture_threshold:
            continue

        docs.append((doc_type, builder))

    return docs


# ---------------------------------------------------------------------------
# Generator
# ---------------------------------------------------------------------------

def generate_docs(
    pkg_info: dict[str, Any],
    config: AidocConfig,
    dry_run: bool = False,
) -> list[Path]:
    """
    Generate documentation files by calling the Claude API.

    Args:
        pkg_info: Project metadata from scanner.
        config: Resolved configuration.
        dry_run: If True, show what would happen without calling API.

    Returns:
        List of paths to generated files.
    """
    docs = _docs_to_generate(pkg_info, config)

    if not docs:
        console.print("[yellow]No documents to generate for this project.[/yellow]")
        return []

    # Cost estimate
    est = estimate_cost(pkg_info, config)
    console.print()
    console.print(Panel(
        f"[bold]Documents:[/bold] {est.num_docs}\n"
        f"[bold]Model:[/bold] {config.resolved_model}\n"
        f"[bold]Est. input tokens:[/bold] ~{est.total_input_tokens:,}\n"
        f"[bold]Est. output tokens:[/bold] ~{est.total_output_tokens:,}\n"
        f"[bold]Est. cost:[/bold] ${est.total_cost:.4f}",
        title="Generation Plan",
        border_style="cyan",
    ))

    if dry_run:
        console.print("\n[bold yellow][DRY RUN][/bold yellow] Showing prompts without calling the API.\n")
        for doc_type, builder in docs:
            prompt = builder(pkg_info)
            console.print(f"[bold]--- {doc_type}.md ---[/bold]")
            console.print(f"  Prompt length: {len(prompt):,} chars (~{estimate_prompt_tokens(prompt):,} tokens)")
            console.print(f"  Preview: {prompt[:300]}...")
            console.print()
        return []

    # Validate API key
    if not config.api_key:
        console.print("[bold red]Error:[/bold red] ANTHROPIC_API_KEY not set.")
        console.print("Set it via environment variable or .env file.")
        return []

    # Lazy import to avoid import error when key is missing
    import anthropic

    client = anthropic.Anthropic(api_key=config.api_key)

    output_root = Path(pkg_info["path"]) / config.output_dir
    output_root.mkdir(parents=True, exist_ok=True)
    saved: list[Path] = []

    with Progress(
        SpinnerColumn(),
        TextColumn("[progress.description]{task.description}"),
        console=console,
    ) as progress:
        for i, (doc_type, builder) in enumerate(docs):
            task = progress.add_task(f"Generating {doc_type}.md ...", total=None)

            prompt = builder(pkg_info)

            try:
                message = client.messages.create(
                    model=config.resolved_model,
                    max_tokens=config.max_tokens,
                    messages=[{"role": "user", "content": prompt}],
                )

                if not message.content:
                    progress.update(task, description=f"[red]Failed {doc_type}.md: empty response[/red]")
                    continue

                content = message.content[0].text

                # Report actual token usage if available
                usage_note = ""
                if hasattr(message, "usage") and message.usage:
                    inp = message.usage.input_tokens
                    out = message.usage.output_tokens
                    usage_note = f" | {inp:,}+{out:,} tokens"

                out_path = output_root / f"{doc_type}.md"
                out_path.write_text(content)
                saved.append(out_path)

                progress.update(
                    task,
                    description=f"[green]Generated {doc_type}.md ({len(content):,} chars{usage_note})[/green]",
                )

            except KeyboardInterrupt:
                progress.update(task, description=f"[yellow]Interrupted {doc_type}.md[/yellow]")
                console.print("\n[yellow]Generation interrupted by user.[/yellow]")
                break

            except Exception as e:
                error_msg = str(e)
                if len(error_msg) > 120:
                    error_msg = error_msg[:120] + "..."
                progress.update(task, description=f"[red]Failed {doc_type}.md: {error_msg}[/red]")

            # Rate limiting between calls
            if i < len(docs) - 1:
                time.sleep(config.api_delay)

    console.print()
    if saved:
        console.print(f"[bold green]Saved {len(saved)} doc(s) to {output_root}/[/bold green]")
    return saved
