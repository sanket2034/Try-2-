# CCTV AI Video Analytics Platform

This repository contains the microservice source code for the CCTV AI Platform.

## Included Components
- RTSP Camera Ingestion
- AI Inference (Edge/Cloud)
- Object Tracking
- Rules & Event Engine
- FastAPI Backend Control Plane
- React Dashboard

## Deployment Commands
**Base Setup (No GPU Inference):**
`docker compose up -d`

**Edge/Jetson Setup:**
`docker compose -f docker-compose.yml -f docker-compose.edge.yml up -d`

**Cloud/Scalable Setup:**
`docker compose -f docker-compose.yml -f docker-compose.cloud.yml up -d`

## Development Testing Mode
If you do not have access to an RTSP camera stream, you can test the pipeline using a local video file. The ingestion service will automatically loop it to simulate an infinite camera stream.

Edit `services/ingestion/config/cameras.yaml` to configure the file source:
```yaml
cameras:
  - id: test_camera
    source: file
    path: /app/test_video.mp4
    target_fps: 5
```
A sample `test_video.mp4` is included inside the built container and will be mounted at `/app/test_video.mp4`.
