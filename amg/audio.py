"""Audio analysis: beats, onsets, loudness, frequency bands, pauses, sections.

Pure numpy, no librosa. Audio is decoded with ffmpeg (system ffmpeg or the
binary bundled with the imageio-ffmpeg package).
"""
from __future__ import annotations

import json
import shutil
import subprocess
from dataclasses import dataclass, asdict, field

import numpy as np

SR = 22050
HOP = 256          # ~11.6 ms analysis hop
NFFT = 2048

# Named bands in Hz used by most effects.
BANDS = {
    "sub": (20, 60),
    "bass": (60, 160),
    "lowmid": (160, 500),
    "mid": (500, 2000),
    "high": (2000, 6000),
    "air": (6000, 11000),
}


def ffmpeg_exe() -> str:
    exe = shutil.which("ffmpeg")
    if exe:
        return exe
    try:
        import imageio_ffmpeg  # type: ignore
        return imageio_ffmpeg.get_ffmpeg_exe()
    except Exception as e:  # pragma: no cover
        raise RuntimeError("ffmpeg not found: pip install imageio-ffmpeg") from e


def load_audio(path: str, sr: int = SR) -> np.ndarray:
    """Decode any audio/video file to mono float32 at `sr`."""
    cmd = [ffmpeg_exe(), "-v", "error", "-i", path, "-vn", "-ac", "1",
           "-ar", str(sr), "-f", "f32le", "-"]
    out = subprocess.run(cmd, capture_output=True, check=True).stdout
    return np.frombuffer(out, dtype=np.float32).copy()


