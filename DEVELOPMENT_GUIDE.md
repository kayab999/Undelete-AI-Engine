# Undeletion AI Development Guide

This document provides the canonical guide to the Undeletion AI project structure, architectural principles, and development workflows.

## Project Structure
- `src/`: Core engine logic, CLI, and GUI code.
- `docs/`: Technical decision records (ADRs) and architectural design.
- `tests/`: Integration and unit tests.
- `schemas/`: IPC and pipeline configuration contracts.
- `models/`: Trained models for fragment classification.

## Architectural Principles
1. **Pydantic-First Contracts:** All IPC messages are strictly validated using Pydantic v2.
2. **Ephemeral Workers:** Long-running workers are discouraged to prevent memory fragmentation; workers are respawned periodically.
3. **IPC Frame-Length Prefixing:** All communications between processes are length-prefixed and validated.
4. **Absolute Path Safety:** All I/O operations are resolved to absolute paths and validated against forbidden system directories.

## Development Workflow
1. **Propose:** Create an ADR if the change affects architecture.
2. **Validate:** Add tests that simulate fragmentation, corruption, or resource stress.
3. **Implement:** Follow the Pydantic-first approach for new IPC messages.
4. **Document:** Keep documentation in `docs/` up to date.

## Running Tests
Use `pytest` to run tests:
```bash
pytest tests/
```
For destructive/integration tests:
```bash
pytest tests/destructive/
```
