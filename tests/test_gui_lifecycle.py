"""
GUI lifecycle tests (close / tray / pause / cancel).

Requires PySide6 + pytest-qt. CI/local:
  QT_QPA_PLATFORM=offscreen pytest tests/test_gui_lifecycle.py -q
"""

from __future__ import annotations

import os
from unittest.mock import MagicMock

import pytest
from PySide6.QtGui import QCloseEvent
from PySide6.QtWidgets import QMessageBox, QSystemTrayIcon

# Offscreen platform before QApplication (pytest-qt creates app via qtbot/qapp)
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

pytest.importorskip("pytestqt")
from src.gui.main_window import MainWindow
from src.gui.bridge import ScanWorker

pytestmark = pytest.mark.gui


@pytest.fixture
def main_window(qtbot, monkeypatch):
    """MainWindow without real system tray (predictable close path)."""
    monkeypatch.setattr(QSystemTrayIcon, "isSystemTrayAvailable", staticmethod(lambda: False))
    win = MainWindow()
    qtbot.addWidget(win)
    win.show()
    qtbot.waitExposed(win)
    return win


def test_main_window_starts_on_dashboard(main_window):
    assert main_window.windowTitle() == "Undeletion AI Engine"
    assert main_window.stack.currentIndex() == 0
    assert main_window.worker is None


def test_close_without_scan_no_tray_accepts(main_window, qtbot):
    """Without tray, close with no active scan must accept and exit cleanly."""
    assert main_window.tray_icon is None or not QSystemTrayIcon.isSystemTrayAvailable()
    event = QCloseEvent()
    main_window.closeEvent(event)
    assert event.isAccepted()


def test_close_without_scan_tray_minimize(qtbot, monkeypatch):
    """With tray, Minimize to tray hides window and ignores close."""
    monkeypatch.setattr(QSystemTrayIcon, "isSystemTrayAvailable", staticmethod(lambda: True))

    # Force tray path even if DE has no tray in offscreen
    win = MainWindow()
    qtbot.addWidget(win)
    if win.tray_icon is None:
        win.tray_icon = QSystemTrayIcon(win)
        win.tray_icon.show()

    # Auto-click first custom button (Minimize to tray)
    def auto_exec(self):
        # AcceptRole button was added first
        for btn in self.buttons():
            if self.buttonRole(btn) == QMessageBox.ButtonRole.AcceptRole:
                self.done(self.standardButton(btn) if False else 0)
                btn.click()
                return 0
        return 0

    clicks = {"minimize": False}

    original_exec = QMessageBox.exec

    def fake_exec(self):
        for btn in self.buttons():
            if "Minimize" in btn.text():
                clicks["minimize"] = True
                self.done(0)
                # Simulate choosing minimize: set clickedButton
                self._test_clicked = btn
                return
        return original_exec(self)

    monkeypatch.setattr(QMessageBox, "exec", fake_exec)
    monkeypatch.setattr(QMessageBox, "clickedButton", lambda self: getattr(self, "_test_clicked", None))

    event = QCloseEvent()
    win.closeEvent(event)
    assert clicks["minimize"] is True
    assert not event.isAccepted()
    assert win.isHidden() or not win.isVisible()


def test_close_without_scan_tray_quit(qtbot, monkeypatch):
    monkeypatch.setattr(QSystemTrayIcon, "isSystemTrayAvailable", staticmethod(lambda: True))
    win = MainWindow()
    qtbot.addWidget(win)
    if win.tray_icon is None:
        win.tray_icon = QSystemTrayIcon(win)
        win.tray_icon.show()

    def fake_exec(self):
        for btn in self.buttons():
            if btn.text() == "Quit":
                self._test_clicked = btn
                self.done(0)
                return
        self.done(0)

    monkeypatch.setattr(QMessageBox, "exec", fake_exec)
    monkeypatch.setattr(QMessageBox, "clickedButton", lambda self: getattr(self, "_test_clicked", None))

    event = QCloseEvent()
    win.closeEvent(event)
    assert event.isAccepted()


def test_close_with_running_scan_cancel_dialog_no_tray(main_window, monkeypatch):
    """Active scan + no tray: Yes quits and cancels worker."""
    worker = MagicMock()
    worker.isRunning.return_value = True
    main_window.worker = worker

    monkeypatch.setattr(
        QMessageBox,
        "question",
        staticmethod(lambda *a, **k: QMessageBox.StandardButton.Yes),
    )
    event = QCloseEvent()
    main_window.closeEvent(event)
    assert event.isAccepted()
    worker.cancel.assert_called()
    assert main_window.worker is None


def test_close_with_running_scan_user_aborts_exit(main_window, monkeypatch):
    worker = MagicMock()
    worker.isRunning.return_value = True
    main_window.worker = worker
    monkeypatch.setattr(
        QMessageBox,
        "question",
        staticmethod(lambda *a, **k: QMessageBox.StandardButton.No),
    )
    event = QCloseEvent()
    main_window.closeEvent(event)
    assert not event.isAccepted()
    worker.cancel.assert_not_called()
    assert main_window.worker is worker


def test_cancel_scan_confirms_and_returns_to_new_scan(main_window, monkeypatch, qtbot):
    worker = MagicMock()
    worker.isRunning.return_value = False
    main_window.worker = worker
    monkeypatch.setattr(
        QMessageBox,
        "question",
        staticmethod(lambda *a, **k: QMessageBox.StandardButton.Yes),
    )
    main_window._cancel_scan()
    worker.cancel.assert_called_once()
    assert main_window.worker is None
    assert main_window.stack.currentIndex() == 1  # New Scan page


def test_pause_toggle_and_auto_resume_ui(main_window, qtbot, monkeypatch):
    worker = ScanWorker(
        manager=MagicMock(),
        image_path="/tmp/x",
        output_dir="/tmp/y",
        max_pause_sec=1,
    )
    main_window.worker = worker
    main_window.worker.pause_auto_resumed.connect(main_window._on_pause_auto_resumed)

    main_window.page_scan_progress.btn_pause.setChecked(True)
    main_window._toggle_pause(True)
    assert worker.is_paused is True
    assert "Resume" in main_window.page_scan_progress.btn_pause.text()

    # Suppress modal warning
    monkeypatch.setattr(QMessageBox, "warning", staticmethod(lambda *a, **k: QMessageBox.StandardButton.Ok))
    main_window._on_pause_auto_resumed("Pause exceeded 1s limit. Auto-resuming.")
    assert main_window.page_scan_progress.btn_pause.isChecked() is False
    assert main_window.page_scan_progress.btn_pause.text() == "Pause"


def test_show_and_raise(main_window, qtbot):
    main_window.hide()
    main_window.show_and_raise()
    assert main_window.isVisible()


def test_force_quit_cancels_worker(main_window, monkeypatch):
    worker = MagicMock()
    worker.isRunning.return_value = True
    main_window.worker = worker
    quits = []
    monkeypatch.setattr("src.gui.main_window.QApplication.quit", lambda: quits.append(1))
    main_window._force_quit()
    worker.cancel.assert_called()
    assert quits == [1]
