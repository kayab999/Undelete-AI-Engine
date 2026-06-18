"""
Central Typer CLI for the Undeletion AI Engine.
Provides unified commands for headless scanning, GUI launching, AI repair, and MCP serving.
"""

from __future__ import annotations

import os
import sys
from pathlib import Path
from typing import Optional

import typer
from rich.console import Console
from rich.panel import Panel

# We need to ensure the project root is in sys.path
# so imports like `from src.config...` work correctly.
project_root = Path(__file__).resolve().parent.parent
if str(project_root) not in sys.path:
    sys.path.insert(0, str(project_root))

from src.config import CLASSIFIER_PATH, SEQUENCER_PATH, REPAIRER_PATH
from src.services.manager import UndeletionManager
from src.utils.reporter import ScanReporter
from src.utils.logger import logger
from src.utils.security import validate_output_path

app = typer.Typer(
    name="undelete-ai",
    help="🔍 AI-Powered Forensic Undeletion Engine",
    no_args_is_help=True,
)
console = Console()

@app.command()
def scan(
    disk_image: str = typer.Argument(..., help="Path to the disk image to scan"),
    output_dir: str = typer.Argument(..., help="Directory to save recovered files"),
    classifier: str = typer.Option(str(CLASSIFIER_PATH), help="Path to classifier model"),
    sequencer: str = typer.Option(str(SEQUENCER_PATH), help="Path to sequencer model"),
    repairer: str = typer.Option(str(REPAIRER_PATH), help="Path to GGUF model for header repair"),
    genetic: bool = typer.Option(False, "--genetic", help="Use Genetic Algorithm for reassembly"),
    checkpoint: Optional[str] = typer.Option(None, "--checkpoint", help="Path to save/load scan checkpoint"),
):
    """
    🔍 Run a headless, streaming recovery scan.
    """
    disk_image = Path(disk_image).resolve()
    output_dir = Path(output_dir).resolve()

    if not disk_image.exists():
        logger.error(f"Disk image not found: {disk_image}")
        console.print(f"[red]Error: Disk image '{disk_image}' not found.[/red]")
        raise typer.Exit(1)

    try:
        output_dir = Path(validate_output_path(output_dir))
    except ValueError as e:
        console.print(f"[red]{e}[/red]")
        raise typer.Exit(1)

    from tqdm import tqdm

    console.print(Panel(
        f"[bold cyan]Starting Recovery Scan[/bold cyan]\n"
        f"Image: {disk_image}\n"
        f"Output: {output_dir}\n"
        f"Checkpoint: {checkpoint or 'None'}",
        title="Undeletion AI Engine",
    ))

    manager = UndeletionManager(classifier_path=classifier, sequencer_path=sequencer)
    if repairer:
        if manager.enable_ai_repair(repairer):
            console.print(f"[green]✓ AI Repair enabled using:[/green] {repairer}")
        else:
            console.print(f"[yellow]! Warning: Repair model not found at {repairer}[/yellow]")

    metadata = manager.get_image_metadata(disk_image)
    total_blocks = metadata["total_blocks"]
    reporter = ScanReporter(total_blocks)

    pbar = tqdm(total=total_blocks, desc="Scanning & Recovery")
    
    def on_progress(n):
        pbar.update(n)

    try:
        results = manager.run_full_recovery(
            disk_image, 
            output_dir, 
            on_progress=on_progress,
            reporter=reporter,
            use_genetic=genetic,
            checkpoint_path=checkpoint
        )

        pbar.close()

        console.print(f"\n[green]✓ Recovery Complete. Found {len(results)} files.[/green]")
        for res in results:
            console.print(f"  |-> [cyan]{res['filename']}[/cyan] (Type: {res['type']}, Integrity: {res['integrity']:.2f})")
        
        map_path = os.path.join(output_dir, "disk_scan_map.txt")
        reporter.save_map(map_path)
        console.print(f"[dim]Final scan map saved to {map_path}[/dim]")
        
    except Exception as e:
        pbar.close()
        logger.exception(f"Fatal Error during scan of {disk_image}")
        console.print(f"[red]Fatal Error during scan: {e}[/red]")
        raise typer.Exit(1)

@app.command()
def gui(
    disk_image: str = typer.Argument(..., help="Path to the disk image to scan"),
    output_dir: str = typer.Argument(..., help="Directory to save recovered files"),
    classifier: str = typer.Option(str(CLASSIFIER_PATH), help="Path to classifier model"),
    sequencer: str = typer.Option(str(SEQUENCER_PATH), help="Path to sequencer model"),
    genetic: bool = typer.Option(False, "--genetic", help="Use Genetic Algorithm for reassembly"),
):
    """
    🖥️ Launch the rich interactive terminal dashboard.
    """
    from src.cli_ui import UndeletionUI
    
    console.print(f"[dim]Launching dashboard for {disk_image}...[/dim]")
    ui = UndeletionUI()
    ui.run_scan(
        disk_image, 
        output_dir, 
        classifier_path=classifier, 
        sequencer_path=sequencer,
        use_genetic=genetic
    )

@app.command()
def repair(
    file_path: str = typer.Argument(..., help="Path to the file to repair"),
    file_type: str = typer.Argument(..., help="Type of file (e.g., jpeg, png, text)"),
    repairer: str = typer.Option(str(REPAIRER_PATH), help="Path to GGUF model for header repair"),
):
    """
    🩹 Use the AI model to hallucinate a missing header.
    """
    if not os.path.exists(file_path):
        console.print(f"[red]Error: File '{file_path}' not found.[/red]")
        raise typer.Exit(1)

    console.print(f"[cyan]Attempting AI header repair on {file_path} (Type: {file_type})...[/cyan]")
    manager = UndeletionManager()
    
    if not manager.enable_ai_repair(repairer):
        console.print(f"[red]Error: Repair model not found at {repairer}[/red]")
        raise typer.Exit(1)
        
    try:
        result = manager.repair_header_for_file(file_path, file_type)
        if "Successfully" in result:
            console.print(f"[green]✓ {result}[/green]")
        else:
            console.print(f"[yellow]! {result}[/yellow]")
    except Exception as e:
        console.print(f"[red]Repair failed: {e}[/red]")
        raise typer.Exit(1)

@app.command()
def mcp():
    """
    🔌 Launch the FastMCP server for automation agents.
    """
    try:
        from src.mcp_server import mcp as mcp_instance
        console.print("[dim]Initializing FastMCP server...[/dim]")
        mcp_instance.run()
    except Exception as e:
        console.print(f"[red]Failed to start MCP server: {e}[/red]")
        sys.exit(0)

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
