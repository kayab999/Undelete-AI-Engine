"""
Design System and Theme Tokens for the Undeletion AI Engine GUI.
Maintains visual consistency with the ockhamRazr ecosystem.
"""

from PySide6.QtGui import QColor, QPalette, QFont
from PySide6.QtWidgets import QApplication

# ── Design Tokens ──────────────────────────────────────────────────
SP = 8               # base spacing grid
BG_DARK = "#121214"
BG_PANEL = "#1B1C1E"
BG_SURFACE = "#232426"
ACCENT = "#4FD1C5"   # mint-teal
ACCENT2 = "#7C5CFF"  # violet
ACCENT_HOVER = "#38B2AC"
TEXT_PRIMARY = "#E6E6E6"
TEXT_SECONDARY = "#A7A7A7"
TEXT_MUTED = "#666666"

SUCCESS = "#6BCB77"
WARNING = "#FFB86B"
DANGER = "#FF6B6B"

# Block Map Colors
COLOR_UNMAPPED = "#2A2B2E"
COLOR_JPEG = "#4FD1C5" # Cyan
COLOR_PNG = "#6BCB77"  # Green
COLOR_TEXT = "#FFB86B" # Yellow/Orange
COLOR_DISCARDED = "#FF6B6B" # Red

def get_font(size: int = 14, bold: bool = False, mono: bool = False) -> QFont:
    """Create a font following the design system."""
    family = "JetBrains Mono" if mono else "Inter"
    f = QFont(family, size)
    if bold:
        f.setWeight(QFont.Weight.DemiBold)
    return f

def apply_dark_theme(app: QApplication):
    """Apply the global dark palette and base stylesheet to the application."""
    app.setStyle("Fusion")
    
    palette = QPalette()
    bg_main = QColor(18, 18, 20)       # #121214
    bg_panel = QColor(27, 28, 30)      # #1B1C1E
    bg_surface = QColor(35, 36, 38)    # #232426
    accent = QColor(79, 209, 197)      # #4FD1C5
    text = QColor(230, 230, 230)       # #E6E6E6
    text_sec = QColor(167, 167, 167)   # #A7A7A7

    palette.setColor(QPalette.ColorRole.Window, bg_main)
    palette.setColor(QPalette.ColorRole.WindowText, text)
    palette.setColor(QPalette.ColorRole.Base, bg_panel)
    palette.setColor(QPalette.ColorRole.AlternateBase, bg_surface)
    palette.setColor(QPalette.ColorRole.ToolTipBase, bg_surface)
    palette.setColor(QPalette.ColorRole.ToolTipText, text)
    palette.setColor(QPalette.ColorRole.Text, text)
    palette.setColor(QPalette.ColorRole.Button, bg_surface)
    palette.setColor(QPalette.ColorRole.ButtonText, text)
    palette.setColor(QPalette.ColorRole.BrightText, QColor(255, 107, 107))
    palette.setColor(QPalette.ColorRole.Link, accent)
    palette.setColor(QPalette.ColorRole.Highlight, accent)
    palette.setColor(QPalette.ColorRole.HighlightedText, bg_main)
    
    # Disabled state
    palette.setColor(QPalette.ColorGroup.Disabled, QPalette.ColorRole.ButtonText, text_sec)
    palette.setColor(QPalette.ColorGroup.Disabled, QPalette.ColorRole.WindowText, text_sec)
    
    app.setPalette(palette)

    # Base stylesheet
    app.setStyleSheet(f"""
        * {{
            font-family: 'Inter', 'Source Sans Pro', 'Segoe UI', sans-serif;
            font-size: 14px;
        }}
        QMainWindow {{
            background-color: {BG_DARK};
        }}
        /* Scrollbars */
        QScrollBar:vertical {{
            border: none;
            background: {BG_DARK};
            width: 10px;
            margin: 0px;
        }}
        QScrollBar::handle:vertical {{
            background: #3A3B3E;
            min-height: 20px;
            border-radius: 5px;
        }}
        QScrollBar::handle:vertical:hover {{
            background: #5A5B5E;
        }}
        QScrollBar::add-line:vertical, QScrollBar::sub-line:vertical {{
            border: none;
            background: none;
        }}
    """)
