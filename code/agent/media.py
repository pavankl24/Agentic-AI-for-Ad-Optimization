"""Local creative inspection: images and videos.

- Structural facts (dimensions, duration, dominant colours, frame grabs) come
  from Pillow / ffmpeg and need no model.
- Semantic descriptions (people, objects, on-screen text, product, opening
  scene) come from a vision-capable LLM when one is configured. They are
  cached per media file under code/cache/media/, so the 88 local assets are
  described once and reused across all 500 requests.
"""
from __future__ import annotations

import base64
import hashlib
import io
import json
import shutil
import subprocess
from pathlib import Path

from PIL import Image

from .data import EvidenceStore

CACHE_DIR = Path(__file__).resolve().parents[1] / "cache" / "media"

VISION_PROMPT = (
    "You are inspecting an advertising creative for a marketing analyst. Describe only what is "
    "visible. List: (1) people (count, what they do), (2) product/objects, (3) background/setting, "
    "(4) every piece of on-screen text verbatim, (5) logo/brand cues, (6) any call-to-action or UI "
    "element (buttons, app screens, selectors). Be concise and factual; do not guess performance."
)


def _ffprobe(path: Path) -> dict:
    if not shutil.which("ffprobe"):
        return {}
    try:
        out = subprocess.run(["ffprobe", "-v", "error", "-print_format", "json", "-show_format", "-show_streams", str(path)],
                             capture_output=True, text=True, timeout=30).stdout
        j = json.loads(out or "{}")
    except Exception:
        return {}
    v = next((s for s in j.get("streams", []) if s.get("codec_type") == "video"), {})
    a = any(s.get("codec_type") == "audio" for s in j.get("streams", []))
    return {"duration_s": round(float(j.get("format", {}).get("duration", 0) or 0), 2),
            "width": v.get("width"), "height": v.get("height"), "has_audio": a,
            "fps": v.get("avg_frame_rate")}


def frame_at(path: Path, t_s: float, max_side: int = 640) -> bytes | None:
    if not shutil.which("ffmpeg"):
        return None
    try:
        out = subprocess.run(["ffmpeg", "-v", "error", "-ss", f"{max(t_s, 0):.3f}", "-i", str(path), "-frames:v", "1",
                              "-vf", f"scale='min({max_side},iw)':-2", "-f", "image2", "-vcodec", "mjpeg", "pipe:1"],
                             capture_output=True, timeout=60).stdout
        return out or None
    except Exception:
        return None


def image_bytes(path: Path, max_side: int = 768) -> bytes:
    im = Image.open(path).convert("RGB")
    im.thumbnail((max_side, max_side))
    buf = io.BytesIO()
    im.save(buf, format="JPEG", quality=85)
    return buf.getvalue()


def dominant_colors(img: Image.Image, k: int = 4) -> list[str]:
    small = img.convert("RGB").resize((64, 64))
    q = small.quantize(colors=k, method=Image.Quantize.MEDIANCUT)
    pal = q.getpalette()[: k * 3]
    counts = sorted(q.getcolors(), reverse=True)
    return ["#%02x%02x%02x" % tuple(pal[i * 3:i * 3 + 3]) for _, i in counts[:k]]


def structural_info(path: Path) -> dict:
    ext = path.suffix.lower()
    if ext in (".jpg", ".jpeg", ".png", ".webp"):
        im = Image.open(path)
        w, h = im.size
        return {"type": "image", "width": w, "height": h, "aspect": round(w / h, 3),
                "orientation": "portrait" if h > w else "landscape" if w > h else "square",
                "dominant_colors": dominant_colors(im)}
    if ext in (".mp4", ".mov", ".webm"):
        info = _ffprobe(path)
        info["type"] = "video"
        return info
    return {"type": "other"}


def sample_times(duration: float, n_max: int = 8) -> list[float]:
    if not duration:
        return [0.0]
    pts = [0.0, 1.0, 2.0, 3.0, 4.0, 6.0, 8.0, 10.0, 12.0, 15.0, 20.0, 25.0, 30.0]
    pts = [p for p in pts if p < duration - 0.1]
    if len(pts) > n_max:
        step = len(pts) / n_max
        pts = [pts[int(i * step)] for i in range(n_max)]
    return pts


