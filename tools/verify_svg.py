#!/usr/bin/env python3
"""
Geometry self-check for the generated SVGs.

Assert the layout numerically: the portrait preserves its source grid, nothing
overflows, and the two themes line up exactly.

Run:  python3 tools/verify_svg.py
Exits non-zero (with a list of problems) if anything is off.
"""

from __future__ import annotations

import pathlib
import sys
import xml.etree.ElementTree as ET

HERE = pathlib.Path(__file__).resolve().parent
ROOT = HERE.parent

# Import the real layout constants so this checker can never drift out of sync
# with the generator.
sys.path.insert(0, str(HERE))
from build_svg import (  # noqa: E402
    ADV, ASCII_FILE, ASCII_HEIGHT, ASCII_X, H, PANEL_X, VALUE_X, W,
)
from fit_ascii import grid_size, refit  # noqa: E402

MARGIN = 12

problems: list[str] = []


def check(path: pathlib.Path, portrait_grid: set[tuple[float, float]]) -> list:
    root = ET.parse(path).getroot()
    layout = []
    portrait_cells = set()

    for group in root.findall("{*}g"):
        size = float(group.attrib["font-size"])
        portrait = group.get("id") == "portrait"
        for t in group.findall("{*}text"):
            positions = tuple(map(float, t.attrib["x"].split()))
            x = positions[0]
            y = float(t.attrib["y"])
            content = "".join(t.itertext())
            label = content[:34]

            if not (0 <= y <= H):
                problems.append(f"{path.name}: y={y} outside 0..{H} ({label!r})")

            if portrait:
                advance = size * 0.6
                if group.get("font-weight") == "bold":
                    # Every photo glyph must have an explicit x coordinate.
                    if len(positions) != len(content) or any(ch.isspace() for ch in content):
                        problems.append(f"{path.name}: portrait row y={y} has unpositioned glyphs")
                else:
                    positions = tuple(x + column * advance for column in range(len(content)))
                portrait_cells.update(
                    (round(px, 3), round(y, 3))
                    for px, ch in zip(positions, content)
                    if not ch.isspace()
                )
                right = max(positions, default=x) + advance
                limit = PANEL_X - 8
                content = ""
            else:
                right = x + len(content) * ADV
                limit = W - MARGIN
                if x not in (PANEL_X, VALUE_X):
                    problems.append(f"{path.name}: unexpected panel x={x} ({label!r})")
            if right > limit:
                problems.append(f"{path.name}: line ends at x={right:.0f} > {limit} ({label!r})")

            layout.append((positions, y, size, content))

    if portrait_cells != portrait_grid:
        problems.append(f"{path.name}: portrait glyph positions differ from the source grid")

    # 5. Required dynamic ids.
    ids = {n.attrib["id"] for n in root.findall(".//{*}tspan[@id]")}
    required = {
        "uptime", "repos", "contributed", "stars",
        "commits", "followers", "loc", "additions", "deletions",
    }
    missing = required - ids
    if missing:
        problems.append(f"{path.name}: missing tspan ids {sorted(missing)}")

    # 6. Background rect present.
    if not any(r.get("width") == str(W) for r in root.findall("{*}rect")):
        problems.append(f"{path.name}: background rect not found")

    print(f"{path.name}: {len(layout)} text nodes, {len(ids)} dynamic ids")
    return layout


def main() -> int:
    source = ASCII_FILE.read_text(encoding="utf-8").splitlines()
    cols, height = grid_size(source)
    size = ASCII_HEIGHT / height
    advance = size * 0.6
    top = (H - ASCII_HEIGHT) / 2
    portrait_grid = {
        (round(ASCII_X + column * advance, 3), round(top + (row + 0.8) * size, 3))
        for row, line in enumerate(refit(source, cols, height))
        for column, ch in enumerate(line)
        if not ch.isspace()
    }
    layouts = []
    for name in ("dark_mode.svg", "light_mode.svg"):
        p = ROOT / "assets" / name
        if not p.exists():
            problems.append(f"missing {p}")
        else:
            layouts.append(check(p, portrait_grid))
    if len(layouts) == 2 and layouts[0] != layouts[1]:
        problems.append("dark/light portrait outlines or information layouts differ")

    if problems:
        print("\nPROBLEMS:")
        for p in problems:
            print("  -", p)
        return 1
    print("\nall geometry checks passed")
    return 0


if __name__ == "__main__":
    sys.exit(main())
