"""
Central Typer CLI for the Undeletion AI Engine.
Provides unified commands for headless scanning, GUI launching, AI repair, and MCP serving.
"""

from __future__ import annotations

import json
import os
import sys
from pathlib import Path
from typing import Optional

import typer
from rich.console import Console
from rich.panel import Panel

project_root = Path(__file__).resolve().parent.parent
if str(project_root) not in sys.path:
    sys.path.insert(0, str(project_root))

from src.config import CLASSIFIER_PATH, SEQUENCER_PATH, REPAIRER_PATH, API_BOOST_ENABLED
from src.services.manager import UndeletionManager
from src.models.ipc_contracts import ResurrectBatchRequest
from src.utils.reporter import ScanReporter
from src.utils.logger import logger
from src.utils.security import validate_output_path, validate_read_path, validate_checkpoint_path, validate_writable_file_path

app = typer.Typer(
    name="undelete-ai",
    help="🔍 Evidence-Guided Forensic Reconstruction Engine (Pipeline > Model)",
    no_args_is_help=True,
)
console = Console()


def _emit_json(data, quiet: bool) -> int:
    """Print JSON and return exit code. 0=success, 1=partial, 2=fatal."""
    if not quiet:
        print(data.model_dump_json(indent=2) if hasattr(data, "model_dump_json") else json.dumps(data, indent=2))
    if hasattr(data, "still_broken") and data.still_broken > 0:
        return 1
    if hasattr(data, "corrupted_count") and data.corrupted_count > 0 and hasattr(data, "healthy_count"):
        if data.healthy_count == 0 and data.corrupted_count > 0:
            return 1
    return 0


@app.command()
def scan(
    disk_image: str = typer.Argument(..., help="Path to the disk image to scan"),
    output_dir: str = typer.Argument(..., help="Directory to save recovered files"),
    classifier: str = typer.Option(str(CLASSIFIER_PATH), help="Path to classifier model"),
    sequencer: str = typer.Option(str(SEQUENCER_PATH), help="Path to sequencer model"),
    genetic: bool = typer.Option(False, "--genetic", help="Use Genetic Algorithm for reassembly"),
    checkpoint: Optional[str] = typer.Option(None, "--checkpoint", help="Path to save/load scan checkpoint"),
    json_output: bool = typer.Option(False, "--json", help="Machine-readable JSON output"),
    quiet: bool = typer.Option(False, "--quiet", help="Suppress stdout; exit code only"),
):
    """🔍 Run scan-only (no reassembly)."""
    try:
        disk_image = Path(validate_read_path(disk_image))
        output_dir = Path(validate_output_path(output_dir))
        if checkpoint:
            checkpoint = validate_checkpoint_path(checkpoint)
    except ValueError as e:
        console.print(f"[red]{e}[/red]")
        raise typer.Exit(2)

    manager = UndeletionManager(classifier_path=classifier, sequencer_path=sequencer)
    metadata = manager.get_image_metadata(disk_image)
    reporter = ScanReporter(metadata["total_blocks"])

    from tqdm import tqdm

    if not quiet:
        console.print(Panel(
            f"[bold cyan]Starting Scan[/bold cyan]\nImage: {disk_image}\nOutput: {output_dir}",
            title="Undeletion AI Engine",
        ))

    pbar = tqdm(total=metadata["total_blocks"], desc="Scanning", disable=quiet)

    def on_progress(n):
        pbar.update(n)

    try:
        manager.run_scan(str(disk_image), on_progress=on_progress, reporter=reporter, checkpoint_path=checkpoint, output_dir=str(output_dir))
        pbar.close()
        map_path = os.path.join(output_dir, "disk_scan_map.txt")
        reporter.save_map(map_path)
        if json_output:
            payload = {"output_dir": str(output_dir), "map_path": map_path, "status": "scan_complete"}
            if not quiet:
                print(json.dumps(payload, indent=2))
        elif not quiet:
            console.print(f"[green]✓ Scan complete. Map saved to {map_path}[/green]")
    except Exception as e:
        pbar.close()
        logger.exception(f"Fatal Error during scan of {disk_image}")
        if not quiet:
            console.print(f"[red]Fatal Error during scan: {e}[/red]")
        raise typer.Exit(2)


