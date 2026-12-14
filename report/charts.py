"""Figures for the v2 report, as standalone HTML pages (one SVG each) for headless rendering.

usage: python3 -I charts.py <dir holding dev.json> <out dir>   (normally run by build_report.py)
Figures 3 and 4 come from dev.json; figures 1, 2 and 5 are drawn from the numbers written here.
"""
import json
import sys
from pathlib import Path

ART, OUT = Path(sys.argv[1]), Path(sys.argv[2])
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


dev = json.loads((ART / "dev.json").read_text())
fig_pipeline()
fig_uncertainty()
fig_units(dev)
fig_latency(dev)
fig_price()
print("ok", sorted(p.name for p in OUT.glob("*.html")))
