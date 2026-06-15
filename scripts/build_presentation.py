#!/usr/bin/env python3
"""Rebuild the fraud-detection deck as a fully EDITABLE .pptx (dark theme).
Honest framing: data is purpose-built / agent-based simulation (lawful stand-in
for confidential real bank data) — never claimed to be a real bank's data."""
from pptx import Presentation
from pptx.util import Inches, Pt, Emu
from pptx.dml.color import RGBColor
from pptx.enum.shapes import MSO_SHAPE
from pptx.enum.text import MSO_ANCHOR, PP_ALIGN
from pptx.oxml.ns import qn

# ----------------------------------------------------------------- palette
BG      = RGBColor(0x0A, 0x14, 0x1B)
BG2     = RGBColor(0x10, 0x22, 0x2C)
PANEL   = RGBColor(0x13, 0x21, 0x2A)
PANEL_GREEN = RGBColor(0x0E, 0x24, 0x20)
LINE    = RGBColor(0x27, 0x39, 0x43)
CHIP    = RGBColor(0x18, 0x27, 0x30)
CHIPLN  = RGBColor(0x31, 0x44, 0x4E)
WHITE   = RGBColor(0xF2, 0xF6, 0xF7)
GRAY    = RGBColor(0xA6, 0xB6, 0xBE)
DIM     = RGBColor(0x6E, 0x82, 0x8C)
GREEN   = RGBColor(0x35, 0xD9, 0xA2)
RED     = RGBColor(0xF2, 0x61, 0x5F)
BLUE    = RGBColor(0x5B, 0xB0, 0xE6)

HEAD = "Segoe UI"          # widely available on Windows PowerPoint
BODY = "Segoe UI"
MONO = "Consolas"

W, H = Inches(13.333), Inches(7.5)
LM = Inches(0.72)                     # left margin
CW = Inches(13.333 - 0.72 * 2)        # content width

prs = Presentation()
prs.slide_width = W
prs.slide_height = H
BLANK = prs.slide_layouts[6]


# ----------------------------------------------------------------- helpers
def _noline(shape):
    shape.line.fill.background()


def _solid(shape, color):
    shape.fill.solid()
    shape.fill.fore_color.rgb = color


def bg(slide):
    r = slide.shapes.add_shape(MSO_SHAPE.RECTANGLE, 0, 0, W, H)
    try:
        r.fill.gradient()
        stops = r.fill.gradient_stops
        stops[0].position = 0.0
        stops[0].color.rgb = BG2
        stops[1].position = 1.0
        stops[1].color.rgb = BG
        try:
            r.fill.gradient_angle = 60.0
        except Exception:
            pass
    except Exception:
        _solid(r, BG)
    _noline(r)
    r.shadow.inherit = False
    # send to back
    sp = r._element
    sp.getparent().remove(sp)
    slide.shapes._spTree.insert(2, sp)
    return r


def panel(slide, x, y, w, h, fill=PANEL, line=LINE, radius=0.045):
    p = slide.shapes.add_shape(MSO_SHAPE.ROUNDED_RECTANGLE, x, y, w, h)
    _solid(p, fill)
    p.line.color.rgb = line
    p.line.width = Pt(0.75)
    p.shadow.inherit = False
    try:
        p.adjustments[0] = radius
    except Exception:
        pass
    return p


def _set_run(r, text, size, color, bold=False, font=BODY, italic=False, spacing=None):
    r.text = text
    f = r.font
    f.size = Pt(size)
    f.bold = bold
    f.italic = italic
    f.name = font
    f.color.rgb = color
    if spacing is not None:
        rPr = r._r.get_or_add_rPr()
        rPr.set('spc', str(int(spacing * 100)))


def textbox(slide, x, y, w, h, anchor=MSO_ANCHOR.TOP):
    tb = slide.shapes.add_textbox(x, y, w, h)
    tf = tb.text_frame
    tf.word_wrap = True
    tf.vertical_anchor = anchor
    tf.margin_left = 0
    tf.margin_right = 0
    tf.margin_top = 0
    tf.margin_bottom = 0
    return tb, tf


