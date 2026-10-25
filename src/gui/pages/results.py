"""
Results Page.
Displays the recovered files in a table.
"""

from PySide6.QtCore import Qt, Signal
from PySide6.QtWidgets import (
    QWidget, QVBoxLayout, QHBoxLayout, QLabel, QPushButton,
    QTableWidget, QTableWidgetItem, QHeaderView,
)
from src.gui.theme import get_font, SP, BG_SURFACE, SUCCESS
from src.models.ipc_contracts import FileListingResponse, RecoverResponse

class ResultsPage(QWidget):
    resurrect_requested = Signal()

    def __init__(self, parent=None):
        super().__init__(parent)
        self._corrupted_count = 0
        self.layout = QVBoxLayout(self)
        self.layout.setContentsMargins(SP * 4, SP * 4, SP * 4, SP * 4)
        self.layout.setSpacing(SP * 2)
        
        self._setup_header()
        self._setup_table()
        self._setup_actions()

    def _setup_header(self):
        self.lbl_title = QLabel("Recovery Complete")
        self.lbl_title.setFont(get_font(24, bold=True))
        self.lbl_title.setStyleSheet(f"color: {SUCCESS};")
        self.layout.addWidget(self.lbl_title)
        
        self.lbl_summary = QLabel("Found 0 files.")
        self.lbl_summary.setFont(get_font(14))
        self.layout.addWidget(self.lbl_summary)

    def _setup_table(self):
        self.table = QTableWidget()
        self.table.setColumnCount(4)
        self.table.setHorizontalHeaderLabels(["Filename", "Type", "Bucket", "Integrity Score"])
        self.table.horizontalHeader().setSectionResizeMode(0, QHeaderView.ResizeMode.Stretch)
        self.table.setStyleSheet(f"""
            QTableWidget {{
                background-color: {BG_SURFACE};
                border: 1px solid #2A2B2E;
                border-radius: 8px;
                gridline-color: #2A2B2E;
            }}
            QHeaderView::section {{
                background-color: #1B1C1E;
                padding: {SP}px;
                border: none;
                border-bottom: 1px solid #2A2B2E;
            }}
        """)
        self.table.setEditTriggers(QTableWidget.EditTrigger.NoEditTriggers)
        self.table.setSelectionBehavior(QTableWidget.SelectionBehavior.SelectRows)
        self.table.setShowGrid(False)
        self.layout.addWidget(self.table)

    def _setup_actions(self):
        row = QHBoxLayout()
        row.addStretch(1)
        
        self.btn_resurrect = QPushButton("Resurrect Corrupted Files")
        self.btn_resurrect.setFont(get_font(12, bold=True))
        self.btn_resurrect.setEnabled(False)
        self.btn_resurrect.setStyleSheet(f"""
            QPushButton {{
                background: {SUCCESS};
                color: #111;
                border: none;
                border-radius: {SP}px;
                padding: {SP}px {SP*2}px;
            }}
            QPushButton:disabled {{
                background: #2A2B2E;
                color: #888;
            }}
        """)
        row.addWidget(self.btn_resurrect)

        self.btn_open = QPushButton("Open Output Folder")
        self.btn_open.setFont(get_font(12, bold=True))
        self.btn_open.setStyleSheet(f"""
            QPushButton {{
                background: #2A2B2E;
                color: #FFF;
                border: none;
                border-radius: {SP}px;
                padding: {SP}px {SP*2}px;
            }}
            QPushButton:hover {{
                background: #3A3B3E;
            }}
        """)
        row.addWidget(self.btn_open)
        
        self.layout.addLayout(row)

    def load_results(self, results):
        if isinstance(results, RecoverResponse):
            files = results.files
            self._corrupted_count = results.corrupted_count
            summary = (
                f"Recovered {len(files)} files — "
                f"healthy: {results.healthy_count}, "
                f"corrupted: {results.corrupted_count}, "
                f"unrecoverable: {results.unrecoverable_count}"
            )
        elif isinstance(results, FileListingResponse):
            files = [
                *results.healthy,
                *results.corrupted,
                *results.unrecoverable,
                *results.resurrected,
                *results.still_broken,
            ]
            self._corrupted_count = len(results.corrupted) + len(results.still_broken)
            summary = (
                f"Current output — {len(files)} files: "
                f"healthy {len(results.healthy)}, "
                f"corrupted {len(results.corrupted)}, "
                f"unrecoverable {len(results.unrecoverable)}, "
                f"resurrected {len(results.resurrected)}, "
                f"still broken {len(results.still_broken)}"
            )
        else:
            files = results or []
            self._corrupted_count = sum(1 for r in files if r.get("integrity", 1) < 0.85)
            summary = f"Recovered {len(files)} files."

        self.lbl_summary.setText(summary)
        self.btn_resurrect.setEnabled(self._corrupted_count > 0)
        self.table.setRowCount(len(files))

        for row, res in enumerate(files):
            if hasattr(res, "filename"):
                fname = QTableWidgetItem(res.filename)
                ftype_text = getattr(res, "type", getattr(res, "file_type", "unknown"))
                ftype = QTableWidgetItem(ftype_text)
                bucket = QTableWidgetItem(res.bucket)
                score_val = res.integrity
            else:
                fname = QTableWidgetItem(res.get("filename", "unknown"))
                ftype = QTableWidgetItem(res.get("type", "unknown"))
                bucket = QTableWidgetItem(res.get("bucket", "unknown"))
                score_val = res.get("integrity", 0.0)

            score_str = f"{score_val:.2%}"
            score_item = QTableWidgetItem(score_str)

            if score_val >= 0.7:
                score_item.setForeground(Qt.GlobalColor.green)
            elif score_val >= 0.3:
                score_item.setForeground(Qt.GlobalColor.yellow)
            else:
                score_item.setForeground(Qt.GlobalColor.red)

            self.table.setItem(row, 0, fname)
            self.table.setItem(row, 1, ftype)
            self.table.setItem(row, 2, bucket)
            self.table.setItem(row, 3, score_item)
