"""
core/hardware/context.py -- Hardware Abstraction Layer
======================================================
Provides a hardware-agnostic interface for device selection, precision,
and capability queries. Business logic must use this module instead of
directly calling torch.cuda.is_available() or referencing 'cuda:0'.

Usage:
    from core.hardware.context import get_hardware_context
    ctx = get_hardware_context()
    device = ctx.get_device()       # e.g. 'cuda:0' or 'cpu'
    half = ctx.supports_half()      # True on CUDA with FP16
    precision = ctx.get_precision() # 'fp32', 'fp16', 'int8'

The context is resolved once at startup from:
  1. HARDWARE_PROFILE env var -> hardware/{profile}.yaml
  2. Direct env var overrides (FORCE_CPU=1, TRT_PRECISION=fp16)
  3. Runtime torch.cuda / platform detection as fallback

Adding a new hardware target:
  1. Create hardware/{target}.yaml with the correct fields.
  2. Set HARDWARE_PROFILE={target} in the container environment.
  3. No code changes required.
"""
import logging
import os
from typing import Optional

logger = logging.getLogger("HardwareContext")

# Valid precision strings
VALID_PRECISIONS = {"fp32", "fp16", "int8"}


class HardwareContext:
    """
    Hardware capability and configuration provider.

    Replaces all direct torch.cuda.is_available() and 'cuda:0' references
    in the model manager and tracker factory.
    """

    def __init__(self, hardware_config: Optional[dict] = None):
        self._cfg = hardware_config or {}
        self._device: Optional[str] = None          # resolved lazily
        self._precision: Optional[str] = None       # resolved lazily
        self._half: Optional[bool] = None           # resolved lazily

    # ------------------------------------------------------------------
    # Public API
    # ------------------------------------------------------------------

    def get_device(self) -> str:
        """
        Return the target compute device string.
        e.g.: 'cuda:0', 'cuda:1', 'cpu'

        Resolution order:
          1. FORCE_CPU=1 env var -> 'cpu'
          2. hardware.yaml 'device' field
          3. torch.cuda.is_available() detection
        """
        if self._device is not None:
            return self._device

        if os.environ.get("FORCE_CPU", "").strip() in ("1", "true", "yes"):
            self._device = "cpu"
            logger.info("HardwareContext: FORCE_CPU set -- using 'cpu'")
            return self._device

        # Check hardware config
        cfg_device = self._cfg.get("device")
        if cfg_device:
            self._device = cfg_device
            logger.info(f"HardwareContext: device from hardware config: '{self._device}'")
            return self._device

        # Runtime detection
        try:
            import torch
            if torch.cuda.is_available():
                self._device = "cuda:0"
                logger.info("HardwareContext: CUDA detected -- using 'cuda:0'")
            else:
                self._device = "cpu"
                logger.info("HardwareContext: CUDA not available -- using 'cpu'")
        except ImportError:
            self._device = "cpu"
            logger.warning("HardwareContext: torch not installed -- using 'cpu'")

        return self._device

    def supports_half(self) -> bool:
        """
        Return True if FP16 half-precision inference is supported and enabled.

        Resolution order:
          1. hardware.yaml 'half_precision' field
          2. TRT_PRECISION env var ('fp16' or 'fp32')
          3. CUDA availability (CUDA = True, CPU = False)
        """
        if self._half is not None:
            return self._half

        # Hardware config explicit setting
        cfg_half = self._cfg.get("half_precision")
        if cfg_half is not None:
            self._half = bool(cfg_half)
            return self._half

        # TRT_PRECISION env var
        trt_prec = os.environ.get("TRT_PRECISION", "").lower()
        if trt_prec == "fp16":
            self._half = True
            return self._half
        if trt_prec == "fp32":
            self._half = False
            return self._half

        # Fallback: half only on CUDA
        self._half = (self.get_device() != "cpu")
        return self._half

    def get_precision(self) -> str:
        """
        Return the TRT/inference precision string: 'fp32', 'fp16', or 'int8'.

        Resolution order:
          1. TRT_PRECISION env var
          2. hardware.yaml 'trt_precision' field
          3. Inferred from supports_half()
        """
        if self._precision is not None:
            return self._precision

        env_prec = os.environ.get("TRT_PRECISION", "").lower()
        if env_prec in VALID_PRECISIONS:
            self._precision = env_prec
            return self._precision

        cfg_prec = self._cfg.get("trt_precision", "").lower()
        if cfg_prec in VALID_PRECISIONS:
            self._precision = cfg_prec
            return self._precision

        # Infer from half support
        self._precision = "fp16" if self.supports_half() else "fp32"
        return self._precision

    def is_cuda(self) -> bool:
        """True if the active device is a CUDA GPU."""
        return self.get_device().startswith("cuda")

    def get_inference_imgsz(self, default: int = 640) -> int:
        """
        Return the recommended inference image size from hardware config.
        Falls back to INFERENCE_IMGSZ env var, then to the provided default.
        """
        env_val = os.environ.get("INFERENCE_IMGSZ")
        if env_val:
            try:
                return int(env_val)
            except ValueError:
                pass
        return int(self._cfg.get("inference_imgsz", default))

    def describe(self) -> dict:
        """Return a summary dict for logging and health checks."""
        return {
            "device": self.get_device(),
            "precision": self.get_precision(),
            "half_precision": self.supports_half(),
            "inference_imgsz": self.get_inference_imgsz(),
            "hardware_profile": os.environ.get("HARDWARE_PROFILE", "desktop"),
        }


# ---------------------------------------------------------------------------
# Module-level singleton
# ---------------------------------------------------------------------------

_hardware_context: Optional[HardwareContext] = None


def get_hardware_context() -> HardwareContext:
    """
    Return the global HardwareContext singleton.
    Loaded from hardware/{HARDWARE_PROFILE}.yaml on first call.
    """
    global _hardware_context
    if _hardware_context is None:
        try:
            from core.config import load_hardware_config
            hw_cfg = load_hardware_config().get("hardware", {})
        except Exception:
            hw_cfg = {}
        _hardware_context = HardwareContext(hardware_config=hw_cfg)
        logger.info(f"HardwareContext resolved: {_hardware_context.describe()}")
    return _hardware_context
