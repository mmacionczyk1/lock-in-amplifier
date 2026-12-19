#!/usr/bin/env python3
"""frame: [SOF=0xAA][cmd u8][payload_len u16 LE][payload][CRC16 u16 LE]
CRC16 Modbus (init 0xFFFF, poly 0xA001)

  cmd                  CmdID               payload
  set_frequency        (mixer + gen)       2 frames, as below
  set_gen_frequency    SET_FREQ_GEN        u32 mHz
  set_mixer_frequency  SET_FREQ_MIXER      u32 mHz
  set_excitation       SET_EXCITATION_GEN  u8 (PWM, SINE, NO_EXCITATION)
  set_amplitude        SET_EXCITATION_AMP  u32 mV (0..3300)
  set_input            SET_AFE_INPUT_MUX   u8 [src<<4 | att]
  set_coupling         SET_AFE_COUPLING    u8 (0=AC, 1=DC)
  set_gain             SET_AFE_GAIN        u16 (lower byte P1, elder P2, one-hot)
  calibrate            CALIBRATE           u16 n | u8 settle | i32 x_ref mV | i32 y_ref mV
  set_gen_mixer_sync   SYNC_GEN_MIXER      u8
  set_ext_sync         SET_EXT_SYNC        u8
"""
import math
import struct
import sys
import threading
import time
from enum import IntEnum

SOF = 0xAA
HEADER_FMT = "<BBH"

FREQ_MIN_HZ = 500.0
FREQ_GEN_MAX_HZ = 100_000.0
FREQ_MIXER_MAX_HZ = 1_000_000.0
AMP_MAX_V = 3.3
CAL_BLOCKS_MAX = 64
CAL_SETTLE_MAX = 255
I32_MAX = 2**31 - 1

P1_GAIN_CODES = {1: 0x01, 2: 0x02, 5: 0x04, 13: 0x08}
P2_GAIN_CODES = {1: 0x01, 5: 0x02, 10: 0x04}


class Cmd(IntEnum):
    SET_FREQ_MIXER = 1
    SET_FREQ_GEN = 2
    SET_EXCITATION_GEN = 3
    SET_EXCITATION_AMP = 4
    STOP_GEN = 5
    SET_AFE_GAIN = 6
    SET_AFE_COUPLING = 7
    SET_AFE_INPUT_MUX = 8
    CALIBRATE = 9
    SET_EXT_SYNC = 10
    SYNC_GEN_MIXER = 11


class Excitation(IntEnum):
    PWM = 0
    SINE = 1
    NO_EXCITATION = 2


class Coupling(IntEnum):
    AC = 0
    DC = 1


class InputSource(IntEnum):
    VIN = 0x8
    VGEN = 0x4
    GND = 0x2


def crc16(data: bytes) -> int:
    crc = 0xFFFF
    for b in data:
        crc ^= b
        for _ in range(8):
            crc = (crc >> 1) ^ 0xA001 if crc & 1 else crc >> 1
    return crc


def build_frame(cmd: int, payload: bytes = b"") -> bytes:
    if len(payload) > 0xFFFF:
        raise ValueError("payload too long (max 65535 B)")
    body = struct.pack(HEADER_FMT, SOF, int(cmd), len(payload)) + payload
    return body + struct.pack("<H", crc16(body))


def list_ports() -> list:
    from serial.tools import list_ports as _lp
    return [p.device for p in _lp.comports()]


def default_port() -> str:
    if sys.platform.startswith("win"):
        return "COM8"
    ports = list_ports()
    return ports[0] if ports else "/dev/ttyACM0"


def _check_freq(freq_hz: float, fmax: float = FREQ_GEN_MAX_HZ) -> float:
    if not math.isfinite(freq_hz) or not FREQ_MIN_HZ <= freq_hz <= fmax:
        raise ValueError(f"frequency {freq_hz} Hz out of range {FREQ_MIN_HZ:g}..{fmax:g} Hz")
    return float(freq_hz)


def check_calibrate_args(x_ref_v, y_ref_v, n_blocks, settle_blocks):
    if not 1 <= n_blocks <= CAL_BLOCKS_MAX:
        raise ValueError(f"n_blocks out of range 1..{CAL_BLOCKS_MAX}")
    if not 1 <= settle_blocks <= CAL_SETTLE_MAX:
        raise ValueError(f"settle_blocks out of range 1..{CAL_SETTLE_MAX}")
    for name, v in (("x_ref_v", x_ref_v), ("y_ref_v", y_ref_v)):
        if not math.isfinite(v) or abs(round(v * 1000)) > I32_MAX:
            raise ValueError(f"{name} out of i32 range [mV]")


