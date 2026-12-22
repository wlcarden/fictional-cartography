"""Boundary outlines stay inside the map area."""
from __future__ import annotations

import numpy as np
from PIL import Image

from src.pipeline import MapBounds
from src.styling import boundaries


def test_outline_is_clipped_to_the_map(monkeypatch):
    h = w = 100
    border = 30
    bounds = MapBounds(lat_n=40.0, lat_s=39.0, lon_w=-77.0, lon_e=-76.0)
    # A box whose left and bottom sides are off the map.
    ring = [(39.5, -77.2), (39.5, -76.5), (38.8, -76.5), (38.8, -77.2)]
    monkeypatch.setattr(
        boundaries, "load_state_boundaries", lambda: {"Test County": [ring]})
    canvas = Image.new("RGBA", (w + 2 * border, h + 2 * border), (255,) * 4)
    n = boundaries.draw_state_boundaries(
        canvas, {"enabled": True, "states": ["Test County"],
                 "other_color": [0, 0, 0, 255]},
        bounds, h, w, border,
    )
    painted = (np.asarray(canvas)[:, :, :3] != 255).any(axis=2)
    assert n == 1
    assert painted[border + 50, border + 10]
    assert painted.sum() == painted[border:-border, border:-border].sum()