@app.command()
def recover(
    disk_image: str = typer.Argument(..., help="Path to the disk image"),
    output_dir: str = typer.Argument(..., help="Directory to save recovered files"),
    classifier: str = typer.Option(str(CLASSIFIER_PATH), help="Path to classifier model"),
    sequencer: str = typer.Option(str(SEQUENCER_PATH), help="Path to sequencer model"),
    genetic: bool = typer.Option(False, "--genetic", help="Use Genetic Algorithm for reassembly"),
    checkpoint: Optional[str] = typer.Option(None, "--checkpoint", help="Checkpoint path"),
    json_output: bool = typer.Option(False, "--json", help="Machine-readable JSON output"),
    quiet: bool = typer.Option(False, "--quiet", help="Suppress stdout; exit code only"),
):
    """🔍 Full recovery: scan, reassemble, triage into healthy/corrupted/unrecoverable."""
    try:
        disk_image = Path(validate_read_path(disk_image))
        output_dir = Path(validate_output_path(output_dir))
        if checkpoint:
            checkpoint = validate_checkpoint_path(checkpoint)
    except ValueError as e:
        if not quiet:
            console.print(f"[red]{e}[/red]")
        raise typer.Exit(2)

    from tqdm import tqdm

    if not quiet and not json_output:
        console.print(Panel(
            f"[bold cyan]Starting Recovery[/bold cyan]\nImage: {disk_image}\nOutput: {output_dir}",
            title="Undeletion AI Engine",
        ))

    manager = UndeletionManager(classifier_path=classifier, sequencer_path=sequencer)
    metadata = manager.get_image_metadata(disk_image)
    reporter = ScanReporter(metadata["total_blocks"])
    pbar = tqdm(total=metadata["total_blocks"], desc="Scanning & Recovery", disable=quiet or json_output)

    def on_progress(n):
        pbar.update(n)

    try:
        response = manager.run_full_recovery(
            str(disk_image),
            str(output_dir),
            on_progress=on_progress,
            reporter=reporter,
            use_genetic=genetic,
            checkpoint_path=checkpoint,
        )
        pbar.close()
        map_path = os.path.join(output_dir, "disk_scan_map.txt")
        if manager.reporter:
            manager.reporter.save_map(map_path)

        if json_output or quiet:
            code = _emit_json(response, quiet)
            raise typer.Exit(code)

        console.print(
            f"\n[green]✓ Recovery complete.[/green] "
            f"Healthy: {response.healthy_count}, Corrupted: {response.corrupted_count}, "
            f"Unrecoverable: {response.unrecoverable_count}"
        )
        for f in response.files:
            console.print(f"  |-> [{f.bucket}] [cyan]{f.filename}[/cyan] (score: {f.integrity:.2f})")
        console.print(f"[dim]Manifest: {response.manifest_path}[/dim]")
    except typer.Exit:
        raise
    except Exception as e:
        pbar.close()
        logger.exception(f"Fatal Error during recovery of {disk_image}")
        if not quiet:
            console.print(f"[red]Fatal Error: {e}[/red]")
        raise typer.Exit(2)


@app.command()
def manifest(
    output_dir: str = typer.Argument(..., help="Recovery output directory"),
    json_output: bool = typer.Option(False, "--json", help="Machine-readable JSON output"),
    quiet: bool = typer.Option(False, "--quiet", help="Suppress stdout"),
    manifest_path: Optional[str] = typer.Option(None, "--manifest", help="Override manifest path"),
):
    """📋 Build or display corruption_manifest.json for Phase 2."""
    try:
        output_dir = validate_output_path(output_dir)
    except ValueError as e:
        if not quiet:
            console.print(f"[red]{e}[/red]")
        raise typer.Exit(2)

    manager = UndeletionManager(classifier_path="nonexistent.pth", sequencer_path="nonexistent.pth")
    m = manager.get_corruption_manifest(output_dir)
    if manifest_path:
        with open(validate_output_path(manifest_path), "w") as f:
            f.write(m.model_dump_json(indent=2))

    if json_output or quiet:
        if not quiet:
            print(m.model_dump_json(indent=2))
    else:
        console.print(f"[cyan]Corruption manifest: {len(m.entries)} entries[/cyan]")
        for e in m.entries:
            console.print(f"  {Path(e.source_path).name}: {e.file_type} (score {e.integrity:.2f})")


