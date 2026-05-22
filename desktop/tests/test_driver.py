from __future__ import annotations

from unittest.mock import patch

import serial

from flexible_mechanical_sensor.driver import FlexibleMechanicalSensorDriver
from flexible_mechanical_sensor.protocol import BANNER_LINE, DataSample, parse_banner_line
from modlink_sdk import DriverContext


class FakePortInfo:
    def __init__(
        self,
        device: str,
        description: str = "",
        manufacturer: str = "",
        hwid: str = "",
    ) -> None:
        self.device = device
        self.description = description
        self.manufacturer = manufacturer
        self.hwid = hwid


class FakeSerial:
    def __init__(self, lines: list[bytes] | None = None, error: Exception | None = None):
        self._lines = list(lines or [])
        self._error = error
        self.closed = False
        self.dtr = True
        self.rts = True

    def readline(self) -> bytes:
        if self._error is not None:
            raise self._error
        if self._lines:
            return self._lines.pop(0)
        return b""

    def close(self) -> None:
        self.closed = True


def bind_driver(driver: FlexibleMechanicalSensorDriver) -> tuple[list[object], list[object]]:
    frames: list[object] = []
    events: list[object] = []
    driver.bind(
        DriverContext(
            frame_sink=frames.append,
            connection_lost_sink=events.append,
        )
    )
    return frames, events


def test_probe_port_ignores_noise_until_banner() -> None:
    driver = FlexibleMechanicalSensorDriver()
    fake_serial = FakeSerial(
        [
            b"rst:0x1\n",
            b"random boot line\n",
            (BANNER_LINE + "\n").encode("utf-8"),
        ]
    )

    with patch.object(driver, "_open_serial", return_value=fake_serial):
        banner = driver._probe_port("COM5")

    assert banner is not None
    assert banner.device == "flexible_mechanical_sensor"
    assert fake_serial.closed is True


def test_search_skips_bluetooth_virtual_ports() -> None:
    driver = FlexibleMechanicalSensorDriver()
    banner = parse_banner_line(BANNER_LINE)
    ports = [
        FakePortInfo(
            "COM9",
            description="蓝牙链接上的标准串行 (COM9)",
            manufacturer="Microsoft",
            hwid="BTHENUM\\DEVICE",
        ),
        FakePortInfo(
            "COM14",
            description="USB-Enhanced-SERIAL CH343 (COM14)",
            manufacturer="wch.cn",
            hwid="USB VID:PID=1A86:55D3",
        ),
    ]
    probed_ports: list[str] = []

    def fake_probe(port: str):
        probed_ports.append(port)
        return banner if port == "COM14" else None

    with (
        patch("flexible_mechanical_sensor.driver.list_ports.comports", return_value=ports),
        patch.object(driver, "_probe_port", side_effect=fake_probe),
    ):
        results = driver.search("serial")

    assert probed_ports == ["COM14"]
    assert len(results) == 1
    assert results[0].title == "柔性力学传感器 (ESP32-S3)"
    assert results[0].extra["port"] == "COM14"


def test_descriptors_expose_uv_and_resistance_streams() -> None:
    driver = FlexibleMechanicalSensorDriver()

    descriptors = driver.descriptors()

    assert [descriptor.stream_key for descriptor in descriptors] == [
        "adc_uv",
        "sensor_resistance_kohm",
    ]
    assert [descriptor.metadata["unit"] for descriptor in descriptors] == ["uV", "kOhm"]


def test_push_sample_emits_chunked_uv_and_resistance_frames() -> None:
    driver = FlexibleMechanicalSensorDriver()
    frames, _ = bind_driver(driver)

    with patch("flexible_mechanical_sensor.driver.time.time_ns", return_value=123456789):
        for index in range(10):
            driver._push_sample(
                DataSample(
                    ticks_us=index,
                    raw_u16=1000 + index,
                    value_uv=1_650_000,
                )
            )

    assert len(frames) == 2
    uv_frame = frames[0]
    assert uv_frame.timestamp_ns == 123456789
    assert uv_frame.stream_id == "flexible_mechanical_sensor.01:adc_uv"
    assert uv_frame.data.shape == (1, 10)
    assert str(uv_frame.data.dtype) == "float32"
    assert uv_frame.data.tolist()[0] == [1_650_000.0] * 10
    assert uv_frame.seq == 0

    resistance_frame = frames[1]
    assert resistance_frame.timestamp_ns == 123456789
    assert resistance_frame.stream_id == (
        "flexible_mechanical_sensor.01:sensor_resistance_kohm"
    )
    assert resistance_frame.data.shape == (1, 10)
    assert str(resistance_frame.data.dtype) == "float32"
    assert resistance_frame.data.tolist()[0] == [680.0] * 10
    assert resistance_frame.seq == 0


def test_reader_loop_reports_timeout() -> None:
    driver = FlexibleMechanicalSensorDriver()
    _, events = bind_driver(driver)
    driver._port = "COM5"
    driver._serial = FakeSerial()
    driver.data_timeout_s = 0.0

    driver._reader_loop()

    assert len(events) == 1
    assert events[0]["code"] == "FLEXIBLE_MECHANICAL_SENSOR_TIMEOUT"


def test_reader_loop_reports_serial_error() -> None:
    driver = FlexibleMechanicalSensorDriver()
    _, events = bind_driver(driver)
    driver._port = "COM5"
    driver._serial = FakeSerial(error=serial.SerialException("boom"))

    driver._reader_loop()

    assert len(events) == 1
    assert events[0]["code"] == "FLEXIBLE_MECHANICAL_SENSOR_SERIAL_ERROR"
