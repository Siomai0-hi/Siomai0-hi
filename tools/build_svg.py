#!/usr/bin/env python3
"""
Build the neofetch-style profile SVGs (dark + light) from a single source of truth.

    assets/ascii.txt  +  STATIC below   ->   assets/dark_mode.svg
                                                assets/light_mode.svg

Why generate instead of hand-writing the SVG?
    The two themes must stay pixel-identical apart from colour. Generating both
    from one description makes that impossible to break by accident.

Column alignment
    Every key/value pair is positioned with explicit x coordinates (KEY_X and
    VALUE_X) rather than relying on spaces. That keeps the columns aligned even
    if the viewer falls back from Consolas to Courier New, whose glyph advance
    differs.

Dynamic values
    Every value that today.py refreshes is wrapped in <tspan id="...">. The ids
    are identical in both files because each SVG is a standalone document.
    If you add a new dynamic value, add its id here and in today.py.

Usage:
    python3 tools/build_svg.py
"""

from __future__ import annotations

import pathlib
from itertools import groupby
from xml.sax.saxutils import escape

if __package__:
    from .fit_ascii import PORTRAIT_GRID, grid_size, refit
else:
    from fit_ascii import PORTRAIT_GRID, grid_size, refit

HERE = pathlib.Path(__file__).resolve().parent
ROOT = HERE.parent
ASCII_FILE = ROOT / "assets" / "ascii.txt"

# ── Static profile information ────────────────────────────────────────────────
# Everything here is hand-maintained. Anything that changes on its own (uptime,
# repo counts, stars, commits, followers, LOC) lives in today.py instead.
STATIC = {
    "name": "M. Davaajargal",
    "username": "Siomai0-hi",
    "birthday": "2007-09-03",  # YYYY-MM-DD -- drives the Uptime line
    "os": "Arch Linux",
    "host": "MUST",       # school or company
    "kernel": "AI student",
    "hardware": "HP Victus",
    "ide": "Visual Studio Code",
    # Comma-separated rather than " · " so the longest line fits inside 985px.
    "prog_langs": "Java, Python, JavaScript, C++",
    "comp_langs": "HTML, CSS, JSON, YAML",
    "real_langs": "English, Mongolian",
    "hobby_software": "Machine learning, Agentic AI",
    "hobby_offline": "Chess, hiking",
    "email_personal": "davkadavka617@gmail.com",
    "github": "github.com/Siomai0-hi",
    "website": "siomai0-hi.github.io",
    "facebook": "facebook.com/davka.davka",
}

# ── Layout ────────────────────────────────────────────────────────────────────
# 985 x 530 total. The portrait has its own type size, independent of the info panel.
FONT_STACK = "Consolas, 'Liberation Mono', 'Courier New', monospace"
FONT_SIZE = 16
# Worst-case monospace advance (Courier New = 0.6em). Used to convert character
# columns into pixel x offsets so the two columns line up deterministically.
ADV = FONT_SIZE * 0.6  # 9.6px

W, H = 985, 530

ASCII_X = 26
ASCII_HEIGHT = 456
# Photo tones run from shadow to highlight. Equivalent-weight strokes give
# the hairline, eyelids and mouth directions as well as brightness.
PHOTO_TONES = (
    ".`", ",'", "-:", "^~_", "!|i", "/\\()", "rlct", "vun", "jxs+",
    "CYJf", "yLak", "TzI7", "FSPZ", "oeG0", "UAEN", "dhKB", "8%Wm", "M#@",
)
# Glyphs with similar ink coverage share a level. Separate the source converter's
# tone order from the display ramp so nearby tones don't swap from heavy to light.
PHOTO_GLYPHS = (
    ":_~", "!/\\", "r^+", "lct()", "ivY7", "xsfJ",
    "nCeyo", "akZP", "AShG", "dKE8", "WNM@",
)
# Clothing marks in ascii.txt retain their own colors rather than following the
# inverted photo-tone ramp. Values are glyph, opacity, and theme color role.
CLOTHING_INK = {
    ";": (":", "0.58", "jacket"),
    "=": ("=", "0.62", "jacket"),
    "*": ("+", "0.82", "jacket"),
    "[": ("/", "0.96", "jacket"),
    "]": ("\\", "0.96", "jacket"),
    "{": ("o", "0.86", "shirt"),
    "}": ("-", "0.82", "shirt"),
    ">": ("_", "0.96", "shirt"),
}

