"""Figures and file excerpts for the v2 report, as standalone HTML pages (one SVG each) for
headless rendering.

usage: python3 -I charts.py <dir holding dev.json> <out dir> [<pilot dir>]   (normally run by build_report.py)

Which figure reads which file:
- fig1, fig2 and fig5 are drawn from the numbers written here.
- fig3 and fig4 read dev.json (the CI gate run of 13 December 2026).
- fig6 to fig9 read the pilot: <pilot dir>/summary.json and the run files it lists, resolved as
  <pilot dir>/<file name>. The pilot dir defaults to the repo's runs/pilot. Bars come from
  criteria.py (BARS, read with ast). No pilot number is typed in this file.
- snap1 to snap3 render excerpts of committed files (runs/pilot/summary.md, criteria.py,
  runs/pilot/manifest.json) in a code-view frame. Line ranges are found from anchors at build time.
"""
import ast
import json
import sys
from html import escape
from pathlib import Path

ART, OUT = Path(sys.argv[1]), Path(sys.argv[2])
ROOT = Path(__file__).resolve().parent.parent
PILOT = Path(sys.argv[3]) if len(sys.argv) > 3 else ROOT / "runs" / "pilot"
OUT.mkdir(parents=True, exist_ok=True)

INK = "#1F2933"       # primary text
MUTED = "#5F6B7A"     # secondary text, axis labels
GRID = "#E3E7EC"      # recessive grid
AXIS = "#C2C8D0"      # baseline
SURFACE = "#FFFFFF"
NAVY = "#14315C"
S1 = "#257DE0"        # categorical slot 1 (validated)
S2 = "#F47230"        # categorical slot 2 (validated; <3:1, so every mark is direct-labelled)
CRIT = "#DC3C3D"      # status: critical (always with a glyph + label)
PANEL = "#F4F6F8"
FONT = "Calibri, 'Segoe UI', Arial, sans-serif"

W = 650  # CSS px; rendered at 2x


