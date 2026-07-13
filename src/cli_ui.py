import os
import time
import sys
import signal
import numpy as np
from rich.console import Console
from rich.layout import Layout
from rich.panel import Panel
from rich.progress import Progress, SpinnerColumn, BarColumn, TextColumn
from rich.live import Live
from rich.table import Table
from rich.text import Text
from src.utils.reporter import MAP_JPEG, MAP_PNG, MAP_TEXT, MAP_DISCARDED

from src.services.manager import UndeletionManager
from src.utils.reporter import ScanReporter
from src.config import CLASSIFIER_PATH, SEQUENCER_PATH
from src.utils.logger import logger

class UndeletionUI:
    def __init__(self):
        self.console = Console()
        self.layout = self._make_layout()
        self.logs = []
        self.max_logs = 100
        self.stats = {"jpeg": 0, "png": 0, "text": 0, "discarded": 0}

    def _make_layout(self):
        layout = Layout()
        layout.split_column(
            Layout(name="header", size=3),
            Layout(name="main"),
            Layout(name="footer", size=3),
        )
        layout["main"].split_row(
            Layout(name="map"),
            Layout(name="status", size=40),
        )
        layout["status"].split_column(
            Layout(name="stats"),
            Layout(name="logs"),
        )
        return layout

    def log(self, message):
        ts = time.strftime("%H:%M:%S")
        self.logs.append(f"[{ts}] {message}")
        if len(self.logs) > self.max_logs:
            self.logs.pop(0)

    def update_stats(self, labels):
        # label_id: 1=jpeg, 2=png, 3=text
        if isinstance(labels, (int, np.integer)):
            labels = [labels]
        for label_id in labels:
            if label_id == 1:
                self.stats["jpeg"] += 1
            elif label_id == 2:
                self.stats["png"] += 1
            elif label_id == 3:
                self.stats["text"] += 1
            elif label_id == -1:
                self.stats["discarded"] += 1

    def run_scan(self, image_path, output_dir, classifier_path=CLASSIFIER_PATH, sequencer_path=SEQUENCER_PATH, use_genetic=False):
        if not os.path.exists(image_path):
            logger.error(f"UI Scan: Image not found: {image_path}")
            self.console.print(f"[red]Error: {image_path} not found.[/red]")
            return

        os.makedirs(output_dir, exist_ok=True)
        checkpoint_path = os.path.join(output_dir, ".undeletion_checkpoint.json")
        
        manager = UndeletionManager(classifier_path, sequencer_path)
        
        # Setup Progress Tracking
        metadata = manager.get_image_metadata(image_path)
        total_blocks = metadata["total_blocks"]
        reporter = ScanReporter(total_blocks, columns=40)

        progress = Progress(
            SpinnerColumn(),
            TextColumn("[progress.description]{task.description}"),
            BarColumn(),
            TextColumn("[progress.percentage]{task.percentage:>3.0f}%"),
        )
        scan_task = progress.add_task("[cyan]Scanning & Recovery...", total=total_blocks)

        # Signal handling for safe exit
        def signal_handler(sig, frame):
            self.log("Interrupt received! Saving checkpoint...")
            # Manager handles checkpointing internally if checkpoint_path is provided
            sys.exit(0)
        
        signal.signal(signal.SIGINT, signal_handler)
        signal.signal(signal.SIGTERM, signal_handler)

        is_tty = sys.stdout.isatty()
        
        def on_progress(n):
            progress.update(scan_task, advance=n)
            if not is_tty and progress.tasks[scan_task].percentage % 5 == 0:
                self.console.print(f"[*] Progress: {progress.tasks[scan_task].percentage:.1f}%")

        try:
            if is_tty:
                with Live(self.layout, refresh_per_second=4, screen=True):
                    self.layout["header"].update(Panel(f"AI-Powered Undeletion Engine | Image: {os.path.basename(image_path)}", style="bold white on blue"))
                    self.layout["footer"].update(Panel(progress, border_style="cyan"))
                    
                    # Periodic UI updates are tricky with a blocking call
                    # We'll rely on the manager's streaming and our callbacks
                    # For a richer UI, we'd need a separate thread, but this is simpler for RC1
                    
                    results = manager.run_full_recovery(
                        image_path, 
                        output_dir, 
                        on_progress=on_progress,
                        reporter=reporter,
                        use_genetic=use_genetic,
                        checkpoint_path=checkpoint_path
                    )
                    
                    # Update layout one last time
                    self._update_ui_layout(reporter, progress)
                    self.log("Scan Complete.")
                    time.sleep(2)
            else:
                self.console.print(f"[*] Running in Headless Mode for: {image_path}")
                results = manager.run_full_recovery(
                    image_path, 
                    output_dir, 
                    on_progress=on_progress,
                    reporter=reporter,
                    use_genetic=use_genetic,
                    checkpoint_path=checkpoint_path
                )
                file_count = len(results.files) if hasattr(results, "files") else len(results or [])
                self.console.print(f"[+] Recovery Complete. Found {file_count} files.")
                if hasattr(results, "healthy_count"):
                    self.console.print(
                        f"    Healthy: {results.healthy_count}, "
                        f"Corrupted: {results.corrupted_count}, "
                        f"Unrecoverable: {results.unrecoverable_count}"
                    )

            return results
            
        except Exception as e:
            logger.exception("UI Scan: Exception during recovery loop")
            self.console.print(f"[bold red]Error during recovery: {e}[/bold red]")
            return []

    def _update_ui_layout(self, reporter, progress):
        self.layout["map"].update(Panel(Text(reporter.get_progress_string(), style="green"), title="Live Disk Map"))
        
        stats_table = Table(title="File Statistics", expand=True)
        stats_table.add_column("Type", style="cyan")
        stats_table.add_column("Blocks", justify="right", style="magenta")
        
        # We need to recalculate stats from reporter.map_data
        current_stats = {"jpeg": 0, "png": 0, "text": 0, "discarded": 0}
        for byte_val in reporter.map_data:
            if byte_val == MAP_JPEG:
                current_stats["jpeg"] += 1
            elif byte_val == MAP_PNG:
                current_stats["png"] += 1
            elif byte_val == MAP_TEXT:
                current_stats["text"] += 1
            elif byte_val == MAP_DISCARDED:
                current_stats["discarded"] += 1
            
        stats_table.add_row("JPEG", str(current_stats["jpeg"]))
        stats_table.add_row("PNG", str(current_stats["png"]))
        stats_table.add_row("TEXT", str(current_stats["text"]))
        stats_table.add_row("Discarded", str(current_stats["discarded"]))
        self.layout["stats"].update(Panel(stats_table))

        log_text = Text("\n".join(self.logs))
        self.layout["logs"].update(Panel(log_text, title="Event Logs"))

if __name__ == "__main__":
    # Example usage:
    # ui = UndeletionUI()
    # ui.run_scan("data/test_disks/test_disk.img", "models/best_classifier.pth", "models/best_sequencer.pth")
    pass
