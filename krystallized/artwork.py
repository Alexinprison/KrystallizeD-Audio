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
_ANGLE = np.linspace(0., np.pi*2, 81)
HEART = np.column_stack((np.sin(_ANGLE)**3,
                         (-13*np.cos(_ANGLE)+5*np.cos(2*_ANGLE)+2*np.cos(3*_ANGLE)
                          +np.cos(4*_ANGLE)-2)/16))
SPARK = np.array([(0,-1),(.22,-.21),(.85,0),(.22,.21),(0,1),(-.22,.21),(-.85,0),(-.22,-.21)])


def _bonbon(n=1024):
    """A striped glass planet behind a translucent, tilted ring."""
    rng = np.random.default_rng(735)
    y, x = np.ogrid[:n, :n]
    x, y = (x.astype("f") / n - .5), (y.astype("f") / n - .5)
    # Work in the orbital plane. Draw its far side, the sphere, then the near side.
    u, v = .9*x - .436*y, .436*x + .9*y
    r = np.hypot(x, y)
    z = np.sqrt(np.maximum(0., 1 - (r/.30)**2))
    sky = np.array((87, 52, 178), "f") + (y+.5)[..., None]*np.array((138, 92, 68), "f")
    sky = sky + np.exp(-11*r*r)[..., None]*np.array((133, 123, 96), "f")
    orbit = np.hypot(u, v*3.8)
    glass = np.clip(1-abs(orbit-.441)*18, 0, 1)
    stripe = np.sin((v+z*.10)*38)
    body = np.stack((237+19*z, 66+82*z+23*stripe, 172+45*z+17*stripe), axis=2)
    rim = np.exp(-np.abs(r-.291)*82)
    hilite = np.exp(-95*(x+.14)**2-130*(y+.14)**2)
    body += (100*rim+110*hilite-36*v)[..., None]
    sky[r<.30] = body[r<.30]
    glass[(r<.30) & (v<=0)] = 0
    factor = glass[..., None]**.4
    sky += (np.array((109, 247, 239), "f") - sky)*factor
    for band in (.395, .431, .490):
        sky += (np.exp(-np.abs(orbit-band)*316)*((v>0)|(r>=.30))*152)[..., None]
    sky += rng.normal(0, 3.4, (n,n,1)).astype("f")
    art = Image.fromarray(sky.clip(0, 255).astype("uint8"))
    draw = ImageDraw.Draw(art, "RGBA")
    for _ in range(130):
        a, b = rng.random(2)*n
        if (a/n-.5)**2+(b/n-.5)**2 < .105:
            continue
        d = n*rng.uniform(.001,.006)
        draw.ellipse((a-d,b-d,a+d,b+d), (255, 253, 219, 180))
    # A white enamel heart and the highlights reflected in the glass.
    px, py = HEART.T
    draw.polygon(list(zip(n*(.486+.126*px+.047*py), n*(.466+.126*py-.047*px))), "#FFF8CA")
    for a,b,d in ((.17,.27,.067),(.26,.33,.026),(.77,.74,.072),(.66,.81,.033),(.72,.145,.041)):
        draw.polygon([(n*(a+dx*d),n*(b+dy*d)) for dx,dy in SPARK], "#FFFCEE")
    return art


def _red_moon(n=1024):
    """A scarlet corona above five ridgelines reflected in still water."""
    rng = np.random.default_rng(916)
    y, x = np.ogrid[:n, :n]
    x, y = x.astype("f")/n, y.astype("f")/n
    rim = np.hypot(x-.5, y-.393) - .253
    halo = np.exp(-np.abs(rim)*10) + .60*np.exp(-12*(y-.65)**2)
    sky = halo[..., None]*np.array((249, 14, 15), "f")
    sky[rim<0] *= .035
    sky += np.exp(-np.abs(rim)[..., None]*98)*np.array((236, 57, 28), "f")
    flare = np.exp(-np.abs(rim)*70 - 36*(x-.69)**2 - 36*(y-.22)**2)
    sky += flare[..., None]*np.array((255, 181, 116), "f")
    for _ in range(680):
        a,b = rng.integers(0,n,2)
        if rim[b,a] > .012:
            sky[b:b+3,a:a+3] += rng.integers(40,180)
    for i in range(5):
        crest = .532 - (.42+.025*i)*abs(x-.5) + i*.069
        for k in (9, 29, 59, 170, 570):
            crest += np.interp(x, np.linspace(0,1,k), rng.normal(size=k))*(.47/k)
        land = y >= crest
        fog = np.exp(-abs(x-.5)*6 - i*.82)
        glow = (fog*(.62+2*(y-crest)))[land, None]
        sky[land] = glow*np.array((221, 12, 18), "f")
    horizon = round(.701*n)
    reflected = np.arange(n-horizon) + rng.normal(0, 4, n-horizon)
    source = np.clip(horizon - reflected.astype(int) - 1, 0, horizon-1)
    sky[horizon:] = sky[source] * np.linspace(.74, .09, n-horizon)[:,None,None]
    torch = np.exp(-np.abs(x-.5)*24) * rng.random((n-horizon,1))
    sky[horizon:] += torch[..., None]*np.array((244, 32, 14), "f")
    sky += rng.normal(0, 4, (n,n,1)).astype("f")
    return Image.fromarray(sky.clip(0, 255).astype("uint8"))


@lru_cache(maxsize=6)
def theme_art(key: str) -> Image.Image:
    """Full-bleed illustration. The jacket itself is cropped at render size."""
    if key == "legacy":
        return landscape()
    if key == "sugar":
        return _bonbon()
    if key == "noir":
        return _red_moon()
    name = "seraph.png" if key == "prism" else "oracle.png"
    with Image.open(ASSETS / name) as image:
        return image.convert("RGB")
