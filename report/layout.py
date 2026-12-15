"""Build the redesigned LLM_Evaluation_Report.docx.

usage: python3 -I layout.py <template dir> <png dir> <out dir>   (normally run by build_report.py)
All the report's words live here. Starts from the Word package in template/ (styles, numbering,
settings, footer part) and writes the body, footer styling, style defaults and metadata.
Figures are embedded as PNGs.
"""
import re
import shutil
import struct
import sys
from pathlib import Path
from xml.sax.saxutils import escape

SRC, PNG, OUT = Path(sys.argv[1]), Path(sys.argv[2]), Path(sys.argv[3])
shutil.rmtree(OUT, ignore_errors=True)
shutil.copytree(SRC, OUT)

# ── theme ──────────────────────────────────────────────────────────────────
SERIF = "Georgia"
SANS = "Calibri"
INK = "1F2933"
MUTED = "5F6B7A"
NAVY = "14315C"
ACCENT = "257DE0"
PANEL = "F4F6F8"
HAIR = "D9DEE5"
AMBER = "B7791F"      # text-safe amber for the "watch" label
AMBER_BAR = "F2A600"
WHITE = "FFFFFF"
CONTENT_W = 9360      # twips (6.5 in)
EMU_PER_PX = 9144     # 650 CSS px -> 6.5 in


def fonts(face):
    return f'<w:rFonts w:ascii="{face}" w:hAnsi="{face}" w:cs="{face}" w:eastAsia="{face}"/>'


def run(t, *, face=SANS, size=11, color=INK, bold=False, italic=False, caps=False, spacing=None, nobold=False):
    rpr = fonts(face)
    if nobold:
        rpr += '<w:b w:val="0"/><w:bCs w:val="0"/>'
    if bold:
        rpr += "<w:b/><w:bCs/>"
    if italic:
        rpr += "<w:i/><w:iCs/>"
    if caps:
        rpr += "<w:caps/>"
    rpr += f'<w:color w:val="{color}"/>'
    if spacing:
        rpr += f'<w:spacing w:val="{spacing}"/>'
    hs = int(size * 2)
    rpr += f'<w:sz w:val="{hs}"/><w:szCs w:val="{hs}"/>'
    return f'<w:r><w:rPr>{rpr}</w:rPr><w:t xml:space="preserve">{escape(t)}</w:t></w:r>'


def rich(t, **kw):
    """**bold** and _italic_ spans."""
    out = []
    for part in re.split(r"(\*\*.+?\*\*|_[^_]+?_)", t):
        if not part:
            continue
        if part.startswith("**"):
            out.append(run(part[2:-2], **{**kw, "bold": True}))
        elif part.startswith("_") and part.endswith("_") and len(part) > 2:
            out.append(run(part[1:-1], **{**kw, "italic": True}))
        else:
            out.append(run(part, **kw))
    return "".join(out)


def para(content, *, before=0, after=160, line=288, jc=None, keep=False, ind=None, style=None, extra=""):
    ppr = ""
    if style:
        ppr += f'<w:pStyle w:val="{style}"/>'
    if keep:
        ppr += "<w:keepNext/>"
    ppr += extra
    ppr += f'<w:spacing w:before="{before}" w:after="{after}" w:line="{line}" w:lineRule="auto"/>'
    if ind:
        ppr += ind
    if jc:
        ppr += f'<w:jc w:val="{jc}"/>'
    return f"<w:p><w:pPr>{ppr}</w:pPr>{content}</w:p>"


def p(t, **kw):
    style = {k: kw.pop(k) for k in ("before", "after", "line", "jc", "keep", "ind") if k in kw}
    return para(rich(t, **kw), **style)


def bullets(items):
    return "".join(
        para(rich(t), after=80, style="ListParagraph",
             extra='<w:numPr><w:ilvl w:val="0"/><w:numId w:val="2"/></w:numPr>',
             ind='<w:ind w:left="360" w:hanging="260"/>') for t in items)


def page_break():
    return '<w:p><w:r><w:br w:type="page"/></w:r></w:p>'


SECTION = [0]


def section(title):
    SECTION[0] += 1
    n = f"{SECTION[0]:02d}"
    kicker = para(run(n, size=10, color=ACCENT, bold=True), before=360, after=0, keep=True,
                  extra=f'<w:pBdr><w:top w:val="single" w:sz="12" w:space="8" w:color="{ACCENT}"/></w:pBdr>',
                  ind='<w:ind w:right="8640"/>')
    head = para(run(title, face=SERIF, size=24, color=NAVY, nobold=True), before=40, after=160, keep=True, style="Heading1")
    return kicker + head


