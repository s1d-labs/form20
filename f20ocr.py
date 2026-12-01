"""OCR of scanned Form 20 sheets (printed ENCORE tables, often rotated, signed). No LLM.

page image -> upright -> grid lines (horizontal rows, vertical columns) -> table lines erased -> Tesseract (digits) with word
boxes -> each number put in its grid cell -> rows checked with the Form 20 checksums (f20parse.split_row). Rows that fail are
re-read cell by cell with other preprocessing; rows that still fail are kept with flag "checksum".
"""
import re
import subprocess
import tempfile
from pathlib import Path

import cv2
import numpy as np
import pytesseract

from f20parse import split_row, PSNUM

DIGITS = "-c tessedit_char_whitelist=0123456789"


def render(pdf, page, dpi=300):
    with tempfile.TemporaryDirectory() as d:
        out = Path(d) / "p"
        subprocess.run(["pdftoppm", "-r", str(dpi), "-gray", "-f", str(page), "-l", str(page), "-png", pdf, str(out)],
                       check=True, capture_output=True, timeout=300)
        f = next(Path(d).glob("p*.png"))
        return cv2.imread(str(f), cv2.IMREAD_GRAYSCALE)


def n_pages(pdf):
    out = subprocess.run(["pdfinfo", pdf], capture_output=True, text=True, timeout=60).stdout
    m = re.search(r"Pages:\s+(\d+)", out)
    return int(m.group(1)) if m else 0


def binarize(g):
    return cv2.adaptiveThreshold(g, 255, cv2.ADAPTIVE_THRESH_MEAN_C, cv2.THRESH_BINARY_INV, 31, 15)