@app.command("resurrect")
def resurrect_batch_cmd(
    output_dir: str = typer.Argument(..., help="Recovery output directory"),
    threshold: float = typer.Option(0.85, "--threshold", help="Integrity threshold for success"),
    rules_only: bool = typer.Option(False, "--rules-only", help="Skip GGUF (airgap mode)"),
    include_unrecoverable: bool = typer.Option(
        False,
        "--include-unrecoverable",
        help="Also attempt resurrection on unrecoverable/ bucket",
    ),
    repairer: str = typer.Option(str(REPAIRER_PATH), help="Path to GGUF repair model"),
    json_output: bool = typer.Option(False, "--json", help="Machine-readable JSON output"),
    quiet: bool = typer.Option(False, "--quiet", help="Suppress stdout; exit code only"),
):
    """🩹 Phase 2: resurrect corrupted files via rules + optional GGUF."""
    try:
        output_dir = validate_output_path(output_dir)
    except ValueError as e:
        if not quiet:
            console.print(f"[red]{e}[/red]")
        raise typer.Exit(2)

    manager = UndeletionManager(classifier_path="nonexistent.pth", sequencer_path="nonexistent.pth")
    if not rules_only:
        manager.enable_ai_repair(repairer)

    req = ResurrectBatchRequest(
        output_dir=output_dir,
        integrity_threshold=threshold,
        rules_only=rules_only,
        include_unrecoverable=include_unrecoverable,
    )
    response = manager.resurrect_batch(req)

    if json_output or quiet:
        code = _emit_json(response, quiet)
        raise typer.Exit(code)

    console.print(
        f"[green]Resurrected {response.resurrected}/{response.attempted}[/green] "
        f"({response.still_broken} still broken)"
    )


@app.command("resurrect-file")
def resurrect_file_cmd(
    file_path: str = typer.Argument(..., help="Path to corrupted file"),
    file_type: str = typer.Argument(..., help="File type: jpeg, png, zip, docx, text, mp4"),
    output_dir: str = typer.Argument(..., help="Recovery output directory"),
    threshold: float = typer.Option(0.85, "--threshold"),
    rules_only: bool = typer.Option(False, "--rules-only"),
    repairer: str = typer.Option(str(REPAIRER_PATH)),
    json_output: bool = typer.Option(False, "--json"),
    quiet: bool = typer.Option(False, "--quiet"),
):
    """🩹 Resurrect a single corrupted file."""
    manager = UndeletionManager(classifier_path="nonexistent.pth", sequencer_path="nonexistent.pth")
    if not rules_only:
        manager.enable_ai_repair(repairer)

    result = manager.resurrect_file(file_path, file_type, output_dir, rules_only=rules_only, integrity_threshold=threshold)

    if json_output or quiet:
        if not quiet:
            print(result.model_dump_json(indent=2))
        raise typer.Exit(0 if result.success else 1)

    color = "green" if result.success else "yellow"
    console.print(f"[{color}]{result.message}[/] (score: {result.score})")


@app.command("list-files")
def list_files_cmd(
    output_dir: str = typer.Argument(..., help="Recovery output directory"),
    json_output: bool = typer.Option(False, "--json"),
    quiet: bool = typer.Option(False, "--quiet"),
):
    """📂 List recovered files in all triage and resurrection buckets."""
    try:
        output_dir = validate_output_path(output_dir)
    except ValueError as e:
        if not quiet:
            console.print(f"[red]{e}[/red]")
        raise typer.Exit(2)

    manager = UndeletionManager(classifier_path="nonexistent.pth", sequencer_path="nonexistent.pth")
    listing = manager.list_recovered_files(output_dir)

    if json_output or quiet:
        if not quiet:
            print(listing.model_dump_json(indent=2))
    else:
        for bucket, entries in (
            ("healthy", listing.healthy),
            ("corrupted", listing.corrupted),
            ("unrecoverable", listing.unrecoverable),
            ("resurrected", listing.resurrected),
            ("still_broken", listing.still_broken),
        ):
            if entries:
                console.print(f"[cyan]{bucket}[/cyan]: {len(entries)} file(s)")


@app.command()
def escalate(
    file_path: str = typer.Argument(..., help="Path to corrupted file"),
    file_type: str = typer.Argument(..., help="File type: jpeg, png, zip, docx, text, mp4"),
    api_key: str = typer.Option(..., "--api-key", help="OpenRouter/API key for cloud escalation"),
    model: str = typer.Option("openai/gpt-3.5-turbo", "--model", help="Cloud model name"),
    json_output: bool = typer.Option(False, "--json"),
    quiet: bool = typer.Option(False, "--quiet"),
):
    """☁️ Phase 3 cloud escalation (requires UNDELETE_API_BOOST=1)."""
    if not API_BOOST_ENABLED:
        msg = "API boost disabled. Set UNDELETE_API_BOOST=1 to enable escalation."
        if not quiet:
            console.print(f"[red]{msg}[/red]")
        raise typer.Exit(2)

    manager = UndeletionManager(classifier_path="nonexistent.pth", sequencer_path="nonexistent.pth")
    result = manager.escalate_repair(file_path, file_type, api_key, model_name=model)

    if json_output or quiet:
        if not quiet:
            print(result.model_dump_json(indent=2))
        raise typer.Exit(0 if result.success else 1)

    color = "green" if result.success else "yellow"
    console.print(f"[{color}]{result.message}[/]")