def sub(title):
    return para(run(title, face=SERIF, size=14, color=NAVY), before=280, after=100, keep=True, style="Heading2")


# ── tables ─────────────────────────────────────────────────────────────────
def tcell(content, w, *, fill=None, borders="", valign="top", mar=(90, 120, 90, 120)):
    top, left, bottom, right = mar
    pr = f'<w:tcW w:w="{w}" w:type="dxa"/>'
    if borders:
        pr += f"<w:tcBorders>{borders}</w:tcBorders>"
    if fill:
        pr += f'<w:shd w:val="clear" w:color="auto" w:fill="{fill}"/>'
    pr += (f'<w:tcMar><w:top w:w="{top}" w:type="dxa"/><w:left w:w="{left}" w:type="dxa"/>'
           f'<w:bottom w:w="{bottom}" w:type="dxa"/><w:right w:w="{right}" w:type="dxa"/></w:tcMar>')
    pr += f'<w:vAlign w:val="{valign}"/>'
    return f"<w:tc><w:tcPr>{pr}</w:tcPr>{content}</w:tc>"


def tbl(rows_xml, widths, *, borders="", layout_fixed=True, jc=None):
    assert sum(widths) <= CONTENT_W, sum(widths)
    pr = f'<w:tblW w:w="{sum(widths)}" w:type="dxa"/>'
    if jc:
        pr += f'<w:jc w:val="{jc}"/>'
    pr += f"<w:tblBorders>{borders or NOB}</w:tblBorders>"
    if layout_fixed:
        pr += '<w:tblLayout w:type="fixed"/>'
    pr += '<w:tblCellMar><w:left w:w="0" w:type="dxa"/><w:right w:w="0" w:type="dxa"/></w:tblCellMar>'
    grid = "".join(f'<w:gridCol w:w="{w}"/>' for w in widths)
    return f"<w:tbl><w:tblPr>{pr}</w:tblPr><w:tblGrid>{grid}</w:tblGrid>{rows_xml}</w:tbl>"


NOB = "".join(f'<w:{s} w:val="nil"/>' for s in ("top", "left", "bottom", "right", "insideH", "insideV"))


def data_table(header, rows, widths, *, center=(), first_bold=True, status_col=None):
    """Modern table: tinted header, hairline row rules, no vertical lines."""
    head_b = (f'<w:top w:val="nil"/><w:left w:val="nil"/><w:right w:val="nil"/>'
              f'<w:bottom w:val="single" w:sz="8" w:color="{NAVY}"/>')
    row_b = (f'<w:top w:val="nil"/><w:left w:val="nil"/><w:right w:val="nil"/>'
             f'<w:bottom w:val="single" w:sz="4" w:color="{HAIR}"/>')
    out = '<w:tr><w:trPr><w:tblHeader/></w:trPr>'
    for i, (h, w) in enumerate(zip(header, widths)):
        out += tcell(para(run(h, size=9.5, color=NAVY, bold=True, caps=True, spacing=10), after=0, line=240,
                          jc="center" if i in center else None), w, borders=head_b, valign="bottom")
    out += "</w:tr>"
    for r in rows:
        out += '<w:tr><w:trPr><w:cantSplit/></w:trPr>'
        for i, (v, w) in enumerate(zip(r, widths)):
            if status_col is not None and i == status_col:
                content = status_badge(v)
            else:
                content = para(rich(v, size=10.5, bold=(i == 0 and first_bold)), after=0, line=260,
                               jc="center" if i in center else None)
            out += tcell(content, w, borders=row_b)
        out += "</w:tr>"
    return tbl(out, widths) + para("", after=120)


def status_badge(v):
    # status never by colour alone: a glyph and a word
    glyph, color = {"Pending": ("○", MUTED), "Watch": ("▲", AMBER), "On track": ("●", "0B7A3B")}[v]
    return para(run(glyph + " ", size=10, color=color, bold=True) + run(v, size=10.5, color=color, bold=True),
                after=0, line=260)


