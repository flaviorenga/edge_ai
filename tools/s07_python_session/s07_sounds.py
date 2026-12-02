import wave
from pathlib import Path
import numpy as np

PLAY_RATE_HZ = 48000
TONE_HZ = 1000
TONE_DBFS = -12.0
DURATION_SEC = 10.0
FADE_SEC = 0.02

SQUARE_MAX_HZ = 20000
SWEEP_START_HZ = 100
SWEEP_STOP_HZ = 20000
SWEEP_SEC = 15.0
STEP_DBFS = (-42.0, -36.0, -30.0, -24.0, -18.0, -12.0, -6.0, 0.0)
STEP_SEC = 2.0
NOISE_LOW_HZ = 4500
NOISE_HIGH_HZ = 15000
NOISE_RMS_DBFS = -18.0
NOISE_SEED = 2026

BEEP_DBFS = -12.0
BEEPS = {
    "beep_start": ((1000,), 0.60, 0.00),
    "beep_count": ((1000,), 0.10, 0.00),
    "beep_move": ((660, 880, 1100), 0.15, 0.05),
    "beep_measure": ((1320,), 0.30, 0.00),
    "beep_done": ((1100, 660), 0.20, 0.05),
    "beep_error": ((330, 330, 330), 0.25, 0.10),
}

SCRIPT_DIR = Path(__file__).resolve().parent
SOUND_DIR = SCRIPT_DIR / "sounds"
SOUND_DIR.mkdir(parents=True, exist_ok=True)


def time_axis(duration_sec):
    return np.arange(int(duration_sec * PLAY_RATE_HZ)) / PLAY_RATE_HZ


def fade(t):
    return np.minimum(1.0, np.minimum(t, t[-1] - t) / FADE_SEC)


def write_sound(name, signal):
    sound_path = SOUND_DIR / f"{name}.wav"
    codes = np.round(32767.0 * signal).astype(np.int16)
    with wave.open(str(sound_path), "wb") as wave_file:
        wave_file.setnchannels(1)
        wave_file.setsampwidth(2)
        wave_file.setframerate(PLAY_RATE_HZ)
        wave_file.writeframes(codes.tobytes())
    peak_dbfs = 20.0 * np.log10(np.abs(signal).max())
    rms_dbfs = 20.0 * np.log10(np.sqrt(np.mean(signal ** 2)))
    print(f"SOUND location: {sound_path} | {len(signal) / PLAY_RATE_HZ:.2f} s"
          f" | peak {peak_dbfs:+.1f} dBFS | rms {rms_dbfs:+.1f} dBFS")


def make_tone(tone_hz, tone_dbfs, duration_sec):
    t = time_axis(duration_sec)
    amplitude = 10.0 ** (tone_dbfs / 20.0)
    return amplitude * np.sin(2.0 * np.pi * tone_hz * t) * fade(t)


def make_square():
    t = time_axis(DURATION_SEC)
    signal = np.zeros_like(t)
    for n in range(1, SQUARE_MAX_HZ // TONE_HZ, 2):
        signal += np.sin(2.0 * np.pi * n * TONE_HZ * t) / n
    amplitude = 10.0 ** (TONE_DBFS / 20.0)
    return amplitude * signal / np.abs(signal).max() * fade(t)


def make_sweep():
    t = time_axis(SWEEP_SEC)
    log_ratio = np.log(SWEEP_STOP_HZ / SWEEP_START_HZ)
    phase = (2.0 * np.pi * SWEEP_START_HZ * SWEEP_SEC / log_ratio
             * (np.exp(t / SWEEP_SEC * log_ratio) - 1.0))
    amplitude = 10.0 ** (TONE_DBFS / 20.0)
    return amplitude * np.sin(phase) * fade(t)


def make_steps():
    return np.concatenate([make_tone(TONE_HZ, step_dbfs, STEP_SEC)
                           for step_dbfs in STEP_DBFS])


def make_noise():
    t = time_axis(DURATION_SEC)
    rng = np.random.default_rng(NOISE_SEED)
    spectrum = np.fft.rfft(rng.standard_normal(len(t)))
    frequencies_hz = np.fft.rfftfreq(len(t), 1.0 / PLAY_RATE_HZ)
    spectrum[(frequencies_hz < NOISE_LOW_HZ)
             | (frequencies_hz > NOISE_HIGH_HZ)] = 0.0
    signal = np.fft.irfft(spectrum, len(t))
    signal *= 10.0 ** (NOISE_RMS_DBFS / 20.0) / np.sqrt(np.mean(signal ** 2))
    return signal * fade(t)


def make_beep(notes_hz, note_sec, gap_sec):
    gap = np.zeros(int(gap_sec * PLAY_RATE_HZ))
    parts = []
    for note_hz in notes_hz:
        parts += [make_tone(note_hz, BEEP_DBFS, note_sec), gap]
    return np.concatenate(parts)


write_sound("tone_1000Hz_-12dBFS",
            make_tone(TONE_HZ, TONE_DBFS, DURATION_SEC))
write_sound("square_1000Hz_-12dBFS", make_square())
write_sound("sweep_100Hz_20000Hz_-12dBFS", make_sweep())
write_sound("steps_1000Hz_-42dBFS_0dBFS", make_steps())
write_sound("noise_4500Hz_15000Hz_-18dBFS", make_noise())
for name, (notes_hz, note_sec, gap_sec) in BEEPS.items():
    write_sound(name, make_beep(notes_hz, note_sec, gap_sec))