def para(tf, runs, size=12, color=GRAY, bold=False, font=BODY, align=PP_ALIGN.LEFT,
         space_before=0, space_after=6, line=1.15, first=False):
    """runs: str  OR  list of (text,color,bold[,font]) tuples for mixed colours."""
    p = tf.paragraphs[0] if first and not tf.paragraphs[0].runs else tf.add_paragraph()
    p.alignment = align
    p.space_before = Pt(space_before)
    p.space_after = Pt(space_after)
    try:
        p.line_spacing = line
    except Exception:
        pass
    if isinstance(runs, str):
        runs = [(runs, color, bold, font)]
    for tup in runs:
        text, c = tup[0], tup[1]
        b = tup[2] if len(tup) > 2 else bold
        fnt = tup[3] if len(tup) > 3 else font
        _set_run(p.add_run(), text, size, c, b, fnt)
    return p


def eyebrow(slide, text):
    tb, tf = textbox(slide, LM, Inches(0.46), CW, Inches(0.35))
    para(tf, [("—  " + text, GREEN, True, MONO)], size=11.5, space_after=0, first=True)
    # letter spacing
    for r in tf.paragraphs[0].runs:
        r._r.get_or_add_rPr().set('spc', "180")


def title(slide, text, size=33, two_line_h=1.0):
    tb, tf = textbox(slide, LM, Inches(0.86), CW, Inches(two_line_h))
    para(tf, [(text, WHITE, True, HEAD)], size=size, line=1.02, space_after=0, first=True)


def footer(slide, left, right, page_green=True):
    tb, tf = textbox(slide, LM, Inches(7.04), Inches(8), Inches(0.3))
    para(tf, [(left, DIM, False, MONO)], size=9, space_after=0, first=True)
    tb2, tf2 = textbox(slide, Inches(13.333 - 0.72 - 4), Inches(7.04), Inches(4), Inches(0.3))
    para(tf2, [(right, GREEN if page_green else DIM, False, MONO)], size=9,
         align=PP_ALIGN.RIGHT, space_after=0, first=True)


def stat(slide, x, y, num, label, numcolor=WHITE, numsize=26, w=2.0):
    tb, tf = textbox(slide, x, y, Inches(w), Inches(0.9))
    para(tf, [(num, numcolor, True, HEAD)], size=numsize, space_after=2, line=1.0, first=True)
    para(tf, [(label, DIM, False, MONO)], size=8.5, line=1.0, space_after=0)


def chips(slide, x, y, w, items, per_row=3, ch=Inches(0.32), gap=Inches(0.12),
          cw=None):
    cw = cw or Inches((w.inches - (per_row - 1) * gap.inches) / per_row)
    cx, cy = x, y
    col = 0
    for it in items:
        c = panel(slide, cx, cy, cw, ch, fill=CHIP, line=CHIPLN, radius=0.5)
        tf = c.text_frame
        tf.word_wrap = False
        tf.vertical_anchor = MSO_ANCHOR.MIDDLE
        tf.margin_top = 0
        tf.margin_bottom = 0
        para(tf, [(it, GRAY, False, MONO)], size=9, align=PP_ALIGN.CENTER,
             space_after=0, first=True)
        col += 1
        if col >= per_row:
            col = 0
            cx = x
            cy = cy + ch + gap
        else:
            cx = cx + cw + gap
    return cy + ch


def newslide():
    s = prs.slides.add_slide(BLANK)
    bg(s)
    return s


# =================================================================== SLIDE 1
s = newslide()
eyebrow(s, "BTEC LEVEL 6 · INDEPENDENT PROJECT")
tb, tf = textbox(s, LM, Inches(1.5), CW, Inches(1.9))
para(tf, [("Fraud Detection in Uzbekistan's", WHITE, True, HEAD)], size=52, line=1.0,
     space_after=0, first=True)
para(tf, [("Banking System", WHITE, True, HEAD)], size=52, line=1.0, space_after=0)
tb, tf = textbox(s, LM, Inches(3.5), Inches(10.5), Inches(1.0))
para(tf, [("Detecting suspicious card transactions with machine learning — on a "
           "purpose-built, high-fidelity ", GRAY),
          ("Uzcard / Humo", GREEN),
          (" dataset, built because real Uzbek banking data is confidential by law.",
           GRAY)], size=14, line=1.25, first=True)
