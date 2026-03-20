FROM python:3.10-slim

WORKDIR /app

# Install system dependencies if any (asyncpg may need some for build)
RUN apt-get update && apt-get install -y \
    gcc \
    python3-dev \
    && rm -rf /var/lib/apt/lists/*

# Pre-install requirements for Docker caching
COPY services/backend/requirements.txt .
RUN pip install --upgrade pip
RUN pip install --no-cache-dir -r requirements.txt

# Copy application code
COPY services/backend /app
COPY shared /app/shared

ENV PYTHONPATH=/app

CMD ["uvicorn", "src.main:app", "--host", "0.0.0.0", "--port", "8000"]
