"""
Navigation Sidebar Widget.
"""

from PySide6.QtCore import Qt, Signal
from PySide6.QtGui import QCursor
from PySide6.QtWidgets import (
    QVBoxLayout, QPushButton, QLabel, QFrame, QHBoxLayout
)
from src.gui.theme import BG_PANEL, ACCENT, TEXT_PRIMARY, TEXT_MUTED, get_font, SP

class Sidebar(QFrame):
    """Fixed sidebar with navigation items."""
    
    page_changed = Signal(int)

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setFixedWidth(240)
        self.setStyleSheet(f"background-color: {BG_PANEL}; border-right: 1px solid #2A2B2E;")
        
        self.layout = QVBoxLayout(self)
        self.layout.setContentsMargins(SP * 2, SP * 4, SP * 2, SP * 4)
        self.layout.setSpacing(SP)

        self._setup_header()
        self.layout.addSpacing(SP * 2)
        
        self.nav_buttons = []
        self._setup_nav()
        
        self.layout.addStretch(1)
        self._setup_footer()

    def _setup_header(self):
        """Brand header."""
        row = QHBoxLayout()
        row.setContentsMargins(0, 0, 0, 0)
        
        logo = QLabel("◉")
        logo.setFont(get_font(20, bold=True))
        logo.setStyleSheet(f"color: {ACCENT}; border: none;")
        row.addWidget(logo)
        
        title = QLabel("Undeletion\nAI Engine")
        title.setFont(get_font(12, bold=True))
        title.setStyleSheet(f"color: {TEXT_PRIMARY}; border: none;")
        row.addWidget(title)
        row.addStretch(1)
        
        self.layout.addLayout(row)

    def _setup_nav(self):
        """Navigation buttons."""
        pages = [
            ("Dashboard", 0),
            ("New Scan", 1),
            ("Scan Progress", 2),
            ("Results", 3),
            ("Settings", 4)
        ]
        
        for name, idx in pages:
            btn = QPushButton(name)
            btn.setFont(get_font(13))
            btn.setCursor(QCursor(Qt.CursorShape.PointingHandCursor))
            btn.setStyleSheet(self._get_nav_style(False))
            
            # Using default argument binding to avoid late binding issues
            btn.clicked.connect(lambda checked=False, i=idx: self.set_active_page(i))
            
            self.nav_buttons.append((idx, btn))
            self.layout.addWidget(btn)

    def _setup_footer(self):
        """Support button."""
        btn = QPushButton("Support Development")
        btn.setFont(get_font(12))
        btn.setCursor(QCursor(Qt.CursorShape.PointingHandCursor))
        btn.setStyleSheet(f"""
            QPushButton {{
                background-color: transparent;
                color: {TEXT_MUTED};
                border: 1px solid #2A2B2E;
                border-radius: {SP}px;
                padding: {SP}px;
            }}
            QPushButton:hover {{
                color: {TEXT_PRIMARY};
                border-color: {ACCENT};
            }}
        """)
        self.layout.addWidget(btn)

    def _get_nav_style(self, active: bool) -> str:
        if active:
            return f"""
                QPushButton {{
                    text-align: left;
                    padding: {SP}px {SP*2}px;
                    background-color: rgba(79, 209, 197, 0.1);
                    color: {ACCENT};
                    border: none;
                    border-left: 3px solid {ACCENT};
                    border-radius: 4px;
                }}
            """
        else:
            return f"""
                QPushButton {{
                    text-align: left;
                    padding: {SP}px {SP*2}px;
                    background-color: transparent;
                    color: {TEXT_PRIMARY};
                    border: none;
                    border-left: 3px solid transparent;
                    border-radius: 4px;
                }}
                QPushButton:hover {{
                    background-color: rgba(255, 255, 255, 0.05);
                }}
            """

    def set_active_page(self, index: int):
        """Update active button state and emit signal."""
        for idx, btn in self.nav_buttons:
            btn.setStyleSheet(self._get_nav_style(idx == index))
        self.page_changed.emit(index)