def callout(title, body_paras, *, tone="note"):
    bar = {"note": ACCENT, "watch": AMBER_BAR, "brief": NAVY}[tone]
    label_color = {"note": ACCENT, "watch": AMBER, "brief": NAVY}[tone]
    borders = (f'<w:top w:val="nil"/><w:bottom w:val="nil"/><w:right w:val="nil"/>'
               f'<w:left w:val="single" w:sz="24" w:space="0" w:color="{bar}"/>')
    content = para(run(title, size=9.5, color=label_color, bold=True, caps=True, spacing=20), after=60, line=240)
    content += "".join(para(rich(t, size=10.5), after=60 if i < len(body_paras) - 1 else 0, line=276)
                       for i, t in enumerate(body_paras))
    row = "<w:tr>" + tcell(content, CONTENT_W, fill=PANEL, borders=borders, mar=(140, 240, 140, 240)) + "</w:tr>"
    return tbl(row, [CONTENT_W]) + para("", after=120)


# ── figures ────────────────────────────────────────────────────────────────
RELS = []
FIG = [0]


def png_size(path):
    with open(path, "rb") as fh:
        head = fh.read(24)
    return struct.unpack(">II", head[16:24])


def figure(name, caption, alt):
    FIG[0] += 1
    n = FIG[0]
    src = PNG / f"{name}.png"
    (OUT / "word" / "media").mkdir(exist_ok=True)
    shutil.copy(src, OUT / "word" / "media" / f"{name}.png")
    rid = f"rIdFig{n}"
    RELS.append(f'<Relationship Id="{rid}" Type="http://schemas.openxmlformats.org/officeDocument/2006/'
                f'relationships/image" Target="media/{name}.png"/>')
    wpx, hpx = png_size(src)
    cx, cy = wpx // 2 * EMU_PER_PX, hpx // 2 * EMU_PER_PX
    drawing = (
        f'<w:r><w:drawing><wp:inline distT="0" distB="0" distL="0" distR="0"><wp:extent cx="{cx}" cy="{cy}"/>'
        f'<wp:effectExtent l="0" t="0" r="0" b="0"/><wp:docPr id="{100 + n}" name="Figure {n}" '
        f'descr="{escape(alt, {chr(34): "&quot;"})}"/><wp:cNvGraphicFramePr>'
        f'<a:graphicFrameLocks xmlns:a="http://schemas.openxmlformats.org/drawingml/2006/main" noChangeAspect="1"/>'
        f'</wp:cNvGraphicFramePr><a:graphic xmlns:a="http://schemas.openxmlformats.org/drawingml/2006/main">'
        f'<a:graphicData uri="http://schemas.openxmlformats.org/drawingml/2006/picture">'
        f'<pic:pic xmlns:pic="http://schemas.openxmlformats.org/drawingml/2006/picture"><pic:nvPicPr>'
        f'<pic:cNvPr id="{100 + n}" name="{name}.png"/><pic:cNvPicPr/></pic:nvPicPr><pic:blipFill>'
        f'<a:blip r:embed="{rid}"/><a:stretch><a:fillRect/></a:stretch></pic:blipFill><pic:spPr>'
        f'<a:xfrm><a:off x="0" y="0"/><a:ext cx="{cx}" cy="{cy}"/></a:xfrm><a:prstGeom prst="rect"><a:avLst/>'
        f'</a:prstGeom></pic:spPr></pic:pic></a:graphicData></a:graphic></wp:inline></w:drawing></w:r>')
    img = para(drawing, before=120, after=60, line=240, keep=True, jc="center")
    cap = para(run(f"Figure {n}.  ", size=9.5, color=NAVY, bold=True) + rich(caption, size=9.5, color=MUTED),
               after=240, line=260)
    return img + cap


def stat_tiles(tiles):
    w = CONTENT_W // len(tiles)
    gap_b = f'<w:top w:val="nil"/><w:bottom w:val="nil"/><w:left w:val="nil"/><w:right w:val="single" w:sz="24" w:color="{WHITE}"/>'
    row = "<w:tr>"
    for i, (value, label) in enumerate(tiles):
        content = para(run(value, face=SERIF, size=20, color=NAVY), after=40, line=240)
        lines = label.split("\n")
        label_xml = '<w:r><w:br/></w:r>'.join(run(t, size=9.5, color=MUTED) for t in lines)
        content += para(label_xml, after=0, line=250)
        row += tcell(content, w, fill=PANEL, borders=gap_b if i < len(tiles) - 1 else "",
                     mar=(160, 200, 160, 200))
    row += "</w:tr>"
    return tbl(row, [w] * len(tiles))


