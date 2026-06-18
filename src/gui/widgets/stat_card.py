"""
Reusable Stat Card Widget for the Dashboard and Scan pages.
"""

from PySide6.QtCore import Qt
from PySide6.QtWidgets import QFrame, QVBoxLayout, QLabel
from src.gui.theme import BG_SURFACE, get_font, SP

class StatCard(QFrame):
    """A single stat card for displaying metrics."""

    def __init__(self, label: str, value: str = "—", parent=None):
        super().__init__(parent)
        self.setObjectName("statCard")
        layout = QVBoxLayout(self)
        layout.setContentsMargins(SP * 2, SP * 2, SP * 2, SP * 2)
        layout.setSpacing(SP)

        self._value_lbl = QLabel(value)
        self._value_lbl.setFont(get_font(24, bold=True))
        self._value_lbl.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self._value_lbl.setStyleSheet("color: #E6EEF2;")  # High contrast numbers
        layout.addWidget(self._value_lbl)

        self._label_lbl = QLabel(label)
        self._label_lbl.setFont(get_font(11))
        self._label_lbl.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self._label_lbl.setStyleSheet("color: #9AA3A8;")  # Subtle labels
        layout.addWidget(self._label_lbl)

        self.setStyleSheet(f"""
            #statCard {{
                background: {BG_SURFACE};
                border: 1px solid #2A2B2E;
                border-radius: {SP*2}px;
            }}
        """)

    def set_value(self, v: str):
        self._value_lbl.setText(v)
