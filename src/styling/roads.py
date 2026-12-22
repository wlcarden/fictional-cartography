"""Road rendering on the canvas with optional water masking and a shadow pass."""
from __future__ import annotations

from typing import Sequence

import numpy as np
from PIL import ImageDraw

from src.pipeline import MapBounds


MILES_PER_DEGREE_LAT = 69.0

# Default OSM `network` value associated with each built-in style key.
# Override per-style in the YAML by adding `network: "..."` (or `prefix: "..."`
# for legacy ref-based matching).
_DEFAULT_NETWORK_FOR_STYLE = {
    "interstate": "US:I",
    "us_highway": "US:US",
}


def _network_for_style(style_name: str, style_cfg: dict) -> str:
    if "network" in style_cfg:
        return style_cfg["network"]
    return _DEFAULT_NETWORK_FOR_STYLE.get(style_name, "")


def _prefix_for_style(style_name: str, style_cfg: dict) -> str:
    return style_cfg.get("prefix", "")


def _classify_route(
    network: str, ref: str, styles: dict[str, dict]
) -> tuple[str, dict] | None:
    """Match a (network, ref) route against the configured styles.

    Network match wins over prefix match. If multiple styles match, the longest
    network/prefix wins so e.g. 'US:NJ:CR' beats 'US:NJ'.

    A style may also restrict to specific `refs` (a list of OSM ref values like
    ["95", "295", "395"]). If `refs` is non-empty and the route's ref isn't in
    it, the style won't match — useful for picking out a handful of named
    highways from a network that contains hundreds of routes.
    """
    def _refs_pass(cfg: dict) -> bool:
        wanted = cfg.get("refs")
        if not wanted:           # missing or [] = no filter, all refs accepted
            return True
        # Cast to str so int "95" in YAML still matches OSM's string "95".
        return str(ref) in {str(r) for r in wanted}

    matches: list[tuple[int, int, str, dict]] = []
    for name, cfg in styles.items():
        net = _network_for_style(name, cfg)
        if net and network == net:
            if _refs_pass(cfg):
                matches.append((1, len(net), name, cfg))
        elif net and network.startswith(net + ":"):
            if _refs_pass(cfg):
                matches.append((0, len(net), name, cfg))
        else:
            prefix = _prefix_for_style(name, cfg)
            if prefix and ref.startswith(prefix) and _refs_pass(cfg):
                matches.append((0, len(prefix), name, cfg))
    if not matches:
        return None
    matches.sort(reverse=True)  # exact-network beats prefix; longer beats shorter
    _, _, name, cfg = matches[0]
    return name, cfg


Point = tuple[float, float]


def _clip_segment(
    p1: Point, p2: Point, x0: float, y0: float, x1: float, y1: float
) -> tuple[Point, Point] | None:
    """Clip a segment to a rectangle (Liang-Barsky). None if fully outside."""
    (ax, ay), (bx, by) = p1, p2
    dx, dy = bx - ax, by - ay
    t0, t1 = 0.0, 1.0
    for p, q in ((-dx, ax - x0), (dx, x1 - ax), (-dy, ay - y0), (dy, y1 - ay)):
        if p == 0:
            if q < 0:
                return None
            continue
        t = q / p
        if p < 0:
            t0 = max(t0, t)
        else:
            t1 = min(t1, t)
    if t0 > t1:
        return None
    return (ax + t0 * dx, ay + t0 * dy), (ax + t1 * dx, ay + t1 * dy)


def _bridge_circles(
    keep_over_water: Sequence[dict], to_canvas, bounds: MapBounds, terrain_h: int
) -> list[tuple[float, float, float]]:
    """Convert `{lat, lon, radius_miles}` entries to (x, y, radius_px)."""
    px_per_mile = terrain_h / (bounds.lat_span * MILES_PER_DEGREE_LAT)
    return [
        (*to_canvas(float(b["lat"]), float(b["lon"])),
         float(b.get("radius_miles", 1.0)) * px_per_mile)
        for b in keep_over_water
    ]


