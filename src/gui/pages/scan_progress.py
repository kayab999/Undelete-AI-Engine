"""
Scan Progress Page.
Shows live disk mapping and progress.
"""

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (
    QWidget, QVBoxLayout, QHBoxLayout, QLabel, QPushButton, 
    QProgressBar
)
from src.gui.theme import get_font, SP, ACCENT, ACCENT2, TEXT_MUTED, DANGER
from src.gui.widgets.disk_map import DiskMapWidget

class ScanProgressPage(QWidget):
    def __init__(self, parent=None):
        super().__init__(parent)
        self.layout = QVBoxLayout(self)
        self.layout.setContentsMargins(SP * 4, SP * 4, SP * 4, SP * 4)
        self.layout.setSpacing(SP * 2)
        
        self._setup_header()
        self._setup_progress()
        self._setup_disk_map()
        self._setup_stats()
        self.layout.addStretch(1)
        self._setup_actions()

    def _setup_header(self):
        self.lbl_title = QLabel("Analyzing Disk Blocks...")
        self.lbl_title.setFont(get_font(20, bold=True))
        self.layout.addWidget(self.lbl_title)
        
        self.lbl_status = QLabel("Reading physical sectors and classifying fragments.")
        self.lbl_status.setStyleSheet(f"color: {TEXT_MUTED};")
        self.layout.addWidget(self.lbl_status)

    def _setup_progress(self):
        self.progress = QProgressBar()
        self.progress.setFixedHeight(24)
        self.progress.setTextVisible(True)
        self.progress.setStyleSheet(f"""
            QProgressBar {{
                border: none;
                border-radius: 4px;
                background: #232426;
                text-align: center;
                color: #E6E6E6;
                font-weight: bold;
            }}
            QProgressBar::chunk {{
                border-radius: 4px;
                background: qlineargradient(x1:0, y1:0, x2:1, y2:0, stop:0 {ACCENT}, stop:1 {ACCENT2});
            }}
        """)
        self.layout.addWidget(self.progress)
        self.layout.addSpacing(SP)

    def _setup_disk_map(self):
        lbl = QLabel("Live Physical Map")
        lbl.setFont(get_font(14, bold=True))
        self.layout.addWidget(lbl)
        
        self.disk_map = DiskMapWidget()
        self.layout.addWidget(self.disk_map)
        
        # Legend
        legend = QHBoxLayout()
        legend.setSpacing(SP * 2)
        legend.setAlignment(Qt.AlignmentFlag.AlignCenter)
        
        items = [
            ("Cyan", "JPEG"),
            ("Green", "PNG"),
            ("Yellow", "Text"),
            ("Red", "Discarded")
        ]
        
        for color, name in items:
            legend_label = QLabel(f"● {name}")
            legend_label.setFont(get_font(11))
            legend_label.setStyleSheet(f"color: {color.lower()};")
            legend.addWidget(legend_label)
            
        self.layout.addLayout(legend)

    def _setup_stats(self):
        row = QHBoxLayout()
        self.lbl_jpeg = QLabel("JPEG: 0")
        self.lbl_png = QLabel("PNG: 0")
        self.lbl_text = QLabel("Text: 0")
        
        for stat_label in (self.lbl_jpeg, self.lbl_png, self.lbl_text):
            stat_label.setFont(get_font(12))
            row.addWidget(stat_label)
            
        row.addStretch(1)
        self.layout.addLayout(row)

    def _setup_actions(self):
        row = QHBoxLayout()
        
        self.btn_cancel = QPushButton("Cancel Recovery")
        self.btn_cancel.setStyleSheet(f"""
            QPushButton {{
                background-color: transparent;
                color: {DANGER};
                border: 1px solid {DANGER};
                border-radius: {SP}px;
                padding: {SP}px {SP*2}px;
            }}
            QPushButton:hover {{
                background-color: rgba(255, 107, 107, 0.1);
            }}
        """)
        row.addWidget(self.btn_cancel)
        
        row.addStretch(1)
        
        self.btn_pause = QPushButton("Pause")
        self.btn_pause.setStyleSheet(f"""
            QPushButton {{
                background-color: #2A2B2E;
                color: #FFF;
                border: none;
                border-radius: {SP}px;
                padding: {SP}px {SP*2}px;
            }}
        """)
        self.btn_pause.setCheckable(True)
        row.addWidget(self.btn_pause)
        
        self.layout.addLayout(row)

    def reset_for_scan(self, total_blocks: int):
        self.progress.setRange(0, total_blocks)
        self.progress.setValue(0)
        self.disk_map.init_map(total_blocks)
        self.lbl_jpeg.setText("JPEG: 0")
        self.lbl_png.setText("PNG: 0")
        self.lbl_text.setText("Text: 0")
        self.btn_pause.setChecked(False)
        self.btn_pause.setText("Pause")

    def update_progress(self, processed: int, map_data: bytearray, jpeg: int, png: int, text: int):
        self.progress.setValue(processed)
        self.disk_map.update_map(map_data)
        self.lbl_jpeg.setText(f"JPEG: {jpeg}")
        self.lbl_png.setText(f"PNG: {png}")
        self.lbl_text.setText(f"Text: {text}")
