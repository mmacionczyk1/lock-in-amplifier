import math
import struct
import threading
import time

import numpy as np

from lockin_api import Cmd, Coupling, Excitation, InputSource, LockIn, crc16

BLOCK_S = 0.05
P1 = {0x01: 1, 0x02: 2, 0x04: 5, 0x08: 13}
P2 = {0x01: 1, 0x02: 5, 0x04: 10}


class SimLockIn(LockIn):
    def __init__(self, buf, tau: float = 0.8, r: float = 200.0, c: float = 100e-9, seed: int = 0):
        self._init_state(cmd_gap=0.0, flush_input=False)
        self.buf, self.tau, self.rc = buf, tau, r * c
        self.rng = np.random.default_rng(seed)
        self.f_gen = self.f_mix = 1000.0
        self.exc, self.amp = Excitation.SINE, 1.0
        self.src, self.att = InputSource.VIN, False
        self.coupling, self.gain = Coupling.AC, 1
        self.sync, self.ext = True, False
        self.cal_off, self.cal_gain = 0j, 1 + 0j
        self._cal = None
        self._state, self._beat = 0j, 0.0
        self._halt = threading.Event()
        self._thread = threading.Thread(target=self._run, daemon=True)

    def start(self):
        self._thread.start()

    def close(self):
        self._halt.set()
        if self._thread.is_alive():
            self._thread.join(1.0)

    @property
    def ser(self):
        return None

    def _write(self, frame: bytes) -> None:
        sof, cmd, n = struct.unpack_from("<BBH", frame)
        assert sof == 0xAA and len(frame) == 6 + n
        assert struct.unpack_from("<H", frame, 4 + n)[0] == crc16(frame[:4 + n])
        p = frame[4:4 + n]
        if cmd == Cmd.SET_FREQ_MIXER:
            mhz = struct.unpack("<I", p)[0]
            if 500_000 <= mhz <= 1_000_000_000:
                self.f_mix = mhz / 1000
                if self.sync:
                    self.f_gen = self.f_mix
        elif cmd == Cmd.SET_FREQ_GEN:
            mhz = struct.unpack("<I", p)[0]
            if mhz >= 500_000:
                self.f_gen = mhz / 1000
                if self.sync:
                    self.f_mix = self.f_gen
        elif cmd == Cmd.SET_EXCITATION_GEN:
            self.exc = Excitation(p[0])
        elif cmd == Cmd.SET_EXCITATION_AMP:
            mv = struct.unpack("<I", p)[0]
            if mv <= 3300:
                self.amp = mv / 1000
        elif cmd == Cmd.SET_AFE_INPUT_MUX:
            self.src, self.att = InputSource(p[0] >> 4), bool(p[0] & 1)
        elif cmd == Cmd.SET_AFE_COUPLING:
            self.coupling = Coupling(1 if p[0] else 0)
        elif cmd == Cmd.SET_AFE_GAIN:
            g = struct.unpack("<H", p)[0]
            self.gain = P1[g & 0xFF] * P2[g >> 8]
        elif cmd == Cmd.SET_EXT_SYNC:
            self.ext = bool(p[0])
        elif cmd == Cmd.SYNC_GEN_MIXER:
            self.sync = bool(p[0])
            self.f_mix = self.f_gen
        elif cmd == Cmd.CALIBRATE:
            n_blocks, settle, x, y = struct.unpack("<HBii", p)
            if n_blocks and n_blocks <= 64 and settle:
                dur = (2 * (settle + n_blocks) + 1) * BLOCK_S
                self._cal = (time.monotonic() + dur, x / 1000, y / 1000)

    def _raw(self, src) -> complex:
        f = self.f_gen
        off = (0.012 + 0.007j) * (1 + f / 2e5)
        if self.exc == Excitation.NO_EXCITATION or src == InputSource.GND:
            return off
        z = complex(self.amp)
        if self.exc == Excitation.PWM:
            z *= 4 / math.pi
        if src == InputSource.VIN:
            z *= 1 / (1 + 2j * math.pi * f * self.rc)
        chain = 0.93 * np.exp(-2j * math.pi * f * 6e-7)
        if self.coupling == Coupling.AC:
            chain *= (1j * f / 20) / (1 + 1j * f / 20)
        chain *= self.gain * (0.1 if self.att else 1.0)
        if abs(self.f_mix - f) > 20:
            return off
        return complex(chain * z) + off

    def _run(self):
        t_next = time.monotonic()
        while not self._halt.is_set():
            t_next += BLOCK_S
            time.sleep(max(0.0, t_next - time.monotonic()))
            if self._cal:
                t_end, x, y = self._cal
                if time.monotonic() < t_end:
                    continue
                off = self._raw(InputSource.GND)
                ref = self._raw(InputSource.VGEN) - off
                if abs(ref) > 1e-6:
                    self.cal_off, self.cal_gain = off, complex(math.hypot(x, y) / abs(ref))
                self._cal = None
            target = self._raw(self.src)
            self._state += (target - self._state) * (1 - math.exp(-BLOCK_S / max(self.tau, 1e-3)))
            self._beat += 2 * math.pi * (self.f_gen - self.f_mix) * BLOCK_S
            z = self._state * np.exp(1j * self._beat)
            z = (z - self.cal_off) * self.cal_gain
            z += 3e-4 * (self.rng.normal() + 1j * self.rng.normal())
            ph = round((180 + math.degrees(np.angle(z))) * 100) % 36000
            self.buf.push(round(abs(z) * 1e6), ph)
