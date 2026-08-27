"""
Dashboard Page (Landing Screen + Blast Radius Monitor)
"""

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (
    QWidget, QVBoxLayout, QHBoxLayout, QLabel, QPushButton, 
    QGraphicsDropShadowEffect, QFrame
)
from src.gui.theme import get_font, SP, ACCENT, ACCENT2, TEXT_MUTED, SUCCESS, WARNING
from src.gui.widgets.stat_card import StatCard

class DashboardPage(QWidget):
    def __init__(self, parent=None):
        super().__init__(parent)
        self.layout = QVBoxLayout(self)
        self.layout.setContentsMargins(SP * 4, SP * 6, SP * 4, SP * 4)
        self.layout.setSpacing(SP * 4)
        
        self._setup_hero()
        self.layout.addStretch(1)
        self._setup_stats()
        self.layout.addSpacing(SP * 3)
        self._setup_system_health()
        self.layout.addStretch(2)

    def _setup_hero(self):
        headline = QLabel("Evidence-Guided\nReconstruction Engine")
        headline.setFont(get_font(28, bold=True))
        headline.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.layout.addWidget(headline)
        
        subtitle = QLabel("When file carving reaches its limits, Undeletion continues\nwith an auditable reconstruction phase.")
        subtitle.setFont(get_font(14))
        subtitle.setAlignment(Qt.AlignmentFlag.AlignCenter)
        subtitle.setStyleSheet(f"color: {TEXT_MUTED};")
        self.layout.addWidget(subtitle)
        
        self.layout.addSpacing(SP * 4)
        
        btn_row = QHBoxLayout()
        btn_row.setAlignment(Qt.AlignmentFlag.AlignCenter)
        
        self.btn_start = QPushButton("  Start New Scan  ")
        self.btn_start.setFont(get_font(14, bold=True))
        self.btn_start.setMinimumSize(220, 50)
        self.btn_start.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_start.setStyleSheet(f"""
            QPushButton {{
                background: qlineargradient(x1:0, y1:0, x2:1, y2:0, stop:0 {ACCENT}, stop:1 {ACCENT2});
                color: #111;
                border: none;
                border-radius: {SP}px;
                font-weight: bold;
            }}
            QPushButton:hover {{
                background: {ACCENT};
            }}
        """)
        
        shadow = QGraphicsDropShadowEffect()
        shadow.setBlurRadius(20)
        shadow.setOffset(0, 4)
        shadow.setColor(Qt.GlobalColor.black)
        self.btn_start.setGraphicsEffect(shadow)
        
        btn_row.addWidget(self.btn_start)
        self.layout.addLayout(btn_row)

    def _setup_stats(self):
        row = QHBoxLayout()
        row.setSpacing(SP * 3)
        row.setAlignment(Qt.AlignmentFlag.AlignCenter)
        
        self.stat_images = StatCard("Images Recovered", "0")
        self.stat_docs = StatCard("Documents Recovered", "0")
        self.stat_success = StatCard("Average Integrity", "0%")
        
        for c in (self.stat_images, self.stat_docs, self.stat_success):
            c.setFixedSize(220, 100)
            row.addWidget(c)
            
        self.layout.addLayout(row)

    def _setup_system_health(self):
        frame = QFrame()
        frame.setStyleSheet("""
            QFrame {
                background-color: #1B1C1E;
                border: 1px solid #2A2B2E;
                border-radius: 8px;
                padding: 8px;
            }
        """)
        frame_layout = QVBoxLayout(frame)
        frame_layout.setContentsMargins(SP * 2, SP * 2, SP * 2, SP * 2)
        frame_layout.setSpacing(SP)
        
        title = QLabel("System Health")
        title.setFont(get_font(14, bold=True))
        frame_layout.addWidget(title)
        
        row = QHBoxLayout()
        row.setSpacing(SP * 4)
        
        self.lbl_workers = QLabel("Workers: —")
        self.lbl_workers.setFont(get_font(12))
        row.addWidget(self.lbl_workers)
        
        self.lbl_throughput = QLabel("Throughput: —")
        self.lbl_throughput.setFont(get_font(12))
        row.addWidget(self.lbl_throughput)
        
        self.lbl_memory = QLabel("Memory: —")
        self.lbl_memory.setFont(get_font(12))
        row.addWidget(self.lbl_memory)
        
        self.lbl_blast = QLabel("Blast Radius: 0")
        self.lbl_blast.setFont(get_font(12, bold=True))
        self.lbl_blast.setStyleSheet(f"color: {SUCCESS};")
        row.addWidget(self.lbl_blast)
        
        row.addStretch(1)
        frame_layout.addLayout(row)
        
        self.layout.addWidget(frame)

    def update_system_health(self, workers_alive: int, workers_total: int,
                              throughput: float, memory_mb: float):
        self.lbl_workers.setText(f"Workers: {workers_alive}/{workers_total}")
        color = SUCCESS if workers_alive == workers_total else WARNING
        self.lbl_workers.setStyleSheet(f"color: {color};")
        
        self.lbl_throughput.setText(f"Throughput: {throughput:.0f} blocks/s")
        self.lbl_memory.setText(f"Memory: {memory_mb:.0f}MB")
        
        if workers_alive < workers_total:
            self.lbl_blast.setText("Blast Radius: 1")
            self.lbl_blast.setStyleSheet(f"color: {WARNING};")
        else:
            self.lbl_blast.setText("Blast Radius: 0")
            self.lbl_blast.setStyleSheet(f"color: {SUCCESS};")
