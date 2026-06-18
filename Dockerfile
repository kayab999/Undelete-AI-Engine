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

# Install Python dependencies
# Using --extra-index-url for CPU-only torch to keep image size smaller
RUN pip install --no-cache-dir torch torchvision --extra-index-url https://download.pytorch.org/whl/cpu && \
    pip install --no-cache-dir -r requirements.txt && \
    pip install --no-cache-dir llama-cpp-python openai python-magic fastmcp

# Copy the rest of the application code
COPY . .

# Ensure the models directory exists (it should be copied if local, but let's be sure)
RUN mkdir -p models data recovered_files

# Environment variables
ENV PYTHONPATH="/app"
ENV PYTHONUNBUFFERED=1

# Expose MCP port (if used over network)
EXPOSE 8000

# Default command (points to the Typer CLI)
ENTRYPOINT ["python3", "src/cli.py"]
CMD ["--help"]