def line_masks(b):
    h, w = b.shape
    hk = cv2.getStructuringElement(cv2.MORPH_RECT, (max(40, w // 25), 1))
    vk = cv2.getStructuringElement(cv2.MORPH_RECT, (1, max(40, h // 40)))
    hor = cv2.morphologyEx(b, cv2.MORPH_OPEN, hk)
    ver = cv2.morphologyEx(b, cv2.MORPH_OPEN, vk)
    return hor, ver


def peaks(profile, min_frac, min_gap):
    """Positions where profile >= min_frac * max, merged when closer than min_gap."""
    thr = profile.max() * min_frac if profile.max() > 0 else 1
    idx = np.where(profile >= thr)[0]
    out = []
    for i in idx:
        if out and i - out[-1][-1] <= min_gap:
            out[-1].append(i)
        else:
            out.append([i])
    return [int(np.mean(g)) for g in out]


def upright(g):
    """Rotate by 0/90/180/270 so rows are horizontal and text reads left to right."""
    b = binarize(cv2.resize(g, None, fx=0.5, fy=0.5))
    hor, ver = line_masks(b)
    hl = len(peaks(hor.sum(1), 0.25, 3))
    vl = len(peaks(ver.sum(0), 0.25, 3))
    if vl > hl * 1.3:                          # rows run vertically: turn 90 degrees
        g = cv2.rotate(g, cv2.ROTATE_90_CLOCKWISE)
    try:
        osd = pytesseract.image_to_osd(cv2.resize(g, None, fx=0.5, fy=0.5), config="--psm 0 -c min_characters_to_try=10")
        rot = int(re.search(r"Rotate:\s+(\d+)", osd).group(1))
        conf = float(re.search(r"Orientation confidence:\s+([\d.]+)", osd).group(1))
    except Exception:                          # noqa: BLE001  OSD fails on sparse pages; keep as is
        rot, conf = 0, 0.0
    if rot == 180 and conf > 1.0:
        g = cv2.rotate(g, cv2.ROTATE_180)
    elif rot in (90, 270) and conf > 3.0:
        g = cv2.rotate(g, cv2.ROTATE_90_CLOCKWISE if rot == 90 else cv2.ROTATE_90_COUNTERCLOCKWISE)
    return g


def grid(g):
    b = binarize(g)
    hor, ver = line_masks(b)
    ys = peaks(hor.sum(1), 0.35, 4)
    xs = peaks(ver.sum(0), 0.25, 4)
    return b, hor, ver, ys, xs


def ocr_words(img, psm=6):
    d = pytesseract.image_to_data(img, config=f"--psm {psm} {DIGITS}", output_type=pytesseract.Output.DICT)
    out = []
    for i, t in enumerate(d["text"]):
        t = t.strip()
        if t and re.fullmatch(r"\d+", t):
            out.append({"t": t, "x": d["left"][i] + d["width"][i] / 2, "y": d["top"][i] + d["height"][i] / 2,
                        "conf": float(d["conf"][i])})
    return out


def cell_of(v, edges):
    for j in range(len(edges) - 1):
        if edges[j] <= v < edges[j + 1]:
            return j
    return None


def read_cell(g, y0, y1, x0, x1):
    pad = 3
    crop = g[y0 + pad:y1 - pad, x0 + pad:x1 - pad]
    if crop.size == 0:
        return ""
    best = ""
    for scale, psm in ((2.0, 7), (2.5, 8), (1.5, 7)):
        c = cv2.resize(crop, None, fx=scale, fy=scale, interpolation=cv2.INTER_CUBIC)
        c = cv2.threshold(c, 0, 255, cv2.THRESH_BINARY + cv2.THRESH_OTSU)[1]
        c = cv2.copyMakeBorder(c, 10, 10, 10, 10, cv2.BORDER_CONSTANT, value=255)
        t = pytesseract.image_to_string(c, config=f"--psm {psm} {DIGITS}").strip()
        t = re.sub(r"\D", "", t)
        if t:
            return t
    return best


def deskew(g):
    """Small-angle correction from the long horizontal table lines."""
    b = binarize(cv2.resize(g, None, fx=0.5, fy=0.5))
    hor, _ = line_masks(b)
    cnts, _ = cv2.findContours(hor, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_NONE)
    angs = []
    for c in cnts:
        x, y, w, h = cv2.boundingRect(c)
        if w < b.shape[1] / 4:
            continue
        vx, vy, _, _ = cv2.fitLine(c, cv2.DIST_L2, 0, 0.01, 0.01).flatten()
        angs.append(np.degrees(np.arctan2(vy, vx)))
    if not angs:
        return g, 0.0
    a = float(np.median(angs))
    if a > 45:
        a -= 180
    if a < -45:
        a += 180
    if abs(a) < 0.05 or abs(a) > 5:
        return g, a
    h, w = g.shape
    m = cv2.getRotationMatrix2D((w / 2, h / 2), a, 1.0)
    return cv2.warpAffine(g, m, (w, h), flags=cv2.INTER_CUBIC, borderValue=255), a


def strip_words(img, x0, x1, y0, y1, scale=1.6):
    crop = img[y0:y1, max(0, x0):x1]
    if crop.size == 0 or crop.shape[1] < 8:
        return []
    c = cv2.resize(crop, None, fx=scale, fy=scale, interpolation=cv2.INTER_CUBIC)
    c = cv2.copyMakeBorder(c, 12, 12, 12, 12, cv2.BORDER_CONSTANT, value=255)
    ws = ocr_words(c, psm=6)
    for w in ws:
        w["x"] = x0 + (w["x"] - 12) / scale
        w["y"] = y0 + (w["y"] - 12) / scale
    return ws


def page_rows(g, k=None):
    """Upright grey page -> (rows, info). rows: [{ids, votes, valid, ..., flags}]."""
    g, ang = deskew(g)
    b, hor, ver, ys, xs = grid(g)
    info = {"h_lines": len(ys), "v_lines": len(xs), "skew": round(ang, 2)}
    if len(xs) < 6:
        return [], {**info, "error": "no grid"}
    clean = g.copy()
    clean[(hor > 0) | (ver > 0)] = 255
    top = ys[0] if ys else 0
    bot = ys[-1] if ys else g.shape[0]
    cols = [(xs[c], xs[c + 1]) for c in range(len(xs) - 1) if xs[c + 1] - xs[c] > 25]
    col_words = [strip_words(clean, x0 + 3, x1 - 3, top, bot) for x0, x1 in cols]
    # rows: y positions of numbers in the first column that has a run of small increasing integers (the serial column)
    anchor = None
    for j, ws in enumerate(col_words):
        if len(ws) >= 3:
            anchor = j
            break
    if anchor is None:
        return [], {**info, "error": "no numbers"}
    row_ys = sorted(w["y"] for w in col_words[anchor])
    if len(row_ys) > 1:
        pitch = float(np.median(np.diff(row_ys)))
    else:
        pitch = 40.0
    info["pitch"] = round(pitch, 1)
    rows = []
    for ry in row_ys:
        vals = []
        for j, ws in enumerate(col_words):
            near = sorted([w for w in ws if abs(w["y"] - ry) < pitch * 0.45], key=lambda w: w["x"])
            vals.append("".join(w["t"] for w in near))
        row = fit_row(vals[anchor:], k)
        if row is None:
            y0, y1 = int(ry - pitch / 2), int(ry + pitch / 2)
            vals2 = [read_cell(clean, y0, y1, x0, x1) for x0, x1 in cols[anchor:]]
            row = fit_row(vals2, k)
            if row is None:
                fixed = fix_one(vals2, k) or fix_one(vals[anchor:], k)
                if fixed:
                    fixed["flags"] = ["fixed_by_sum"]
                    fixed["y"] = ry
                    rows.append(fixed)
                    continue
                rows.append({"raw": vals[anchor:], "raw2": vals2, "flags": ["checksum"], "y": ry})
                continue
            row["flags"] = ["reread"]
        row["y"] = ry
        rows.append(row)
    return rows, info


def fix_one(vals, k=None):
    """One vote cell misread: when total = valid + rejected + NOTA holds, set the single cell that makes sum(votes) = valid.
    Only used when exactly one cell differs between two independent readings is not available; we try each cell and accept only
    if exactly one position gives a non-negative value with the same digit count as read."""
    for lead in (1, 2):
        ids = vals[:lead]
        if not all(PSNUM.match(x or "") for x in ids):
            continue
        rest = [int(x) if x else 0 for x in vals[lead:]]
        for tail in (("valid", "rejected", "nota", "total", "tendered"), ("valid", "nota", "total", "tendered"),
                     ("valid", "rejected", "nota", "total"), ("valid", "nota", "total")):
            t = len(tail)
            if len(rest) < t + 1:
                continue
            votes, d = rest[:-t], dict(zip(tail, rest[-t:]))
            if k is not None and len(votes) != k:
                continue
            if d["valid"] + d.get("rejected", 0) + d["nota"] != d["total"]:
                continue
            diff = d["valid"] - sum(votes)
            if diff == 0:
                continue
            cands = []
            for j, v in enumerate(votes):
                nv = v + diff
                if nv >= 0 and len(str(nv)) == len(str(v)) and sum(a != b for a, b in zip(str(nv), str(v))) == 1:
                    cands.append((j, nv))
            if len(cands) == 1:
                j, nv = cands[0]
                votes = votes[:j] + [nv] + votes[j + 1:]
                return {"ids": ids, "votes": votes, **d, "fixed_cell": j}
    return None


def fit_row(vals, k=None):
    """Cell strings of one grid row -> parsed row when a split makes the checksums hold."""
    toks = [v for v in vals]
    while toks and not toks[0]:
        toks = toks[1:]
    while toks and not toks[-1]:
        toks = toks[:-1]
    for lead in (1, 2):
        if len(toks) <= lead + 3:
            continue
        ids = toks[:lead]
        if not all(PSNUM.match(x or "") for x in ids):
            continue
        rest = [int(x) if x else 0 for x in toks[lead:]]
        while rest and rest[-1] == 0 and len(rest) > 4 and not toks[-1]:
            rest = rest[:-1]
        sp = split_row(rest, k)
        if sp:
            votes, d = sp
            return {"ids": ids, "votes": votes, **d}
    return None
