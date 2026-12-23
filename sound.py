"""Retro 8-bit music and sound effects, synthesized at startup (stdlib only).

Playback uses Windows MCI, which can mix several files at once (winsound
cannot). Any audio failure is swallowed: the game must run without sound.
"""
from __future__ import annotations

import ctypes
import math
import os
import random
import struct
import tempfile
import wave

RATE = 22050
STEP = 0.205 # one eighth note (seconds)
NOTES = {"C": 0, "D": 2, "E": 4, "F": 5, "G": 7, "G#": 8, "A": 9, "B": 11}


def _freq(name):
    midi = 12 * (int(name[-1]) + 1) + NOTES[name[:-1]]
    return 440.0 * 2 ** ((midi - 69) / 12)


def _tone(f0, dur, vol=0.2, duty=0.5, f1=None):
    """Square wave with a short decay, optionally sliding from f0 to f1."""
    n = int(RATE * dur)
    out, phase = [], 0.0
    for i in range(n):
        f = f0 + ((f1 or f0) - f0) * i / n
        phase = (phase + f / RATE) % 1.0
        env = min(1.0, i / 60) * (1.0 - 0.7 * i / n) * min(1.0, (n - i) / 60)
        out.append((vol if phase < duty else -vol) * env)
    return out


def _noise(dur, vol):
    rng = random.Random(1)
    n = int(RATE * dur)
    return [rng.uniform(-vol, vol) * (1 - i / n) ** 2 for i in range(n)]


def _seq(names, dur, **kw):
    return [s for name in names.split() for s in _tone(_freq(name), dur, **kw)]


def _wave(harmonics, size=512):
    table = [sum(amp * math.sin(2 * math.pi * h * i / size)
                 for h, amp in harmonics) for i in range(size)]
    peak = max(map(abs, table))
    return [v / peak for v in table]


# soft waves: few harmonics, so nothing screeches
LEAD = _wave([(1, 1.0), (3, 0.28), (5, 0.1)])
BASS = _wave([(1, 1.0), (3, -0.11)])

# Korobeiniki, the Russian folk tune (note:length in eighths, - is a rest)
MELODY = """
E5:2 B4 C5 D5:2 C5 B4   A4:2 A4 C5 E5:2 D5 C5   B4:3 C5 D5:2 E5:2   C5:2 A4:2 A4:4
D5:3 F5 A5:2 G5 F5      E5:3 C5 E5:2 D5 C5      B4:2 B4 C5 D5:2 E5:2 C5:2 A4:2 A4:2 -:2
E5:4 C5:4  D5:4 B4:4  C5:4 A4:4  G#4:4 B4:2 -:2
E5:4 C5:4  D5:4 B4:4  C5:2 E5:2 A5:4  G#5:6 -:2
"""
ROOTS = "E2 A2 E2 A2 D2 C2 E2 A2  A2 E2 A2 E2 A2 E2 A2 E2".split()


def _add(mix, start, freq, dur, vol, table):
    n = int(RATE * dur)
    step = freq * len(table) / RATE
    for i in range(n):
        env = min(1.0, i / 150, (n - i) / 500) * (1.0 - 0.45 * i / n)
        mix[(start + i) % len(mix)] += vol * env * table[int(i * step) % len(table)]


def _music():
    """16-bar loop: lead with echo, bouncing bass and light drums."""
    eighth = int(RATE * STEP)
    mix = [0.0] * (eighth * 8 * len(ROOTS))
    t = 0
    for token in MELODY.split():
        name, _, length = token.partition(":")
        length = int(length or 1)
        if name != "-":
            dur = STEP * length * 0.95
            _add(mix, t, _freq(name), dur, 0.11, LEAD)
            _add(mix, t + eighth * 3 // 2, _freq(name), dur, 0.025, LEAD)  # echo
        t += eighth * length
    kick = _tone(130, 0.08, 0.07, f1=45)
    hat = _noise(0.03, 0.025)
    for i in range(8 * len(ROOTS)):
        start = i * eighth
        _add(mix, start, _freq(ROOTS[i // 8]) * (2 if i % 2 else 1),
             STEP * 0.8, 0.1, BASS)
        for j, v in enumerate(hat if i % 2 else (kick if i % 4 == 0 else [])):
            mix[start + j] += v
    return mix


def _effects():
    return {
        "move": _tone(220, 0.035, 0.12),
        "rotate": _tone(330, 0.06, 0.15, 0.25, 660),
        "hold": _seq("E5 A4", 0.05),
        "drop": [a + b for a, b in zip(_tone(160, 0.12, 0.2, f1=50),
                                       _noise(0.12, 0.2))],
        "lock": _tone(130, 0.07, 0.18),
        "clear": _seq("C5 E5 G5 C6", 0.06),
        "tetris": _seq("C5 E5 G5 C6 G5 C6 E6", 0.08, duty=0.25),
        "level": _seq("G4 C5 E5 G5 E5 G5", 0.09),
        "over": _seq("E5 C5 A4 F4 D4 A3", 0.18),
        "pause": _seq("B5 F5", 0.07),
    }


class Sound:
    def __init__(self):
        self.ok = False
        self.muted = False
        self.playing = False
        try:
            self.mm = ctypes.WinDLL("winmm")
            folder = tempfile.mkdtemp(prefix="tetris_snd_")
            sounds = dict(_effects(), music=_music())
            for name, samples in sounds.items():
                path = os.path.join(folder, name + ".wav")
                with wave.open(path, "wb") as w:
                    w.setnchannels(1)
                    w.setsampwidth(2)
                    w.setframerate(RATE)
                    w.writeframes(b"".join(
                        struct.pack("<h", int(32767 * max(-1, min(1, s))))
                        for s in samples))
                self._mci(f'open "{path}" type mpegvideo alias t_{name}')
            self.ok = True
        except Exception:
            pass

    def _mci(self, command):
        self.mm.mciSendStringW(command, None, 0, None)

    def play(self, name):
        if self.ok and not self.muted:  # ok first: may be stubbed
            self._mci(f"play t_{name} from 0")

    def music(self, on):
        """Call every frame; only acts when the wanted state changes."""
        if not self.ok:
            return
        on = on and not self.muted
        if on == self.playing:
            return
        self.playing = on
        self._mci("play t_music repeat" if on else "pause t_music")

    def toggle_mute(self):
        self.muted = not self.muted

    def close(self):
        if self.ok:
            self._mci("close all")
            self.ok = False
