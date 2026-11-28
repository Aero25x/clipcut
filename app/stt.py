"""Speech-to-text with word timestamps. Providers: ElevenLabs Scribe, local faster-whisper."""
import os
from pathlib import Path

import httpx

_whisper = None


SETTINGS = Path(os.environ.get("CLIPCUT_DATA", "/data")) / "settings.json"


def set_provider(p: str) -> None:
    import json
    SETTINGS.parent.mkdir(parents=True, exist_ok=True)
    SETTINGS.write_text(json.dumps({"stt": p}))


def provider() -> str:
    import json
    p = os.environ.get("STT_PROVIDER", "off").lower() or "off"  # off by default: nothing is transcribed
    try:  # a choice made in the UI wins over .env
        p = json.loads(SETTINGS.read_text()).get("stt", p)
    except (OSError, ValueError):
        pass
    has_key = bool(os.environ.get("ELEVENLABS_API_KEY"))
    if p == "auto":
        return "elevenlabs" if has_key else "openrouter" if os.environ.get("OPENROUTER_API_KEY") else "local"
    return p


def is_cloud() -> bool:
    """Cloud providers do the heavy work remotely, so several clips can go in parallel."""
    return provider() in ("openrouter", "elevenlabs")


BATCH = int(os.environ.get("CLOUD_BATCH", "7"))


def available() -> dict:
    p = provider()
    try:
        import faster_whisper  # noqa: F401
        local = True
    except ImportError:
        local = False
    ok = p != "off" and (bool(os.environ.get("ELEVENLABS_API_KEY")) if p == "elevenlabs"
                         else bool(os.environ.get("OPENROUTER_API_KEY")) if p == "openrouter" else local)
    return {"provider": p, "enabled": p != "off", "ready": ok, "local_installed": local,
            "elevenlabs_key": bool(os.environ.get("ELEVENLABS_API_KEY")),
            "openrouter_key": bool(os.environ.get("OPENROUTER_API_KEY"))}


def transcribe(audio: Path) -> list[dict]:
    if provider() == "off":
        raise RuntimeError("Voice detection is off (set STT_PROVIDER in .env)")
    p = provider()
    return _elevenlabs(audio) if p == "elevenlabs" else _openrouter(audio) if p == "openrouter" else _local(audio)


def _elevenlabs(audio: Path) -> list[dict]:
    key = os.environ.get("ELEVENLABS_API_KEY")
    if not key:
        raise RuntimeError("ELEVENLABS_API_KEY is not set (see .env.example)")
    data = {"model_id": os.environ.get("ELEVENLABS_STT_MODEL", "scribe_v1"),
            "timestamps_granularity": "word", "tag_audio_events": "false"}
    if os.environ.get("STT_LANGUAGE"):
        data["language_code"] = os.environ["STT_LANGUAGE"]
    with audio.open("rb") as fh:
        r = httpx.post("https://api.elevenlabs.io/v1/speech-to-text", headers={"xi-api-key": key},
                       data=data, files={"file": (audio.name, fh, "audio/mpeg")}, timeout=900)
    if r.status_code != 200:
        raise RuntimeError(f"ElevenLabs {r.status_code}: {r.text[:200]}")
    return [{"t": w["text"], "s": round(w["start"], 3), "e": round(w["end"], 3)}
            for w in r.json().get("words", []) if w.get("type") == "word" and w.get("text", "").strip()]


def _local(audio: Path) -> list[dict]:
    global _whisper
    try:
        from faster_whisper import WhisperModel
    except ImportError:
        raise RuntimeError("No STT available: set ELEVENLABS_API_KEY or build with WITH_WHISPER=1")
    if _whisper is None:
        _whisper = WhisperModel(os.environ.get("WHISPER_MODEL", "small"), device="cpu", compute_type="int8",
                                cpu_threads=2, download_root=os.environ.get("HF_HOME", "/tmp") + "/whisper")
    import subprocess

    import numpy as np  # decode with ffmpeg ourselves: skips faster-whisper's PyAV decoder (version clash)
    raw = subprocess.run(["ffmpeg", "-v", "error", "-i", str(audio), "-f", "f32le", "-ac", "1", "-ar", "16000", "-"],
                         capture_output=True, check=True).stdout
    segs, _ = _whisper.transcribe(np.frombuffer(raw, dtype=np.float32), word_timestamps=True, vad_filter=True,
                                  language=os.environ.get("STT_LANGUAGE") or None)
    return [{"t": w.word.strip(), "s": round(w.start, 3), "e": round(w.end, 3)}
            for s in segs for w in (s.words or []) if w.word.strip()]


def _openrouter(audio: Path, chunk: int = 240) -> list[dict]:
    """OpenRouter /audio/transcriptions (verbose_json + word timestamps). Long audio is sent in
    4-minute pieces (provider timeout is ~60 s per request); timestamps are shifted back."""
    import base64
    import subprocess
    import tempfile

    key = os.environ.get("OPENROUTER_API_KEY")
    if not key:
        raise RuntimeError("OPENROUTER_API_KEY is not set")
    model = os.environ.get("OPENROUTER_STT_MODEL", "elevenlabs/scribe-v2")
    words: list[dict] = []
    with tempfile.TemporaryDirectory() as td:
        subprocess.run(["ffmpeg", "-v", "error", "-i", str(audio), "-f", "segment", "-segment_time", str(chunk),
                        "-c", "copy", f"{td}/p%03d.mp3"], check=True, capture_output=True)
        for i, part in enumerate(sorted(Path(td).glob("p*.mp3"))):
            body = {"model": model, "response_format": "verbose_json", "timestamp_granularities": ["word"],
                    "input_audio": {"data": base64.b64encode(part.read_bytes()).decode(), "format": "mp3"}}
            if os.environ.get("STT_LANGUAGE"):
                body["language"] = os.environ["STT_LANGUAGE"]
            r = httpx.post("https://openrouter.ai/api/v1/audio/transcriptions", json=body,
                           headers={"Authorization": f"Bearer {key}"}, timeout=180)
            if r.status_code != 200:
                raise RuntimeError(f"OpenRouter {r.status_code}: {r.text[:200]}")
            ws = r.json().get("words")
            if not ws:
                if r.json().get("text", "").strip():
                    raise RuntimeError(f"model {model} returned no word timestamps; set OPENROUTER_STT_MODEL")
                continue
            off = i * chunk
            words += [{"t": w["word"].strip(), "s": round(w["start"] + off, 3), "e": round(w["end"] + off, 3)}
                      for w in ws if w.get("type", "word") == "word" and w.get("word", "").strip()]
    return words