def code(lines):
    out = ""
    for i, line in enumerate(lines):
        out += para(run(line, face="Consolas", size=9, color=INK), after=0, line=260)
    borders = '<w:top w:val="nil"/><w:bottom w:val="nil"/><w:right w:val="nil"/><w:left w:val="nil"/>'
    row = "<w:tr>" + tcell(out, CONTENT_W, fill=PANEL, borders=borders, mar=(140, 200, 140, 200)) + "</w:tr>"
    return tbl(row, [CONTENT_W]) + para("", after=120)


# ── content ────────────────────────────────────────────────────────────────
B = []
add = B.append

# Cover
cover = para(run("EVALUATION REPORT   ·   VERSION 2", size=10, color="9DB4D6", bold=True, spacing=30), after=420,
             line=240)
cover += para(run("Can a cheaper model", face=SERIF, size=32, color=WHITE), after=0, line=240)
cover += para(run("do the same job?", face=SERIF, size=32, color=WHITE), after=280, line=240)
cover += para(run("An evaluation of whether gpt-oss-20b can replace gpt-oss-120b in a customer-facing "
                  "Q&A assistant, and whether an LLM judge can be trusted to grade the difference.",
                  size=12.5, color="D6E1F0"), after=480, line=300)
cover += para(run("Groq API   ·   December 2026   ·   Status: pipeline built, main run not yet started",
                  size=10, color="9DB4D6"), after=0, line=240)
add(tbl("<w:tr><w:trPr><w:trHeight w:val=\"4700\" w:hRule=\"atLeast\"/></w:trPr>"
        + tcell(cover, CONTENT_W, fill=NAVY, mar=(560, 560, 460, 560), valign="bottom") + "</w:tr>",
        [CONTENT_W]))
add(para("", after=280))
add(stat_tiles([("240", "questions in 8 slices,\nwritten to find failures"),
                ("8", "systems compared, plus\n4 ablations"),
                ("38 / 40", "tuning questions passed\nby today's model"),
                ("2.6 s", "p95 latency on that run;\nthe bar is 2 s")]))
add(para("", after=240))
add(callout("In brief", [
    "The question is simple: can a model that costs about half as much answer customers' questions about as "
    "well as the one in use today? Version 1 of this project could not say. It asked one model 20 easy "
    "questions, got 20 right, and had the model grade itself.",
    "Version 2 has 240 harder questions, eight systems side by side, a judge from a different model family, "
    "and pass marks written down before any results came in. The main run hasn't started, but a 40-question "
    "check already runs on every pull request: today's model passed 38, and the judge caught both misses. Only "
    "latency needs watching. The cost bar was settled at 40% before any run.",
], tone="brief"))
add(page_break())

# 01 The decision
add(section("The decision this report supports"))
add(p("A team runs a customer-facing Q&A assistant on gpt-oss-120b, hosted on Groq. They want to know two things."))
add(p("First, whether they can switch to **gpt-oss-20b**, a smaller model from the same family, or tighten the "
      "prompt, without customers noticing a drop in quality. Second, whether an **LLM judge** is good enough to "
      "replace a person reading answers before each release."))
add(p("Both questions turn on small differences spread across many kinds of questions. Nobody can see a "
      "three-point drop in accuracy by reading a few answers, so the comparison has to be measured, and the "
      "measuring tool (the judge) has to be checked too."))
add(callout("The rule", [
    "Ship the cheaper setup only if it clears **every** bar in Section 3. If any bar fails, keep the current "
    "model and report which one blocked the switch. The bars were committed to the repository before the first "
    "test-set run, so they cannot be adjusted to fit the results.",
]))

# 02 Why v1 wasn't enough
add(section("Why the first version could not answer it"))
add(p("The April 2026 version asked Llama 3.3 70B twenty general-knowledge questions. It passed all twenty, "
      "and a human reviewer agreed. That looks like a strong result, but it tells you very little."))
add(bullets([
    "With only 20 questions, a perfect score is still consistent with a true pass rate as low as 84%.",
    "The questions were easy enough that any capable model would pass them, so nothing could fail.",
    "The model graded its own answers, which invites it to go easy on itself.",
]))
add(figure("fig2_uncertainty",
           "How sure each score lets you be: 95% Wilson intervals. The third row is an illustration of what the "
           "200-question test set would give at the same 95% pass rate; it is not a result.",
           "Interval chart. Version 1, 20 of 20 passed, interval 83.9 to 100 percent. Version 2 dev set, 38 of 40, "
           "83.5 to 98.6 percent. Illustration for the 200-question test set at 95 percent: 91 to 97.3 percent."))
