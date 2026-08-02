# Use Ultralytics official image which is pre-configured for GPU (CUDA)
FROM ultralytics/ultralytics:latest

WORKDIR /app

# Install system dependencies for OpenCV and other extras
RUN apt-get update && apt-get install -y \
    libgl1 \
    libglib2.0-0 \
    && rm -rf /var/lib/apt/lists/*

# Install specific Python requirements (though most are in the base image)
COPY services/inference/requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

# Copy application code, shared, core, and verticals
COPY services/inference /app
COPY shared /app/shared
COPY core /app/core
COPY verticals /app/verticals

# Ensure GPU is used by default if available
ENV NVIDIA_VISIBLE_DEVICES=all
ENV NVIDIA_DRIVER_CAPABILITIES=compute,utility

CMD ["python", "src/main.py"]
