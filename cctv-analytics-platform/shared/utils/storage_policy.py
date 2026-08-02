"""
shared/utils/storage_policy.py -- Event Snapshot Storage Policy
===============================================================
Controls when and how event snapshots are saved to disk.

The policy is driven by the active deployment config (deployment/{DEPLOYMENT_ENV}.yaml).
Business logic never makes snapshot decisions -- it delegates to StoragePolicy.

Policy tiers (configured in deployment/*.yaml):
  development: All events saved, full timeline, replay enabled.
  qa:          All events saved, timeline enabled, replay enabled.
  production:  Severity-tiered + rate-limited. info events NOT saved.
               Max 1 snapshot per event per 60 seconds (configurable).

Usage (in redis_consumer.py):
    from shared.utils.storage_policy import storage_policy
    if storage_policy.should_save_snapshot(event_dict):
        save_snapshot(...)
"""
import logging
import os
import time
from typing import Optional, Dict

logger = logging.getLogger("StoragePolicy")


class StoragePolicy:
    """
    Evaluates whether a snapshot should be saved for a given event.

    Loaded from the active deployment config at startup.
    Reloads config on each should_save_snapshot() call (period: 30s) to
    allow live config changes without restart.
    """

    def __init__(self, config: Optional[dict] = None):
        self._config = config or {}
        self._snapshot_cfg = self._config.get("storage", {}).get("snapshots", {})
        # Rate-limit state: event_type:camera_id -> last_saved_timestamp
        self._last_saved: Dict[str, float] = {}
        self._last_reload = time.time()
        self._reload_interval = 30.0
        logger.info(f"StoragePolicy initialized: {self._summarize()}")

    def _summarize(self) -> str:
        sc = self._snapshot_cfg
        if sc.get("all_severities"):
            return "ALL severities enabled"
        sp = sc.get("severity_policy", {})
        rl = sc.get("rate_limit", {})
        return (
            f"critical={sp.get('critical', True)}, "
            f"warning={sp.get('warning', True)}, "
            f"info={sp.get('info', False)}, "
            f"rate_limit={rl.get('max_per_event', 1)}/event "
            f"cooldown={rl.get('cooldown_seconds', 60)}s"
        )

    def reload_if_stale(self) -> None:
        """Periodically reload config from disk to pick up live changes."""
        now = time.time()
        if now - self._last_reload < self._reload_interval:
            return
        self._last_reload = now
        try:
            from core.config import load_deployment_config
            fresh = load_deployment_config()
            self._config = fresh
            self._snapshot_cfg = fresh.get("storage", {}).get("snapshots", {})
        except Exception as e:
            logger.warning(f"StoragePolicy config reload failed: {e}")

    def should_save_snapshot(self, event: dict) -> bool:
        """
        Evaluate whether a snapshot should be saved for this event.

        Decision order:
          1. Are snapshots globally enabled?
          2. Does the severity policy allow this event's severity?
          3. Does the rate limit allow saving right now?

        Args:
            event: Event dict from the event_engine (must have 'severity', 'event_type', 'camera_id').

        Returns:
            True if a snapshot should be saved, False otherwise.
        """
        self.reload_if_stale()
        sc = self._snapshot_cfg

        # 1. Global enable check
        if not sc.get("enabled", True):
            return False

        severity = event.get("severity", "info").lower()

        # 2. all_severities mode (development + qa)
        if sc.get("all_severities", False):
            return self._check_rate_limit(event)

        # 3. Severity policy check (production)
        severity_policy = sc.get("severity_policy", {})
        severity_defaults = {"critical": True, "warning": True, "info": False}
        allowed = severity_policy.get(severity, severity_defaults.get(severity, False))
        if not allowed:
            logger.debug(f"StoragePolicy: Suppressed {severity} snapshot for {event.get('event_type')}")
            return False

        # 4. Rate limit check
        return self._check_rate_limit(event)

    def _check_rate_limit(self, event: dict) -> bool:
        """
        Enforces per-event-type per-camera rate limiting.
        Key: '{event_type}:{camera_id}'
        """
        rl = self._snapshot_cfg.get("rate_limit", {})
        cooldown = rl.get("cooldown_seconds", 60.0)

        # 0 or no cooldown = unlimited
        if cooldown <= 0:
            return True

        key = f"{event.get('event_type', 'unknown')}:{event.get('camera_id', 'unknown')}"
        last = self._last_saved.get(key, 0.0)
        now = time.time()

        if now - last >= cooldown:
            self._last_saved[key] = now
            return True

        logger.debug(
            f"StoragePolicy: Rate-limited snapshot for {key} "
            f"(cooldown: {cooldown}s, elapsed: {now - last:.1f}s)"
        )
        return False


def _load_initial_config() -> dict:
    """Load the deployment config at module import time."""
    try:
        from core.config import load_deployment_config
        return load_deployment_config()
    except Exception:
        return {}


# Global singleton -- import and use this everywhere
storage_policy = StoragePolicy(config=_load_initial_config())

