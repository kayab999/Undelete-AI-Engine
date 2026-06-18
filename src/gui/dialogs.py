"""
Help and About Dialogs for the Undeletion AI Engine.
"""

import os
from PySide6.QtCore import Qt
from PySide6.QtWidgets import QDialog, QVBoxLayout, QTextBrowser, QPushButton
from src.gui.theme import get_font, SP, BG_PANEL, TEXT_PRIMARY

class MarkdownDialog(QDialog):
    """A dialog that renders a markdown file."""
    
    def __init__(self, title: str, file_path: str, parent=None):
        super().__init__(parent)
        self.setWindowTitle(title)
        self.resize(700, 500)
        self.setAttribute(Qt.WA_DeleteOnClose)
        
        layout = QVBoxLayout(self)
        layout.setContentsMargins(SP * 2, SP * 2, SP * 2, SP * 2)
        
        self.browser = QTextBrowser()
        self.browser.setFont(get_font(13))
        self.browser.setStyleSheet(f"""
            QTextBrowser {{
                background-color: {BG_PANEL};
                color: {TEXT_PRIMARY};
                border: 1px solid #2A2B2E;
                border-radius: 8px;
                padding: {SP}px;
            }}
        """)
        
        content = "File not found."
        if os.path.exists(file_path):
            with open(file_path, "r", encoding="utf-8") as f:
                content = f.read()
        
        # Simple markdown-ish rendering
        self.browser.setMarkdown(content)
        layout.addWidget(self.browser)
        
        btn_close = QPushButton("Close")
        btn_close.setFixedWidth(100)
        btn_close.clicked.connect(self.accept)
        layout.addWidget(btn_close, 0, Qt.AlignmentFlag.AlignRight)