y = Inches(4.85)
stat(s, LM, y, "22M", "labelled transactions", WHITE)
stat(s, Inches(3.0), y, "10", "fraud scenarios", WHITE)
stat(s, Inches(5.0), y, "0.886", "honest PR-AUC", GREEN)
stat(s, Inches(7.2), y, "32", "models compared", WHITE)
footer(s, "Akhmedov Khasanboy  ·  Supervisor: Jurabek Pirnazarov", "June 2026")

# =================================================================== SLIDE 2
s = newslide()
eyebrow(s, "01 / BACKGROUND & PROBLEM")
title(s, "Real fraud data is locked away — so detection research stalls", size=30)
tb, tf = textbox(s, LM, Inches(2.05), Inches(6.5), Inches(4.3))
para(tf, [("•  Uzbekistan's card payments run almost entirely on two national networks — ",
           GRAY), ("Uzcard (BIN 8600)", GREEN), (" and ", GRAY), ("Humo (BIN 9860)", GREEN),
          (" — amid rapid digital-payment growth.", GRAY)], size=13, line=1.25,
     space_after=14, first=True)
para(tf, [("•  Card fraud is large and rising worldwide — ", GRAY),
          ("~$33.8bn", RED), (" in 2023 losses, projected above ", GRAY),
          ("$43bn", RED), (" by 2026.", GRAY)], size=13, line=1.25, space_after=14)
para(tf, [("•  Banks lean on rigid ", GRAY), ("rule-based", RED),
          (" systems — many false positives, blind to novel patterns.", GRAY)],
     size=13, line=1.25, space_after=0)
p = panel(s, Inches(7.6), Inches(1.95), Inches(5.0), Inches(4.4), radius=0.04)
tb, tf = textbox(s, Inches(7.95), Inches(2.25), Inches(4.35), Inches(3.9))
para(tf, [("THE GAP", DIM, True, MONO)], size=10, space_after=12, first=True)
para(tf, [("No public, labelled Uzbek fraud dataset", WHITE, True, HEAD)], size=18,
     line=1.05, space_after=10)
para(tf, [("Privacy and banking secrecy mean local ML research has nothing to "
           "train or benchmark on.", GRAY)], size=12.5, line=1.25, space_after=22)
para(tf, [("~3.5%", RED, True, HEAD)], size=30, space_after=2)
para(tf, [("fraud rate — severe class imbalance makes accuracy meaningless", GRAY)],
     size=11.5, line=1.2, space_after=0)
footer(s, "Fraud Detection · Uzbekistan", "02 / 10")

# =================================================================== SLIDE 3
s = newslide()
eyebrow(s, "02 / AIM & OBJECTIVES")
title(s, "Build a realistic benchmark — then detect fraud honestly", size=30)
p = panel(s, LM, Inches(1.95), CW, Inches(1.25), fill=PANEL_GREEN, line=GREEN, radius=0.06)
tb, tf = textbox(s, Inches(1.0), Inches(2.12), Inches(11.3), Inches(1.0),
                 anchor=MSO_ANCHOR.MIDDLE)
para(tf, [("AIM   ", GREEN, True, MONO)], size=10.5, space_after=6, first=True)
para(tf, [("Design, build and ", GRAY), ("honestly evaluate", GREEN),
          (" a machine-learning model that detects suspicious transactions in an Uzbek "
           "banking context — on a purpose-built dataset that lawfully stands in for "
           "unavailable real data.", GRAY)], size=13, line=1.22, space_after=0)
objs = [
    ("01", "Build data", "A high-fidelity, agent-based dataset of ≥10 labelled "
     "Uzbek fraud scenarios, at national scale."),
    ("02", "Engineer", "Leakage-safe features; compare class-imbalance strategies."),
    ("03", "Compare", "Train multiple models; select the best with imbalance-aware "
     "metrics."),
    ("04", "Evaluate", "Per-scenario recall, leakage audit, FULL vs HARD, rule "
     "baselines."),
]
cw = Inches((CW.inches - 3 * 0.25) / 4)
for i, (n, head, body) in enumerate(objs):
    x = Emu(int(LM) + i * (int(cw) + int(Inches(0.25))))
    panel(s, x, Inches(3.5), cw, Inches(2.7), radius=0.05)
    tb, tf = textbox(s, Emu(int(x) + int(Inches(0.28))), Inches(3.78),
                     Emu(int(cw) - int(Inches(0.56))), Inches(2.2))
    para(tf, [(n, GREEN, True, HEAD)], size=26, space_after=6, first=True)
    para(tf, [(head, WHITE, True, HEAD)], size=14, space_after=8)
    para(tf, [(body, GRAY)], size=11.5, line=1.22, space_after=0)
