"""Word-level speech timestamps. Uses mlx-whisper on Apple Silicon if installed,
otherwise faster-whisper. Both are optional extras."""
from __future__ import annotations


def words(path: str, language: str | None = None, model: str = "small") -> list:
    try:
        import mlx_whisper  # type: ignore
        repo = {"small": "mlx-community/whisper-small-mlx",
                "medium": "mlx-community/whisper-medium-mlx",
                "large": "mlx-community/whisper-large-v3-turbo"}.get(model, model)
        res = mlx_whisper.transcribe(path, path_or_hf_repo=repo, word_timestamps=True, language=language)
        return [{"text": w["word"].strip(), "start": round(w["start"], 3), "end": round(w["end"], 3)}
                for seg in res["segments"] for w in seg.get("words", [])]
    except ImportError:
        pass
    try:
        from faster_whisper import WhisperModel  # type: ignore
    except ImportError as e:
        raise RuntimeError("Install speech support: pip install mlx-whisper (Mac M-chip) "
                           "or pip install faster-whisper") from e
    m = WhisperModel(model, compute_type="int8")
    segs, _ = m.transcribe(path, language=language, word_timestamps=True, vad_filter=True)
    return [{"text": w.word.strip(), "start": round(w.start, 3), "end": round(w.end, 3)}
            for s in segs for w in (s.words or [])]
