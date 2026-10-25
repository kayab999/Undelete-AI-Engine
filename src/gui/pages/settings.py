from PySide6.QtCore import QSettings
from PySide6.QtWidgets import (
    QWidget, QVBoxLayout, QHBoxLayout, QLabel, 
    QSpinBox, QCheckBox, QPushButton, QComboBox
)
from src.gui.theme import get_font, SP, TEXT_MUTED, ACCENT

class SettingsPage(QWidget):
    def __init__(self, parent=None):
        super().__init__(parent)
        self.settings = QSettings("UndeletionAI", "Engine")
        self.layout = QVBoxLayout(self)
        self.layout.setContentsMargins(SP * 4, SP * 4, SP * 4, SP * 4)
        self.layout.setSpacing(SP * 3)
        
        self._setup_ui()
        self._load_settings()

    def _setup_ui(self):
        title = QLabel("Application Settings")
        title.setFont(get_font(20, bold=True))
        self.layout.addWidget(title)
        
        # 1. Recovery Settings
        self.layout.addWidget(self._section_header("Forensic Recovery"))
        
        # Checkpoint Interval
        self.spin_ckpt = QSpinBox()
        self.spin_ckpt.setRange(1000, 100000)
        self.spin_ckpt.setSingleStep(1000)
        self.layout.addLayout(self._form_row("Checkpoint Interval (Blocks):", self.spin_ckpt))
        
        # Max Recovery Size
        self.spin_max_size = QSpinBox()
        self.spin_max_size.setRange(10, 10000)
        self.spin_max_size.setSuffix(" MB")
        self.layout.addLayout(self._form_row("Max Total Recovery Size:", self.spin_max_size))
        
        # 2. Performance
        self.layout.addWidget(self._section_header("Performance"))
        
        self.chk_gpu = QCheckBox("Enable GPU Acceleration (if available)")
        self.layout.addWidget(self.chk_gpu)
        
        self.combo_workers = QComboBox()
        self.combo_workers.addItems(["Auto (CPU Count)", "1", "2", "4", "8"])
        self.layout.addLayout(self._form_row("Max Parallel Workers:", self.combo_workers))
        
        self.layout.addStretch(1)
        
        # Save Button
        self.btn_save = QPushButton("Save Configuration")
        self.btn_save.setMinimumHeight(40)
        self.btn_save.setStyleSheet(f"""
            QPushButton {{
                background-color: {ACCENT};
                color: #000;
                border: none;
                border-radius: 4px;
                font-weight: bold;
            }}
            QPushButton:hover {{ background-color: #38B2AC; }}
        """)
        self.btn_save.clicked.connect(self._save_settings)
        self.layout.addWidget(self.btn_save)

    def _section_header(self, text):
        lbl = QLabel(text)
        lbl.setFont(get_font(14, bold=True))
        lbl.setStyleSheet(f"margin-top: {SP*2}px; border-bottom: 1px solid #333;")
        return lbl

    def _form_row(self, label_text, widget):
        row = QHBoxLayout()
        lbl = QLabel(label_text)
        lbl.setStyleSheet(f"color: {TEXT_MUTED};")
        row.addWidget(lbl)
        row.addStretch(1)
        row.addWidget(widget)
        return row

    def _load_settings(self):
        self.spin_ckpt.setValue(int(self.settings.value("checkpoint_interval", 10000)))
        # Engine default is 500 MB (src/config.py MAX_RECOVERY_SIZE_MB); GUI previously 1000 was placebo
        self.spin_max_size.setValue(int(self.settings.value("max_recovery_size", 500)))
        self.chk_gpu.setChecked(self.settings.value("enable_gpu", "true") == "true")
        self.combo_workers.setCurrentText(self.settings.value("max_workers", "Auto (CPU Count)"))

    def _save_settings(self):
        self.settings.setValue("checkpoint_interval", self.spin_ckpt.value())
        self.settings.setValue("max_recovery_size", self.spin_max_size.value())
        self.settings.setValue("enable_gpu", "true" if self.chk_gpu.isChecked() else "false")
        self.settings.setValue("max_workers", self.combo_workers.currentText())
        
        # Propagate to env for manager/pipeline to pick up (P1-8: wire, no placebo)
        import os
        os.environ["UNDELETE_CHECKPOINT_INTERVAL"] = str(self.spin_ckpt.value())
        os.environ["UNDELETE_MAX_RECOVERY_MB"] = str(self.spin_max_size.value())
        os.environ["UNDELETE_ENABLE_GPU"] = "1" if self.chk_gpu.isChecked() else "0"
        workers_text = self.combo_workers.currentText()
        if workers_text.startswith("Auto"):
            if "UNDELETE_NUM_WORKERS" in os.environ:
                del os.environ["UNDELETE_NUM_WORKERS"]
            if "UNDELETE_WORKERS" in os.environ:
                del os.environ["UNDELETE_WORKERS"]
        else:
            try:
                n = int(workers_text)
                os.environ["UNDELETE_NUM_WORKERS"] = str(n)
                # Keep alias for backward compat (pipeline reads both)
                os.environ["UNDELETE_WORKERS"] = str(n)
            except ValueError:
                pass
        
        from PySide6.QtWidgets import QMessageBox
        QMessageBox.information(self, "Settings Saved", "Application configuration has been updated.\nWorkers and recovery cap will apply to the next scan (pipeline reads UNDELETE_NUM_WORKERS / UNDELETE_MAX_RECOVERY_MB).")