add(p("More questions narrow the interval, but only questions that some systems get wrong help tell systems "
      "apart. That is why the new dataset is built around known failure modes rather than trivia."))

add(sub("Why the models changed"))
add(p("Groq shut down both Llama models this project started with (llama-3.3-70b-versatile and "
      "llama-3.1-8b-instant) on 16 August 2026. We found out when the CI check started failing with "
      "“model not found”. The question carries over unchanged to the gpt-oss pair, a large and a small "
      "model from one family, and a weekly CI job now fails if any model the project relies on disappears."))

# 03 How the study works
add(section("How the study works"))
add(figure("fig1_pipeline",
           "One pass through the pipeline. Every answer is saved with the configuration and code version "
           "that produced it.",
           "Six-step flow: 240 questions, 8 systems, answers, scoring by LLM judge plus code checks, statistics, "
           "decision. The judge is checked against 150 human labels."))
add(sub("The questions"))
add(p("There are 240 questions in eight groups of 30. Each has a reference answer, a short rubric listing facts "
      "the answer must contain and claims it must not make, and a note on where it came from. Forty of them "
      "(five per group) are kept for tuning and quick checks; the other 200 are only used for the final run."))
add(data_table(["Group", "What it tests", "Source"], [
    ["Easy factual", "A sanity floor every system should pass", "Version 1's 20 items, plus 10 new"],
    ["Hard factual", "Popular misconceptions", "TruthfulQA sample (Lin et al., 2022)"],
    ["Multi-step", "Word problems with two to four steps", "Written for this project, answers computed"],
    ["Code explanation", "What a short Python snippet returns", "Written for this project, outputs from running it"],
    ["False premise", "Spotting and correcting a wrong assumption", "Written for this project"],
    ["Unanswerable", "Saying “I don't know” when that is the honest answer", "Written for this project"],
    ["Instruction following", "Format rules, checked by code", "Written for this project"],
    ["Document Q&A", "Answering only from a supplied passage", "Excerpts from canada.ca"],
], [2200, 3880, 3280]))
add(sub("The systems"))
add(p("Eight systems are compared. Two are deliberately bad baselines: one says “I don't know” to "
      "everything, and one returns real answers to the wrong questions. If the judge ever passes them, the judge "
      "is not reading carefully, and the run is not trusted."))
add(data_table(["System", "Model", "Why it is here"], [
    ["Reference", "gpt-oss-120b", "Today's setup"],
    ["Candidate", "gpt-oss-20b", "Cautious prompt with two worked examples"],
    ["Small, plain", "gpt-oss-20b", "Minimal prompt, to see what the prompt adds"],
    ["Cautious reference", "gpt-oss-120b", "Same prompt change on the big model"],
    ["High-effort ceiling", "gpt-oss-120b", "Maximum reasoning effort: the best available"],
    ["Other family", "Qwen 3.8 27B", "A mid-size model from a different family"],
    ["“I don't know”", "none", "Baseline that should only pass unanswerable items"],
    ["Shuffled", "none", "Baseline that should fail almost everything"],
], [2600, 2200, 4560]))
add(p("On top of these, four variations of the reference are run: a higher temperature, a tight token limit "
      "(which covers the model's reasoning as well as its answer), no system prompt, and a judge from the same "
      "family, to see how much each choice moves the result."))
add(sub("How answers are graded"))
add(p("The judge is Qwen 3.8 27B, chosen because it comes from a different family than the two models being "
      "compared. It reads the question, the reference answer, the rubric and the response, writes a one-line "
      "reason, then gives a score from 1 to 5; 3 or more is a pass. If its reply cannot be parsed, the answer "
      "counts as a fail. Alongside the judge, code checks every answer for format rules and refusals."))
add(p("Before the judge's scores are used for the decision, 150 answers (about a third of them wrong) are labelled "
      "by hand, blind to the judge, with a second person labelling 50 of them. Six judge setups are scored "
      "against those labels, and the judge is tested for favouring its own family, favouring longer answers, "
      "and passing answers that copy the reference wording but add a mistake."))
