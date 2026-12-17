"""Rebuild landing prints: uv run --with numpy --with pillow scripts/print_art.py"""

from pathlib import Path

import numpy as np
from PIL import Image

root = Path(__file__).resolve().parents[1] / "site"
rng = np.random.default_rng(42)


def print_screen(name, tone, pitch):
    h, w = tone.shape
    y, x = np.ogrid[:h, :w]
    grain = rng.normal(0, 0.085, tone.shape)
    for scale, weight in [(9, 0.07), (34, 0.065), (96, 0.045)]:
        noise = rng.standard_normal((h // scale, w // scale)).astype("f")
        grain += weight * np.asarray(
            Image.fromarray(noise).resize((w, h), Image.Resampling.BICUBIC)
        )
    phase = (x + 0.82 * y) * 2 * np.pi / pitch
    threshold = 0.5 + 0.31 * np.sin(phase) + 0.18 * np.cos((y - 0.82 * x) * 2 * np.pi / pitch)
    ink = tone + grain * np.clip(tone * 5, 0, 1) > threshold
    image = Image.fromarray(np.uint8(255 - ink * 228))
    image.resize((w // 2, h // 2), Image.Resampling.LANCZOS).save(root / f"{name}.webp", quality=92)


def print_ring():
    # Rotate a complete circular print before projecting it onto the ellipse.
    y, x = np.ogrid[-1:1:3200j, -1:1:3200j]
    r = np.hypot(x, y) / 0.65
    angle = np.arctan2(y, x)
    width = 0.202 + 0.014 * np.cos(3 * angle) + 0.01 * np.sin(7 * angle)
    tone = 1.04 * np.exp(-(((r - 1) / width) ** 4))
    tone += 0.29 * np.exp(-(((r - 1) / 0.36) ** 2))
    for a in [-2.7, -0.5, 1.3]:
        tone += 0.24 * np.exp(-(((r - 1.24) / 0.2) ** 2) + 19 * (np.cos(angle - a) - 1))
    print_screen("arc", tone * np.clip((1.53 - r) * 9, 0, 1), 18)


y, x = np.mgrid[-1:1:840j, -1:1:840j]
u, v = 0.88 * x + 0.475 * y, 0.88 * y - 0.475 * x
layers = np.zeros_like(u)
for i in range(-2, 3):
    layers = np.where(
        (abs(u) < 0.59) & (abs(v + 0.21 * i - 0.24 * u) < 0.27),
        0.22 + 0.12 * (i + 2) + u * 0.28,
        layers,
    )
print_screen("layers", layers, 15)
r = np.hypot(u, v)
print_screen("sphere", (r < 0.77) * (0.51 + 0.25 * np.sin(39 * v + 6 * r * r) + 0.26 * u), 14)
ring = np.hypot(u, v * 1.52)
print_screen(
    "loop", np.exp(-(((ring - 0.58) / 0.24) ** 4)) * (0.57 + 0.36 * np.cos(5 * u - 3 * v)), 14
)
print_ring()
