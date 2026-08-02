FROM python:3.10-slim

WORKDIR /app

# Install native dependencies required by OpenCV
RUN apt-get update && apt-get install -y \
    libglib2.0-0 \
    libsm6 \
    libxext6 \
    libxrender-dev \
    && rm -rf /var/lib/apt/lists/*

COPY services/event_engine/requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

# Copy application code, shared, core, and verticals
COPY services/event_engine /app
COPY shared /app/shared
COPY core /app/core
COPY verticals /app/verticals

ENV PYTHONPATH=/app

CMD ["python", "src/main.py"]