class LockIn:
    def __init__(self, port: str = "COM8", timeout: float = 0.1,
                 cmd_gap: float = 0.05, flush_input: bool = True):
        import serial
        self._init_state(cmd_gap, flush_input)
        self._ser = serial.Serial(port, 115200, timeout=timeout, write_timeout=2.0)

    def _init_state(self, cmd_gap: float, flush_input: bool) -> None:
        self._lock = threading.Lock()
        self._last_tx = 0.0
        self.cmd_gap = cmd_gap
        self.flush_input = flush_input
        self.sync_on = None
        self.on_tx = None

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        self.close()

    def close(self):
        if self._ser.is_open:
            self._ser.close()

    @property
    def ser(self):
        return self._ser

    def _send(self, cmd: Cmd, payload: bytes = b"") -> None:
        cmd = Cmd(cmd)
        frame = build_frame(cmd, payload)
        with self._lock:
            wait = self.cmd_gap - (time.monotonic() - self._last_tx)
            if wait > 0:
                time.sleep(wait)
            self._write(frame)
            self._last_tx = time.monotonic()
        if self.on_tx:
            self.on_tx(cmd, frame)

    def _write(self, frame: bytes) -> None:
        if self.flush_input:
            self._ser.reset_input_buffer()
        self._ser.write(frame)
        self._ser.flush()

    def set_gen_mixer_sync(self, on: bool = True) -> None:
        self._send(Cmd.SYNC_GEN_MIXER, struct.pack("<B", bool(on)))
        self.sync_on = bool(on)

    def set_ext_sync(self, on: bool = True) -> None:
        self._send(Cmd.SET_EXT_SYNC, struct.pack("<B", bool(on)))

    def set_gen_frequency(self, freq_hz: float) -> None:
        self._send(Cmd.SET_FREQ_GEN, struct.pack("<I", round(_check_freq(freq_hz) * 1000)))

    def set_mixer_frequency(self, freq_hz: float) -> None:
        fmax = FREQ_MIXER_MAX_HZ if self.sync_on is False else FREQ_GEN_MAX_HZ
        self._send(Cmd.SET_FREQ_MIXER, struct.pack("<I", round(_check_freq(freq_hz, fmax) * 1000)))

    def set_frequency(self, freq_hz: float, mixer: bool = True) -> None:
        _check_freq(freq_hz)
        if mixer:
            self.set_mixer_frequency(freq_hz)
        self.set_gen_frequency(freq_hz)

    def set_excitation(self, mode: Excitation) -> None:
        self._send(Cmd.SET_EXCITATION_GEN, struct.pack("<B", int(Excitation(mode))))

    def set_amplitude(self, amp_v: float) -> None:
        if not math.isfinite(amp_v) or not 0 <= amp_v <= AMP_MAX_V:
            raise ValueError(f"amplitude out of range 0..{AMP_MAX_V} V")
        self._send(Cmd.SET_EXCITATION_AMP, struct.pack("<I", round(amp_v * 1000)))

    def stop_generator(self) -> None:
        self._send(Cmd.STOP_GEN)
        self.set_excitation(Excitation.NO_EXCITATION)

    def set_input(self, source: InputSource, attenuator: bool = False) -> None:
        raw = (int(InputSource(source)) << 4) | bool(attenuator)
        self._send(Cmd.SET_AFE_INPUT_MUX, struct.pack("<B", raw))

    def set_coupling(self, coupling: Coupling) -> None:
        self._send(Cmd.SET_AFE_COUPLING, struct.pack("<B", int(Coupling(coupling))))

    def set_gain(self, p1: int = 1, p2: int = 1) -> None:
        if p1 not in P1_GAIN_CODES:
            raise ValueError(f"p1 must be one of {sorted(P1_GAIN_CODES)}")
        if p2 not in P2_GAIN_CODES:
            raise ValueError(f"p2 must be one of {sorted(P2_GAIN_CODES)}")
        self._send(Cmd.SET_AFE_GAIN, struct.pack("<H", (P2_GAIN_CODES[p2] << 8) | P1_GAIN_CODES[p1]))

    def calibrate(self, x_ref_v: float, y_ref_v: float, n_blocks: int = 16,
                  settle_blocks: int = 2, wait_s: float = 0.0) -> None:
        check_calibrate_args(x_ref_v, y_ref_v, n_blocks, settle_blocks)
        self._send(Cmd.CALIBRATE, struct.pack("<HBii", n_blocks, settle_blocks,
                                              round(x_ref_v * 1000), round(y_ref_v * 1000)))
        if wait_s > 0:
            time.sleep(wait_s)

    set_freq = set_frequency
    set_freq_gen = set_gen_frequency
    set_freq_mixer = set_mixer_frequency
    set_gen_amp = set_amplitude
    set_afe_input_mux = set_input
    set_afe_coupling = set_coupling
    set_afe_gain = set_gain
    stop_gen = stop_generator


if __name__ == "__main__":
    with LockIn(default_port()) as li:
        li.set_excitation(Excitation.SINE)
        li.set_frequency(10_000)
        li.set_amplitude(1.0)