footer(s, "Fraud Detection · Uzbekistan", "03 / 10")

# =================================================================== SLIDE 4
s = newslide()
eyebrow(s, "03 / LITERATURE REVIEW")
title(s, "What the field recommends — and where we diverge", size=30)
tiles = [
    ("Imbalance handling", "Cost-sensitive weighting, under/over-sampling, and SMOTE "
     "interpolation.", "Mayo 2025 · Chawla 2002 · Wu & Radewagen 2017"),
    ("Honest metrics", "Prefer PR-AUC over accuracy/ROC under imbalance; add F1, MCC, "
     "confusion matrices.", "Dornadula & Geetha 2019"),
    ("Model family", "Gradient-boosted trees beat linear models; per-card "
     "sliding-window behaviour.", "Dornadula & Geetha 2019"),
    ("Leakage discipline", "Resample only after the split / inside the fold; validate "
     "temporally.", "Wu & Radewagen 2017"),
    ("Rules fall short", "Rule-based systems are inflexible with high false-positive "
     "rates.", "Vangibhurathachhi 2025"),
    ("Purpose-built data", "The accepted, lawful approach when real data is restricted "
     "— rigour comes from auditing and controlling generator artefacts.",
     "This project's core methodological contribution"),
]
cw = Inches((CW.inches - 2 * 0.25) / 3)
ch = Inches(1.95)
for i, (head, body, cite) in enumerate(tiles):
    col, row = i % 3, i // 3
    x = Emu(int(LM) + col * (int(cw) + int(Inches(0.25))))
    yy = Emu(int(Inches(2.0)) + row * (int(ch) + int(Inches(0.22))))
    last = (i == 5)
    panel(s, x, yy, cw, ch, fill=PANEL_GREEN if last else PANEL,
          line=GREEN if last else LINE, radius=0.05)
    tb, tf = textbox(s, Emu(int(x) + int(Inches(0.26))), Emu(int(yy) + int(Inches(0.22))),
                     Emu(int(cw) - int(Inches(0.52))), Emu(int(ch) - int(Inches(0.4))))
    para(tf, [(head, WHITE, True, HEAD)], size=13.5, space_after=6, first=True)
    para(tf, [(body, GRAY)], size=10.8, line=1.18, space_after=8)
    para(tf, [(cite, GREEN if last else DIM, False, MONO)], size=8.2, line=1.1,
         space_after=0)
footer(s, "Fraud Detection · Uzbekistan", "04 / 10")

# =================================================================== SLIDE 5
s = newslide()
eyebrow(s, "04 / METHODOLOGY")
title(s, "A reproducible, leakage-audited experimental pipeline", size=30)
steps = [
    ("01", "Build", "Agent-based simulation"),
    ("02", "Store", "PostgreSQL · 22M rows"),
    ("03", "Features", "DuckDB, out-of-core"),
    ("04", "Split", "Temporal, no look-ahead"),
    ("05", "Train", "4 learners × 4 strategies"),
    ("06", "Evaluate", "PR-AUC · per-scenario"),
]
n = len(steps)
gap = Inches(0.16)
pw = Inches((CW.inches - (n - 1) * gap.inches) / n)
for i, (num, head, sub) in enumerate(steps):
    x = Emu(int(LM) + i * (int(pw) + int(gap)))
    last = (i == n - 1)
    panel(s, x, Inches(2.0), pw, Inches(1.2),
          fill=PANEL_GREEN if last else PANEL, line=GREEN if last else LINE, radius=0.07)
    tb, tf = textbox(s, Emu(int(x) + int(Inches(0.16))), Inches(2.16),
                     Emu(int(pw) - int(Inches(0.32))), Inches(0.95))
    para(tf, [(num, GREEN, True, MONO)], size=9, space_after=3, first=True)
    para(tf, [(head, WHITE, True, HEAD)], size=13, space_after=3)
    para(tf, [(sub, DIM, False, MONO)], size=7.8, line=1.05, space_after=0)
