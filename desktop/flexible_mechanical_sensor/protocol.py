from __future__ import annotations

from dataclasses import dataclass
import math

DEVICE_NAME = "flexible_mechanical_sensor"
PROTOCOL_VERSION = 1
BOARD_NAME = "esp32-s3-n16r8"
SAMPLE_RATE_HZ = 50.0
ADC_PIN = 4
ADC_NAME = "adc1_ch3"
ATTEN_DB = 11
RAW_SOURCE = "read_u16"
UNIT = "uV"
ADC_REFERENCE_VOLTAGE_V = 3.2
DIVIDER_FIXED_RESISTANCE_KOHM = 680.0
BANNER_LINE = (
    f"MLINK,device={DEVICE_NAME},proto={PROTOCOL_VERSION},board={BOARD_NAME},"
    f"rate_hz={int(SAMPLE_RATE_HZ)},pin={ADC_PIN},adc={ADC_NAME},"
    f"atten_db={ATTEN_DB},raw={RAW_SOURCE},unit={UNIT}"
)


@dataclass(frozen=True, slots=True)
class BannerInfo:
    device: str
    proto: int
    board: str
    rate_hz: float
    pin: int
    adc: str
    atten_db: int
    raw: str
    unit: str


@dataclass(frozen=True, slots=True)
class DataSample:
    ticks_us: int
    raw_u16: int
    value_uv: int


def decode_serial_line(raw: bytes) -> str | None:
    if not raw:
        return None
    try:
        line = raw.decode("utf-8")
    except UnicodeDecodeError:
        return None

    line = line.strip()
    return line or None


def parse_banner_line(line: str | None) -> BannerInfo | None:
    if not line or not line.startswith("MLINK,"):
        return None

    fields: dict[str, str] = {}
    for token in line.split(",")[1:]:
        if "=" not in token:
            return None
        key, value = token.split("=", 1)
        key = key.strip()
        value = value.strip()
        if not key or not value:
            return None
        fields[key] = value

    try:
        banner = BannerInfo(
            device=fields["device"],
            proto=int(fields["proto"]),
            board=fields["board"],
            rate_hz=float(fields["rate_hz"]),
            pin=int(fields["pin"]),
            adc=fields["adc"],
            atten_db=int(fields["atten_db"]),
            raw=fields["raw"],
            unit=fields["unit"],
        )
    except (KeyError, ValueError):
        return None

    if banner.device != DEVICE_NAME:
        return None
    if banner.proto != PROTOCOL_VERSION:
        return None
    if banner.board != BOARD_NAME:
        return None
    if not math.isclose(banner.rate_hz, SAMPLE_RATE_HZ):
        return None
    if banner.pin != ADC_PIN:
        return None
    if banner.adc != ADC_NAME:
        return None
    if banner.atten_db != ATTEN_DB:
        return None
    if banner.raw != RAW_SOURCE:
        return None
    if banner.unit != UNIT:
        return None
    return banner


def parse_data_line(line: str | None) -> DataSample | None:
    if not line or not line.startswith("DATA,"):
        return None

    parts = line.split(",")
    if len(parts) != 4:
        return None

    try:
        ticks_us = int(parts[1])
        raw_u16 = int(parts[2])
        value_uv = int(parts[3])
    except ValueError:
        return None

    if ticks_us < 0 or raw_u16 < 0 or raw_u16 > 65535 or value_uv < 0:
        return None
    return DataSample(ticks_us=ticks_us, raw_u16=raw_u16, value_uv=value_uv)


def value_uv_to_resistance_kohm(value_uv: int) -> float:
    if value_uv >= int(ADC_REFERENCE_VOLTAGE_V * 1_000_000):
        return math.inf

    voltage_v = value_uv / 1_000_000.0
    return (
        DIVIDER_FIXED_RESISTANCE_KOHM
        * voltage_v
        / (ADC_REFERENCE_VOLTAGE_V - voltage_v)
    )
