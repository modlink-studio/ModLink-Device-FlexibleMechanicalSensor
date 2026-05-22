from __future__ import annotations

import math

from flexible_mechanical_sensor.protocol import (
    BANNER_LINE,
    decode_serial_line,
    parse_banner_line,
    parse_data_line,
    value_uv_to_resistance_kohm,
)


def test_decode_serial_line_rejects_non_utf8() -> None:
    assert decode_serial_line(b"\xff\xfe") is None


def test_parse_banner_line_accepts_expected_banner() -> None:
    banner = parse_banner_line(BANNER_LINE)

    assert banner is not None
    assert banner.device == "flexible_mechanical_sensor"
    assert banner.board == "esp32-s3-n16r8"
    assert banner.pin == 4
    assert banner.adc == "adc1_ch3"
    assert banner.unit == "uV"


def test_parse_banner_line_rejects_unexpected_banner() -> None:
    assert (
        parse_banner_line(
            "MLINK,device=flexible_mechanical_sensor,proto=1,board=esp32-s3-n16r8,"
            "rate_hz=50,pin=5,adc=adc1_ch3,atten_db=11,raw=read_u16,unit=uV"
        )
        is None
    )


def test_parse_data_line_accepts_valid_sample() -> None:
    sample = parse_data_line("DATA,123456,45678,987654")

    assert sample is not None
    assert sample.ticks_us == 123456
    assert sample.raw_u16 == 45678
    assert sample.value_uv == 987654


def test_parse_data_line_rejects_bad_records() -> None:
    assert parse_data_line("") is None
    assert parse_data_line("DATA,abc,1,2") is None
    assert parse_data_line("DATA,1,-1,2") is None
    assert parse_data_line("DATA,1,1,-2") is None
    assert parse_data_line("DATA,1,70000,2") is None
    assert parse_data_line("NOPE,1,2,3") is None


def test_value_uv_to_resistance_kohm_uses_divider_formula() -> None:
    assert value_uv_to_resistance_kohm(0) == 0.0
    assert value_uv_to_resistance_kohm(1_650_000) == 680.0
    assert math.isinf(value_uv_to_resistance_kohm(3_300_000))