def _stft_mag(y: np.ndarray) -> np.ndarray:
    pad = NFFT // 2
    y = np.pad(y, (pad, pad))
    n = 1 + (len(y) - NFFT) // HOP
    if n <= 0:
        return np.zeros((NFFT // 2 + 1, 0), np.float32)
    win = np.hanning(NFFT).astype(np.float32)
    mags = []
    chunk = 2048
    for s in range(0, n, chunk):
        e = min(n, s + chunk)
        idx = np.arange(s, e)[:, None] * HOP + np.arange(NFFT)[None, :]
        frames = y[idx] * win
        mags.append(np.abs(np.fft.rfft(frames, axis=1)).astype(np.float32))
    return np.concatenate(mags, 0).T  # (bins, frames)


def _norm(x: np.ndarray, pct: float = 98.0) -> np.ndarray:
    if x.size == 0:
        return x
    lo = np.percentile(x, 5)
    hi = np.percentile(x, pct)
    if hi - lo < 1e-9:
        return np.zeros_like(x)
    return np.clip((x - lo) / (hi - lo), 0, 1)


def _smooth_env(x: np.ndarray, attack: float, release: float) -> np.ndarray:
    """One-pole attack/release follower (coefficients per sample, 0..1)."""
    out = np.empty_like(x)
    v = 0.0
    for i, s in enumerate(x):
        a = attack if s > v else release
        v = v + a * (s - v)
        out[i] = v
    return out


def _pick_peaks(env: np.ndarray, rate: float, min_gap: float, delta: float) -> np.ndarray:
    w = max(1, int(0.1 * rate))
    peaks = []
    last = -1e9
    for i in range(1, len(env) - 1):
        lo, hi = max(0, i - w), min(len(env), i + w + 1)
        if env[i] == env[lo:hi].max() and env[i] > env[max(0, i - 3 * w):hi].mean() + delta:
            if (i - last) / rate >= min_gap:
                peaks.append(i)
                last = i
    return np.array(peaks, dtype=int)


def _tempo_and_beats(onset: np.ndarray, rate: float):
    """Autocorrelation tempo + dynamic-programming beat tracking (Ellis 2007)."""
    if len(onset) < rate * 2:
        return 0.0, np.array([], int)
    o = onset - onset.mean()
    ac = np.correlate(o, o, mode="full")[len(o) - 1:]
    min_lag, max_lag = int(rate * 60 / 200), int(rate * 60 / 60)
    lags = np.arange(min_lag, min(max_lag, len(ac) - 1))
    if len(lags) == 0:
        return 0.0, np.array([], int)
    # weight towards ~120 bpm
    bpm = 60 * rate / lags
    weight = np.exp(-0.5 * (np.log2(bpm / 120.0) / 0.9) ** 2)
    period = int(lags[np.argmax(ac[lags] * weight)])
    tempo = 60.0 * rate / period

    tightness = 100.0
    score = onset.astype(np.float64).copy()
    back = np.full(len(onset), -1)
    prange = np.arange(-2 * period, -period // 2)
    txcost = -tightness * (np.log(-prange / period) ** 2)
    for i in range(len(onset)):
        cand = i + prange
        ok = cand >= 0
        if not ok.any():
            continue
        vals = score[cand[ok]] + txcost[ok]
        j = int(np.argmax(vals))
        score[i] = onset[i] + vals[j]
        back[i] = cand[ok][j]
    # start from best score in the last period
    tail = score[-period:]
    i = len(score) - period + int(np.argmax(tail))
    beats = []
    while i >= 0:
        beats.append(i)
        i = back[i]
    beats = np.array(beats[::-1], int)
    # drop weak leading/trailing beats (silence)
    if len(beats):
        thr = 0.1 * np.median(onset[beats]) if np.median(onset[beats]) > 0 else 0
        keep = onset[beats] >= thr
        beats = beats[keep] if keep.any() else beats
        on_idx = np.nonzero(onset > 0.3)[0]
        if len(on_idx):
            beats = beats[(beats >= on_idx[0] - rate * 0.1) & (beats <= on_idx[-1] + rate * 0.1)]
    return float(tempo), beats


@dataclass
class Analysis:
    path: str
    duration: float
    fps: float
    tempo: float
    beats: list            # seconds
    downbeats: list        # every 4th beat, seconds
    onsets: list           # seconds
    bass_hits: list        # seconds (kick-like transients)
    silences: list         # [start, end] seconds
    sections: list         # boundaries in seconds
    curves: dict = field(default_factory=dict)  # name -> list per video frame, 0..1
    spectrum: list = field(default_factory=list)  # frames x N log bands, 0..1

    def to_json(self) -> str:
        return json.dumps(asdict(self))

    @staticmethod
    def from_json(s: str) -> "Analysis":
        return Analysis(**json.loads(s))

    def summary(self) -> dict:
        return {
            "duration_sec": round(self.duration, 2),
            "fps": self.fps,
            "tempo_bpm": round(self.tempo, 1),
            "beats": len(self.beats),
            "first_beats": [round(b, 2) for b in self.beats[:8]],
            "bass_hits": len(self.bass_hits),
            "onsets": len(self.onsets),
            "silences": [[round(a, 2), round(b, 2)] for a, b in self.silences[:20]],
            "sections": [round(s, 2) for s in self.sections],
            "curves": list(self.curves.keys()),
        }


def analyze(path: str, fps: float, n_spectrum: int = 16) -> Analysis:
    y = load_audio(path)
    return analyze_signal(y, SR, fps, path=path, n_spectrum=n_spectrum)


def analyze_signal(y: np.ndarray, sr: int, fps: float, path: str = "", n_spectrum: int = 16) -> Analysis:
    duration = len(y) / sr
    rate = sr / HOP
    S = _stft_mag(y)
    freqs = np.fft.rfftfreq(NFFT, 1 / sr)
    logS = np.log1p(10 * S)

    # onset strength: half-wave rectified spectral flux
    flux = np.maximum(0, np.diff(logS, axis=1, prepend=logS[:, :1])).sum(0)
    flux[:4] = 0  # STFT edge artefact
    onset = _norm(flux)
    tempo, beat_idx = _tempo_and_beats(onset, rate)
    onset_idx = _pick_peaks(onset, rate, 0.08, 0.08)

    # per-band energy
    band_env = {}
    for name, (lo, hi) in BANDS.items():
        m = (freqs >= lo) & (freqs < hi)
        band_env[name] = S[m].sum(0) if m.any() else np.zeros(S.shape[1])
    lowflux = np.maximum(0, np.diff(logS[(freqs >= 30) & (freqs < 160)], axis=1, prepend=0)).sum(0) \
        if S.shape[1] else np.zeros(0)
    bass_idx = _pick_peaks(_norm(lowflux), rate, 0.18, 0.25)

    rms = np.sqrt(np.convolve(y.astype(np.float64) ** 2, np.ones(HOP) / HOP, "same")[::HOP])[:S.shape[1]]

    # resample curves to the video frame grid
    n_vf = max(1, int(round(duration * fps)))
    t_vf = np.arange(n_vf) / fps
    t_a = np.arange(S.shape[1]) / rate

    def to_frames(x):
        if len(x) == 0:
            return np.zeros(n_vf)
        return np.interp(t_vf, t_a, x)

    # envelope followers: fast attack, slower release -> nice "pump" motion
    att, rel = 0.6, 0.08
    curves = {}
    curves["rms"] = _smooth_env(_norm(to_frames(rms)), att, rel)
    for name, env in band_env.items():
        curves[name] = _smooth_env(_norm(to_frames(np.log1p(env))), att, rel)
    curves["onset"] = _smooth_env(to_frames(onset), 0.9, 0.25)
    # beat impulse curve: 1 on beat decaying exponentially
    beat_t = t_a[beat_idx] if len(beat_idx) else np.array([])
    imp = np.zeros(n_vf)
    for b in beat_t:
        i = int(round(b * fps))
        if 0 <= i < n_vf:
            imp[i] = 1.0
    curves["beat"] = _smooth_env(imp, 1.0, 0.25)

    # log-spaced spectrum bands for EQ bars
    edges = np.geomspace(40, min(12000, sr / 2 - 1), n_spectrum + 1)
    spec = []
    for i in range(n_spectrum):
        m = (freqs >= edges[i]) & (freqs < edges[i + 1])
        e = S[m].sum(0) if m.any() else np.zeros(S.shape[1])
        spec.append(_smooth_env(_norm(to_frames(np.log1p(e))), att, rel))
    spectrum = np.round(np.array(spec).T, 3).tolist() if spec else []

    # silences: rms below -40 dBFS-ish relative for >= 0.35 s
    db = 20 * np.log10(np.maximum(rms, 1e-6))
    ref = np.percentile(db, 95) if len(db) else 0
    quiet = db < ref - 35
    silences = []
    start = None
    for i, q in enumerate(quiet):
        if q and start is None:
            start = i
        if (not q or i == len(quiet) - 1) and start is not None:
            a, b = start / rate, i / rate
            if b - a >= 0.35:
                silences.append([round(a, 3), round(b, 3)])
            start = None

    # sections: novelty on smoothed band profile (checkerboard on self-similarity
    # is overkill here; use big changes in 4-second averaged loudness/brightness)
    sections = [0.0]
    if duration > 8:
        prof = np.stack([curves[k] for k in ("bass", "mid", "high", "rms")], 1)
        win = int(fps * 4)
        if len(prof) > 2 * win:
            csum = np.cumsum(np.vstack([np.zeros((1, 4)), prof]), 0)
            nov = np.zeros(len(prof))
            for i in range(win, len(prof) - win):
                a = (csum[i] - csum[i - win]) / win
                b = (csum[i + win] - csum[i]) / win
                nov[i] = np.abs(a - b).sum()
            pk = _pick_peaks(_norm(nov), fps, 6.0, 0.25)
            sections += [round(i / fps, 2) for i in pk if nov[i] > 0]

    def r(a):
        return [round(float(x), 3) for x in a]

    beats_s = r(beat_t)
    return Analysis(
        path=path, duration=duration, fps=fps, tempo=tempo,
        beats=beats_s, downbeats=beats_s[::4],
        onsets=r(t_a[onset_idx]) if len(onset_idx) else [],
        bass_hits=r(t_a[bass_idx]) if len(bass_idx) else [],
        silences=silences, sections=sections,
        curves={k: np.round(v, 3).tolist() for k, v in curves.items()},
        spectrum=spectrum,
    )
