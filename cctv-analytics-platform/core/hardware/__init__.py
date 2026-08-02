"""
core/hardware/__init__.py
Exposes HardwareContext as the public API for hardware abstraction.
"""
from core.hardware.context import HardwareContext, get_hardware_context

__all__ = ["HardwareContext", "get_hardware_context"]
