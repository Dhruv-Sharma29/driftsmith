"""Render captured terminal output as a terminal-window SVG for the README. Stdlib only.

  python demo/term2svg.py INPUT.txt OUTPUT.svg [--title TITLE]

The text is real driftsmith output (see demo/screenshots.sh); this only draws it, colouring
lines by what they say: commands, table headers, VERIFIED, REFUSED, ticked boxes.
"""

import argparse
import re
from html import escape

FONT, SIZE, CHAR_W, LINE_H, PAD, BAR = "ui-monospace, SFMono-Regular, Menlo, Consolas, monospace", 13, 8.2, 19, 16, 30
BG, FG, DIM = "#0d1117", "#c9d1d9", "#6e7681"
GREEN, RED, YELLOW, CYAN, BLUE = "#3fb950", "#f85149", "#d29922", "#58a6ff", "#79c0ff"


def spans(line: str) -> str:
    """One line -> SVG tspans, coloured by content."""
    e = escape
    if line.startswith("$ "):
        return f'<tspan fill="{GREEN}">$</tspan> <tspan fill="{FG}" font-weight="600">{e(line[2:])}</tspan>'
    if line.lstrip().startswith(("# ", "…")):  # narration / elided output
        return f'<tspan fill="{DIM}" font-style="italic">{e(line)}</tspan>'
    if line.startswith("VERIFIED"):
        head, _, rest = line.partition(":")
        return f'<tspan fill="{GREEN}" font-weight="700">{e(head)}</tspan><tspan fill="{FG}">:{e(rest)}</tspan>'
    if line.startswith("REFUSED"):
        head, _, rest = line.partition(":")
        return f'<tspan fill="{RED}" font-weight="700">{e(head)}</tspan><tspan fill="{FG}">:{e(rest)}</tspan>'
    if re.match(r"^feature\s+aspect", line):
        return f'<tspan fill="{CYAN}" font-weight="600">{e(line)}</tspan>'
    if re.match(r"^[-\s]+$", line) and "-" in line:
        return f'<tspan fill="{DIM}">{e(line)}</tspan>'
    if re.match(r"^(\d+ differences?|No drift)", line):
        return f'<tspan fill="{YELLOW}" font-weight="600">{e(line)}</tspan>'
    if m := re.match(r"^(\s*\d+ )(\[x\]|\[ \])(.*)$", line):
        box_col = GREEN if m.group(2) == "[x]" else DIM
        rest_col = FG if m.group(2) == "[x]" else DIM
        return (f'<tspan fill="{DIM}">{e(m.group(1))}</tspan><tspan fill="{box_col}" font-weight="700">{e(m.group(2))}</tspan>'
                f'<tspan fill="{rest_col}">{e(m.group(3))}</tspan>')
    if line.startswith(("backup:", "plan:", "Toggle numbers")) or re.match(r"^\d+ of \d+ selected", line):
        return f'<tspan fill="{BLUE}">{e(line)}</tspan>'
    if m := re.match(r"^(\s+)(applied)(.*)$", line):
        return f'<tspan fill="{FG}">{e(m.group(1))}</tspan><tspan fill="{GREEN}">{e(m.group(2))}</tspan><tspan fill="{FG}">{e(m.group(3))}</tspan>'
    return f'<tspan fill="{FG}">{e(line)}</tspan>'


def render(text: str, title: str) -> str:
    lines = text.rstrip("\n").split("\n")
    width = int(max(60, max(len(l) for l in lines)) * CHAR_W + 2 * PAD)
    height = BAR + PAD + len(lines) * LINE_H + PAD // 2
    dots = "".join(f'<circle cx="{18 + i * 18}" cy="15" r="5.5" fill="{c}"/>'
                   for i, c in enumerate(("#ff5f57", "#febc2e", "#28c840")))
    # textLength pins every line to len(line) * CHAR_W whatever monospace font the viewer has,
    # so columns stay aligned and nothing is clipped (GitHub renders with the visitor's fonts).
    def line_el(i, l):
        fit = f' textLength="{len(l) * CHAR_W:.1f}" lengthAdjust="spacing"' if l.strip() else ""
        return f'<text x="{PAD}" y="{BAR + PAD + (i + 0.75) * LINE_H:.1f}" xml:space="preserve"{fit}>{spans(l)}</text>'
    body = "\n".join(line_el(i, l) for i, l in enumerate(lines))
    return f"""<svg xmlns="http://www.w3.org/2000/svg" width="{width}" height="{height}" viewBox="0 0 {width} {height}" role="img" aria-label="{escape(title)}">
<title>{escape(title)}</title>
<rect width="{width}" height="{height}" rx="10" fill="{BG}"/>
<rect width="{width}" height="{BAR}" rx="10" fill="#161b22"/><rect y="{BAR - 10}" width="{width}" height="10" fill="#161b22"/>
{dots}<text x="{width / 2:.0f}" y="19" text-anchor="middle" fill="{DIM}" font-family="{FONT}" font-size="12">{escape(title)}</text>
<g font-family="{FONT}" font-size="{SIZE}">
{body}
</g>
</svg>
"""


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("input"); ap.add_argument("output"); ap.add_argument("--title", default="driftsmith")
    a = ap.parse_args()
    with open(a.input) as f, open(a.output, "w") as out:
        out.write(render(f.read(), a.title))


if __name__ == "__main__":
    main()
