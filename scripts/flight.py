"""Rebuild the auth backdrop: uv run --with pillow --with numpy scripts/flight.py"""

from pathlib import Path

import numpy as np
from PIL import Image, ImageFilter

random = np.random.default_rng(42)
width, height = 1800, 2048
y, x = np.ogrid[0 : 1 : complex(height), 0 : 1 : complex(width)]
base = 13 + 19 * np.exp(-(((x - 0.6) / 0.5) ** 2) - ((y - 0.32) / 0.37) ** 2)
glow = np.zeros_like(base)
stars = np.zeros_like(base)


def scatter(x, y, energy, layer):
    a = (x * width).astype(int)
    b = (y * height).astype(int)
    keep = (a >= 0) & (b >= 0) & (a < width) & (b < height)
    np.add.at(layer, (b[keep], a[keep]), energy[keep])


def wave(x, z):
    return (
        0.53
        - 0.12 * x
        + 0.065 * np.sin(6 * x - 1.6 + z * 0.75)
        + z * (0.045 + 0.04 * np.sin(x * 6 + 1))
        - 0.10 * x**5
    )


for i in range(235):
    z = random.normal(0, 0.82)
    t = np.linspace(0, 1, 3200)
    intensity = random.uniform(2, 34) * np.exp(-abs(z) * 1.5)
    scatter(t, wave(t, z), intensity * (1 + np.cos(t * 8 + i)), glow)

for count, spread, brightness in [(420000, 0.008, 28), (125000, 0.035, 85), (35000, 0.09, 135)]:
    t = random.random(count)
    z = random.normal(0, 0.95, count)
    scatter(
        t,
        wave(t, z) + random.normal(0, spread, count),
        brightness * random.random(count) ** 3,
        stars,
    )

t = random.random(7600)
scatter(t, random.random(len(t)), random.random(len(t)) ** 4 * 168, stars)


def blur(arr, radius):
    img = Image.fromarray(np.minimum(255, arr).astype("uint8"))
    return np.asarray(img.filter(ImageFilter.GaussianBlur(radius)), dtype=float)


light = blur(glow, 0.55) * 0.46 + blur(glow, 5) * 0.62 + blur(glow, 48) * 1.6
light += blur(stars, 0.48) * 1.48 + blur(stars, 3) * 1.1
for a, b, s in [
    (0.15, 0.43, 1),
    (0.29, 0.29, 0.45),
    (0.85, 0.25, 0.7),
    (0.72, 0.58, 0.55),
    (0.41, 0.19, 0.52),
    (0.92, 0.51, 0.44),
]:
    u, v = (x - a) * width / s, (y - b) * height / s
    light += 225 * np.exp(-np.abs(u * v) / 17 - (u * u + v * v) / 580)
    light += 42 * np.exp(-(u * u + v * v) / 730)

level = base + light * np.clip(1.7 - y * 1.55, 0, 1)
level += random.normal(0, 1.9, level.shape)
rgb = np.stack([level * 0.98, level, level * 1.026 + 1], axis=2)
path = Path(__file__).resolve().parents[1] / "web/art/flight.webp"
Image.fromarray(rgb.clip(0, 255).astype("uint8")).save(path, quality=90)
