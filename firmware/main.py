from machine import ADC, Pin
import sys
import time

BOARD_NAME = "esp32-s3-n16r8"
DEVICE_NAME = "flexible_mechanical_sensor"
PROTOCOL_VERSION = 1
ADC_PIN = 4
ADC_NAME = "adc1_ch3"
ATTEN_DB = 11
RAW_SOURCE = "read_u16"
UNIT = "uV"
SAMPLE_RATE_HZ = 50
SAMPLE_PERIOD_MS = 1000 // SAMPLE_RATE_HZ
BANNER_INTERVAL_MS = 1000
BANNER_LINE = (
    "MLINK,device=%s,proto=%d,board=%s,rate_hz=%d,pin=%d,adc=%s,"
    "atten_db=%d,raw=%s,unit=%s"
    % (
        DEVICE_NAME,
        PROTOCOL_VERSION,
        BOARD_NAME,
        SAMPLE_RATE_HZ,
        ADC_PIN,
        ADC_NAME,
        ATTEN_DB,
        RAW_SOURCE,
        UNIT,
    )
)


def _write_line(text):
    sys.stdout.write(text)
    sys.stdout.write("\n")


def run():
    adc = ADC(Pin(ADC_PIN), atten=ADC.ATTN_11DB)
    next_sample_at = time.ticks_ms()
    next_banner_at = time.ticks_ms()

    while True:
        now = time.ticks_ms()

        if time.ticks_diff(now, next_banner_at) >= 0:
            _write_line(BANNER_LINE)
            next_banner_at = time.ticks_add(next_banner_at, BANNER_INTERVAL_MS)

        if time.ticks_diff(now, next_sample_at) >= 0:
            ticks_us = time.ticks_us()
            raw_u16 = adc.read_u16()
            voltage_uv = adc.read_uv()
            _write_line("DATA,%d,%d,%d" % (ticks_us, raw_u16, voltage_uv))
            next_sample_at = time.ticks_add(next_sample_at, SAMPLE_PERIOD_MS)
            continue

        time.sleep_ms(1)


if __name__ == "__main__":
    run()
