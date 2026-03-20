$env:PYTHONPATH = "."
$env:DATABASE_URL = "postgresql+asyncpg://admin:admin_password@localhost:5432/cctv_platform"
$env:REDIS_URL = "redis://localhost:6379/0"
Write-Host "Starting CCTV Analytics Backend service..." -ForegroundColor Cyan
.\services\backend\venv\Scripts\uvicorn.exe services.backend.src.main:app --host 0.0.0.0 --port 8000 --reload
