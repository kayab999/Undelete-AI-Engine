"""
Main Window for Undeletion AI Engine GUI.
"""

import sys
import os
import subprocess
from PySide6.QtGui import QIcon
from PySide6.QtWidgets import (
    QApplication, QMainWindow, QWidget, QHBoxLayout, QStackedWidget, QMessageBox
)

from src.gui.theme import apply_dark_theme
from src.gui.widgets.sidebar import Sidebar
from src.gui.pages.dashboard import DashboardPage
from src.gui.pages.new_scan import NewScanPage
from src.gui.pages.scan_progress import ScanProgressPage
from src.gui.pages.results import ResultsPage
from src.gui.pages.settings import SettingsPage
from src.gui.bridge import ScanWorker, ResurrectWorker
from src.config import REPAIRER_PATH
from src.gui.dialogs import MarkdownDialog
from src.services.manager import UndeletionManager
from src.utils.logger import logger
from PySide6.QtWidgets import QMenu, QSystemTrayIcon
from PySide6.QtGui import QAction

class MainWindow(QMainWindow):
    def __init__(self):
        super().__init__()
        self.setWindowTitle("Undeletion AI Engine")
        self.resize(1100, 700)
        
        # Setup Menu Bar
        self._setup_menu()
        
        # Load Application Icon
        icon_path = os.path.join(os.path.dirname(__file__), "assets", "icons", "undeletion-icon.png")
        self.tray_icon = None
        if os.path.exists(icon_path):
            self.setWindowIcon(QIcon(icon_path))
            
            if QSystemTrayIcon.isSystemTrayAvailable():
                self.tray_icon = QSystemTrayIcon(self)
                self.tray_icon.setIcon(QIcon(icon_path))
                self.tray_icon.setToolTip("Undeletion AI Engine")
                
                # Tray Context Menu
                self.tray_menu = QMenu()
                show_action = QAction("Show Dashboard", self)
                show_action.triggered.connect(self.show_and_raise)
                self.tray_menu.addAction(show_action)
                
                self.tray_menu.addSeparator()
                
                quit_action = QAction("Exit Application", self)
                quit_action.triggered.connect(self._force_quit)
                self.tray_menu.addAction(quit_action)
                
                self.tray_icon.setContextMenu(self.tray_menu)
                self.tray_icon.activated.connect(self._tray_activated)
                self.tray_icon.show()
                logger.debug("System tray icon initialized with context menu.")
            else:
                logger.warning("System tray is not available on this system.")
        
        # Central widget and main layout
        central = QWidget()
        self.setCentralWidget(central)
        main_layout = QHBoxLayout(central)
        main_layout.setContentsMargins(0, 0, 0, 0)
        main_layout.setSpacing(0)
        
        # Sidebar
        self.sidebar = Sidebar()
        self.sidebar.page_changed.connect(self._change_page)
        main_layout.addWidget(self.sidebar)
        
        # Stacked Pages
        self.stack = QStackedWidget()
        main_layout.addWidget(self.stack, 1)
        
        # Initialize Pages
        self.page_dashboard = DashboardPage()
        self.page_new_scan = NewScanPage()
        self.page_scan_progress = ScanProgressPage()
        self.page_results = ResultsPage()
        self.page_settings = SettingsPage()
        
        self.stack.addWidget(self.page_dashboard)
        self.stack.addWidget(self.page_new_scan)
        self.stack.addWidget(self.page_scan_progress)
        self.stack.addWidget(self.page_results)
        self.stack.addWidget(self.page_settings)
        
        # Connections
        self.page_dashboard.btn_start.clicked.connect(lambda: self.sidebar.set_active_page(1))
        self.page_new_scan.scan_requested.connect(self._start_scan)
        self.page_scan_progress.btn_cancel.clicked.connect(self._cancel_scan)
        self.page_scan_progress.btn_pause.toggled.connect(self._toggle_pause)
        self.page_results.btn_open.clicked.connect(self._open_output_dir)
        self.page_results.btn_resurrect.clicked.connect(self._start_resurrect)
        
        # Worker state
        self.worker = None
        self.resurrect_worker = None
        self.manager = None
        self.output_dir = ""
        self._enable_repair = True
        
        # Set initial page
        self.sidebar.set_active_page(0)

    def _setup_menu(self):
        """Build the menu bar."""
        menubar = self.menuBar()
        
        # Help Menu
        help_menu = menubar.addMenu("&Help")
        
        about_act = help_menu.addAction("About Undeletion AI Engine...")
        about_act.triggered.connect(self._show_about)
        
        manual_act = help_menu.addAction("User Technical Manual...")
        manual_act.triggered.connect(self._show_manual)

    def _show_about(self):
        """Show the About dialog rendering README.md."""
        readme_path = os.path.join(os.path.dirname(__file__), "..", "..", "README.md")
        dlg = MarkdownDialog("About Undeletion AI Engine", readme_path, self)
        dlg.exec()

    def _show_manual(self):
        """Show the User Manual dialog rendering USER_MANUAL.md."""
        manual_path = os.path.join(os.path.dirname(__file__), "..", "..", "USER_MANUAL.md")
        dlg = MarkdownDialog("User Technical Manual", manual_path, self)
        dlg.exec()

    def _change_page(self, index: int):
        self.stack.setCurrentIndex(index)

    def _start_scan(self, image_path: str, output_dir: str, use_genetic: bool = False, enable_repair: bool = True):
        self.output_dir = output_dir
        self._enable_repair = enable_repair
        
        try:
            self.manager = UndeletionManager()
            if enable_repair:
                self.manager.enable_ai_repair(REPAIRER_PATH)
        except Exception as e:
            QMessageBox.critical(self, "Initialization Error", f"Failed to initialize Manager:\n{e}")
            return
            
        self.worker = ScanWorker(self.manager, image_path, output_dir, use_genetic=use_genetic)
        self.worker.started_scan.connect(self._on_scan_started)
        self.worker.progress_update.connect(self.page_scan_progress.update_progress)
        self.worker.scan_completed.connect(self._on_scan_completed)
        self.worker.scan_error.connect(self._on_scan_error)
        self.worker.pause_auto_resumed.connect(self._on_pause_auto_resumed)
        self.worker.finished.connect(self._on_worker_finished)
        
        self.worker.start()
        self.sidebar.set_active_page(2)

    def _on_scan_started(self, total_blocks: int):
        self.page_scan_progress.reset_for_scan(total_blocks)

    def _on_scan_completed(self, results):
        count = len(results.files) if hasattr(results, "files") else len(results or [])
        self.page_results.load_results(results)
        self.sidebar.set_active_page(3)
        self.page_dashboard.stat_success.set_value(f"{count}")
        self.worker = None

    def _start_resurrect(self):
        if not self.manager or not self.output_dir:
            QMessageBox.warning(self, "Resurrect", "No recovery session available.")
            return
        self.page_results.btn_resurrect.setEnabled(False)
        self.resurrect_worker = ResurrectWorker(
            self.manager,
            self.output_dir,
            rules_only=not self._enable_repair,
        )
        self.resurrect_worker.resurrect_completed.connect(self._on_resurrect_completed)
        self.resurrect_worker.resurrect_error.connect(self._on_resurrect_error)
        self.resurrect_worker.start()

    def _on_resurrect_completed(self, response):
        QMessageBox.information(
            self,
            "Resurrection Complete",
            f"Resurrected {response.resurrected}/{response.attempted} files.\n"
            f"{response.still_broken} still broken.",
        )
        self.page_results.btn_resurrect.setEnabled(response.still_broken > 0)
        # P2-17: refresh results listing after resurrect (resurrected/still_broken buckets)
        try:
            if self.manager and self.output_dir:
                # Reload the original RecoverResponse to keep healthy/corrupted counts,
                # then also update from disk listing if available
                refreshed = self.manager.reassembly._load_recover_response(self.output_dir)
                if refreshed:
                    self.page_results.load_results(refreshed)
                # Also log listing for audit
                listing = self.manager.list_recovered_files(self.output_dir)
                logger.info(
                    f"Post-resurrect listing: healthy={len(listing.healthy)} corrupted={len(listing.corrupted)} "
                    f"resurrected={len(listing.resurrected)} still_broken={len(listing.still_broken)}"
                )
        except Exception as e:
            logger.warning(f"Failed to refresh results after resurrect: {e}")
        self.resurrect_worker = None

    def _on_resurrect_error(self, err: str):
        QMessageBox.critical(self, "Resurrect Error", err)
        self.page_results.btn_resurrect.setEnabled(True)
        self.resurrect_worker = None

    def _on_scan_error(self, err: str):
        QMessageBox.critical(self, "Scan Error", f"An error occurred during recovery:\n{err}")
        self.sidebar.set_active_page(1)
        self.worker = None

    def _on_worker_finished(self):
        """Handle worker thread termination — detects unexpected crashes (P2-18)."""
        if self.worker is None:
            return
        if self.worker.isRunning():
            return
        if self.worker.is_cancelled:
            return
        # If no progress, worker likely failed before emitting; _on_scan_error will handle
        try:
            val = self.page_scan_progress.progress.value() if hasattr(self.page_scan_progress, "progress") else 0
        except Exception:
            val = 0
        if not val:
            return
        
        last = self.worker.get_last_progress()
        if last and last[0] > 0:
            logger.warning(f"ScanWorker terminated unexpectedly at block {last[0]}. Forensic integrity cannot be guaranteed.")
            # P2-18: do not show "Recovery Complete" with empty results on crash
            self._on_scan_error(f"Scan terminated unexpectedly at block {last[0]}. Forensic integrity cannot be guaranteed. Check logs and retry.")
        self.worker = None

    def _cancel_scan(self):
        reply = QMessageBox.question(self, "Cancel Recovery", "Are you sure you want to cancel the recovery process?", QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No)
        if reply == QMessageBox.StandardButton.Yes and self.worker:
            self.worker.cancel()
            # Cooperative cancel only — never QThread.terminate() (P1-7: flock leak)
            self.worker.wait(8000)
            if self.worker.isRunning():
                logger.warning("ScanWorker still running after cancel; waiting for checkpoint and pipeline drain.")
                self.worker.wait(4000)
            self.worker = None
            self.sidebar.set_active_page(1)

    def _toggle_pause(self, checked: bool):
        if self.worker:
            if checked:
                self.worker.pause()
                self.page_scan_progress.btn_pause.setText("Resume")
            else:
                self.worker.resume()
                self.page_scan_progress.btn_pause.setText("Pause")

    def _on_pause_auto_resumed(self, message: str):
        """SF-3: pause budget exhausted — keep UI toggle in sync with worker state."""
        self.page_scan_progress.btn_pause.blockSignals(True)
        self.page_scan_progress.btn_pause.setChecked(False)
        self.page_scan_progress.btn_pause.setText("Pause")
        self.page_scan_progress.btn_pause.blockSignals(False)
        QMessageBox.warning(
            self,
            "Pause Limit Reached",
            f"{message}\n\nLong pauses can kill background workers and invalidate the scan.",
        )

    def _open_output_dir(self):
        if os.path.exists(self.output_dir):
            if sys.platform == "win32":
                os.startfile(self.output_dir)
            elif sys.platform == "darwin":
                subprocess.Popen(["open", self.output_dir])
            else:
                subprocess.Popen(["xdg-open", self.output_dir])

    def show_and_raise(self):
        self.show()
        self.raise_()
        self.activateWindow()

    def _tray_activated(self, reason):
        if self.tray_icon and reason == QSystemTrayIcon.ActivationReason.Trigger:
            self.show_and_raise()

    def _force_quit(self):
        logger.info("Forced quit from tray menu.")
        self._force_cancel_and_exit()
        QApplication.quit()

    def _force_cancel_and_exit(self):
        """Cancel scan without confirmation dialog. Used by closeEvent and tray exit."""
        if self.worker:
            logger.info("Force cancelling active scan for exit.")
            self.worker.cancel()
            # P1-7: never terminate — wait for cooperative exit and flock release
            self.worker.wait(8000)
            if self.worker.isRunning():
                logger.warning("ScanWorker still running after force cancel; waiting additional time for cleanup.")
                self.worker.wait(4000)
            # Also join resurrect worker if active (GUI-2)
            if self.resurrect_worker and self.resurrect_worker.isRunning():
                logger.info("Waiting for ResurrectWorker to finish.")
                self.resurrect_worker.wait(5000)
            self.worker = None

    def closeEvent(self, event):
        """Override close event to minimize to tray if a scan is active."""
        if self.worker and self.worker.isRunning():
            if self.tray_icon and QSystemTrayIcon.isSystemTrayAvailable():
                reply = QMessageBox.question(
                    self, "Scan in Progress",
                    "A recovery scan is currently running.\n\nDo you want to minimize to the system tray? (Selecting 'No' will terminate the scan and exit)",
                    QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No | QMessageBox.StandardButton.Cancel
                )
                
                if reply == QMessageBox.StandardButton.Yes:
                    self.hide()
                    self.tray_icon.showMessage(
                        "Undeletion AI",
                        "Scanning is continuing in the background.",
                        QSystemTrayIcon.MessageIcon.Information, 2000
                    )
                    event.ignore()
                    logger.info("Window hidden, scan continues in background.")
                elif reply == QMessageBox.StandardButton.No:
                    logger.info("Exiting application during active scan.")
                    self._force_cancel_and_exit()
                    event.accept()
                else:
                    event.ignore()
            else:
                reply = QMessageBox.question(
                    self, "Scan in Progress",
                    "A recovery scan is currently running. Exiting now will terminate the scan.\n\nAre you sure you want to exit?",
                    QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No
                )
                if reply == QMessageBox.StandardButton.Yes:
                    logger.info("Exiting application during active scan (no tray).")
                    self._force_cancel_and_exit()
                    event.accept()
                else:
                    event.ignore()
        else:
            # No active scan: explicit minimize-vs-quit when tray is usable (no silent ghost).
            tray_ok = bool(
                self.tray_icon
                and QSystemTrayIcon.isSystemTrayAvailable()
                and self.tray_icon.isVisible()
            )
            if not tray_ok:
                logger.info("Standard application exit (no usable tray).")
                event.accept()
                return

            box = QMessageBox(self)
            box.setWindowTitle("Close Undeletion")
            box.setText("The application can stay in the system tray or quit completely.")
            minimize_btn = box.addButton("Minimize to tray", QMessageBox.ButtonRole.AcceptRole)
            quit_btn = box.addButton("Quit", QMessageBox.ButtonRole.DestructiveRole)
            box.addButton(QMessageBox.StandardButton.Cancel)
            box.exec()
            clicked = box.clickedButton()
            if clicked == minimize_btn:
                self.hide()
                self.tray_icon.showMessage(
                    "Undeletion AI",
                    "Still running in the system tray. Use tray menu to Exit.",
                    QSystemTrayIcon.MessageIcon.Information,
                    2500,
                )
                event.ignore()
                logger.info("Window minimized to tray (explicit).")
                return
            if clicked == quit_btn:
                logger.info("Explicit quit from close dialog.")
                self._force_cancel_and_exit()
                event.accept()
                return
            event.ignore()


def launch():
    app = QApplication(sys.argv)
    
    # Apply theme early
    apply_dark_theme(app)
    
    window = MainWindow()
    
    # Ensure application quits when window is closed IF tray is not used
    if not window.tray_icon or not QSystemTrayIcon.isSystemTrayAvailable():
        app.setQuitOnLastWindowClosed(True)
    else:
        app.setQuitOnLastWindowClosed(False)
    window.show()
    sys.exit(app.exec())

if __name__ == "__main__":
    launch()