def _dry_runs(
    p1: Point,
    p2: Point,
    water_mask: np.ndarray | None,
    border: int,
    bridges: Sequence[tuple[float, float, float]],
) -> list[tuple[Point, Point]]:
    """Split a canvas-space segment into the stretches that should be drawn.

    OSM nodes can be far apart on straight roads, so testing only the two ends
    lets a road cut across a bay between them. Sample every pixel instead.
    """
    if water_mask is None:
        return [(p1, p2)]
    h, w = water_mask.shape
    n = max(1, int(max(abs(p2[0] - p1[0]), abs(p2[1] - p1[1]))))
    t = np.linspace(0.0, 1.0, n + 1)
    xs = p1[0] + t * (p2[0] - p1[0])
    ys = p1[1] + t * (p2[1] - p1[1])
    cols = np.clip((xs - border).astype(int), 0, w - 1)
    rows = np.clip((ys - border).astype(int), 0, h - 1)
    dry = ~water_mask[rows, cols].astype(bool)
    for bx, by, r in bridges:
        dry |= (xs - bx) ** 2 + (ys - by) ** 2 <= r * r
    if dry.all():
        return [(p1, p2)]
    edges = np.flatnonzero(np.diff(np.concatenate(([0], dry.view(np.int8), [0]))))
    return [
        ((float(xs[a]), float(ys[a])), (float(xs[b - 1]), float(ys[b - 1])))
        for a, b in zip(edges[::2], edges[1::2])
    ]


def draw_roads(
    draw: ImageDraw.ImageDraw,
    routes: dict[tuple[str, str], list[list[tuple[float, float]]]],
    styles: dict[str, dict],
    bounds: MapBounds,
    terrain_h: int,
    terrain_w: int,
    border: int,
    water_mask: np.ndarray | None,
    shadow_color: tuple[int, int, int],
    keep_over_water: Sequence[dict] = (),
) -> int:
    """Render named routes in two passes (shadows below, color above).

    `routes` is the parse_routes output: {(network, ref): [[(lat, lon), ...], ...]}.
    `styles` keys (e.g. "interstate", "us_highway") map to
    {color, width, shadow_width, network?, prefix?}. The classifier prefers
    exact `network` match; if a style only sets `prefix`, it falls back to
    matching the route's ref by prefix.
    `water_mask` is the same h/w as the terrain image (NOT the canvas); when
    provided, the parts of a road over water are skipped so roads end at the new
    coast. `keep_over_water` lists circles ({lat, lon, radius_miles}) where a road
    is drawn over water anyway, for bridges that still stand.
    Roads are always clipped to the map area, never drawn on the paper border.

    Returns the number of distinct routes drawn.
    """
    classified: list[tuple[str, list[list[tuple[float, float]]], tuple[int, int, int], int, int]] = []
    for (network, ref), segs in routes.items():
        match = _classify_route(network, ref, styles)
        if match is None:
            continue
        _, cfg = match
        color = tuple(cfg["color"])
        width = int(cfg.get("width", 2))
        shadow_width = int(cfg.get("shadow_width", 1))
        classified.append((f"{network} {ref}", segs, color, width, shadow_width))

    canvas_w = terrain_w + 2 * border
    canvas_h = terrain_h + 2 * border

    def to_canvas(lat: float, lon: float) -> tuple[float, float]:
        x = border + (lon - bounds.lon_w) / bounds.lon_span * terrain_w
        y = border + (bounds.lat_n - lat) / bounds.lat_span * terrain_h
        return x, y

    bridges = _bridge_circles(keep_over_water, to_canvas, bounds, terrain_h)

    for shadow_pass in (True, False):
        for _ref, segs, color, width, sw in classified:
            # Inset by the stroke's half-width so a road meets the map edge
            # without painting over the border. Both passes use the shadow's
            # width so the colored line and its outline stop together.
            stroke = width + sw * 2
            inset = (stroke + 1) // 2
            for seg in segs:
                for a, b in zip(seg, seg[1:]):
                    p1, p2 = to_canvas(*a), to_canvas(*b)
                    clipped = _clip_segment(
                        p1, p2,
                        border + inset, border + inset,
                        canvas_w - border - 1 - inset,
                        canvas_h - border - 1 - inset,
                    )
                    if clipped is None:
                        continue
                    for run in _dry_runs(*clipped, water_mask, border, bridges):
                        draw.line(
                            [(round(x), round(y)) for x, y in run],
                            fill=shadow_color if shadow_pass else color,
                            width=stroke if shadow_pass else width,
                        )
    return len(classified)
