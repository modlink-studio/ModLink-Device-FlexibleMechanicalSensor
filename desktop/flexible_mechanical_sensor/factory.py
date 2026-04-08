"""Factory function for the flexible mechanical sensor driver."""

from __future__ import annotations

from .driver import FlexibleMechanicalSensorDriver


def create_driver() -> FlexibleMechanicalSensorDriver:
    return FlexibleMechanicalSensorDriver()
