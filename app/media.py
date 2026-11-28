"""ffmpeg helpers. Low priority + few threads so the machine stays responsive."""
import json
import subprocess
from pathlib import Path

NICE = ["nice", "-n", "10"]


def _run(cmd: list[str], timeout: int = 3600) -> str:
    r = subprocess.run(NICE + cmd, capture_output=True, text=True, timeout=timeout)
    if r.returncode != 0:
        raise RuntimeError((r.stderr or "ffmpeg failed")[-400:])
    return r.stdout


def probe(src: Path) -> dict:
    out = _run(["ffprobe", "-v", "error", "-print_format", "json", "-show_format", "-show_streams", str(src)])
    d = json.loads(out)
    v = next((s for s in d.get("streams", []) if s.get("codec_type") == "video"), None)
    has_audio = any(s.get("codec_type") == "audio" for s in d.get("streams", []))
    return {
        "duration": float(d.get("format", {}).get("duration") or 0),
        "width": int(v["width"]) if v else 0,
        "height": int(v["height"]) if v else 0,
        "video": v is not None, "audio": has_audio,
    }


def extract_audio(src: Path, dst: Path) -> None:
    """16 kHz mono mp3: tiny upload for STT, plenty for speech."""
    _run(["ffmpeg", "-y", "-v", "error", "-i", str(src), "-vn", "-ac", "1", "-ar", "16000",
          "-b:a", "32k", "-threads", "2", str(dst)])


def make_proxy(src: Path, dst: Path) -> None:
    """540p h264 preview: cheap to decode in the browser; originals are never touched."""
    tmp = dst.with_suffix(".part.mp4")
    _run(["ffmpeg", "-y", "-v", "error", "-i", str(src),
          "-vf", "scale='if(gt(iw,ih),-2,min(540,iw))':'if(gt(iw,ih),min(540,ih),-2)'",
          "-c:v", "libx264", "-preset", "veryfast", "-crf", "28", "-pix_fmt", "yuv420p",
          "-c:a", "aac", "-b:a", "64k", "-movflags", "+faststart", "-threads", "2", str(tmp)])
    tmp.replace(dst)


def make_thumb(src: Path, dst: Path, at: float) -> None:
    _run(["ffmpeg", "-y", "-v", "error", "-ss", f"{at:.2f}", "-i", str(src), "-frames:v", "1",
          "-vf", "scale=320:-2", "-q:v", "6", str(dst)])
