FROM python:3.11-slim

# Prevent Python from writing .pyc files and enable unbuffered logging
ENV PYTHONDONTWRITEBYTECODE=1
ENV PYTHONUNBUFFERED=1
ENV PYTHONPATH=/app

WORKDIR /app

# Install system dependencies
RUN apt-get update && apt-get install -y --no-install-recommends \
    curl \
    && rm -rf /var/lib/apt/lists/*

# Install Python dependencies
COPY consumer/requirements.txt ./
RUN pip install --no-cache-dir -r requirements.txt

# Copy consumer code and shared modules
COPY consumer/app ./app
COPY shared ./shared

# Default command: RabbitMQ consumer worker daemon
CMD ["python", "-m", "app.worker"]

