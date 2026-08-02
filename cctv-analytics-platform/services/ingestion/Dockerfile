FROM python:3.10-slim

WORKDIR /app

# Install system dependencies required for OpenCV
RUN apt-get update && apt-get install -y \
    build-essential \
    gcc \
    g++ \
    python3-dev \
    libgl1 \
    libglib2.0-0 \
    && rm -rf /var/lib/apt/lists/*

# Install Python requirements
COPY services/ingestion/requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

# Copy test video for development mode
COPY services/ingestion/test_video.mp4 /app/test_video.mp4

# Copy shared modules, core, verticals and local source
COPY shared /app/shared
COPY core /app/core
COPY verticals /app/verticals
COPY services/ingestion /app/services/ingestion

# Set Python path to make modules resolvable
ENV PYTHONPATH=/app

CMD ["python", "services/ingestion/src/main.py"]
