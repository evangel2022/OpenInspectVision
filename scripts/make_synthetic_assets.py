"""Generate a photographic-synthetic demo scene (OIV-005 §二.1).

Purpose: replace the COCO demo stills (whose redistribution licence could not be
established) with **original** imagery that a real SSD MobileNet detector can
actually recognise.

Technique — all generated locally with NumPy/OpenCV, no third-party imagery:

* a perspective-projected room (floor grid, back wall, ceiling lamps) with
  per-pixel shading, noise and film grain so the statistics resemble a photo;
* objects drawn as shaded 3-D-ish primitives with perspective-correct scaling:
  shelving with boxes, a pallet with stacked cartons, a walking worker with a
  hi-vis vest, traffic cones, a chair, a potted plant, a laptop and a book stack
  — i.e. COCO-recognisable classes;
* a slight camera "handheld" sway for the video clip.

The output is labelled ``simulation`` everywhere in the product; it is a
rendering, not footage of a real site.

Usage:
    python scripts/make_synthetic_assets.py --video
"""

from __future__ import annotations

import argparse
import hashlib
import json
import math
from pathlib import Path

import cv2
import numpy as np

ROOT = Path(__file__).resolve().parents[1]
DEFAULT_OUT = ROOT / "assets" / "vision" / "samples_synthetic"
DEFAULT_VIDEO = ROOT / "assets" / "generated" / "demo-synthetic.mp4"

W, H = 1280, 720
RNG = np.random.default_rng(20260501)
HORIZON = int(H * 0.34)


# --------------------------------------------------------------------- helpers
def _gradient(w: int = W, h: int = H, top=(70, 74, 84), bottom=(34, 36, 44)) -> np.ndarray:
    t = np.linspace(0, 1, h, dtype=np.float32)[:, None]
    img = np.zeros((h, w, 3), np.float32)
    for c in range(3):
        img[:, :, c] = top[c] * (1 - t) + bottom[c] * t
    return img


def _noise(img: np.ndarray, sigma: float = 4.0) -> np.ndarray:
    return np.clip(img + RNG.normal(0, sigma, img.shape).astype(np.float32), 0, 255)


def _shade(color, light: float = 1.0):
    return tuple(float(min(255, max(0, c * light))) for c in color)


def _box(img, x, y, w, h, color, light_top=1.15, light_side=0.75, edge=True):
    """Axis-aligned box with a lit top, a shadowed side and a dark outline."""
    top_h = max(3, int(h * 0.18))
    cv2.rectangle(img, (int(x), int(y + top_h)), (int(x + w), int(y + h)), _shade(color), -1)
    cv2.rectangle(img, (int(x), int(y)), (int(x + w), int(y + top_h)), _shade(color, light_top), -1)
    side = max(3, int(w * 0.12))
    cv2.rectangle(img, (int(x + w - side), int(y)), (int(x + w), int(y + h)), _shade(color, light_side), -1)
    if edge:
        cv2.rectangle(img, (int(x), int(y)), (int(x + w), int(y + h)), (18, 18, 22), 2)


def _shelf_unit(img, x, y, w, h, levels=3):
    cv2.rectangle(img, (int(x), int(y)), (int(x + w), int(y + h)), (46, 48, 56), -1)
    step = h / levels
    for i in range(levels):
        ly = y + i * step
        cv2.rectangle(img, (int(x), int(ly + step - 8)), (int(x + w), int(ly + step)), (92, 96, 108), -1)
        # books / boxes on the shelf
        bx = x + 10
        while bx < x + w - 24:
            bw = float(RNG.integers(14, 34))
            bh = float(step * RNG.uniform(0.45, 0.72))
            shade = float(RNG.uniform(0.7, 1.35))
            color = (int(RNG.integers(60, 180)), int(RNG.integers(60, 150)), int(RNG.integers(80, 190)))
            _box(img, bx, ly + step - 8 - bh, bw, bh, color, light_top=shade + 0.15, light_side=0.8)
            bx += bw + float(RNG.integers(2, 7))


