"""Reconstruct reading order from quadrilaterals in corrected-page coordinates."""
from dataclasses import dataclass
from math import atan2, cos, degrees, sin
from statistics import median
from unicodedata import bidirectional

from .models import OCRDatum


@dataclass
class Region:
    item: OCRDatum
    left: float
    right: float
    top: float
    bottom: float

    @property
    def center(self):
        return (self.top + self.bottom) / 2


def rtl(regions):
    directions = [bidirectional(c) for r in regions for c in r.item.text]
    return sum(d in ("R", "AL") for d in directions) >= directions.count("L")


def split_gap(regions, start, end, minimum):
    """Find the widest clear strip across this block."""
    ordered = sorted(regions, key=lambda r: getattr(r, start))
    edge = getattr(ordered[0], end)
    best, split = minimum, None
    for i, r in enumerate(ordered[1:], 1):
        gap = getattr(r, start) - edge
        if gap > best:
            best, split = gap, i
        edge = max(edge, getattr(r, end))
    if split:
        return ordered[:split], ordered[split:]


def blocks(regions, height):
    # Split separated titles, metadata bands and footers before finding columns.
    bands = split_gap(regions, "top", "bottom", 1.5 * height)
    if bands:
        return blocks(bands[0], height) + blocks(bands[1], height)
    columns = split_gap(regions, "left", "right", 1.35 * height)
    if columns and all(len(col) >= 2 for col in columns):
        first, second = reversed(columns) if rtl(regions) else columns
        return blocks(first, height) + blocks(second, height)
    # A spanning title can hide the gutter. Peel off its complete row when
    # the remaining body has a persistent gap.
    ordered = sorted(regions, key=lambda r: r.center)
    for anchor in (ordered[0], ordered[-1]):
        band = [r for r in ordered if abs(r.center - anchor.center) <= height * .55]
        rest = [r for r in ordered if abs(r.center - anchor.center) > height * .55]
        gutter = split_gap(rest, "left", "right", height * 1.35) if rest else None
        if gutter and all(len(col) >= 2 for col in gutter):
            parts = (band, rest) if anchor is ordered[0] else (rest, band)
            return blocks(parts[0], height) + blocks(parts[1], height)
    rows = []
    for r in ordered:
        if not rows or r.center - rows[-1][0].center > height * .55:
            rows.append([])
        rows[-1].append(r)
    return [[sorted(row, key=lambda r: r.left, reverse=rtl(row)) for row in rows]]


def page_layout(data):
    items = [d for d in data if len(d.poly) == 4]
    if not items:
        return 0.0, []
    angles = []
    for d in items:
        tl, tr, br, bl = d.poly
        dx = tr[0] + br[0] - tl[0] - bl[0]
        dy = tr[1] + br[1] - tl[1] - bl[1]
        if dx > abs(dy):
            angles.append(atan2(dy, dx))
    angle = median(angles) if angles else 0
    c, s = cos(angle), sin(angle)
    regions = []
    for item in items:
        xs, ys = zip(*[(x*c + y*s, y*c - x*s) for x, y in item.poly])
        regions.append(Region(item, min(xs), max(xs), min(ys), max(ys)))
    height = max(1, median(r.bottom - r.top for r in regions))
    return degrees(angle), blocks(regions, height)


def document_text(data):
    _, layout = page_layout(data)
    return "\n\n".join(
        "\n".join(" ".join(r.item.text.strip() for r in row) for row in block)
        for block in layout
    )