panels = [
    ("Two feature contracts", [
        [("FULL = 51", BLUE), (" features vs ", GRAY), ("HARD = 35", GREEN),
         (" — HARD excludes the ", GRAY), ("16 “giveaway”", RED),
         (" artefacts the simulation makes too perfectly. The honesty mechanism.", GRAY)]]),
    ("32 models", [
        [("LightGBM · XGBoost · CatBoost · Logistic Regression", WHITE)],
        [("× cost-sensitive / under / over / SMOTE   ×   FULL & HARD.", GRAY)]]),
    ("Leakage audit", [
        [("Strictly causal windows; encoders & resamplers fit on ", GRAY),
         ("train only", GREEN), ("; calibrate on validation; test touched once. ", GRAY),
         ("Seed = 42.", GREEN)]]),
]
cw = Inches((CW.inches - 2 * 0.25) / 3)
for i, (head, paras) in enumerate(panels):
    x = Emu(int(LM) + i * (int(cw) + int(Inches(0.25))))
    panel(s, x, Inches(3.55), cw, Inches(2.75), radius=0.05)
    tb, tf = textbox(s, Emu(int(x) + int(Inches(0.28))), Inches(3.82),
                     Emu(int(cw) - int(Inches(0.56))), Inches(2.3))
    para(tf, [(head, WHITE, True, HEAD)], size=14, space_after=10, first=True)
    for pr in paras:
        para(tf, pr, size=11.5, line=1.25, space_after=6)
footer(s, "Fraud Detection · Uzbekistan", "05 / 10")

# =================================================================== SLIDE 6
s = newslide()
eyebrow(s, "05 / PROJECT PLANNING")
title(s, "Data-first critical path, milestones M1–M7", size=30)
mil = [
    ("M1 Proposal", "Apr 2026"), ("M2 Dataset", "~1 May"), ("M3 Live store", "15 May+"),
    ("M4 Features & EDA", "early Jun"), ("M5 ML training", "10–11 Jun"),
    ("M6 Report", "Jun"), ("M7 Viva", "14 Jun 2026"),
]
n = len(mil)
# connecting line
ln = s.shapes.add_shape(MSO_SHAPE.RECTANGLE, LM, Inches(2.28), CW, Pt(1.6))
_solid(ln, LINE)
_noline(ln)
seg = CW.inches / n
for i, (name, date) in enumerate(mil):
    cx = LM.inches + seg * i + seg / 2
    dot = s.shapes.add_shape(MSO_SHAPE.OVAL, Inches(cx - 0.06), Inches(2.21),
                             Inches(0.12), Inches(0.12))
    _solid(dot, GREEN)
    _noline(dot)
    tb, tf = textbox(s, Inches(cx - seg / 2), Inches(2.45), Inches(seg), Inches(0.7))
    para(tf, [(name, WHITE, True, HEAD)], size=10, align=PP_ALIGN.CENTER,
         space_after=2, first=True)
    para(tf, [(date, DIM, False, MONO)], size=8, align=PP_ALIGN.CENTER, space_after=0)
p = panel(s, LM, Inches(3.5), Inches(6.3), Inches(2.8), radius=0.04)
tb, tf = textbox(s, Inches(1.0), Inches(3.78), Inches(5.7), Inches(2.3))
para(tf, [("Top risk — R2: label leakage", WHITE, True, HEAD)], size=15,
     space_after=10, first=True)
para(tf, [("Dataset artefacts could inflate metrics. ", GRAY),
          ("Mitigated", GREEN),
          (" by the HARD feature contract plus a formal leakage audit. "
           "Reproducibility risks (unseeded UUIDs, random-seed batch job) "
           "documented openly.", GRAY)], size=12.5, line=1.3, space_after=0)
