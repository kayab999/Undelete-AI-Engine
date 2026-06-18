# User Technical Manual — Undeletion AI Engine

## Getting Started
1. **Prepare your Image**: Ensure your disk image is in a raw format (`.dd`, `.img`, `.raw`).
2. **Select Target**: Open the GUI and go to "New Scan". Select your image file.
3. **Configure**:
    - **AI Hallucination**: Recommended for images where the start of the file is missing.
    - **Genetic Reassembly**: Use this if standard Beam Search fails to produce valid files.

## Understanding the Disk Map
- **Cyan**: JPEG fragments detected.
- **Green**: PNG fragments detected.
- **Yellow**: Text/Log fragments detected.
- **Red**: Junk or discarded blocks.

## Safety Limits
The software enforces a `MAX_RECOVERY_SIZE_MB` (default 500MB) to protect your system from disk exhaustion. This can be adjusted in the environment variables.

## Troubleshooting
- **Model not found**: If the `models/` directory is missing or paths are incorrect, the engine will enter **Degraded Mode**. In this mode, AI-based classification and reassembly are disabled, and the tool relies solely on magic-byte validation and entropy triage.
- **Another process is using this directory**: This error indicates an active lock file (`.undeletion.lock`) in the output directory. Ensure no other instance of Undeletion AI is running. If a previous instance crashed, the lock should automatically release on Linux, but you can manually delete the `.undeletion.lock` file if you are certain no processes are active.
- **OOM Errors**: Reduce the `UNDELETE_NUM_WORKERS` environment variable or close other memory-intensive applications.

## Observability & Logs
Undeletion AI maintains detailed logs for forensic auditing and troubleshooting.
- **Log Location**: By default, logs are stored in the `logs/` directory relative to the execution path.
- **Log Level**: You can adjust the verbosity by setting the `LOG_LEVEL` environment variable (e.g., `DEBUG`, `INFO`, `WARNING`, `ERROR`).
- **File Rotation**: Logs are automatically rotated once they reach 5MB, keeping up to 5 historical backups.

## Security & Path Safety
The engine resolves all paths to their absolute form and performs validation to prevent accidental overwrites of system-critical directories. Output directories like `/`, `/usr`, or `/etc` will trigger a warning or rejection.
