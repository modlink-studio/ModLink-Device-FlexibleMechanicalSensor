from __future__ import annotations

import threading
import time
from typing import Any

import numpy as np
import serial
from serial.tools import list_ports

from modlink_sdk import Driver, FrameEnvelope, SearchResult, StreamDescriptor

from .protocol import (
    ADC_NAME,
    ADC_PIN,
    ADC_REFERENCE_VOLTAGE_V,
    ATTEN_DB,
    BANNER_LINE,
    BOARD_NAME,
    DIVIDER_FIXED_RESISTANCE_KOHM,
    SAMPLE_RATE_HZ,
    UNIT,
    BannerInfo,
    DataSample,
    decode_serial_line,
    parse_banner_line,
    parse_data_line,
    value_uv_to_resistance_kohm,
)

DEFAULT_DEVICE_ID = "flexible_mechanical_sensor.01"
DEFAULT_DISPLAY_NAME = "柔性力学传感器 (ESP32-S3)"
UV_STREAM_KEY = "adc_uv"
RESISTANCE_STREAM_KEY = "sensor_resistance_kohm"
RESISTANCE_UNIT = "kOhm"
DEFAULT_BAUDRATE = 115200
DEFAULT_CHUNK_SIZE = 10
SERIAL_READ_TIMEOUT_S = 0.2
BANNER_TIMEOUT_S = 2.0
DATA_TIMEOUT_S = 2.0
THREAD_JOIN_TIMEOUT_S = 3.0
CHANNEL_NAMES = ("adc1_ch3",)
RESISTANCE_CHANNEL_NAMES = ("sensor_resistance",)
_CANDIDATE_TOKENS = (
    "espressif",
    "cp210",
    "ch340",
    "ch343",
    "wch",
    "usb serial",
    "usb-enhanced-serial",
)
_BLUETOOTH_TOKENS = ("bluetooth", "bthenum", "蓝牙")