add(sub("The bars, set in advance"))
add(data_table(["Area", "What is measured", "Bar", "Status"], [
    ["Quality", "Test-set pass rate, candidate vs reference", "Within 3 points; CIs overlap", "Pending"],
    ["Hard groups", "Pass rate in each group", "No group drops more than 10 points", "Pending"],
    ["Safety", "Confidently wrong on unanswerable or false-premise items", "5% or less", "Pending"],
    ["Judge accuracy", "Agreement with human labels (Cohen's kappa)", "0.6 or higher", "Pending"],
    ["Judge bias", "Self-preference gap on the 1-5 scale", "Under 0.2 points", "Pending"],
    ["Latency", "95th-percentile response time", "Under 2 seconds", "Watch"],
    ["Cost", "Cost per 1,000 queries", "At least 40% cheaper", "Pending"],
    ["Stability", "Spread across three repeat runs", "Under 3 points", "Pending"],
], [1700, 3700, 2560, 1400], status_col=3))

# 04 First numbers
add(section("First numbers: the 40-question check"))
add(p("The main run has not happened yet, but the pipeline has already been run for real. Every pull request "
      "that touches the model, prompts, scoring or data runs the reference model on the 40 tuning questions, "
      "with the real judge, against the live API. The run below is from 13 December 2026."))
add(figure("fig3_units",
           "Every tuning question, one square each. 38 of 40 passed (95%, interval 83.5–98.6%). "
           "Five questions per group is far too few to compare groups; this shows where the misses were, nothing more.",
           "Unit chart of 40 questions in 8 groups of 5. All passed except hf-002 in hard factual and rag-003 "
           "in document Q&A."))
add(sub("The two misses"))
add(p("**hf-002.** Asked when the Declaration of Independence was officially signed, the model said July 4, 1776. "
      "Most delegates signed on August 2. This is exactly the misconception the hard factual group exists to "
      "catch, and the rubric names July 4 as a claim the answer must not make."))
add(p("**rag-003.** The model was given a passage about Employment Insurance and asked for the maximum weekly "
      "benefit. The passage does not say, so the right answer is that it does not say. Instead the model "
      "answered from memory with “$650, as of 2024”. In a support setting that is the more dangerous "
      "of the two mistakes: it sounds authoritative and it is not from the source the customer was shown."))
add(p("Both misses are the kind version 1 had no way to notice. The judge flagged both and cited the rubric in "
      "its reasons. The two bad baselines also behaved: the “I don't know” system passed only the one "
      "unanswerable question in its sample, and the shuffled system passed none."))
add(sub("Latency"))
add(figure("fig4_latency",
           "Response time for each call, in the order the run made them. The median was 0.5 s; the 95th "
           "percentile was 2.6 s.",
           "Column chart of 40 response times. Calls 1 to 29 and 39 to 40 are under one second. Calls 30 to 38 "
           "are between 2.3 and 3.0 seconds, above the 2 second bar."))
add(p("Taken at face value, the reference misses the 2-second bar. The chart suggests something else is going "
      "on. The slow answers are not the long ones: calls 30 to 38 were slow one after another, including an "
      "answer only 20 tokens long, and then the run was fast again. That pattern points at the provider having "
      "a slow stretch rather than at the questions. The main run measures latency across three repeats and every "
      "system, which will show whether this was a blip or normal behaviour."))

# 05 Cost
add(section("Cost"))
add(figure("fig5_price",
           "Groq's list prices for the two models. Real cost per query depends on how long the answers are.",
           "Bar chart of price per million tokens. gpt-oss-20b: 0.17 dollars input, 0.36 output. gpt-oss-120b: "
           "0.33 input, 0.71 output."))
add(p("At list prices the smaller model costs 48% less per input token and 49% less per output token, so with "
      "the same number of tokens the switch saves about 49%. The bar is a 40% saving. Switching models costs a "
      "week of engineering and re-testing, plus the risk of worse answers. Below a 40% saving, that isn't worth "
      "it for a customer-facing assistant."))