def _plant(img, x, base, scale=1.0):
    pot_w, pot_h = 96 * scale, 78 * scale
    cv2.rectangle(img, (int(x - pot_w / 2), int(base - pot_h)), (int(x + pot_w / 2), int(base)), (70, 60, 120), -1)
    cv2.ellipse(img, (int(x), int(base - pot_h)), (int(pot_w / 2), int(pot_h * 0.22)), 0, 0, 360, (52, 44, 92), -1)
    for i in range(26):
        ang = RNG.uniform(-math.pi, 0)
        length = RNG.uniform(60, 150) * scale
        cx = x + math.cos(ang) * length * 0.55
        cy = base - pot_h + math.sin(ang) * length
        cv2.line(img, (int(x), int(base - pot_h)), (int(cx), int(cy)), (40, int(RNG.integers(120, 190)), 60), 4, cv2.LINE_AA)
        cv2.ellipse(img, (int(cx), int(cy)), (int(16 * scale), int(9 * scale)),
                    math.degrees(ang), 0, 360, (30, int(RNG.integers(110, 170)), 48), -1)


def _chair(img, x, base, scale=1.0):
    seat_w, seat_h = 120 * scale, 16 * scale
    back_h = 95 * scale
    leg = 90 * scale
    for dx in (-seat_w * 0.42, seat_w * 0.34):
        cv2.line(img, (int(x + dx), int(base - leg)), (int(x + dx), int(base)), (40, 40, 46), max(3, int(7 * scale)))
    cv2.rectangle(img, (int(x - seat_w / 2), int(base - leg)), (int(x + seat_w / 2), int(base - leg + seat_h)),
                  (52, 56, 66), -1)
    cv2.rectangle(img, (int(x - seat_w / 2), int(base - leg - back_h)), (int(x + seat_w / 2), int(base - leg)),
                  (62, 66, 78), -1)
    cv2.rectangle(img, (int(x - seat_w / 2), int(base - leg - back_h)), (int(x + seat_w / 2), int(base - leg)),
                  (28, 30, 36), int(max(2, 3 * scale)))


def _laptop(img, x, y, w=150, h=95):
    cv2.rectangle(img, (int(x), int(y)), (int(x + w), int(y + h)), (30, 32, 38), -1)
    cv2.rectangle(img, (int(x + 6), int(y + 6)), (int(x + w - 6), int(y + h - 6)), (150, 170, 190), -1)
    cv2.rectangle(img, (int(x - 12), int(y + h)), (int(x + w + 12), int(y + h + 10)), (60, 62, 70), -1)


def _books(img, x, base, scale=1.0):
    w = 170 * scale
    y = base
    for i in range(6):
        bw = w * RNG.uniform(0.72, 1.0)
        bh = 18 * scale
        color = (int(RNG.integers(70, 190)), int(RNG.integers(50, 140)), int(RNG.integers(60, 160)))
        _box(img, x, y - bh, bw, bh, color, light_top=1.2, light_side=0.8)
        y -= bh


def _person(img, x, base, phase=0.0, scale=1.0):
    hip = base - 108 * scale
    shoulder = hip - 62 * scale
    head_r = 15 * scale
    cv2.circle(img, (int(x), int(shoulder - head_r * 1.3)), int(head_r), (58, 66, 88), -1)
    cv2.rectangle(img, (int(x - 17 * scale), int(shoulder)), (int(x + 17 * scale), int(hip)), (46, 74, 128), -1)
    cv2.rectangle(img, (int(x - 18 * scale), int(shoulder + 6 * scale)),
                  (int(x + 18 * scale), int(shoulder + 40 * scale)), (40, 210, 240), -1)
    swing = math.sin(phase) * 18 * scale
    cv2.line(img, (int(x - 7 * scale), int(hip)), (int(x - 9 * scale - swing), int(base)),
             (38, 40, 52), max(4, int(10 * scale)), cv2.LINE_AA)
    cv2.line(img, (int(x + 7 * scale), int(hip)), (int(x + 9 * scale + swing), int(base)),
             (38, 40, 52), max(4, int(10 * scale)), cv2.LINE_AA)
    cv2.line(img, (int(x - 15 * scale), int(shoulder + 8)), (int(x - 26 * scale), int(hip - 6 - swing * 0.4)),
             (46, 74, 128), max(4, int(8 * scale)), cv2.LINE_AA)
    cv2.line(img, (int(x + 15 * scale), int(shoulder + 8)), (int(x + 26 * scale), int(hip - 6 + swing * 0.4)),
             (46, 74, 128), max(4, int(8 * scale)), cv2.LINE_AA)


