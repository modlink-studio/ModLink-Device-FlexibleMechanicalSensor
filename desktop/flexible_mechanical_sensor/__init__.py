"""Flexible mechanical sensor ModLink plugin package."""

from __future__ import annotations

from .driver import FlexibleMechanicalSensorDriver
from .factory import create_driver

__all__ = ["FlexibleMechanicalSensorDriver", "create_driver"]