PANEL_X = 412
Y0 = 30
LINE_H = 19  # 26 lines, with the last baseline at y=505

# Character column where every value starts, measured from PANEL_X.
VALUE_COL = 25
VALUE_X = PANEL_X + int(round(VALUE_COL * ADV))  # 412 + 250 = 662

# How many characters fit to the right of VALUE_X before hitting the edge.
VALUE_CHARS = int((W - VALUE_X - 12) // ADV)

DASH = "─"
DOT = "."

# ── Colour themes ─────────────────────────────────────────────────────────────
# Dark: the colours the task asked for.
# Light: the same roles, darkened so each one clears ~4.5:1 on white.
THEMES = {
    "dark": {
        "file": "dark_mode.svg",
        "bg": "#161b22",
        "key": "#ffa657",
        "value": "#a5d6ff",
        "muted": "#6e7681",
        "ascii": "#c4e2f9",
        "terminal_portrait": "#d8d5cb",
        "jacket": "#54b6a6",
        "shirt": "#b3c8d6",
        "add": "#3fb950",
        "del": "#f85149",
        "term": "#c9d1d9",
    },
    "light": {
        "file": "light_mode.svg",
        "bg": "#ffffff",
        "key": "#a15c00",
        "value": "#0550ae",
        "muted": "#57606a",
        "ascii": "#113965",
        "terminal_portrait": "#484843",
        "jacket": "#17695f",
        "shirt": "#62788a",
        "add": "#1a7f37",
        "del": "#cf222e",
        "term": "#24292f",
    },
}


# ── Line construction helpers ─────────────────────────────────────────────────
# A "line" is (kind, runs) where kind is:
#   "kv"     -> two aligned columns: `Key:`+leader at PANEL_X, value at VALUE_X
#   "inline" -> one run of text starting at PANEL_X (headers, rules, stats)
#   "blank"  -> vertical spacing only
# runs are (colour_role, text, tspan_id):
#   colour_role -> one of: key value muted add del term
#   tspan_id    -> unique id for today.py, or None for static text

def norm(runs: list) -> list:
    """Allow (role, text) as a shorthand for (role, text, None).

    Keeps the line builders readable without letting a missing id blow up
    somewhere deep in the renderer.
    """
    out = []
    for r in runs:
        if len(r) >= 3:
            out.append((r[0], r[1], r[2]))
        elif len(r) == 2:
            out.append((r[0], r[1], None))
        else:
            raise ValueError(f"run needs (role, text) or (role, text, id): {r!r}")
    return out


def leader(key_text: str) -> list:
    """Dotted leader filling the gap between a key and the value column."""
    pad = VALUE_COL - len(key_text) - 1  # -1 for the ':'
    n = max(2, min(pad, 14))
    return [("muted", " " + DOT * n + " ", None)]


def kv(key: str, value: str, vid: str | None = None, vrole: str = "value") -> tuple:
    """A `Key:<dotted leader>value` line, both columns explicitly positioned."""
    return ("kv", [
        ("key", key + ":", None),
        *leader(key),
        (vrole, value, vid),
    ])


def rule(label: str, width_chars: int = 58) -> tuple:
    """A `- Section -------...` divider line."""
    head = f"- {label} "
    fill = max(3, width_chars - len(head))
    return ("inline", [("muted", "- "), ("key", label), ("muted", " " + DASH * fill)])


def header() -> tuple:
    handle = f"{STATIC['name']}@{STATIC['username']}"
    return ("inline", [
        ("key", handle),
        ("muted", " " + DASH * max(3, 58 - len(handle) - 1)),
    ])


def stats_repos() -> tuple:
    """`Repos: N {Contributed: N} | Stars: N` -- inline, no dotted leaders."""
    return ("inline", [
        ("key", "Repos: ", None),
        ("value", "", "repos"),
        ("muted", " {", None),
        ("key", "Contributed: ", None),
        ("value", "", "contributed"),
        ("muted", "} | ", None),
        ("key", "Stars: ", None),
        ("value", "", "stars"),
    ])


def stats_commits() -> tuple:
    return ("inline", [
        ("key", "Commits: ", None),
        ("value", "", "commits"),
        ("muted", " | ", None),
        ("key", "Followers: ", None),
        ("value", "", "followers"),
    ])


def stats_loc() -> tuple:
    """`Lines of Code on GitHub: 1,234 (+5,678/-9,012)` -- LOC is the net value
    (additions - deletions); additions and deletions are the raw sums."""
    return ("inline", [
        ("key", "Lines of Code on GitHub:", None),
        *leader("Lines of Code on GitHub"),
        ("value", "", "loc"),
        ("muted", "  (+", None),
        ("add", "", "additions"),
        ("muted", "/-", None),
        ("del", "", "deletions"),
        ("muted", ")", None),
    ])


def build_lines() -> list:
    """The full neofetch info block, in display order. Order matters here."""
    blank = ("blank", [])
    return [
        header(),
        blank,
        kv("OS", STATIC["os"]),
        kv("Uptime", "0 years, 0 months, 0 days", "uptime"),
        kv("Host", STATIC["host"]),
        kv("Kernel", STATIC["kernel"]),
        kv("Hardware", STATIC["hardware"]),
        kv("IDE", STATIC["ide"]),
        blank,
        kv("Languages.Programming", STATIC["prog_langs"]),
        kv("Languages.Computer", STATIC["comp_langs"]),
        kv("Languages.Real", STATIC["real_langs"]),
        blank,
        kv("Hobbies.Software", STATIC["hobby_software"]),
        kv("Hobbies.Offline", STATIC["hobby_offline"]),
        blank,
        rule("Contact"),
        kv("Email", STATIC["email_personal"]),
        kv("GitHub", STATIC["github"]),
        kv("Website", STATIC["website"]),
        kv("Facebook", STATIC["facebook"]),
        blank,
        rule("GitHub Stats"),
        stats_repos(),
        stats_commits(),
        stats_loc(),
    ]


# ── Rendering ─────────────────────────────────────────────────────────────────

def photo_ink(light: bool) -> dict[str, tuple[str, str, str]]:
    """Select the glyph and ink strength for each source tone on this background."""
    ink = {}
    last = len(PHOTO_TONES) - 1
    # Keep light-theme highlights off the punctuation end of the ramp so the
    # nose and cheeks remain visible on white, especially on narrow screens.
    min_weight, max_weight = (2, 9) if light else (0, len(PHOTO_GLYPHS) - 1)
    for index, marks in enumerate(PHOTO_TONES):
        strength = (last - index if light else index) / last
        glyphs = PHOTO_GLYPHS[round(min_weight + (max_weight - min_weight) * strength)]
        opacity = f"{0.42 + 0.56 * strength ** 0.8:.2f}"
        for j, mark in enumerate(marks):
            ink[mark] = (glyphs[j % len(glyphs)], opacity, "ascii")
    return ink | CLOTHING_INK


def render_ascii(theme_name: str) -> str:
    """Left panel: the ASCII portrait, one <text> per row."""
    if not ASCII_FILE.exists():
        raise SystemExit(
            f"error: {ASCII_FILE} missing.\n"
            f"       Run: python3 tools/make_ascii.py me.jpg"
        )
    source = ASCII_FILE.read_text(encoding="utf-8").splitlines()
    cols, height = grid_size(source)
    rows = refit(source, cols, height)
    colors = THEMES[theme_name]
    ink = photo_ink(theme_name == "light")
    toned = (cols, height) == PORTRAIT_GRID and set("".join(source)).issubset(ink.keys() | {" "})
    size = ASCII_HEIGHT / height
    advance = size * 0.6
    top = (H - ASCII_HEIGHT) / 2
    weight = "bold" if toned else "normal"
    color_role = "ascii" if toned else "terminal_portrait"
    out = []
    if toned:
        left, right = 10, PANEL_X - 10
        upper, lower = 15, H - 15
        out.append(
            f'  <path d="M{left} {upper + 10}v-10h14 M{right - 14} {upper}h14v10 '
            f'M{left} {lower - 10}v10h14 M{right - 14} {lower}h14v-10" '
            f'fill="none" stroke="{THEMES[theme_name]["ascii"]}" stroke-opacity="0.35"/>'
        )
    out.append(
        f'  <g id="portrait" font-family="{FONT_STACK}" font-size="{size:.6f}" '
        f'font-weight="{weight}" fill="{colors[color_role]}" xml:space="preserve">'
    )
    for i, row in enumerate(rows):
        y = top + (i + 0.8) * size
        if toned:
            # Chromium can drop leading spaces before a <tspan> even with
            # xml:space="preserve". Anchor each glyph to its cell instead.
            cells = [(column, ink[ch]) for column, ch in enumerate(row) if ch != " "]
            if not cells:
                continue
            positions = " ".join(f"{ASCII_X + column * advance:g}" for column, _ in cells)
            runs = []
            for (opacity, role), group in groupby(
                (glyph for _, glyph in cells), key=lambda glyph: glyph[1:]
            ):
                text = escape("".join(char for char, _, _ in group))
                fill = f' fill="{colors[role]}"' if role != "ascii" else ""
                runs.append(f'<tspan fill-opacity="{opacity}"{fill}>{text}</tspan>')
            out.append(f'    <text x="{positions}" y="{y:.6f}">{"".join(runs)}</text>')
        else:
            text = escape(row.rstrip(" ")).replace(" ", "&#160;")
            out.append(f'    <text x="{ASCII_X}" y="{y:.6f}">{text}</text>')
    out.append("  </g>")
    return "\n".join(out)


def render_panel(lines: list, c: dict) -> str:
    """Right panel: the info block, with each column pinned to an x offset."""
    out = [
        f'  <g font-family="{FONT_STACK}" font-size="{FONT_SIZE}" '
        f'fill="{c["value"]}" xml:space="preserve">'
    ]
    for i, (kind, runs) in enumerate(lines):
        if kind == "blank" or not runs:
            continue
        y = Y0 + i * LINE_H
        runs = norm(runs)

        if kind == "kv":
            # Key + dotted leader start at PANEL_X and flow naturally; the value
            # is pinned to VALUE_X so every value lines up in one column.
            out.append(
                f'    <text x="{PANEL_X}" y="{y}">'
                + spans(runs[:2], c)
                + "</text>"
            )
            out.append(
                f'    <text x="{VALUE_X}" y="{y}">'
                + spans(runs[2:], c)
                + "</text>"
            )
        else:  # "inline" -- a single flowing group, no second column.
            out.append(
                f'    <text x="{PANEL_X}" y="{y}">'
                + spans(runs, c)
                + "</text>"
            )
    out.append("  </g>")
    return "\n".join(out)


def spans(runs: list, c: dict) -> str:
    """Turn (role, text, id) runs into <tspan> elements."""
    out = []
    for role, text, vid in runs:
        if text == "" and vid:
            # Empty placeholder run that exists purely to carry an id.
            out.append(f'<tspan id="{vid}" fill="{c[role]}"> </tspan>')
            continue
        if not text:
            continue
        attrs = f' fill="{c[role]}"'
        if vid:
            attrs = f' id="{vid}"' + attrs
        out.append(f'<tspan{attrs}>{escape(text)}</tspan>')
    return "".join(out)


def render_svg(theme_name: str, lines: list, ascii_block: str) -> str:
    c = THEMES[theme_name]
    return f"""<svg xmlns="http://www.w3.org/2000/svg" width="{W}" height="{H}"
     viewBox="0 0 {W} {H}" role="img"
     aria-label="Terminal profile card for {escape(STATIC['name'])}">
  <title>{escape(STATIC['name'])}@{escape(STATIC['username'])}</title>
  <rect width="{W}" height="{H}" rx="10" fill="{c['bg']}"/>
  <rect x="0.5" y="0.5" width="{W-1}" height="{H-1}" rx="10" fill="none"
        stroke="{c['muted']}" stroke-opacity="0.35"/>
{ascii_block}
{render_panel(lines, c)}
</svg>
"""


def main() -> int:
    lines = build_lines()
    for name, theme in THEMES.items():
        out = ROOT / "assets" / theme["file"]
        out.write_text(render_svg(name, lines, render_ascii(name)), encoding="utf-8")
        print(f"wrote {out.relative_to(ROOT)}")

    # Overflow guard: no line may run past the right edge of the card.
    budget = int((W - PANEL_X - 12) // ADV)
    worst = max(
        (sum(len(t) for _, t, _ in norm(runs)), i)
        for i, (_, runs) in enumerate(lines) if runs
    )
    flag = "ok" if worst[0] <= budget else "OVERFLOW"
    print(f"widest line: {worst[0]} chars (budget {budget}) [{flag}]")
    if flag == "OVERFLOW":
        raise SystemExit(
            f"error: line {worst[1]} is {worst[0]} chars wide, budget is {budget}.\n"
            "       Shorten the value in STATIC, or raise W / lower FONT_SIZE."
        )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