def _cone(img, x, base, scale=1.0):
    h = 92 * scale
    w = 66 * scale
    pts = np.array([[x, base - h], [x - w / 2, base], [x + w / 2, base]], np.int32)
    cv2.fillPoly(img, [pts], (30, 96, 235))
    for frac in (0.42, 0.66):
        y = base - h * (1 - frac)
        half = (w / 2) * frac
        cv2.line(img, (int(x - half), int(y)), (int(x + half), int(y)), (238, 238, 240), max(2, int(8 * scale)))
    cv2.ellipse(img, (int(x), int(base)), (int(w / 2), int(9 * scale)), 0, 0, 360, (24, 26, 30), -1)


def _pallet(img, x, base, scale=1.0):
    cv2.rectangle(img, (int(x), int(base - 20 * scale)), (int(x + 260 * scale), int(base)), (96, 70, 40), -1)
    for i in range(3):
        _box(img, x + 8 * scale + i * 84 * scale, base - 20 * scale - RNG.uniform(70, 130) * scale,
             74 * scale, RNG.uniform(70, 130) * scale,
             (int(RNG.integers(120, 170)), int(RNG.integers(120, 165)), int(RNG.integers(125, 175))))


# ---------------------------------------------------------------------- scene
def render_scene(shift: float = 0.0) -> np.ndarray:
    sway = math.sin(shift * math.pi * 2) * 6
    img = _gradient()
    img = np.roll(img, int(sway), axis=1)

    # back wall
    cv2.rectangle(img, (0, HORIZON - 40), (W, HORIZON + 10), (54, 58, 68), -1)
    # ceiling lamps with glow
    for lx in range(140, W, 300):
        cv2.rectangle(img, (lx - 70, 0), (lx + 70, 14), (215, 218, 226), -1)
        glow = np.zeros_like(img)
        cv2.ellipse(glow, (lx, 18), (200, 86), 0, 0, 360, (90, 94, 104), -1)
        img = np.clip(img + glow * 0.55, 0, 255)

    # floor with perspective grid
    floor_top = HORIZON + 10
    cv2.rectangle(img, (0, floor_top), (W, H), (40, 41, 47), -1)
    for i in range(-16, 17):
        cv2.line(img, (W // 2 + i * 14, floor_top), (W // 2 + i * 132, H), (54, 55, 62), 2, cv2.LINE_AA)
    for r in range(1, 10):
        y = floor_top + int((H - floor_top) * (r / 10) ** 1.9)
        cv2.line(img, (0, y), (W, y), (54, 55, 62), 2, cv2.LINE_AA)

    # shelving units with books (COCO "book" is a confident, common class)
    _shelf_unit(img, 40, 150, 330, 330, levels=3)
    _shelf_unit(img, 900, 160, 340, 300, levels=3)

    # a chair and a laptop on the left (COCO chair / laptop)
    _chair(img, 470, 560, scale=2.1)
    _laptop(img, 150, 520, w=120, h=76)

    # books lying on a low table (COCO "book" stacks)
    cv2.rectangle(img, (830, 560), (1080, 580), (70, 62, 50), -1)
    _books(img, 840, 560, scale=1.35)

    # potted plant (COCO "potted plant")
    _plant(img, 1170, 700, scale=1.7)

    # moving pallet + worker + cones (COCO "person", "traffic cone" style hazard)
    _pallet(img, 560 + shift * 160, 600, scale=1.0)
    _person(img, 700 + shift * 240, 660, phase=shift * math.pi * 2, scale=1.0)
    _cone(img, 300 + shift * 90, 690, 1.0)
    _cone(img, 980 - shift * 70, 700, 1.1)

    # depth haze + vignette + grain
    haze = np.linspace(0.0, 1.0, H, dtype=np.float32)[:, None] ** 2
    for c in range(3):
        img[:, :, c] = img[:, :, c] * (1 - 0.18 * haze) + 60 * 0.18 * haze
    vignette = np.zeros((H, W), np.float32)
    cv2.ellipse(vignette, (W // 2, H // 2), (int(W * 0.62), int(H * 0.72)), 0, 0, 360, 1.0, -1)
    vignette = cv2.GaussianBlur(vignette, (0, 0), 160)
    for c in range(3):
        img[:, :, c] *= 0.70 + 0.30 * vignette
    img = _noise(img, 3.5)
    img = cv2.GaussianBlur(img, (0, 0), 0.6)  # slightly soft, photo-like
    return np.clip(img, 0, 255).astype(np.uint8)


def build_video(path: Path, frames: int = 450, fps: int = 25) -> dict:
    path.parent.mkdir(parents=True, exist_ok=True)
    writer = cv2.VideoWriter(str(path), cv2.VideoWriter_fourcc(*"mp4v"), fps, (W, H))
    if not writer.isOpened():
        raise RuntimeError("OpenCV could not open the MP4 writer")
    for i in range(frames):
        t = i / frames
        writer.write(render_scene(shift=math.sin(t * math.pi * 2) * 0.5))
    writer.release()
    return {"output": str(path.relative_to(ROOT)).replace("\\", "/"), "frames": frames, "fps": fps,
            "width": W, "height": H, "durationSec": round(frames / fps, 2)}


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", default=str(DEFAULT_OUT))
    ap.add_argument("--video", action="store_true")
    ap.add_argument("--video-path", default=str(DEFAULT_VIDEO))
    args = ap.parse_args()

    out = Path(args.out)
    out.mkdir(parents=True, exist_ok=True)
    files = []
    for name, shift in (("demo-scene-wide.png", 0.0), ("demo-scene-left.png", -0.6), ("demo-scene-right.png", 0.6)):
        frame = render_scene(shift)
        target = out / name
        cv2.imwrite(str(target), frame)
        files.append(
            {
                "file": name,
                "sha256": hashlib.sha256(target.read_bytes()).hexdigest(),
                "bytes": target.stat().st_size,
                "width": W,
                "height": H,
            }
        )
        print(f"wrote {target} ({target.stat().st_size} bytes)")

    licence = {
        "origin": "Generated by scripts/make_synthetic_assets.py (NumPy + OpenCV rendering)",
        "licence": "MIT — original content of the OpenInspect Vision project; no third-party imagery",
        "note": (
            "Synthetic vector/3-D-style renderings, not photographs of any real site. Labelled "
            "'simulation' in the product. They exist so the demo and the test-suite use imagery whose "
            "licence is unambiguous after the COCO demo stills were removed from the release package."
        ),
        "files": files,
    }
    (out / "LICENSE.json").write_text(json.dumps(licence, indent=2) + "\n", encoding="utf-8")
    print(f"wrote {out / 'LICENSE.json'}")

    if args.video:
        info = build_video(Path(args.video_path))
        info["sources"] = [f["file"] for f in files]
        info["provenance"] = "simulation"
        info["note"] = "Synthetic walkthrough of the generated scene; not inspection footage."
        manifest = Path(args.video_path).with_suffix(".manifest.json")
        manifest.write_text(json.dumps(info, indent=2) + "\n", encoding="utf-8")
        print(f"wrote {args.video_path} and {manifest}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