p = panel(s, Inches(7.3), Inches(3.5), Inches(5.3), Inches(2.8), radius=0.04)
tb, tf = textbox(s, Inches(7.65), Inches(3.78), Inches(4.6), Inches(0.5))
para(tf, [("Tooling", WHITE, True, HEAD)], size=15, space_after=0, first=True)
chips(s, Inches(7.65), Inches(4.45), Inches(4.6),
      ["Python", "FastAPI", "React", "PostgreSQL", "DuckDB", "LightGBM"],
      per_row=3)
footer(s, "Fraud Detection · Uzbekistan", "06 / 10")

# =================================================================== SLIDE 7
s = newslide()
eyebrow(s, "06 / DATA COLLECTION")
title(s, "A purpose-built, agent-based Uzbek dataset — lawful & reproducible", size=27)
tb, tf = textbox(s, LM, Inches(1.55), CW, Inches(0.4))
para(tf, [("Built because Uzbek banking data is confidential by law and no public "
           "dataset exists.", GREEN, False, MONO)], size=10.5, space_after=0, first=True)
sts = [("22.04M", "cleaned transactions"), ("775,856", "fraud · 3.52%"),
       ("10", "fraud scenarios"), ("13", "regions modelled"),
       ("29,140", "rows cleaned out")]
n = len(sts)
gap = Inches(0.18)
pw = Inches((CW.inches - (n - 1) * gap.inches) / n)
for i, (num, lab) in enumerate(sts):
    x = Emu(int(LM) + i * (int(pw) + int(gap)))
    panel(s, x, Inches(2.05), pw, Inches(1.05), radius=0.06)
    tb, tf = textbox(s, Emu(int(x) + int(Inches(0.18))), Inches(2.2),
                     Emu(int(pw) - int(Inches(0.36))), Inches(0.8),
                     anchor=MSO_ANCHOR.MIDDLE)
    para(tf, [(num, GREEN if i in (0, 1) else WHITE, True, HEAD)], size=18,
         space_after=2, first=True)
    para(tf, [(lab, DIM, False, MONO)], size=8, line=1.0, space_after=0)
# left panel
panel(s, LM, Inches(3.45), Inches(6.0), Inches(2.85), radius=0.04)
tb, tf = textbox(s, Inches(1.0), Inches(3.72), Inches(5.4), Inches(2.4))
para(tf, [("Three data artefacts — one dataset of record", WHITE, True, HEAD)],
     size=14, space_after=12, first=True)
for lab, val, c in [("CSV reference run", "2.6M", GRAY), ("SQLite export", "5.19M", GRAY),
                    ("PostgreSQL (record)", "22.07M", GREEN)]:
    para(tf, [(lab + "   ", GRAY), (val, c, True, MONO)], size=12, space_after=6)
para(tf, [("After removing 29,088 out-of-window + duplicate rows  →  22,038,200 "
           "modelling rows.", DIM)], size=10, line=1.2, space_after=0)
# right panel
panel(s, Inches(7.0), Inches(3.45), Inches(5.6), Inches(2.85), radius=0.04)
tb, tf = textbox(s, Inches(7.35), Inches(3.72), Inches(4.95), Inches(1.3))
para(tf, [("Realistic structure", WHITE, True, HEAD)], size=14, space_after=8, first=True)
para(tf, [("Users (Uzcard/Humo) · merchants (MCC) · transactions (15 fields). "
           "Legitimate spending + 291 injected fraud incidents; 30M UZS income ceiling.",
           GRAY)], size=11, line=1.22, space_after=0)
chips(s, Inches(7.35), Inches(5.15), Inches(4.95),
      ["smurfing", "micro-loan cash-out", "pensioner trap", "account takeover",
       "salami", "Telegram scam", "rapid funnelling", "remote access",
       "holiday shell", "social eng."], per_row=3, ch=Inches(0.28), gap=Inches(0.1))
footer(s, "Fraud Detection · Uzbekistan", "07 / 10")

