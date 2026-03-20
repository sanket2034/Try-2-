import os
import time
import yaml
import logging
import signal
import sys

from shared.utils.redis_client import RedisStreamClient
from services.ingestion.src.camera_manager import CameraWorker

# Configure standard logging format
logging.basicConfig(
    level=logging.INFO,
    format='%(asctime)s - [%(levelname)s] - %(name)s: %(message)s'
)
logger = logging.getLogger("IngestionService")

# Module variables
workers = []

def load_config(config_path: str) -> dict:
    if not os.path.exists(config_path):
        logger.error(f"Config file not found at {config_path}")
        sys.exit(1)
        
    try:
        with open(config_path, 'r') as file:
            return yaml.safe_load(file)
    except Exception as e:
        logger.error(f"Failed to load config file: {e}")
        sys.exit(1)

def shutdown_handler(signum, frame):
    logger.info("Shutdown signal received. Stopping camera workers...")
    for worker in workers:
        worker.stop()
    for worker in workers:
        worker.join()
    logger.info("All workers stopped. Exiting.")
    sys.exit(0)

def main():
    signal.signal(signal.SIGINT, shutdown_handler)
    signal.signal(signal.SIGTERM, shutdown_handler)

    # Resolve paths (assuming run from project root, fallback to relative)
    config_path = os.environ.get('CONFIG_PATH', 'services/ingestion/config/cameras.yaml')
    redis_url = os.environ.get('REDIS_URL', 'redis://localhost:6379/0')

    logger.info("Starting Ingestion Service")
    
    # Load cameras config
    config = load_config(config_path)
    cameras = config.get('cameras', [])
    
    if not cameras:
        logger.warning("No cameras defined in configuration file.")
        
    # Setup Redis Client
    logger.info(f"Connecting to Redis at {redis_url}")
    redis_client = RedisStreamClient(redis_url=redis_url)

    # Start camera workers
    for cam_cfg in cameras:
        worker = CameraWorker(camera_config=cam_cfg, redis_client=redis_client)
        workers.append(worker)
        worker.start()

    # Main loop does nothing but wait for signals to shutdown gracefully
    try:
        while True:
            time.sleep(1)
            # Optional: Add health checks here to restart dead worker threads
    except KeyboardInterrupt:
        shutdown_handler(None, None)

if __name__ == "__main__":
    main()