def page(name, h, body, w=W):
    h = int(-(-h // 1))  # whole pixels: the browser's window size must be an integer
    svg = (f'<svg xmlns="http://www.w3.org/2000/svg" width="{w}" height="{h}" viewBox="0 0 {w} {h}" '
           f'font-family="{FONT}" fill="{INK}">{body}</svg>')
    html = (f'<!DOCTYPE html><html><head><meta charset="utf-8"><style>html,body{{margin:0;padding:0;'
            f'background:{SURFACE}}}</style></head><body>{svg}</body></html>')
    (OUT / f"{name}.html").write_text(html, encoding="utf-8")
    (OUT / f"{name}.size").write_text(f"{w},{h}")


def text(x, y, s, *, size=12, color=INK, anchor="start", weight="normal", italic=False):
    st = ' font-style="italic"' if italic else ""
    return (f'<text x="{x}" y="{y}" font-size="{size}" fill="{color}" text-anchor="{anchor}" '
            f'font-weight="{weight}"{st}>{s}</text>')


def hbar(x, y, w, h, color, r=4):
    """Horizontal bar anchored at x: square at the baseline, rounded data end."""
    if w <= r:
        return f'<rect x="{x}" y="{y}" width="{w}" height="{h}" fill="{color}"/>'
    return (f'<path d="M{x},{y} H{x + w - r} Q{x + w},{y} {x + w},{y + r} V{y + h - r} '
            f'Q{x + w},{y + h} {x + w - r},{y + h} H{x} Z" fill="{color}"/>')


def vbar(x, base, w, h, color, r=3):
    """Vertical bar anchored at the baseline, rounded top."""
    top = base - h
    r = min(r, h)
    return (f'<path d="M{x},{base} V{top + r} Q{x},{top} {x + r},{top} H{x + w - r} '
            f'Q{x + w},{top} {x + w},{top + r} V{base} Z" fill="{color}"/>')


# ── Figure 1: how a run flows ──────────────────────────────────────────────
def fig_pipeline():
    steps = [
        ("240 questions", "8 slices, rubric", "and source each"),
        ("8 systems", "models, prompts", "and 2 baselines"),
        ("Answers", "cached, retried,", "saved with config"),
        ("Scoring", "LLM judge plus", "code checks"),
        ("Statistics", "CIs, McNemar,", "per-slice tables"),
        ("Decision", "every bar met:", "ship, else keep"),
    ]
    n = len(steps)
    gap = 14
    bw = (W - 2 - gap * (n - 1)) / n
    body = ""
    y, h = 18, 96
    for i, (title, l1, l2) in enumerate(steps):
        x = 1 + i * (bw + gap)
        last = i == n - 1
        fill = NAVY if last else PANEL
        tc = "#FFFFFF" if last else INK
        sc = "#C9D6EA" if last else MUTED
        body += f'<rect x="{x}" y="{y}" width="{bw}" height="{h}" rx="6" fill="{fill}"/>'
        body += text(x + 10, y + 22, f"{i + 1:02d}", size=11, color=sc, weight="bold")
        body += text(x + 10, y + 46, title, size=14, color=tc, weight="bold")
        body += text(x + 10, y + 66, l1, size=11.5, color=sc)
        body += text(x + 10, y + 82, l2, size=11.5, color=sc)
        if not last:
            ax = x + bw + 2
            body += (f'<path d="M{ax},{y + h / 2} L{ax + gap - 5},{y + h / 2}" stroke="{AXIS}" stroke-width="2"/>'
                     f'<path d="M{ax + gap - 7},{y + h / 2 - 4} L{ax + gap - 3},{y + h / 2} '
                     f'L{ax + gap - 7},{y + h / 2 + 4}" fill="none" stroke="{AXIS}" stroke-width="2"/>')
    # human labels and CI sit under the scoring step
    sx = 1 + 3 * (bw + gap)
    body += (f'<path d="M{sx + bw / 2},{y + h + 4} V{y + h + 20}" stroke="{AXIS}" stroke-width="2" '
             f'stroke-dasharray="3 3"/>')
    body += text(sx + bw / 2, y + h + 36, "judge checked against 150 human labels", size=11.5,
                 color=MUTED, anchor="middle", italic=True)
    page("fig1_pipeline", 160, body)


# ── Figure 2: what n buys you ──────────────────────────────────────────────
def fig_uncertainty():
    rows = [
        ("Version 1: 20 easy questions", "20/20 passed", 100.0, 83.9, 100.0, False),
        ("Version 2: 40 tuning questions", "38/40 passed", 95.0, 83.5, 98.6, False),
        ("Version 2: 200 test questions", "if 190/200 pass", 95.0, 91.0, 97.3, True),
    ]
    x0, x1 = 250, W - 20
    lo, hi = 80, 100

    def sx(v):
        return x0 + (v - lo) / (hi - lo) * (x1 - x0)

    body = ""
    top, step = 30, 46
    for t in range(80, 101, 5):
        gx = sx(t)
        body += f'<line x1="{gx}" y1="{top - 14}" x2="{gx}" y2="{top + step * 3 - 18}" stroke="{GRID}"/>'
        body += text(gx, top + step * 3 - 2, f"{t}%", size=11, color=MUTED, anchor="middle")
    for i, (label, sub, p, a, b, hypo) in enumerate(rows):
        y = top + i * step
        body += text(0, y + 1, label, size=12.5, weight="bold")
        body += text(0, y + 17, sub, size=11.5, color=MUTED, italic=hypo)
        col = MUTED if hypo else S1
        dash = ' stroke-dasharray="4 3"' if hypo else ""
        body += f'<line x1="{sx(a)}" y1="{y + 4}" x2="{sx(b)}" y2="{y + 4}" stroke="{col}" stroke-width="2"{dash}/>'
        for e in (a, b):
            body += f'<line x1="{sx(e)}" y1="{y - 2}" x2="{sx(e)}" y2="{y + 10}" stroke="{col}" stroke-width="2"/>'
        body += f'<circle cx="{sx(p)}" cy="{y + 4}" r="5" fill="{col}" stroke="{SURFACE}" stroke-width="2"/>'
        span = f"{a:.1f}–{b:.1f}%".replace(".0–", "–").replace(".0%", "%")
        lx = sx(a) - 8
        body += text(lx, y + 8, span, size=11, color=MUTED, anchor="end")
    page("fig2_uncertainty", top + step * 3 + 4, body)


# ── Figure 3: dev-set results, one square per question ─────────────────────
def fig_units(dev):
    order = ["easy_factual", "hard_factual", "multi_step", "code_explanation", "false_premise",
             "unanswerable", "instruction_following", "domain_rag"]
    by = {s: [] for s in order}
    for r in dev["results"]:
        by[r["slice"]].append((r["id"], bool(r["score_result"]["passed"])))
    body = ""
    top, rh, sq, sgap = 34, 27, 19, 5
    x0 = 170
    # legend
    body += f'<rect x="{x0}" y="4" width="12" height="12" rx="2" fill="{S1}"/>'
    body += text(x0 + 18, 14, "Passed", size=11.5, color=MUTED)
    body += f'<rect x="{x0 + 80}" y="4" width="12" height="12" rx="2" fill="{CRIT}"/>'
    body += (f'<path d="M{x0 + 83},{7} L{x0 + 89},{13} M{x0 + 89},{7} L{x0 + 83},{13}" '
             f'stroke="#fff" stroke-width="1.8"/>')
    body += text(x0 + 98, 14, "Failed (labelled with the item)", size=11.5, color=MUTED)
    for i, s in enumerate(order):
        y = top + i * rh
        names = {"easy_factual": "Easy factual", "hard_factual": "Hard factual", "multi_step": "Multi-step",
                 "code_explanation": "Code explanation", "false_premise": "False premise",
                 "unanswerable": "Unanswerable", "instruction_following": "Instruction following",
                 "domain_rag": "Document Q&amp;A"}
        body += text(x0 - 14, y + 14, names[s], size=12, anchor="end")
        passed = sum(1 for _, ok in by[s] if ok)
        for j, (qid, ok) in enumerate(by[s]):
            x = x0 + j * (sq + sgap)
            body += f'<rect x="{x}" y="{y}" width="{sq}" height="{sq}" rx="3" fill="{S1 if ok else CRIT}"/>'
            if not ok:
                body += (f'<path d="M{x + 5.5},{y + 5.5} L{x + sq - 5.5},{y + sq - 5.5} M{x + sq - 5.5},{y + 5.5} '
                         f'L{x + 5.5},{y + sq - 5.5}" stroke="#fff" stroke-width="2"/>')
        tx = x0 + 5 * (sq + sgap) + 8
        body += text(tx, y + 14, f"{passed}/5", size=12, weight="bold")
        for qid, ok in by[s]:
            if not ok:
                body += text(tx + 34, y + 14, qid, size=11.5, color=MUTED)
    page("fig3_units", top + 8 * rh + 4, body, w=430)


# ── Figure 4: latency in the order the calls were made ─────────────────────
def fig_latency(dev):
    lat = [r["latency_ms"] for r in dev["results"]]
    n = len(lat)
    x0, x1, base, ytop = 44, W - 10, 220, 40
    ymax = 3200

    def sy(v):
        return base - v / ymax * (base - ytop)

    body = ""
    for t in range(0, 3001, 1000):
        gy = sy(t)
        body += f'<line x1="{x0}" y1="{gy}" x2="{x1}" y2="{gy}" stroke="{GRID if t else AXIS}"/>'
        body += text(x0 - 8, gy + 4, f"{t / 1000:.0f} s", size=11, color=MUTED, anchor="end")
    slot = (x1 - x0) / n
    bw = slot - 3
    for i, v in enumerate(lat):
        body += vbar(x0 + i * slot + 1.5, base, bw, base - sy(v), S1)
    # the 2 s bar
    gy = sy(2000)
    body += f'<line x1="{x0}" y1="{gy}" x2="{x1}" y2="{gy}" stroke="{INK}" stroke-width="1.5" stroke-dasharray="5 4"/>'
    body += text(x0 + 4, gy - 6, "2 s bar for p95 latency", size=11.5, color=INK, weight="bold")
    # bracket over calls 30-38 (0-based 29..37)
    a, b = x0 + 29 * slot + 1.5, x0 + 38 * slot - 1.5
    by = sy(3200) + 2
    body += (f'<path d="M{a},{by + 8} V{by} H{b} V{by + 8}" fill="none" stroke="{MUTED}" stroke-width="1.5"/>')
    body += text((a + b) / 2, by - 6, "9 slow calls in a row, then fast again", size=11.5, color=MUTED,
                 anchor="middle")
    for k in (1, 10, 20, 30, 40):
        body += text(x0 + (k - 0.5) * slot, base + 16, str(k), size=11, color=MUTED, anchor="middle")
    body += text((x0 + x1) / 2, base + 34, "Call number, in the order the run made them", size=11.5,
                 color=MUTED, anchor="middle")
    page("fig4_latency", base + 42, body)


# ── Figure 5: price per million tokens ─────────────────────────────────────
def fig_price():
    groups = [("Input tokens", 0.17, 0.33), ("Output tokens", 0.36, 0.71)]
    x0, x1 = 120, W - 70
    vmax = 0.8

    def sx(v):
        return x0 + v / vmax * (x1 - x0)

    body = ""
    body += f'<rect x="{x0}" y="4" width="12" height="12" rx="2" fill="{S1}"/>'
    body += text(x0 + 18, 14, "gpt-oss-20b (candidate)", size=11.5, color=MUTED)
    body += f'<rect x="{x0 + 175}" y="4" width="12" height="12" rx="2" fill="{S2}"/>'
    body += text(x0 + 193, 14, "gpt-oss-120b (reference)", size=11.5, color=MUTED)
    top, bh, inner, outer = 36, 20, 2, 22
    y = top
    for label, small, big in groups:
        body += text(x0 - 12, y + bh + 5, label, size=12, anchor="end", weight="bold")
        for v, col in ((small, S1), (big, S2)):
            body += hbar(x0, y, sx(v) - x0, bh, col)
            body += text(sx(v) + 6, y + 14.5, f"${v:.2f}", size=12, color=INK)
            y += bh + inner
        y += outer
    body += f'<line x1="{x0}" y1="{top - 6}" x2="{x0}" y2="{y - outer + 4}" stroke="{AXIS}"/>'
    body += text(x0, y + 4, "USD per million tokens, Groq list prices, 12 December 2026", size=11.5,
                 color=MUTED)
    page("fig5_price", y + 12, body)


# ── pilot data and helpers ─────────────────────────────────────────────────
MONO = "Consolas, 'SFMono-Regular', Menlo, 'Courier New', monospace"
FRAME = "#D0D7DE"     # code-view border
FRAME_BG = "#F6F8FA"  # code-view header and gutter
GROUP_ORDER = ["easy_factual", "hard_factual", "multi_step", "code_explanation", "false_premise",
               "unanswerable", "instruction_following", "domain_rag"]
GROUP_NAMES = {"easy_factual": "Easy factual", "hard_factual": "Hard factual", "multi_step": "Multi-step",
               "code_explanation": "Code explanation", "false_premise": "False premise",
               "unanswerable": "Unanswerable", "instruction_following": "Instruction following",
               "domain_rag": "Document Q&amp;A"}


def load_pilot(folder):
    """summary.json, manifest.json and {system id: result rows}. Run files are found by name in
    `folder`, because the manifest's paths are relative to the repo root."""
    summary = json.loads((folder / "summary.json").read_text(encoding="utf-8"))
    manifest = json.loads((folder / "manifest.json").read_text(encoding="utf-8"))
    rows = {}
    for f in manifest["files"]:
        data = json.loads((folder / Path(f["path"]).name).read_text(encoding="utf-8"))
        rows.setdefault(f["system"], []).extend(data["results"])
    return summary, manifest, rows


def bars():
    """criteria.BARS, read with ast so this script needs no project import."""
    tree = ast.parse((ROOT / "criteria.py").read_text(encoding="utf-8"))
    for node in tree.body:
        if isinstance(node, ast.Assign) and any(getattr(t, "id", None) == "BARS" for t in node.targets):
            return ast.literal_eval(node.value)
    raise SystemExit("BARS not found in criteria.py")


def block_lines(path, start):
    """1-based (first, last) line of the block that opens on the line starting with `start`
    and closes at the next line that is just a closing bracket at the same indent."""
    lines = path.read_text(encoding="utf-8").splitlines()
    a = next(i for i, line in enumerate(lines) if line.startswith(start))
    indent = len(lines[a]) - len(lines[a].lstrip())
    closer = {"{": "}", "[": "]"}[lines[a].rstrip()[-1]]
    b = next(i for i in range(a + 1, len(lines))
             if lines[i].strip().rstrip(",") == closer and len(lines[i]) - len(lines[i].lstrip()) == indent)
    return a + 1, b + 1


def roles(manifest, summary):
    """[(system id, display name, colour)], reference first. Candidate S1, reference S2, as in fig 5."""
    ref = manifest["reference"]
    out = []
    for sid in [ref] + [s["id"] for s in manifest["systems"] if s["id"] != ref]:
        model = summary["systems"][sid]["model"].split("/")[-1]
        out.append((sid, f"{model} ({'reference' if sid == ref else 'candidate'})", S2 if sid == ref else S1))
    return out


def halo(svg_text):
    """A white outline behind a label, so a line drawn under it stays readable."""
    return svg_text.replace("<text ", '<text stroke="#fff" stroke-width="4" paint-order="stroke" ', 1)


def pct(v):
    return f"{v * 100:.1f}%"


def frame(title, rng, h, w=W):
    """GitHub-like file frame: rounded border and a header bar with the path and line range."""
    body = f'<rect x="0.5" y="0.5" width="{w - 1}" height="{h - 1}" rx="6" fill="{SURFACE}" stroke="{FRAME}"/>'
    body += (f'<path d="M0.5,34 V6.5 Q0.5,0.5 6.5,0.5 H{w - 6.5} Q{w - 0.5},0.5 {w - 0.5},6.5 V34 Z" '
             f'fill="{FRAME_BG}" stroke="{FRAME}"/>')
    body += text(14, 22, escape(title), size=12.5, weight="bold")
    body += text(w - 14, 22, rng, size=11.5, color=MUTED, anchor="end")
    return body


def excerpt_page(name, path, a, b, w=W):
    """Lines a..b of a committed file, with line numbers, in a code view."""
    rel = path.relative_to(ROOT).as_posix() if path.is_relative_to(ROOT) else path.name
    lines = path.read_text(encoding="utf-8").splitlines()[a - 1:b]
    lh, top, gut = 15, 46, 44
    h = top + lh * len(lines) + 10
    body = frame(rel, f"lines {a}–{b}", h, w)
    body += f'<rect x="1" y="34.5" width="{gut - 1}" height="{h - 36}" fill="{FRAME_BG}"/>'
    for i, line in enumerate(lines):
        y = top + i * lh + 4
        body += text(gut - 8, y, str(a + i), size=10.5, color=MUTED, anchor="end")
        body += (f'<text x="{gut + 10}" y="{y}" font-size="11" fill="{INK}" font-family="{MONO}" '
                 f'xml:space="preserve">{escape(line)}</text>')
    page(name, h, body, w)


def md_table_page(name, path, heading):
    """The first pipe table under the `## heading...` line of a markdown file, drawn as a table."""
    rel = path.relative_to(ROOT).as_posix() if path.is_relative_to(ROOT) else path.name
    lines = path.read_text(encoding="utf-8").splitlines()
    h_at = next(i for i, line in enumerate(lines) if line.startswith("## " + heading))
    a = next(i for i in range(h_at + 1, len(lines)) if lines[i].startswith("|"))
    b = a
    while b + 1 < len(lines) and lines[b + 1].startswith("|"):
        b += 1
    cells = [[c.strip() for c in line.strip().strip("|").split("|")] for line in lines[a:b + 1]]
    header, rows = cells[0], cells[2:]
    size, pad, x0 = 10.5, 9, 14
    widths = [max(len(r[i]) for r in [header] + rows) * size * 0.53 + 2 * pad for i in range(len(header))]
    scale = min(1.0, (W - 2 * x0) / sum(widths))
    widths = [w * scale for w in widths]
    size *= scale
    rh, top = 24, 44
    h = top + rh * (len(rows) + 1) + 12
    body = frame(rel, f"lines {a + 1}–{b + 1}", h)
    y = top
    for r, row in enumerate([header] + rows):
        x = x0
        if r == 0:
            body += f'<rect x="{x0}" y="{y}" width="{sum(widths)}" height="{rh}" fill="{FRAME_BG}"/>'
        for c, (cell, w) in enumerate(zip(row, widths)):
            body += text(x + pad * scale, y + 16, escape(cell), size=size,
                         weight="bold" if r == 0 or cell == "NO" else "normal")
            x += w
        body += (f'<line x1="{x0}" y1="{y + rh}" x2="{x0 + sum(widths)}" y2="{y + rh}" '
                 f'stroke="{FRAME if r else AXIS}"/>')
        y += rh
    page(name, h, body)


# ── Figure 6: pilot pass rate with intervals ───────────────────────────────
def fig_pilot_passrate(summary, manifest, rows):
    systems = roles(manifest, summary)
    lows = [summary["systems"][sid]["ci"][0] for sid, _, _ in systems]
    lo = max(0, int(min(lows) * 10) * 10)
    hi = 100
    x0, x1 = 260, W - 20

    def sx(v):
        return x0 + (v * 100 - lo) / (hi - lo) * (x1 - x0)

    top, step = 34, 50
    body = ""
    for t in range(lo, hi + 1, 5):
        gx = x0 + (t - lo) / (hi - lo) * (x1 - x0)
        body += f'<line x1="{gx}" y1="{top - 16}" x2="{gx}" y2="{top + step * len(systems) - 22}" stroke="{GRID}"/>'
        body += text(gx, top + step * len(systems) - 6, f"{t}%", size=11, color=MUTED, anchor="middle")
    for i, (sid, label, col) in enumerate(systems):
        s = summary["systems"][sid]
        passed = sum(1 for r in rows[sid] if r["score_result"]["passed"])
        a, b = s["ci"]
        y = top + i * step
        body += text(0, y + 1, label, size=12.5, weight="bold")
        body += text(0, y + 18, f"{passed}/{len(rows[sid])} = {pct(s['pass_rate'])}, interval "
                     f"{a * 100:.1f}–{b * 100:.1f}%", size=11.5, color=MUTED)
        body += f'<line x1="{sx(a)}" y1="{y + 4}" x2="{sx(b)}" y2="{y + 4}" stroke="{col}" stroke-width="2"/>'
        for e in (a, b):
            body += f'<line x1="{sx(e)}" y1="{y - 2}" x2="{sx(e)}" y2="{y + 10}" stroke="{col}" stroke-width="2"/>'
        body += f'<circle cx="{sx(s["pass_rate"])}" cy="{y + 4}" r="5" fill="{col}" stroke="{SURFACE}" stroke-width="2"/>'
    pr = summary["paired"]
    y = top + step * len(systems) + 20
    body += text(0, y, f"Paired difference {pr['diff'] * 100:+.1f} points, interval {pr['diff_ci'][0] * 100:+.1f} "
                 f"to {pr['diff_ci'][1] * 100:+.1f}; McNemar p = {pr['mcnemar']['p_value']:.3f}. The interval "
                 "includes zero.", size=11.5, color=MUTED, italic=True)
    page("fig6_pilot_passrate", y + 10, body)


# ── Figure 7: pilot, one square per question, both systems ─────────────────
def fig_pilot_squares(summary, manifest, rows):
    systems = roles(manifest, summary)
    top, rh, sq, sgap = 58, 25, 16, 4
    x_names = 150
    blocks = [168, 412]
    body = ""
    # legend: words, not colour alone
    lx = 168
    body += f'<rect x="{lx}" y="4" width="12" height="12" rx="2" fill="{S2}"/>'
    body += f'<rect x="{lx + 15}" y="4" width="12" height="12" rx="2" fill="{S1}"/>'
    body += text(lx + 33, 14, "Passed", size=11.5, color=MUTED)
    body += f'<rect x="{lx + 90}" y="4" width="12" height="12" rx="2" fill="{CRIT}"/>'
    body += (f'<path class="legend-cross" d="M{lx + 93},7 L{lx + 99},13 M{lx + 99},7 L{lx + 93},13" '
             f'stroke="#fff" stroke-width="1.8"/>')
    body += text(lx + 108, 14, "Failed (labelled with the question id)", size=11.5, color=MUTED)
    for i, s in enumerate(GROUP_ORDER):
        body += text(x_names - 12, top + i * rh + 12.5, GROUP_NAMES[s], size=12, anchor="end")
    for (sid, label, col), bx in zip(systems, blocks):
        body += text(bx, top - 14, label, size=12, weight="bold")
        by = {g: [] for g in GROUP_ORDER}
        for r in rows[sid]:
            by[r["slice"]].append((r["id"], bool(r["score_result"]["passed"])))
        for i, g in enumerate(GROUP_ORDER):
            y = top + i * rh
            for j, (qid, ok) in enumerate(by[g]):
                x = bx + j * (sq + sgap)
                body += f'<rect x="{x}" y="{y}" width="{sq}" height="{sq}" rx="3" fill="{col if ok else CRIT}"/>'
                if not ok:
                    body += (f'<path class="cross" d="M{x + 4.5},{y + 4.5} L{x + sq - 4.5},{y + sq - 4.5} '
                             f'M{x + sq - 4.5},{y + 4.5} L{x + 4.5},{y + sq - 4.5}" stroke="#fff" stroke-width="2"/>')
            tx = bx + 5 * (sq + sgap) + 6
            body += text(tx, y + 12.5, f"{sum(ok for _, ok in by[g])}/{len(by[g])}", size=11.5, weight="bold")
            fx = tx + 30
            for qid, ok in by[g]:
                if not ok:
                    body += text(fx, y + 12.5, qid, size=11, color=MUTED)
                    fx += 46
    page("fig7_pilot_squares", top + 8 * rh + 2, body)


# ── Figure 8: pilot cost per 1,000 questions, input and output ─────────────
def fig_pilot_cost(summary, manifest, rows):
    systems = roles(manifest, summary)
    prices = summary["prices"]["table"]
    ref = manifest["reference"]
    target = summary["systems"][ref]["cost"]["per_1k"] * (1 - bars()["cost_cut_min"])
    parts = []
    for sid, label, col in systems:
        s = summary["systems"][sid]
        price = prices[s["model"]]
        tok = s["mean_tokens"]
        parts.append((sid, label, col, tok, tok["prompt"] * price["input"] / 1000,
                      tok["completion"] * price["output"] / 1000))
    vmax = max([i + o for *_, i, o in parts] + [target]) * 1.22
    x0, x1 = 236, W - 20

    def sx(v):
        return x0 + v / vmax * (x1 - x0)

    top, step, bh = 30, 74, 24
    body = labels = ""
    for k, (sid, label, col, tok, inp, outp) in enumerate(parts):
        y = top + k * step
        body += text(x0 - 14, y + 16, label, size=12.5, weight="bold", anchor="end")
        body += text(x0 - 14, y + 33, f"{tok['prompt']:.1f} input, {tok['completion']:.1f} output", size=11,
                     color=MUTED, anchor="end")
        body += text(x0 - 14, y + 48, "tokens per question (mean)", size=11, color=MUTED, anchor="end")
        by = y + 18
        body += f'<rect x="{x0}" y="{by}" width="{sx(inp) - x0 - 1}" height="{bh}" fill="{col}"/>'
        body += hbar(sx(inp) + 1, by, sx(inp + outp) - sx(inp) - 1, bh, col)
        body += f'<rect x="{sx(inp) + 1}" y="{by}" width="{sx(inp + outp) - sx(inp) - 1}" height="{bh}" ' \
                f'fill="{SURFACE}" opacity="0.45"/>'
        for cx, word, v in (((x0 + sx(inp)) / 2, "input", inp), ((sx(inp) + sx(inp + outp)) / 2, "output", outp)):
            labels += halo(text(cx, by - 6, f"{word} ${v:.4f}", size=11, anchor="middle"))
        total = f"${inp + outp:.4f}"
        cut = summary["systems"][sid]["cost"].get("cut_vs_reference")
        body += text(sx(inp + outp) + 8, by + 16, total, size=12.5, weight="bold")
        if cut is not None:
            body += text(sx(inp + outp) + 8, by + 32, f"{pct(cut)} less", size=11, color=MUTED)
    bottom = top + step * len(parts) - 6
    body += f'<line x1="{x0}" y1="{top + 8}" x2="{x0}" y2="{bottom}" stroke="{AXIS}"/>'
    tx = sx(target)
    body += (f'<line x1="{tx}" y1="{top + 8}" x2="{tx}" y2="{bottom}" stroke="{INK}" stroke-width="1.5" '
             f'stroke-dasharray="5 4"/>') + labels
    body += text(tx, bottom + 16, f"${target:.4f}: the cost a {bars()['cost_cut_min'] * 100:.0f}% cut needs",
                 size=11.5, weight="bold", anchor="middle")
    body += text(x0, bottom + 36, f"USD per 1,000 questions, Groq list prices of {summary['prices']['as_of']}.",
                 size=11, color=MUTED)
    body += text(x0, bottom + 52, "Darker part: input tokens. Lighter part: output tokens.", size=11, color=MUTED)
    page("fig8_pilot_cost", bottom + 60, body)


# ── Figure 9: pilot response times, call by call ───────────────────────────
def fig_pilot_latency(summary, manifest, rows):
    systems = roles(manifest, summary)
    bar_ms = bars()["p95_latency_ms_max"]
    lat = {sid: [r["latency_ms"] for r in rows[sid]] for sid, _, _ in systems}
    peak = max(max(v) for v in lat.values())
    ymax = (int(peak // 2000) + 1) * 2000
    x0, x1 = 44, W - 10
    ph, gap, top = 100, 54, 40
    body = ""
    ref = manifest["reference"]
    for k, (sid, label, col) in enumerate(systems):
        base = top + k * (ph + gap) + ph
        ytop = base - ph + 12

        def sy(v):
            return base - v / ymax * (base - ytop)

        s = summary["systems"][sid]["latency"]
        body += text(0, ytop - 18, label, size=12.5, weight="bold")
        body += text(x1, ytop - 18, f"p50 {s['p50']:.0f} ms   ·   p95 {s['p95']:.0f} ms", size=12, anchor="end")
        for t in range(0, ymax + 1, 2000):
            body += f'<line x1="{x0}" y1="{sy(t)}" x2="{x1}" y2="{sy(t)}" stroke="{GRID if t else AXIS}"/>'
            body += text(x0 - 8, sy(t) + 4, f"{t / 1000:.0f} s", size=11, color=MUTED, anchor="end")
        values = lat[sid]
        slot = (x1 - x0) / len(values)
        for i, v in enumerate(values):
            body += vbar(x0 + i * slot + 1.5, base, slot - 3, base - sy(v), col)
        gy = sy(bar_ms)
        body += (f'<line x1="{x0}" y1="{gy}" x2="{x1}" y2="{gy}" stroke="{INK}" stroke-width="1.5" '
                 f'stroke-dasharray="5 4"/>')
        if sid == ref:
            lead = next((i for i, v in enumerate(values) if v >= bar_ms), len(values))
            rest = values[lead:]
            note = f"First {lead} calls under {bar_ms / 1000:.0f} s"
            if rest:
                note += f"; the other {len(rest)} took {min(rest) / 1000:.2f} to {max(rest) / 1000:.2f} s each"
            body += text(x0 + 6, gy - 6, f"{bar_ms / 1000:.0f} s bar for p95", size=11, weight="bold")
            body += text(x1, ytop - 2, note, size=11, color=MUTED, anchor="end", italic=True)
        else:
            body += text(x1 - 4, gy - 6, f"{bar_ms / 1000:.0f} s bar for p95", size=11, weight="bold", anchor="end")
        if k == len(systems) - 1:
            for n in (1, 10, 20, 30, 40):
                if n <= len(values):
                    body += text(x0 + (n - 0.5) * slot, base + 16, str(n), size=11, color=MUTED, anchor="middle")
            body += text((x0 + x1) / 2, base + 34, "Call number, in the order the run made them", size=11.5,
                         color=MUTED, anchor="middle")
            h = base + 42
    page("fig9_pilot_latency", h, body)


dev = json.loads((ART / "dev.json").read_text())
fig_pipeline()
fig_uncertainty()
fig_units(dev)
fig_latency(dev)
fig_price()
pilot = load_pilot(PILOT)
fig_pilot_passrate(*pilot)
fig_pilot_squares(*pilot)
fig_pilot_cost(*pilot)
fig_pilot_latency(*pilot)
md_table_page("snap1_pilot_criteria", PILOT / "summary.md", "Success criteria")
excerpt_page("snap2_criteria_bars", ROOT / "criteria.py", *block_lines(ROOT / "criteria.py", "BARS = {"))
excerpt_page("snap3_pilot_manifest", PILOT / "manifest.json",
             1, block_lines(PILOT / "manifest.json", '  "systems": [')[1], w=480)
print("ok", sorted(p.name for p in OUT.glob("*.html")))