# =================================================================== SLIDE 8
s = newslide()
eyebrow(s, "07 / FINDINGS & ANALYSIS")
title(s, "Genuine detection ability — not just data artefacts", size=30)
# TL: PR-AUC bars
panel(s, LM, Inches(2.0), Inches(5.95), Inches(2.15), radius=0.04)
tb, tf = textbox(s, Inches(1.0), Inches(2.2), Inches(5.3), Inches(1.9))
para(tf, [("Test PR-AUC by model", WHITE, True, HEAD)], size=13, space_after=6, first=True)
for name, val, c in [("LightGBM-FULL", ".936", GREEN), ("LightGBM-HARD", ".886", GREEN),
                     ("XGBoost-HARD", ".873", GRAY), ("CatBoost-HARD", ".857", GRAY),
                     ("LogReg-HARD", ".626", DIM)]:
    para(tf, [(f"{name:<16}", GRAY, False, MONO), (val, c, True, MONO)], size=10.5,
         space_after=3)
# TR: confusion
panel(s, Inches(6.9), Inches(2.0), Inches(5.7), Inches(2.15), radius=0.04)
tb, tf = textbox(s, Inches(7.25), Inches(2.2), Inches(5.0), Inches(1.9))
para(tf, [("Honest model — confusion (HARD, test)", WHITE, True, HEAD)], size=13,
     space_after=8, first=True)
para(tf, [("TP 80,295", GREEN, True, MONO), ("      FN 47,946", RED, True, MONO)],
     size=12, space_after=4)
para(tf, [("FP 4,117", GRAY, True, MONO), ("       TN 3.57M", GRAY, True, MONO)],
     size=12, space_after=8)
para(tf, [("At 95% precision → +1,380 alerts/day, only ~68 false alarms.", DIM)],
     size=10, line=1.2, space_after=0)
# BL: per-scenario
panel(s, LM, Inches(4.3), Inches(5.95), Inches(2.0), radius=0.04)
tb, tf = textbox(s, Inches(1.0), Inches(4.5), Inches(5.3), Inches(1.7))
para(tf, [("Per-scenario recall (HARD)", WHITE, True, HEAD)], size=13, space_after=6,
     first=True)
for name, val, c in [("Account takeover", ".87", GREEN), ("Micro-loan cash-out", ".77", GREEN),
                     ("Smurfing", ".31", DIM), ("Telegram scam", ".22", RED)]:
    para(tf, [(f"{name:<20}", GRAY, False, MONO), (val, c, True, MONO)], size=10.5,
         space_after=3)
# BR: central finding
panel(s, Inches(6.9), Inches(4.3), Inches(5.7), Inches(2.0), fill=PANEL_GREEN,
      line=GREEN, radius=0.04)
tb, tf = textbox(s, Inches(7.25), Inches(4.5), Inches(5.0), Inches(1.7))
para(tf, [("The central honest finding", WHITE, True, HEAD)], size=13, space_after=6,
     first=True)
para(tf, [("Removing the ", GRAY), ("16 giveaway", RED),
          (" artefacts costs only ", GRAY), ("~0.05 PR-AUC", GREEN),
          (" (0.936 → 0.886).", GRAY)], size=11, line=1.22, space_after=5)
para(tf, [("Top drivers (HARD gain): distance 22% · amount 17% · MCC 14% · bank 13% "
           "· velocity 9% — spread across many signals, not one oracle.", GRAY)],
     size=10, line=1.2, space_after=0)
footer(s, "Fraud Detection · Uzbekistan", "08 / 10")