@app.command()
def report(
    output_dir: str = typer.Argument(..., help="Recovery output directory"),
    json_output: bool = typer.Option(False, "--json"),
    quiet: bool = typer.Option(False, "--quiet"),
):
    """📊 Forensic recovery audit report."""
    try:
        output_dir = validate_output_path(output_dir)
    except ValueError as e:
        if not quiet:
            console.print(f"[red]{e}[/red]")
        raise typer.Exit(2)

    manager = UndeletionManager(classifier_path="nonexistent.pth", sequencer_path="nonexistent.pth")
    r = manager.get_recovery_report(output_dir)

    if json_output or quiet:
        if not quiet:
            print(r.model_dump_json(indent=2))
    else:
        console.print(f"Healthy: {r.healthy_count}, Corrupted: {r.corrupted_count}, Resurrected: {r.resurrected_count}")


@app.command()
def gui(
    disk_image: str = typer.Argument(..., help="Path to the disk image to scan"),
    output_dir: str = typer.Argument(..., help="Directory to save recovered files"),
    classifier: str = typer.Option(str(CLASSIFIER_PATH), help="Path to classifier model"),
    sequencer: str = typer.Option(str(SEQUENCER_PATH), help="Path to sequencer model"),
    genetic: bool = typer.Option(False, "--genetic", help="Use Genetic Algorithm for reassembly"),
):
    """🖥️ Launch the rich interactive terminal dashboard."""
    from src.cli_ui import UndeletionUI

    console.print(f"[dim]Launching dashboard for {disk_image}...[/dim]")
    ui = UndeletionUI()
    ui.run_scan(disk_image, output_dir, classifier_path=classifier, sequencer_path=sequencer, use_genetic=genetic)


@app.command()
def repair(
    file_path: str = typer.Argument(..., help="Path to the file to repair"),
    file_type: str = typer.Argument(..., help="Type of file (e.g., jpeg, png, text)"),
    output_dir: Optional[str] = typer.Option(None, "--output-dir", help="Recovery output dir for resurrect path"),
    repairer: str = typer.Option(str(REPAIRER_PATH), help="Path to GGUF model"),
    rules_only: bool = typer.Option(False, "--rules-only"),
    json_output: bool = typer.Option(False, "--json"),
):
    """🩹 Resurrect a file (alias for resurrect-file with legacy name)."""
    try:
        file_path = validate_writable_file_path(file_path)
        if not output_dir:
            output_dir = str(Path(file_path).parent)
        output_dir = validate_output_path(output_dir)
    except ValueError as e:
        console.print(f"[red]{e}[/red]")
        raise typer.Exit(2)

    manager = UndeletionManager()
    if not rules_only:
        manager.enable_ai_repair(repairer)

    result = manager.resurrect_file(file_path, file_type, output_dir, rules_only=rules_only)
    if json_output:
        print(result.model_dump_json(indent=2))
        raise typer.Exit(0 if result.success else 1)

    color = "green" if result.success else "yellow"
    console.print(f"[{color}]{result.message}[/]")


@app.command()
def mcp(
    http: bool = typer.Option(
        False,
        "--http",
        help="Serve streamable HTTP with Bearer auth instead of stdio (default: stdio)",
    ),
    host: Optional[str] = typer.Option(
        None,
        "--host",
        help="HTTP bind host (default: UNDELETE_MCP_HOST or 127.0.0.1)",
    ),
    port: Optional[int] = typer.Option(
        None,
        "--port",
        help="HTTP bind port (default: UNDELETE_MCP_PORT or 8000)",
    ),
):
    """🔌 Launch the MCP server for automation agents (stdio by default)."""
    try:
        from src.mcp_server import run_server

        transport = "http" if http else "stdio"
        if transport == "stdio":
            console.print("[dim]Starting MCP over stdio (no network listener)...[/dim]")
        else:
            console.print(f"[dim]Starting MCP over HTTP on {host or '127.0.0.1'}...[/dim]")
        run_server(transport, host=host, port=port)
    except typer.Exit:
        raise
    except SystemExit as e:
        console.print(f"[red]{e}[/red]")
        raise typer.Exit(1)
    except Exception as e:
        console.print(f"[red]Failed to start MCP server: {type(e).__name__}[/red]")
        raise typer.Exit(1)


@app.command()
def gui_desktop():
    """🖥️ Launch the PySide6 desktop application."""
    if "DISPLAY" not in os.environ and sys.platform != "darwin":
        console.print("[red]Error: Cannot launch GUI: No DISPLAY environment variable found.[/red]")
        raise typer.Exit(1)

    from src.gui.main_window import launch
    launch()


if __name__ == "__main__":
    app()