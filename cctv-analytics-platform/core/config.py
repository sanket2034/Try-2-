import os
import yaml
import logging

logger = logging.getLogger("CoreConfig")

# Root path of verticals relative to project root
PROJECT_ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
VERTICALS_DIR = os.path.join(PROJECT_ROOT, "verticals")

ACTIVE_VERTICAL = os.environ.get("ACTIVE_VERTICAL", "construction")

def get_vertical_dir() -> str:
    """Returns the absolute path to the active vertical directory"""
    return os.path.join(VERTICALS_DIR, ACTIVE_VERTICAL)

def load_yaml(file_path: str) -> dict:
    if not os.path.exists(file_path):
        logger.warning(f"YAML config file not found at {file_path}. Returning empty dict.")
        return {}
    try:
        with open(file_path, "r") as f:
            return yaml.safe_load(f) or {}
    except Exception as e:
        logger.error(f"Failed to load YAML from {file_path}: {e}")
        return {}

def load_vertical_config() -> dict:
    config_path = os.path.join(get_vertical_dir(), "configs", "config.yaml")
    return load_yaml(config_path)

def load_vertical_rules() -> dict:
    rules_path = os.path.join(get_vertical_dir(), "rules", "rules.yaml")
    return load_yaml(rules_path)

def load_vertical_zones() -> dict:
    zones_path = os.path.join(get_vertical_dir(), "zones", "zones.yaml")
    return load_yaml(zones_path)

logger.info(f"Initialized Vertical Config Loader for vertical: '{ACTIVE_VERTICAL}'")


# ── Phase 8: Layered configuration loaders ───────────────────────────────────

HARDWARE_PROFILE = os.environ.get("HARDWARE_PROFILE", "desktop")
DEPLOYMENT_ENV   = os.environ.get("DEPLOYMENT_ENV",   "development")


def load_hardware_config() -> dict:
    """
    Load hardware-specific configuration from hardware/{HARDWARE_PROFILE}.yaml.

    Profiles: desktop | nano | orin   (see hardware/ directory)
    Override via: HARDWARE_PROFILE env var
    """
    profile = os.environ.get("HARDWARE_PROFILE", HARDWARE_PROFILE)
    path = os.path.join(PROJECT_ROOT, "hardware", f"{profile}.yaml")
    cfg = load_yaml(path)
    if cfg:
        logger.info(f"Loaded hardware profile: '{profile}' from {path}")
    return cfg


def load_deployment_config() -> dict:
    """
    Load deployment environment configuration from deployment/{DEPLOYMENT_ENV}.yaml.

    Environments: development | qa | production   (see deployment/ directory)
    Override via: DEPLOYMENT_ENV env var
    """
    env = os.environ.get("DEPLOYMENT_ENV", DEPLOYMENT_ENV)
    path = os.path.join(PROJECT_ROOT, "deployment", f"{env}.yaml")
    cfg = load_yaml(path)
    if cfg:
        logger.info(f"Loaded deployment config: '{env}' from {path}")
    return cfg


def load_layered_config() -> dict:
    """
    Merge hardware + vertical + deployment configs into a single resolved dict.

    Priority (highest wins): deployment > vertical > hardware
    This is the single config entry point for services that need full context.

    Example:
        cfg = load_layered_config()
        imgsz     = cfg.get('hardware', {}).get('inference_imgsz', 640)
        precision = cfg.get('hardware', {}).get('trt_precision', 'fp32')
        snapshots = cfg.get('storage', {}).get('snapshots', {})
    """
    hardware   = load_hardware_config()
    vertical   = load_vertical_config()
    deployment = load_deployment_config()
    # Merge: deployment values win over vertical, vertical wins over hardware
    merged = {}
    merged.update(hardware)
    merged.update(vertical)
    merged.update(deployment)
    return merged

