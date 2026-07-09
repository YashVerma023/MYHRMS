# Use official Python base image
FROM python:3.11-slim

# Set working directory
WORKDIR /app

# Install required system packages
RUN apt-get update && apt-get install -y \
    gcc \
    default-libmysqlclient-dev \
    && rm -rf /var/lib/apt/lists/*

# Copy requirements and install Python dependencies
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

# Copy all project files
COPY . .

# Expose the Flask port
EXPOSE 8080

# Start the application using Gunicorn (tuned for Cloud Run).
# 1 worker + 8 threads gives request concurrency without doubling memory or the
# per-worker boot cost; Cloud Run adds more container instances under load.
# 120s timeout so a legitimately slow request isn't killed prematurely.
CMD ["gunicorn", "--bind", "0.0.0.0:8080", "--workers", "1", "--threads", "8", "--timeout", "120", "run:app"]
