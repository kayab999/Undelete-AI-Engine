"""
Results Page.
Displays the recovered files in a table.
"""

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (
    QWidget, QVBoxLayout, QHBoxLayout, QLabel, QPushButton, 
    QTableWidget, QTableWidgetItem, QHeaderView
)
from src.gui.theme import get_font, SP, BG_SURFACE, SUCCESS

class ResultsPage(QWidget):
    def __init__(self, parent=None):
        super().__init__(parent)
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
        self.table.setColumnCount(3)
        self.table.setHorizontalHeaderLabels(["Filename", "Type", "Integrity Score"])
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

    def load_results(self, results: list):
        self.lbl_summary.setText(f"Recovered {len(results)} files.")
        self.table.setRowCount(len(results))
        
        for row, res in enumerate(results):
            fname = QTableWidgetItem(res.get("filename", "unknown"))
            ftype = QTableWidgetItem(res.get("type", "unknown"))
            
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
            self.table.setItem(row, 2, score_item)
