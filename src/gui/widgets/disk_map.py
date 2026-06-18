"""
Visual Disk Map Widget.
Paints a grid of blocks representing the scan state.
"""

import math
from PySide6.QtCore import Qt, QRect
from PySide6.QtGui import QPainter, QColor
from PySide6.QtWidgets import QWidget
from src.gui.theme import (
    COLOR_UNMAPPED, COLOR_JPEG, COLOR_PNG, COLOR_TEXT, COLOR_DISCARDED, BG_SURFACE
)
from src.utils.reporter import MAP_UNMAPPED, MAP_JPEG, MAP_PNG, MAP_TEXT, MAP_DISCARDED

class DiskMapWidget(QWidget):
    """Renders a grid of colored blocks representing the disk."""

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setMinimumHeight(200)
        self.setStyleSheet(f"background-color: {BG_SURFACE}; border-radius: 8px;")
        
        self.total_blocks = 0
        self.map_data = bytearray()
        
        self.colors = {
            MAP_UNMAPPED: QColor(COLOR_UNMAPPED),
            MAP_JPEG: QColor(COLOR_JPEG),
            MAP_PNG: QColor(COLOR_PNG),
            MAP_TEXT: QColor(COLOR_TEXT),
            MAP_DISCARDED: QColor(COLOR_DISCARDED),
        }

    def init_map(self, total_blocks: int):
        self.total_blocks = total_blocks
        self.map_data = bytearray(total_blocks)
        self.update()

    def update_map(self, map_data: bytearray):
        self.map_data = map_data
        self.total_blocks = len(map_data)
        self.update()

    def paintEvent(self, event):
        if not self.total_blocks:
            return

        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing, False)

        width = self.width() - 16
        height = self.height() - 16

        area = width * height
        if area == 0:
            return
            
        cell_area = area / max(1, self.total_blocks)
        cell_size = max(2, int(math.sqrt(cell_area)))
        
        cols = max(1, width // cell_size)
        
        draw_count = min(self.total_blocks, cols * (height // cell_size))
        step = max(1, self.total_blocks // draw_count) if draw_count < self.total_blocks else 1

        x_offset = 8
        y_offset = 8

        painter.setPen(Qt.PenStyle.NoPen)

        for i in range(draw_count):
            data_idx = i * step
            if data_idx >= self.total_blocks:
                break
                
            byte_val = self.map_data[data_idx]
            color = self.colors.get(byte_val, QColor("#FFFFFF"))
            
            row = i // cols
            col = i % cols
            
            rect = QRect(
                x_offset + col * cell_size, 
                y_offset + row * cell_size, 
                cell_size - 1,
                cell_size - 1
            )
            
            painter.fillRect(rect, color)
