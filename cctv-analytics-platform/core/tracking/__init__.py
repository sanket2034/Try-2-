"""
core/tracking/__init__.py
Exposes TrackerFactory and BaseTracker as the public API of this package.
"""
from core.tracking.base import BaseTracker, TrackerFactory

__all__ = ["BaseTracker", "TrackerFactory"]
