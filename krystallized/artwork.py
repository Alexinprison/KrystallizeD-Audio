"""Original procedural artwork for tracks without album art."""
from __future__ import annotations

from functools import lru_cache
from pathlib import Path

import numpy as np
from PIL import Image, ImageDraw


@lru_cache(maxsize=1)
def landscape() -> Image.Image:
    """A night sky and reflected mountain silhouettes, reproducible at every seek."""
    n = 1024
    rng = np.random.default_rng(314)
    y, x = np.mgrid[:n, :n].astype("float32") / n
    colors = [(20, 17, 65), (74, 53, 156), (197, 98, 189), (255, 175, 141), (56, 35, 117)]
    stops = [0, .28, .48, .61, 1.0]
    sky = np.stack([np.interp(y, stops, channel) for channel in zip(*colors)], axis=2)
    distance = np.hypot(x - .55, y - .412)
    sky += np.exp(-distance[..., None] ** 2 * 17) * [88, 47, 25]
    sun = distance < .187
    sky[sun] = [255, 235, 191] - (y[sun, None] - .225) * [0, 220, 150]
    image = Image.fromarray(sky.clip(0, 255).astype("uint8"))
    draw = ImageDraw.Draw(image, "RGBA")
    for _ in range(600):
        u, v = rng.random(2)
        if v > .49 or (u - .55)**2 + (v - .412)**2 < .038:
            continue
        size = rng.choice([1, 1, 1, 2, 3])
        draw.ellipse((u*n, v*n, u*n+size, v*n+size), (255, 238, 251, int(rng.integers(80, 255))))
    for u, v, length in ((.36, .08, .15), (.86, .17, .09), (.18, .31, .055)):
        for i in range(100):
            t = i / 100 * length
            draw.line(((u-t)*n, (v+.65*t)*n, (u-t-.002)*n, (v+.65*t+.0013)*n),
                      (255, 229, 210, 30 + 2*i), 2)
    # Midpoint noise on multiple scales gives each ridge a distinct outline.
    for layer, color in enumerate(["#c269ad", "#934ea0", "#653b98", "#47287c", "#2a1b59", "#171337"]):
        contour = np.interp(x[0], [0, .25, .45, .6, .8, 1],
                            [.32, .404, .51, .46, .39, .29]) + layer * .041
        for knots in (9, 19, 48, 121, 400):
            contour += np.interp(x[0], np.linspace(0, 1, knots), rng.normal(size=knots)) * (.32 / knots)
        draw.polygon([(0, n)] + list(enumerate((contour * n).tolist())) + [(n, n)], fill=color)
    horizon = 670
    data = np.array(image, dtype=np.float32)
    water = data[horizon:]
    ripple = np.arange(len(water), dtype=float)
    ripple += rng.normal(size=len(water)) * (1.8 + ripple / 32)
    water[:] = data[np.clip(horizon - ripple.astype(int) - 1, 0, horizon-1)] * [.68, .61, .84]
    water += np.linspace(0, 1, len(water))[:, None, None] * [12, 6, 20]
    data += rng.normal(0, 3, (n, n, 1)).astype("float32")
    image = Image.fromarray(data.clip(0, 255).astype("uint8"))
    draw = ImageDraw.Draw(image, "RGBA")
    for _ in range(680):
        u, v = rng.random(2)
        w = rng.uniform(.002, .09)
        line_y = horizon + (n-horizon) * v
        draw.line((u*n, line_y, (u+w)*n, line_y), (255, 186, 229, int(rng.integers(5, 55))), 1)
    return image

ASSETS = Path(__file__).with_name("assets")


@lru_cache(maxsize=4)
def theme_art(key: str) -> Image.Image:
    """Full-bleed illustration. The jacket itself is cropped at render size."""
    if key == "legacy":
        return landscape()
    name = "seraph.png" if key == "prism" else "oracle.png"
    with Image.open(ASSETS / name) as image:
        return image.convert("RGB")
