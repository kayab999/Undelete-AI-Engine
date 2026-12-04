"""
New Scan Page.
Configures and launches the Undeletion scan.
"""

import os
from PySide6.QtCore import Qt, Signal
from PySide6.QtWidgets import (
    QWidget, QVBoxLayout, QHBoxLayout, QLabel, QPushButton, 
    QFileDialog, QLineEdit, QCheckBox, QFrame
)
from src.gui.theme import get_font, SP, ACCENT, ACCENT2, BG_SURFACE, TEXT_MUTED
from src.utils.security import validate_output_path

class NewScanPage(QWidget):
    scan_requested = Signal(str, str, bool, bool)  # image_path, output_dir, use_genetic, enable_repair

    def __init__(self, parent=None):
        super().__init__(parent)
        self.image_path = ""
        self.output_dir = os.environ.get("UNDELETE_OUTPUT_DIR") or os.path.join(
            os.path.expanduser("~"), "undeletion_output"
        )
        
        self.layout = QVBoxLayout(self)
        self.layout.setContentsMargins(SP * 4, SP * 4, SP * 4, SP * 4)
        self.layout.setSpacing(SP * 3)
        
        self._setup_header()
        self._setup_file_picker()
        self._setup_options()
        self.layout.addStretch(1)
        self._setup_actions()

    def _setup_header(self):
        title = QLabel("Configure Scan")
        title.setFont(get_font(20, bold=True))
        self.layout.addWidget(title)
        
        desc = QLabel("Select a raw disk image (.dd, .img) and configure recovery parameters.")
        desc.setStyleSheet(f"color: {TEXT_MUTED};")
        self.layout.addWidget(desc)

    def _setup_file_picker(self):
        card = QFrame()
        card.setStyleSheet(f"background-color: {BG_SURFACE}; border-radius: 8px;")
        card_layout = QVBoxLayout(card)
        card_layout.setContentsMargins(SP * 2, SP * 2, SP * 2, SP * 2)
        card_layout.setSpacing(SP)
        
        lbl = QLabel("Target Disk Image:")
        lbl.setFont(get_font(12, bold=True))
        card_layout.addWidget(lbl)
        
        row = QHBoxLayout()
        self.input_path = QLineEdit()
        self.input_path.setPlaceholderText("/path/to/disk.img")
        self.input_path.setStyleSheet(f"padding: {SP}px; background: #1B1C1E; border: 1px solid #2A2B2E; border-radius: 4px;")
        self.input_path.textChanged.connect(self._check_ready)
        row.addWidget(self.input_path)
        
        btn_browse = QPushButton("Browse...")
        btn_browse.setStyleSheet(f"padding: {SP}px; background: #2A2B2E; border-radius: 4px;")
        btn_browse.clicked.connect(self._browse_image)
        row.addWidget(btn_browse)
        
        card_layout.addLayout(row)

        lbl_out = QLabel("Output Directory:")
        lbl_out.setFont(get_font(12, bold=True))
        card_layout.addWidget(lbl_out)
        
        row_out = QHBoxLayout()
        self.output_input = QLineEdit()
        self.output_input.setText(self.output_dir)
        self.output_input.setStyleSheet(f"padding: {SP}px; background: #1B1C1E; border: 1px solid #2A2B2E; border-radius: 4px;")
        self.output_input.textChanged.connect(self._update_output_dir)
        row_out.addWidget(self.output_input)
        
        btn_browse_out = QPushButton("Browse...")
        btn_browse_out.setStyleSheet(f"padding: {SP}px; background: #2A2B2E; border-radius: 4px;")
        btn_browse_out.clicked.connect(self._browse_output)
        row_out.addWidget(btn_browse_out)
        
        card_layout.addLayout(row_out)
        
        self.layout.addWidget(card)

    def _setup_options(self):
        card = QFrame()
        card.setStyleSheet(f"background-color: {BG_SURFACE}; border-radius: 8px;")
        card_layout = QVBoxLayout(card)
        card_layout.setContentsMargins(SP * 2, SP * 2, SP * 2, SP * 2)
        card_layout.setSpacing(SP)
        
        lbl = QLabel("Advanced Options")
        lbl.setFont(get_font(12, bold=True))
        card_layout.addWidget(lbl)
        
        self.chk_repair = QCheckBox("Enable Phase 2 Resurrection (rules + optional local GGUF) — explicit repair")
        self.chk_repair.setChecked(False)
        self.chk_repair.setToolTip("Phase 1 never silently repairs. Check to allow explicit resurrection after triage (ADR-005).")
        card_layout.addWidget(self.chk_repair)
        
        self.chk_genetic = QCheckBox("Use Genetic Algorithm for Reassembly (Slower, higher accuracy)")
        card_layout.addWidget(self.chk_genetic)
        
        self.layout.addWidget(card)

    def _setup_actions(self):
        row = QHBoxLayout()
        row.addStretch(1)
        
        self.btn_run = QPushButton("Begin Recovery")
        self.btn_run.setFont(get_font(14, bold=True))
        self.btn_run.setMinimumSize(200, 44)
        self.btn_run.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_run.setEnabled(False)
        self.btn_run.setStyleSheet(f"""
            QPushButton {{
                background: qlineargradient(x1:0, y1:0, x2:1, y2:0, stop:0 {ACCENT}, stop:1 {ACCENT2});
                color: #111;
                border: none;
                border-radius: {SP}px;
            }}
            QPushButton:disabled {{
                background: #2A2B2E;
                color: {TEXT_MUTED};
            }}
        """)
        self.btn_run.clicked.connect(self._emit_run)
        row.addWidget(self.btn_run)
        
        self.layout.addLayout(row)

    def _browse_image(self):
        path, _ = QFileDialog.getOpenFileName(self, "Select Disk Image", "", "Disk Images (*.img *.dd *.raw *.E01);;All Files (*)")
        if path:
            self.input_path.setText(path)
            
    def _browse_output(self):
        dir_path = QFileDialog.getExistingDirectory(self, "Select Output Directory")
        if dir_path:
            self.output_input.setText(dir_path)

    def _update_output_dir(self):
        self.output_dir = self.output_input.text().strip()
        self._check_ready()

    def _check_ready(self):
        self.image_path = self.input_path.text().strip()
        image_ok = os.path.exists(self.image_path) and os.path.isfile(self.image_path)
        output_ok = False
        output_error = ""
        if self.output_dir:
            try:
                safe_output = validate_output_path(self.output_dir)
                parent = safe_output if os.path.isdir(safe_output) else os.path.dirname(safe_output)
                output_ok = bool(parent) and os.path.isdir(parent) and os.access(parent, os.W_OK)
                if not output_ok:
                    output_error = f"Output parent is not writable: {parent}"
            except Exception as e:
                output_error = str(e)
        self.output_input.setToolTip(output_error)
        self.btn_run.setEnabled(image_ok and output_ok)


    def _emit_run(self):
        self.scan_requested.emit(
            self.image_path,
            self.output_dir,
            self.chk_genetic.isChecked(),
            self.chk_repair.isChecked(),
        )