def contact_sheet(path: Path, times: list[float], width: int = 320) -> bytes | None:
    """One labelled grid image of several video frames: a single vision call
    covers the whole played window instead of one call per frame."""
    from PIL import ImageDraw
    frames = []
    for t in times:
        b = frame_at(path, t, max_side=width)
        if b:
            im = Image.open(io.BytesIO(b)).convert("RGB")
            im.thumbnail((width, width * 2))
            d = ImageDraw.Draw(im)
            m, s_ = int(t // 60), t - 60 * int(t // 60)
            label = f"{m:02d}:{s_:04.1f}"
            d.rectangle([0, 0, 64, 16], fill=(0, 0, 0))
            d.text((3, 2), label, fill=(255, 255, 0))
            frames.append(im)
    if not frames:
        return None
    cols = min(4, len(frames))
    rows = (len(frames) + cols - 1) // cols
    cw, ch = max(f.width for f in frames), max(f.height for f in frames)
    sheet = Image.new("RGB", (cols * cw, rows * ch), (20, 20, 20))
    for i, f in enumerate(frames):
        sheet.paste(f, ((i % cols) * cw, (i // cols) * ch))
    buf = io.BytesIO()
    sheet.save(buf, format="JPEG", quality=82)
    return buf.getvalue()


def window_times(windows_ms: list[tuple[int, int]], per_window: int = 3) -> list[float]:
    ts = []
    for a, b in windows_ms:
        for k in range(per_window):
            ts.append(round((a + (b - a) * (k + 0.5) / per_window) / 1000, 2))
    return sorted(set(ts))


def _cache_key(path: Path, extra: str = "") -> str:
    h = hashlib.sha1((str(path.name) + str(path.stat().st_size) + extra).encode()).hexdigest()[:16]
    return h


def describe(path: Path, llm=None, times: list[float] | None = None) -> dict:
    """Return structural info plus (cached) vision descriptions. `times` lets the
    agent request specific video timestamps (e.g. a segment window)."""
    CACHE_DIR.mkdir(parents=True, exist_ok=True)
    info = structural_info(path)
    info["file"] = path.name
    key = _cache_key(path, json.dumps(times) if times else "")
    cp = CACHE_DIR / f"{key}.json"
    if cp.exists():
        cached = json.loads(cp.read_text())
        info.update(cached)
        return info
    if llm is None or not getattr(llm, "vision_enabled", False):
        info["vision"] = "not available (no vision model configured); structural facts only"
        return info
    try:
        if info["type"] == "image":
            desc = llm.describe_images([image_bytes(path)], VISION_PROMPT)
            info["vision"] = desc
        elif info["type"] == "video":
            ts = times or sample_times(info.get("duration_s") or 0)
            sheet = contact_sheet(path, ts)
            prompt = VISION_PROMPT + (" The image is a contact sheet of frames from ONE video; each tile is labelled with its "
                                      "timestamp (mm:ss.s) in the top-left corner, ordered left-to-right, top-to-bottom. "
                                      "Describe each tile on its own line prefixed with its timestamp (camera angle: forward-facing/"
                                      "side-on/close-up, setting, people, product visibility, any caption text verbatim), then summarise "
                                      "what this stretch of video shows and when the product/app/CTA first appears.")
            info["vision"] = llm.describe_images([sheet] if sheet else [], prompt)
            info["frame_times_s"] = ts
        cp.write_text(json.dumps({k: info[k] for k in ("vision", "frame_times_s") if k in info}))
    except Exception as e:  # never fail the case because of media
        info["vision"] = f"vision call failed: {e.__class__.__name__}"
    return info


def inspect_ad(store: EvidenceStore, ad_id: str, llm=None, times: list[float] | None = None,
               played_windows_ms: list[tuple[int, int]] | None = None) -> dict:
    """played_windows_ms: playback windows reported for this ad's deliveries
    (video_segment_metrics). When given, frames are taken from the portion that
    actually ran, not just the start of the master file."""
    if not times and played_windows_ms:
        times = window_times(played_windows_ms)
    ad = store.ad(ad_id)
    if not ad:
        return {"error": f"unknown ad {ad_id}"}
    out = {"ad_id": ad_id, "brand": ad["brand"], "ad_source": ad["ad_source"], "campaign_id": ad["campaign_id"],
           "ad_copy": ad["ad_copy"], "cta": ad["cta"], "media": []}
    for mp in [m.strip() for m in (ad.get("media_path") or "").splitlines() if m.strip()]:
        p = store.dir / mp
        if p.exists():
            out["media"].append({"path": mp, **describe(p, llm, times)})
        else:
            out["media"].append({"path": mp, "error": "file not found"})
    if played_windows_ms:
        out["played_windows_s"] = [[a / 1000, b / 1000] for a, b in played_windows_ms]
    if not out["media"]:
        out["media_note"] = "text-only ad (no media attached)"
    return out


def b64(b: bytes) -> str:
    return base64.b64encode(b).decode()
