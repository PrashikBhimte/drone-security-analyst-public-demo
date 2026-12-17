"""Demonstration image-space zones; bottom-center of the box is the reference point."""

from collections.abc import Sequence


def contains(point: tuple[float, float], polygon: Sequence[Sequence[float]]) -> bool:
    x, y = point
    inside = False
    for i in range(len(polygon)):
        x1, y1 = polygon[i]
        x2, y2 = polygon[(i + 1) % len(polygon)]
        if (y1 > y) != (y2 > y) and x < (x2 - x1) * (y - y1) / (y2 - y1) + x1:
            inside = not inside
    return inside


def assign_zone(box: tuple[float, float, float, float], zones: dict[str, list[list[float]]]) -> str:
    foot = ((box[0] + box[2]) / 2, box[3])
    for name, polygon in zones.items():
        if len(polygon) >= 3 and contains(foot, polygon):
            return name
    return "unassigned"