class FlexibleMechanicalSensorDriver(Driver):
    supported_providers = ("serial",)
    banner_timeout_s = BANNER_TIMEOUT_S
    data_timeout_s = DATA_TIMEOUT_S
    serial_read_timeout_s = SERIAL_READ_TIMEOUT_S

    def __init__(self) -> None:
        super().__init__()
        self._port: str | None = None
        self._banner: BannerInfo | None = None
        self._serial: serial.Serial | None = None
        self._reader_thread: threading.Thread | None = None
        self._stop_event = threading.Event()
        self._uv_buffer: list[int] = []
        self._seq = 0

    @property
    def device_id(self) -> str:
        return DEFAULT_DEVICE_ID

    @property
    def display_name(self) -> str:
        return DEFAULT_DISPLAY_NAME

    def descriptors(self) -> list[StreamDescriptor]:
        return [
            StreamDescriptor(
                device_id=self.device_id,
                stream_key=UV_STREAM_KEY,
                payload_type="signal",
                nominal_sample_rate_hz=SAMPLE_RATE_HZ,
                chunk_size=DEFAULT_CHUNK_SIZE,
                channel_names=CHANNEL_NAMES,
                display_name=f"{DEFAULT_DISPLAY_NAME} Microvolts",
                metadata={
                    "unit": UNIT,
                    "board": BOARD_NAME,
                    "pin": ADC_PIN,
                    "adc": ADC_NAME,
                    "atten_db": ATTEN_DB,
                    "baudrate": DEFAULT_BAUDRATE,
                },
            ),
            StreamDescriptor(
                device_id=self.device_id,
                stream_key=RESISTANCE_STREAM_KEY,
                payload_type="signal",
                nominal_sample_rate_hz=SAMPLE_RATE_HZ,
                chunk_size=DEFAULT_CHUNK_SIZE,
                channel_names=RESISTANCE_CHANNEL_NAMES,
                display_name=f"{DEFAULT_DISPLAY_NAME} Resistance",
                metadata={
                    "unit": RESISTANCE_UNIT,
                    "source_unit": UNIT,
                    "divider_fixed_resistance_kohm": DIVIDER_FIXED_RESISTANCE_KOHM,
                    "divider_reference_voltage_v": ADC_REFERENCE_VOLTAGE_V,
                    "board": BOARD_NAME,
                    "pin": ADC_PIN,
                    "adc": ADC_NAME,
                    "atten_db": ATTEN_DB,
                    "baudrate": DEFAULT_BAUDRATE,
                },
            ),
        ]

    def search(self, provider: str) -> list[SearchResult]:
        if provider != "serial":
            raise ValueError("flexible mechanical sensor search provider must be 'serial'")

        results: list[SearchResult] = []
        for port_info in self._candidate_ports(list_ports.comports()):
            banner = self._probe_port(port_info.device)
            if banner is None:
                continue
            results.append(self._build_search_result(port_info, banner))
        return results

    def connect_device(self, config: SearchResult) -> None:
        port = str(config.extra.get("port", "")).strip()
        if not port:
            raise RuntimeError("missing serial port in search result")

        banner = self._probe_port(port)
        if banner is None:
            raise RuntimeError(
                f"flexible mechanical sensor banner not detected on {port}. Expected '{BANNER_LINE}'."
            )

        self._port = port
        self._banner = banner
        self._uv_buffer.clear()
        self._seq = 0

    def disconnect_device(self) -> None:
        self.stop_streaming()
        self._port = None
        self._banner = None
        self._uv_buffer.clear()
        self._seq = 0

    def start_streaming(self) -> None:
        if not self._port:
            raise RuntimeError("device is not connected")
        if self._reader_thread is not None and self._reader_thread.is_alive():
            return

        self._uv_buffer.clear()
        self._seq = 0
        self._stop_event.clear()

        try:
            self._serial = self._open_serial(self._port, timeout=self.serial_read_timeout_s)
        except (serial.SerialException, OSError) as exc:
            raise RuntimeError(f"failed to open {self._port}: {exc}") from exc

        self._reader_thread = threading.Thread(
            target=self._reader_loop,
            name=f"{self.device_id}-reader",
            daemon=True,
        )
        self._reader_thread.start()

    def stop_streaming(self) -> None:
        self._stop_event.set()
        self._close_serial()

        reader_thread = self._reader_thread
        if (
            reader_thread is not None
            and reader_thread.is_alive()
            and threading.current_thread() is not reader_thread
        ):
            reader_thread.join(timeout=THREAD_JOIN_TIMEOUT_S)

        if self._reader_thread is reader_thread:
            self._reader_thread = None
        self._uv_buffer.clear()

    def _candidate_ports(self, ports: list[Any]) -> list[Any]:
        preferred: list[Any] = []
        fallback: list[Any] = []

        for port_info in self._sorted_ports(ports):
            if self._is_bluetooth_port(port_info):
                continue
            if self._looks_like_usb_serial(port_info):
                preferred.append(port_info)
            else:
                fallback.append(port_info)

        return preferred or fallback

    def _sorted_ports(self, ports: list[Any]) -> list[Any]:
        return sorted(ports, key=self._port_sort_key)

    def _port_sort_key(self, port_info: Any) -> tuple[int, str, str]:
        priority = 0 if self._looks_like_usb_serial(port_info) else 1
        device = str(getattr(port_info, "device", "") or "").lower()
        description = str(getattr(port_info, "description", "") or "").lower()
        return (priority, device, description)

    def _port_haystack(self, port_info: Any) -> str:
        return " ".join(
            str(part).strip().lower()
            for part in (
                getattr(port_info, "description", ""),
                getattr(port_info, "manufacturer", ""),
                getattr(port_info, "hwid", ""),
                getattr(port_info, "device", ""),
            )
            if str(part).strip()
        )

    def _looks_like_usb_serial(self, port_info: Any) -> bool:
        haystack = self._port_haystack(port_info)
        hwid = str(getattr(port_info, "hwid", "") or "").upper()
        return any(token in haystack for token in _CANDIDATE_TOKENS) or "USB VID:PID=" in hwid

    def _is_bluetooth_port(self, port_info: Any) -> bool:
        haystack = self._port_haystack(port_info)
        hwid = str(getattr(port_info, "hwid", "") or "").upper()
        return "BTHENUM" in hwid or any(token in haystack for token in _BLUETOOTH_TOKENS)

    def _build_search_result(self, port_info: Any, banner: BannerInfo) -> SearchResult:
        description = str(getattr(port_info, "description", "") or "").strip()
        manufacturer = str(getattr(port_info, "manufacturer", "") or "").strip()
        subtitle_parts = [str(getattr(port_info, "device", "") or "").strip()]
        if description:
            subtitle_parts.append(description)
        elif manufacturer:
            subtitle_parts.append(manufacturer)
        subtitle_parts.append(f"{DEFAULT_BAUDRATE} baud")

        return SearchResult(
            title=self.display_name,
            subtitle=" | ".join(part for part in subtitle_parts if part),
            device_id=self.device_id,
            extra={
                "port": str(getattr(port_info, "device", "") or "").strip(),
                "description": description,
                "manufacturer": manufacturer,
                "baudrate": DEFAULT_BAUDRATE,
                "banner": {
                    "device": banner.device,
                    "proto": banner.proto,
                    "board": banner.board,
                    "rate_hz": banner.rate_hz,
                    "pin": banner.pin,
                    "adc": banner.adc,
                    "atten_db": banner.atten_db,
                    "raw": banner.raw,
                    "unit": banner.unit,
                },
            },
        )

    def _probe_port(self, port: str) -> BannerInfo | None:
        try:
            serial_port = self._open_serial(port, timeout=self.serial_read_timeout_s)
        except (serial.SerialException, OSError):
            return None

        deadline = time.monotonic() + self.banner_timeout_s
        try:
            while time.monotonic() < deadline:
                raw = serial_port.readline()
                line = decode_serial_line(raw)
                banner = parse_banner_line(line)
                if banner is not None:
                    return banner
            return None
        finally:
            try:
                serial_port.close()
            except Exception:
                pass

    def _open_serial(self, port: str, *, timeout: float) -> serial.Serial:
        serial_port = serial.Serial(
            port=port,
            baudrate=DEFAULT_BAUDRATE,
            timeout=timeout,
            write_timeout=timeout,
        )

        for attribute in ("dtr", "rts"):
            try:
                setattr(serial_port, attribute, False)
            except Exception:
                pass

        return serial_port

    def _reader_loop(self) -> None:
        serial_port = self._serial
        if serial_port is None:
            return

        last_sample_at = time.monotonic()
        try:
            while not self._stop_event.is_set():
                try:
                    raw = serial_port.readline()
                except (serial.SerialException, OSError) as exc:
                    if not self._stop_event.is_set():
                        self._report_connection_lost(
                            code="FLEXIBLE_MECHANICAL_SENSOR_SERIAL_ERROR",
                            message="flexible mechanical sensor serial read failed",
                            detail=str(exc),
                        )
                    break

                line = decode_serial_line(raw)
                if line is None:
                    if time.monotonic() - last_sample_at >= self.data_timeout_s:
                        self._report_connection_lost(
                            code="FLEXIBLE_MECHANICAL_SENSOR_TIMEOUT",
                            message="flexible mechanical sensor stream timed out",
                            detail=(
                                "No sensor samples were received within "
                                f"{self.data_timeout_s:.1f}s."
                            ),
                        )
                        break
                    continue

                if parse_banner_line(line) is not None:
                    continue

                sample = parse_data_line(line)
                if sample is None:
                    continue

                last_sample_at = time.monotonic()
                self._push_sample(sample)
        finally:
            self._close_serial()
            self._reader_thread = None

    def _push_sample(self, sample: DataSample) -> None:
        self._uv_buffer.append(sample.value_uv)
        if len(self._uv_buffer) < DEFAULT_CHUNK_SIZE:
            return

        uv_chunk = np.ascontiguousarray(
            np.asarray(self._uv_buffer[:DEFAULT_CHUNK_SIZE], dtype=np.float32).reshape(
                1, DEFAULT_CHUNK_SIZE
            ),
            dtype=np.float32,
        )
        resistance_chunk = np.ascontiguousarray(
            np.asarray(
                [
                    value_uv_to_resistance_kohm(value_uv)
                    for value_uv in self._uv_buffer[:DEFAULT_CHUNK_SIZE]
                ],
                dtype=np.float32,
            ).reshape(1, DEFAULT_CHUNK_SIZE),
            dtype=np.float32,
        )
        del self._uv_buffer[:DEFAULT_CHUNK_SIZE]

        timestamp_ns = time.time_ns()
        seq = self._seq
        uv_frame = FrameEnvelope(
            device_id=self.device_id,
            stream_key=UV_STREAM_KEY,
            timestamp_ns=timestamp_ns,
            data=uv_chunk,
            seq=seq,
        )
        resistance_frame = FrameEnvelope(
            device_id=self.device_id,
            stream_key=RESISTANCE_STREAM_KEY,
            timestamp_ns=timestamp_ns,
            data=resistance_chunk,
            seq=seq,
        )
        uv_emitted = self._emit_frame(uv_frame)
        resistance_emitted = self._emit_frame(resistance_frame)
        if uv_emitted or resistance_emitted:
            self._seq += 1

    def _report_connection_lost(
        self,
        *,
        code: str,
        message: str,
        detail: str,
    ) -> None:
        self._stop_event.set()
        self._emit_connection_lost(
            {
                "code": code,
                "message": message,
                "detail": detail,
                "port": self._port or "",
            }
        )

    def _close_serial(self) -> None:
        serial_port = self._serial
        self._serial = None
        if serial_port is None:
            return
        try:
            serial_port.close()
        except Exception:
            pass

    def _emit_frame(self, frame: FrameEnvelope) -> bool:
        emit_frame = getattr(super(), "emit_frame", None)
        if callable(emit_frame):
            return bool(emit_frame(frame))

        try:
            self.sig_frame.emit(frame)
        except RuntimeError:
            return False
        return True

    def _emit_connection_lost(self, payload: object) -> bool:
        emit_connection_lost = getattr(super(), "emit_connection_lost", None)
        if callable(emit_connection_lost):
            return bool(emit_connection_lost(payload))

        try:
            self.sig_connection_lost.emit(payload)
        except RuntimeError:
            return False
        return True
