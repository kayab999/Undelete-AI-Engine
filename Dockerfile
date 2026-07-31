# Use an official Python runtime as a parent image
FROM python:3.13-slim-bookworm

# Install system dependencies
RUN apt-get update && apt-get install -y --no-install-recommends \
    build-essential \
    libmagic1 \
    libgl1 \
    libglib2.0-0 \
    && rm -rf /var/lib/apt/lists/*

# Set the working directory in the container
WORKDIR /app

# Copy requirements first to leverage Docker cache
COPY requirements.txt .

# Install Python dependencies (CPU-only torch for smaller images)
RUN pip install --no-cache-dir torch torchvision --extra-index-url https://download.pytorch.org/whl/cpu && \
    pip install --no-cache-dir -r requirements.txt

# Copy the rest of the application code
COPY . .

RUN mkdir -p models data recovered_files logs && \
    useradd --create-home --uid 1000 --shell /usr/sbin/nologin undeletion && \
    chown -R undeletion:undeletion /app

# Environment variables
ENV PYTHONPATH="/app"
ENV PYTHONUNBUFFERED=1
ENV UNDELETE_MCP_HOST=127.0.0.1
ENV UNDELETE_IMAGE_ROOTS=/app/data:/tmp
# Release operators should set at runtime:
#   UNDELETE_RELEASE=1 UNDELETE_MCP_REQUIRE_TOKEN=1 UNDELETE_MCP_TOKEN=...
# See docs/release/DEPLOY_CHECKLIST.md

USER undeletion

# Expose MCP port (bind to localhost by default via UNDELETE_MCP_HOST)
EXPOSE 8000

# Default command (points to the Typer CLI)
ENTRYPOINT ["python3", "src/cli.py"]
CMD ["--help"]