# =================================================================== SLIDE 9
s = newslide()
eyebrow(s, "08 / RECOMMENDATIONS")
title(s, "Toward deployment — and a harder benchmark", size=30)
recs = [
    ("01", "Report by attack type", "Never a single headline number. Treat the HARD "
     "result as the honest, upper-bound estimate."),
    ("02", "Improve the dataset", "Stochastic arrivals, legit device churn/failures, and "
     "remove deterministic giveaways — so no FULL/HARD split is needed."),
    ("03", "Strengthen modelling", "Cardholder clustering, hyperparameter search, "
     "walk-forward validation, repeated seeds for variance bands."),
    ("04", "Attack the frontier", "Low-and-slow fraud (smurfing, funnelling, Telegram) "
     "needs graph / network-of-accounts features."),
    ("05", "Validate on real data", "Test on real (even partial) bank data before any "
     "deployment claim is made."),
    (None, None, "The model is a credible decision-support tool — not an autonomous "
     "blocker."),
]
cw = Inches((CW.inches - 2 * 0.25) / 3)
ch = Inches(1.95)
for i, (n_, head, body) in enumerate(recs):
    col, row = i % 3, i // 3
    x = Emu(int(LM) + col * (int(cw) + int(Inches(0.25))))
    yy = Emu(int(Inches(2.05)) + row * (int(ch) + int(Inches(0.22))))
    summary = (n_ is None)
    panel(s, x, yy, cw, ch, fill=PANEL_GREEN if summary else PANEL,
          line=GREEN if summary else LINE, radius=0.05)
    tb, tf = textbox(s, Emu(int(x) + int(Inches(0.28))), Emu(int(yy) + int(Inches(0.24))),
                     Emu(int(cw) - int(Inches(0.56))), Emu(int(ch) - int(Inches(0.45))),
                     anchor=MSO_ANCHOR.MIDDLE if summary else MSO_ANCHOR.TOP)
    if not summary:
        para(tf, [(n_, GREEN, True, HEAD)], size=20, space_after=4, first=True)
        para(tf, [(head, WHITE, True, HEAD)], size=13, space_after=6)
        para(tf, [(body, GRAY)], size=10.8, line=1.2, space_after=0)
    else:
        para(tf, [(body, WHITE, True, HEAD)], size=14, line=1.25, space_after=0,
             first=True)
footer(s, "Fraud Detection · Uzbekistan", "09 / 10")

# =================================================================== SLIDE 10
s = newslide()
eyebrow(s, "09 / CONCLUSION & REFLECTION")
title(s, "An honest benchmark, openly bounded", size=30)
panel(s, LM, Inches(2.0), Inches(5.95), Inches(3.3), radius=0.04)
tb, tf = textbox(s, Inches(1.0), Inches(2.28), Inches(5.3), Inches(2.8))
para(tf, [("Delivered", WHITE, True, HEAD)], size=15, space_after=10, first=True)
para(tf, [("•  A scalable, Uzbekistan-specific dataset (~22M tx, 10 scenarios).", GRAY)],
     size=12, line=1.25, space_after=8)
para(tf, [("•  A full 32-model ML benchmark with an honest evaluation framework.", GRAY)],
     size=12, line=1.25, space_after=8)
para(tf, [("•  Headline: ", GRAY), ("0.886", GREEN, True),
          (" PR-AUC (HARD) proves genuine, artefact-independent detection; rule "
           "baselines empirically inadequate.", GRAY)], size=12, line=1.25, space_after=0)
panel(s, Inches(6.9), Inches(2.0), Inches(5.7), Inches(3.3), radius=0.04)
tb, tf = textbox(s, Inches(7.25), Inches(2.28), Inches(5.0), Inches(2.8))
para(tf, [("Reflection & limits", WHITE, True, HEAD)], size=15, space_after=10, first=True)
para(tf, [("•  Evaluated on purpose-built data — ", GRAY),
          ("real-data validation", BLUE),
          (" inside a bank's perimeter is the natural next step.", GRAY)], size=12,
     line=1.25, space_after=8)
para(tf, [("•  Metrics are point estimates without variance bands.", GRAY)], size=12,
     line=1.25, space_after=8)
para(tf, [("•  Strengths: the FULL/HARD honesty split and disciplined leakage audit. "
           "Next: real-data validation, clustering, tuning.", GRAY)], size=12,
     line=1.25, space_after=0)
p = panel(s, LM, Inches(5.55), CW, Inches(0.95), fill=PANEL_GREEN, line=GREEN, radius=0.1)
tb, tf = textbox(s, LM, Inches(5.55), CW, Inches(0.95), anchor=MSO_ANCHOR.MIDDLE)
para(tf, [("Contribution — ", GRAY), ("the first reproducible, Uzbekistan-specific "
          "ML fraud-detection benchmark.", BLUE, True)], size=14,
     align=PP_ALIGN.CENTER, space_after=0, first=True)
footer(s, "Akhmedov Khasanboy · BTEC Level 6", "10 / 10 · Thank you")

# ----------------------------------------------------------------- save
out = "/tmp/Presentation_editable.pptx"
prs.save(out)
print("saved", out, "slides:", len(prs.slides._sldIdLst))
