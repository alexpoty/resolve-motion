"""Word-level speech timestamps. Uses mlx-whisper on Apple Silicon if installed,
otherwise faster-whisper. Both are optional extras."""
from __future__ import annotations


# Whisper leaves out "um" and repeated words unless its prompt shows that they are wanted.
VERBATIM = {"en": "Um, uh, so, um, let me, let me start again. Uh, okay.",
            "ru": "Э-э, ну, эм, сейчас, сейчас ещё раз. Ммм, так.",
            "uk": "Е-е, ну, ем, зараз, зараз ще раз. Ммм, так."}


def words(path: str, language: str | None = None, model: str = "small", verbatim: bool = False) -> list:
    """verbatim: keep repeats and stumbles (raw takes) instead of the tidy text subtitles need."""
    extra = {"condition_on_previous_text": False, "initial_prompt": VERBATIM.get(language or "")} if verbatim else {}
    try:
        import mlx_whisper  # type: ignore
        repo = {"small": "mlx-community/whisper-small-mlx",
                "medium": "mlx-community/whisper-medium-mlx",
                "large": "mlx-community/whisper-large-v3-turbo"}.get(model, model)
        res = mlx_whisper.transcribe(path, path_or_hf_repo=repo, word_timestamps=True, language=language, **extra)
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
    segs, _ = m.transcribe(path, language=language, word_timestamps=True, vad_filter=True, **extra)
    return [{"text": w.word.strip(), "start": round(w.start, 3), "end": round(w.end, 3)}
            for s in segs for w in (s.words or [])]
