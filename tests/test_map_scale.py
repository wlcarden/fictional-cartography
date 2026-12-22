"""True proportions, legend sizing and font paths."""
from __future__ import annotations

import math

import numpy as np
from PIL import Image, ImageFont

from src.furniture.legend import draw_legend
from src.pipeline import MapBounds, _legend_placement, font_path
from src.terrain.srtm import true_proportions

BOUNDS = MapBounds(lat_n=40.5, lat_s=39.5, lon_w=-77.0, lon_e=-76.0)


def test_true_proportions_makes_miles_square():
    dem = np.arange(200 * 200, dtype=float).reshape(200, 200)
    out = true_proportions(dem, BOUNDS)
    assert out.shape[1] == 200
    px_per_km_ns = out.shape[0] / (BOUNDS.lat_span * 111.32)
    px_per_km_ew = out.shape[1] / (
        BOUNDS.lon_span * 111.32 * math.cos(math.radians(40.0))
    )
    assert abs(px_per_km_ns / px_per_km_ew - 1) < 0.01


def test_true_proportions_keeps_north_and_south_edges():
    dem = np.repeat(np.linspace(100, 0, 50)[:, None], 50, axis=1)
    out = true_proportions(dem, BOUNDS)
    assert out[0, 0] == 100 and out[-1, 0] == 0


def test_font_path_accepts_absolute_and_bare_names():
    assert font_path("/opt/fonts/A.ttf") == "/opt/fonts/A.ttf"
    assert font_path("A.ttf", "/usr/fonts") == "/usr/fonts/A.ttf"


def test_scaled_legend_stays_inside_its_reserved_box():
    entries = [
        {"type": "marker", "marker": "diamond", "color": [90, 200, 230], "label": "Port"},
        {"type": "line", "color": [220, 190, 120], "label": "Road"},
    ]
    cfg = {"position": "bottom-right", "scale": 1.5, "width": 250}
    x, y, box = _legend_placement(cfg, len(entries), False, 900, 700, 40)
    font = ImageFont.load_default()
    before = Image.new("RGBA", (900, 700), (255, 255, 255, 255))
    after, _ = draw_legend(
        before, x, y, entries, {}, font, font, width=250, scale=1.5,
    )
    changed = np.argwhere(
        (np.asarray(before) != np.asarray(after)).any(axis=2)
    )
    top, left = changed.min(axis=0)
    bottom, right = changed.max(axis=0)
    assert box[0] <= left and box[1] <= top
    assert right <= box[2] and bottom <= box[3]