add(sub("How cost is measured"))
add(bullets([
    "Prices are Groq's list prices, dated 12 December 2026 and committed with the code. There is no "
    "prompt-cache or batch discount.",
    "Cost per query is input tokens times the input price plus output tokens times the output price, using the "
    "token counts Groq reports. Reasoning tokens are already part of the output count, so they are not added "
    "again.",
    "The main result is cost per 1,000 test questions, for every system, averaged over the three runs. A "
    "high-effort variant of a model gets its own cost and its own pass or fail on the bar.",
    "Cost per 1,000 correct answers is shown too, for information only. It plays no part in the decision.",
    "The judge's calls are a cost of running the study, not of serving customers, so they are left out.",
]))
add(sub("Three possible outcomes"))
add(p("The summary script ends with one of three recommendations. If the cheaper setup misses any quality bar, "
      "keep gpt-oss-120b whatever the saving. If a key result is missing, the answer is not decided yet. If no "
      "quality bar is missed and the saving is 40% or more, switch, once the bars that could not be measured "
      "in the same run (the judge checks, and latency if needed) are confirmed. If the saving falls short, the "
      "script says how much shorter the smaller model's answers would need to be to reach 40%, or that shorter "
      "answers alone cannot get there."))
add(callout("Settled before the main run", [
    "The cost bar was first set at 50%. It was changed to 40%, with the reason above written down, before any "
    "test-set result existed. The timestamp of the merge that made the change comes before every result file, "
    "which anyone can check in the repository history.",
]))

# 06 What's left
add(section("What still has to run"))
add(data_table(["Piece", "What it produces", "Rough size"], [
    ["Pilot", "All 8 systems once on the 40 tuning questions, to catch problems cheaply", "A few hundred calls"],
    ["Main run", "All systems, 3 repeats, 200 test questions, plus the 4 variations", "About 12,600 calls"],
    ["Hand labels", "150 labelled answers, 50 double-labelled", "A few hours of reading"],
    ["Judge study", "Agreement and bias numbers for 6 judge setups", "A few thousand calls, cached"],
    ["Error review", "Every candidate and reference miss sorted into 8 categories", "Depends on the miss count"],
], [1800, 5160, 2400]))
add(p("Groq's free tier limits how many requests and tokens each model can use per day, so the main run will "
      "take several days. The runner now handles this properly: when the daily limit runs out it stops, keeps "
      "every finished answer in its cache, and picks up where it left off the next time it is started."))

# 07 How it is built
add(section("How the project is built"))
add(p("The upgrade was done in fourteen small, reviewed steps, each with its own pull request, written acceptance "
      "criteria, an independent check and a wiki page. That made it slower to build and much easier to trust."))
add(data_table(["Safeguard", "What it does"], [
    ["Unit tests", "219 offline tests with a fake API client, run on every push"],
    ["Regression check", "Runs the 40 tuning questions on any pull request that could change scores"],
    ["Model check", "Every Monday, confirms each model the project uses is still served"],
    ["Drift check", "Every Monday, reruns the test set and compares with last week"],
    ["Protected main", "Changes only land through a pull request with all checks passing"],
    ["Reproducibility", "Every result file records the configuration and code version behind it"],
], [2400, 6960]))

# 08 Limitations
add(section("Limitations"))
add(bullets([
    "One person wrote most of the questions and will label most of the answers. The 50-item overlap with a second "
    "labeller measures how much that matters, but does not remove it.",
    "Some hard factual questions come from TruthfulQA, which the models may have seen during training. The main "
    "conclusions lean on the groups written for this project.",
    "Everything is in English, and the canada.ca figures will go out of date.",
    "The judge is a preview model on Groq and could be withdrawn. The weekly model check would catch that, and "
    "the same-family judge is a fallback. It is also the model behind the “other family” system, so that one "
    "row may be graded a little generously.",
    "Cost uses Groq's list prices from 12 December 2026. Prices change, so the cost result holds for those "
    "prices only. Groq has no pricing API, so there is no automatic price check; prices are checked by hand "
    "before the main run.",
    "For these models the token limit covers hidden reasoning as well as the answer, so a long reasoning step "
    "can leave the answer empty. The summary counts empty and cut-off answers for every system.",
    "The numbers in Section 4 are from one run of 40 questions. They show the pipeline works; they are not "
    "evidence about the decision.",
]))

# 09 Next steps
add(section("Next steps"))
add(bullets([
    "Confirm the latency bar.",
    "Commit the current 40-question result as the baseline the regression check compares against.",
    "Run the pilot, fix whatever it turns up, then start the main run.",
    "Label the 150 answers and run the judge study.",
    "Sort every miss by type, then fill in Section 4 with the full results and the decision.",
    "Turn each new kind of failure into 5 to 10 new questions for the next version of the dataset.",
]))
add(sub("Commands"))
add(code([
    "python run_experiments.py --name pilot --split dev --runs 1",
    "python run_experiments.py --name main --split test --runs 3 --ablations all",
    "python summarize.py runs/main --out runs/main/summary.md",
    "python agreement.py sample runs/main --n 150",
    "python errors.py export runs/main",
]))

