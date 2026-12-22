"""Roads stay on the map and off the water."""
from __future__ import annotations

import numpy as np
import pytest
from PIL import Image, ImageDraw

from src.pipeline import MapBounds
from src.styling.roads import draw_roads

SIZE = 200
BORDER = 40
PAPER = (255, 255, 255)
ROAD = (200, 0, 0)
SHADOW = (0, 0, 0)
BOUNDS = MapBounds(lat_n=40.0, lat_s=39.0, lon_w=-77.0, lon_e=-76.0)
STYLES = {"interstate": {"color": ROAD, "width": 5, "shadow_width": 3}}


def render(way, water=None, keep=()):
    """Draw one interstate; return a bool canvas of the painted pixels."""
    img = Image.new("RGB", (SIZE + 2 * BORDER,) * 2, PAPER)
    draw_roads(
        ImageDraw.Draw(img), {("US:I", "95"): [way]}, STYLES, BOUNDS,
        SIZE, SIZE, BORDER, water, SHADOW, keep_over_water=keep,
    )
    return (np.asarray(img) != 255).any(axis=2)


@pytest.fixture
def bay():
    """Water across the middle fifth of the map."""
    mask = np.zeros((SIZE, SIZE), dtype=bool)
    mask[:, 80:120] = True
    return mask


CROSSING = [(39.5, -77.5), (39.5, -75.5)]  # both nodes are off the map


@pytest.mark.parametrize("masked", [True, False])
@pytest.mark.parametrize("way", [
    CROSSING,
    [(40.5, -76.5), (38.5, -76.5)],
    [(40.4, -77.4), (38.6, -75.6)],
    [(40.0, -77.0), (40.0, -76.0)],  # runs along the map edge
])
def test_border_is_never_painted(way, masked):
    water = np.zeros((SIZE, SIZE), dtype=bool) if masked else None
    painted = render(way, water)
    inner = painted[BORDER:-BORDER, BORDER:-BORDER]
    assert painted.sum() == inner.sum()


def test_road_reaches_the_map_edge():
    row = render(CROSSING)[BORDER + SIZE // 2]
    assert row[BORDER + 8] and row[BORDER + SIZE - 9]


def test_long_segment_does_not_cross_water(bay):
    row = render(CROSSING, bay)[BORDER + SIZE // 2]
    assert row[BORDER + 40] and row[BORDER + 160]
    assert not row[BORDER + 90:BORDER + 110].any()


def test_unmasked_road_crosses_water():
    assert render(CROSSING)[BORDER + SIZE // 2, BORDER + 90:BORDER + 110].all()


def test_bridge_is_kept_only_inside_its_radius(bay):
    bridge = [{"lat": 39.5, "lon": -76.5, "radius_miles": 10}]
    assert render(CROSSING, bay, bridge)[
        BORDER + SIZE // 2, BORDER + 80:BORDER + 120].all()
    elsewhere = [{"lat": 39.9, "lon": -76.5, "radius_miles": 10}]
    assert not render(CROSSING, bay, elsewhere)[
        BORDER + SIZE // 2, BORDER + 90:BORDER + 110].any()


def test_fully_off_map_way_draws_nothing():
    assert not render([(41.0, -77.5), (41.0, -75.5)]).any()
