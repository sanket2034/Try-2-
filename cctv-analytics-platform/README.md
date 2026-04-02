# CCTV Analytics Platform

A production-grade, scalable microservices-based platform for real-time CCTV video analytics, featuring object detection, tracking, and rule-based event generation.

## 🏗️ System Architecture

The platform follows a decoupled, message-driven architecture using **Redis Streams** as the primary transport layer and **PostgreSQL** for persistent storage.

```mermaid
graph TD
    subgraph "Edge / Ingestion Layer"
        C1[Camera 1] --> ING[Ingestion Service]
        C2[Camera 2] --> ING
        ING --> RS_RAW[(Redis: Raw Frames)]
    end

    subgraph "Processing Pipeline"
        RS_RAW --> INF[Inference Service]
        INF --> RS_DET[(Redis: Detections)]
        RS_DET --> TRK[Tracking Service]
        TRK --> RS_TRK[(Redis: Tracks)]
        RS_TRK --> EE[Event Engine]
        EE --> RS_EVT[(Redis: Events)]
    end

    subgraph "Storage & API Layer"
        RS_EVT --> BE[Backend Service]
        BE --> DB[(PostgreSQL)]
        BE --> API[REST API]
    end

    subgraph "Frontend"
        API --> DS[React Dashboard]
    end

    INF -.-> |GPU Acceleration| GPU[NVIDIA GPU]
```

## 🔄 Workflow Diagram

This sequence diagram illustrates the flow of a single frame through the system.

```mermaid
sequenceDiagram
    participant Cam as CCTV Camera
    participant Ing as Ingestion Service
    participant Red as Redis (Streams)
    participant Inf as Inference Service
    participant Trk as Tracking Service
    participant EE as Event Engine
    participant BE as Backend Service
    participant DB as PostgreSQL
    participant Dash as React Dashboard

    Cam->>Ing: RTSP Stream
    Ing->>Ing: Sample Frame
    Ing->>Red: Push Raw Frame (MsgPack)
    Red->>Inf: Pull Raw Frame
    Inf->>Inf: Perform Object Detection (YOLO)
    Inf->>Red: Push Detections
    Red->>Trk: Pull Detections
    Trk->>Trk: Sort/Track Objects
    Trk->>Red: Push Tracks
    Red->>EE: Pull Tracks
    EE->>EE: Check Rules (e.g. Area Entry)
    EE->>Red: Push Event
    Red->>BE: Consume Event
    BE->>DB: Persist Event Data
    Dash->>BE: GET /events
    BE->>Dash: Event History JSON
```

## 🧩 Component Breakdown

### 1. Ingestion Service (`services/ingestion`)
Handles the acquisition of video streams from RTSP cameras. It samples frames at a configurable rate and pushes them into the Redis processing pipeline.
- **Key Features**: Auto-reconnection, multi-camera support, frame sampling.
- **Dependencies**: `opencv-python-headless`, `redis`, `pydantic`, `msgpack`.

### 2. Inference Service (`services/inference`)
The AI core of the platform. It consumes raw frames and performs object detection using optimized models.
- **Key Features**: GPU acceleration (NVIDIA), YOLO-based detection.
- **Dependencies**: `ultralytics`, `opencv-python-headless`, `numpy`, `redis`, `msgpack`.

### 3. Tracking Service (`services/tracking`)
Maintains temporal consistency by tracking detected objects across multiple frames.
- **Key Features**: ID persistence, temporal interpolation, hysteresis.
- **Dependencies**: `supervision`, `opencv-python-headless`, `numpy`, `redis`, `msgpack`.

### 4. Event Engine (`services/event_engine`)
A rule-based engine that evaluates tracking data against predefined business logic.
- **Key Features**: Zone entry/exit detection, custom alerts, YAML-based configuration.
- **Dependencies**: `pyyaml`, `redis`, `pydantic`, `msgpack`.

### 5. Backend Service (`services/backend`)
The central API and orchestration layer. It consumes processed events and provides a RESTful interface for external clients.
- **Key Features**: Async database operations, Redis consumption, Pydantic validation.
- **Dependencies**: `fastapi`, `uvicorn`, `sqlalchemy`, `asyncpg`, `pydantic`, `redis`.

### 6. Dashboard (`services/dashboard`)
A modern web interface for monitoring real-time events and historical data.
- **Key Features**: Auto-refreshing event table, severity color coding.
- **Tech Stack**: React 18, Vite, Vanilla CSS.

### 7. Shared Library (`shared/`)
Contains common data models and utility functions used across all microservices to ensure consistency.
- **Components**: `schemas` (Pydantic models), `utils` (Redis wrappers, MsgPack helpers).

## 🚀 Getting Started

Follow these steps to get the platform running on your local machine.

### Prerequisites

- **Docker** and **Docker Compose** installed.
- **Git** (optional, for cloning).
- **NVIDIA GPU** (optional, but recommended for better inference performance).

### Quick Start

1. **Clone the repository**:
   ```bash
   git clone <repository-url>
   cd cctv-analytics-platform
   ```

2. **Configure Environment**:
   Copy the example environment file and adjust if necessary:
   ```bash
   cp .env.example .env
   ```

3. **Start the Platform**:
   ```bash
   docker-compose up --build
   ```

4. **Access the Services**:
   - **Dashboard**: [http://localhost:3000](http://localhost:3000)
   - **API Documentation**: [http://localhost:8000/docs](http://localhost:8000/docs)
   - **Redis Insight** (if installed separately): [http://localhost:6379](http://localhost:6379)

### ⚙️ Configuration

The platform uses a `.env` file for configuration. Key variables:
- `DATABASE_URL`: Connection string for PostgreSQL.
- `REDIS_URL`: Connection string for Redis.
- `POSTGRES_USER`/`PASSWORD`: Database credentials.

### 🛠️ Troubleshooting

#### GPU vs CPU Inference
By default, the `inference` service is configured to use an NVIDIA GPU. If you do not have one, you should:
1. Open `docker-compose.yml`.
2. Comment out or remove the `deploy` section under the `inference` service.
3. The system will automatically fallback to CPU (though it will be slower).

#### Camera Configuration
To add or modify cameras, edit `services/ingestion/config/cameras.yaml`. You can use RTSP URLs or local video files.

## 🛠️ Tech Stack & Dependencies

| Category | Technology |
| :--- | :--- |
| **Language** | Python 3.10+, JavaScript (ESM) |
| **Backend** | FastAPI, SQLAlchemy |
| **Database** | PostgreSQL 15, Redis 7 (Streams) |
| **AI/CV** | OpenCV, Ultralytics (YOLO), Supervision |
| **Frontend** | React 18, Vite |
| **Serialization** | MsgPack (MessagePack) |
| **Deployment** | Docker, Docker Compose, Terraform, Kubernetes |