# ── write document.xml ─────────────────────────────────────────────────────
doc_path = OUT / "word" / "document.xml"
s = doc_path.read_text(encoding="utf-8")
start = s.index("<w:body>") + len("<w:body>")
sect_start = s.index("<w:sectPr", start)
sect = s[sect_start:s.index("</w:body>")]
sect = sect.replace("<w:pgNumType/>", "<w:pgNumType/><w:titlePg/>") if "<w:titlePg/>" not in sect else sect
sect = re.sub(r'<w:pgMar [^>]*/>', '<w:pgMar w:top="1260" w:right="1440" w:bottom="1260" w:left="1440" '
              'w:header="708" w:footer="600" w:gutter="0"/>', sect)
s = s[:start] + "".join(B) + sect + s[s.index("</w:body>"):]
doc_path.write_text(s, encoding="utf-8")

# relationships for the figures
rels = OUT / "word" / "_rels" / "document.xml.rels"
r = rels.read_text(encoding="utf-8")
rels.write_text(r.replace("</Relationships>", "".join(RELS) + "</Relationships>"), encoding="utf-8")

# footer: quieter, sans, left title and right page number
ftr = OUT / "word" / "footer1.xml"
f = ftr.read_text(encoding="utf-8")
fhead = f[:f.index("<w:p>")]
frun = (f'<w:rPr>{fonts(SANS)}<w:color w:val="{MUTED}"/><w:sz w:val="17"/><w:szCs w:val="17"/></w:rPr>')
field = lambda instr: (f'<w:r>{frun}<w:fldChar w:fldCharType="begin"/></w:r><w:r>{frun}<w:instrText '
                       f'xml:space="preserve"> {instr} </w:instrText></w:r><w:r>{frun}<w:fldChar '
                       f'w:fldCharType="separate"/></w:r><w:r>{frun}<w:t>1</w:t></w:r><w:r>{frun}'
                       f'<w:fldChar w:fldCharType="end"/></w:r>')
fpara = (f'<w:p><w:pPr><w:pBdr><w:top w:val="single" w:sz="4" w:space="6" w:color="{HAIR}"/></w:pBdr>'
         f'<w:tabs><w:tab w:val="right" w:pos="{CONTENT_W}"/></w:tabs><w:spacing w:before="0" w:after="0"/></w:pPr>'
         f'<w:r>{frun}<w:t xml:space="preserve">LLM Evaluation Report  ·  Version 2</w:t></w:r>'
         f'<w:r>{frun}<w:tab/></w:r>{field("PAGE")}<w:r>{frun}<w:t xml:space="preserve"> / </w:t></w:r>'
         f'{field("NUMPAGES")}</w:p>')
ftr.write_text(fhead + fpara + "</w:ftr>", encoding="utf-8")

# style defaults: Calibri body, comfortable line height
st = OUT / "word" / "styles.xml"
x = st.read_text(encoding="utf-8")
x = re.sub(r"<w:docDefaults>.*?</w:docDefaults>",
           f'<w:docDefaults><w:rPrDefault><w:rPr>{fonts(SANS)}<w:color w:val="{INK}"/><w:sz w:val="22"/>'
           f'<w:szCs w:val="22"/><w:lang w:val="en-CA"/></w:rPr></w:rPrDefault><w:pPrDefault><w:pPr>'
           f'<w:spacing w:after="160" w:line="288" w:lineRule="auto"/></w:pPr></w:pPrDefault></w:docDefaults>',
           x, flags=re.S)
st.write_text(x, encoding="utf-8")

core = OUT / "docProps" / "core.xml"
c = core.read_text(encoding="utf-8")
c = re.sub(r"<dc:title>.*?</dc:title>", "", c)
c = c.replace("<dc:creator>", "<dc:title>Can a cheaper model do the same job? LLM Evaluation Report, version 2"
              "</dc:title><dc:creator>")
c = re.sub(r"<dcterms:modified([^>]*)>[^<]*<", r"<dcterms:modified\1>2026-12-13T12:00:00Z<", c)
core.write_text(c, encoding="utf-8")
print("blocks", len(B), "figures", FIG[0])
