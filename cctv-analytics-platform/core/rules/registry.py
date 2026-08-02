"""
core/rules/registry.py — Rule Plugin Registry
==============================================
Static plugin registry: maps rule name strings to plugin classes.
Consumed by RuleEngine at startup.

To add a new rule:
  1. Create a class in core/rules/plugins/ that subclasses BaseRulePlugin.
  2. Import it here and add it to RULE_PLUGINS.

Dynamic discovery (Phase 5 SDK):
  Call discover_plugins(path) to scan a directory for any Python file
  containing a BaseRulePlugin subclass and auto-register it.
  This allows vertical appliances to ship custom rules without modifying
  this file — just drop a .py file in their vertical's plugins/ directory.
"""
import importlib.util
import inspect
import logging
import os

from core.rules.plugins.zone_entry import ZoneEntryPlugin
from core.rules.plugins.loitering import LoiteringPlugin
from core.rules.plugins.wrong_way import WrongWayPlugin
from core.rules.plugins.line_crossing import LineCrossingPlugin
from core.rules.plugins.crowd_formation import CrowdFormationPlugin
from core.rules.plugins.speed_violation import SpeedViolationPlugin
from core.rules.plugins.object_removed import ObjectRemovedPlugin
from core.rules.plugins.no_helmet import NoHelmetPlugin
from core.rules.plugins.fire_detected import FireDetectedPlugin
from core.rules.base import BaseRulePlugin

logger = logging.getLogger("RuleRegistry")

# Static plugin registry — the source of truth for built-in rules.
# Keys match rule names in rules.yaml.
RULE_PLUGINS: dict = {
    "zone_entry": ZoneEntryPlugin,
    "intrusion": ZoneEntryPlugin,
    "vehicle_intrusion": ZoneEntryPlugin,
    "forklift_intrusion": ZoneEntryPlugin,

    "loitering": LoiteringPlugin,
    "zone_blocking": LoiteringPlugin,

    "wrong_way": WrongWayPlugin,
    "line_crossing": LineCrossingPlugin,
    "crowd_formation": CrowdFormationPlugin,
    "speed_violation": SpeedViolationPlugin,
    "object_removed": ObjectRemovedPlugin,

    "no_helmet": NoHelmetPlugin,
    "fire_detected": FireDetectedPlugin,
}


def discover_plugins(plugin_dir: str) -> int:
    """
    Dynamically scans a directory for Python files containing BaseRulePlugin
    subclasses and registers them into RULE_PLUGINS.

    Each plugin file must define exactly one class that:
      - Subclasses BaseRulePlugin
      - Has a class attribute `rule_name: str` identifying its registry key.
        e.g.:  rule_name = "forklift_zone"

    This allows vertical appliances to ship custom rules by dropping a .py
    file into their vertical's plugins/ directory — no changes to this file needed.

    Args:
        plugin_dir: Absolute path to the directory to scan.

    Returns:
        Number of new plugins registered.
    """
    if not os.path.isdir(plugin_dir):
        logger.debug(f"Plugin discovery: directory not found: {plugin_dir}")
        return 0

    registered = 0
    for filename in os.listdir(plugin_dir):
        if not filename.endswith(".py") or filename.startswith("_"):
            continue

        filepath = os.path.join(plugin_dir, filename)
        module_name = f"_discovered_plugin_{filename[:-3]}"

        try:
            spec = importlib.util.spec_from_file_location(module_name, filepath)
            module = importlib.util.module_from_spec(spec)
            spec.loader.exec_module(module)

            for name, obj in inspect.getmembers(module, inspect.isclass):
                if (
                    issubclass(obj, BaseRulePlugin)
                    and obj is not BaseRulePlugin
                    and hasattr(obj, "rule_name")
                ):
                    rule_key = obj.rule_name
                    if rule_key not in RULE_PLUGINS:
                        RULE_PLUGINS[rule_key] = obj
                        logger.info(
                            f"[PluginDiscovery] Registered '{rule_key}' from {filename}"
                        )
                        registered += 1
                    else:
                        logger.debug(
                            f"[PluginDiscovery] '{rule_key}' already registered — skipping {filename}"
                        )
        except Exception as e:
            logger.error(f"[PluginDiscovery] Failed to load {filename}: {e}")

    return registered

