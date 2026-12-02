"""OCR of scanned Form 20 sheets (printed ENCORE tables, often rotated, signed). No LLM.

page image -> upright -> grid lines (horizontal rows, vertical columns) -> table lines erased -> Tesseract (digits) with word
boxes -> each number put in its grid cell -> rows checked with the Form 20 checksums (f20parse.split_row). Rows that fail are
re-read cell by cell with other preprocessing; rows that still fail are kept with flag "checksum".
"""
import re
import subprocess
import sys
import tempfile
from pathlib import Path

import cv2
import numpy as np
import pytesseract

cv2.setNumThreads(1)          # many worker processes per box: one thread each (default = one per core per process)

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


DPI = 300
ROTS = {0: None, 90: cv2.ROTATE_90_CLOCKWISE, 180: cv2.ROTATE_180, 270: cv2.ROTATE_90_COUNTERCLOCKWISE}


def apply_rot(g, rot):
    code = ROTS.get(rot)                                    # ROTATE_90_CLOCKWISE is 0: test for None, not for truth
    return g if code is None else cv2.rotate(g, code)


def upright_rot(g):
    """(upright image, clockwise rotation applied in degrees)."""
    u = upright(g)
    for rot in (0, 90, 180, 270):
        c = apply_rot(g, rot)
        if c.shape == u.shape and np.array_equal(c, u):
            return u, rot
    return u, 0


def osd(g):
    """(rotation to apply clockwise, confidence) from Tesseract OSD, or (None, 0)."""
    try:
        o = pytesseract.image_to_osd(cv2.resize(g, None, fx=0.5, fy=0.5), config="--psm 0 -c min_characters_to_try=10")
        return int(re.search(r"Rotate:\s+(\d+)", o).group(1)), float(re.search(r"Orientation confidence:\s+([\d.]+)", o).group(1))
    except Exception:                                             # noqa: BLE001
        return None, 0.0


def upright(g):
    """Rotate by 0/90/180/270 so the text reads left to right. Tesseract OSD first (it reads the printed headings);
    when it is unsure, the table lines decide (rows of an ENCORE sheet run along the long side)."""
    rot, conf = osd(g)
    if rot is not None and conf >= 2.0:
        return apply_rot(g, rot)
    b = binarize(cv2.resize(g, None, fx=0.5, fy=0.5))
    hor, ver = line_masks(b)
    hl = len(peaks(hor.sum(1), 0.25, 3))
    vl = len(peaks(ver.sum(0), 0.25, 3))
    if vl > hl * 1.3:
        g = cv2.rotate(g, cv2.ROTATE_90_CLOCKWISE)
        rot2, conf2 = osd(g)
        if rot2 == 180 and conf2 > 1.0:
            g = cv2.rotate(g, cv2.ROTATE_180)
    return g


def grid(g, vthr=0.25):
    b = binarize(g)
    hor, ver = line_masks(b)
    ys = peaks(hor.sum(1), 0.35, 4)
    xs = peaks(ver.sum(0), vthr, 4)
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


# ------------------------------------------------------------------ CRNN cell reader (ONNX)

MODEL_DIR = Path(__file__).resolve().parent / "models"
_SESS = None
_CHARS = None
CH = 32


def reader():
    global _SESS, _CHARS
    if _SESS is None:
        import json
        import onnxruntime as ort
        so = ort.SessionOptions()
        so.intra_op_num_threads = 2
        _SESS = ort.InferenceSession(str(MODEL_DIR / "digits.onnx"), so, providers=["CPUExecutionProvider"])
        _CHARS = json.load(open(MODEL_DIR / "charset.json"))
    return _SESS, _CHARS


def prep_cell(im):
    im = cv2.copyMakeBorder(im, 3, 3, 3, 3, cv2.BORDER_CONSTANT, value=255)
    w = max(8, int(im.shape[1] * CH / im.shape[0]))
    w = min(w, 320)
    im = cv2.resize(im, (w, CH), interpolation=cv2.INTER_AREA if im.shape[0] > CH else cv2.INTER_CUBIC)
    return (255 - im).astype(np.float32) / 255.0


SECOND_DIR = Path(__file__).resolve().parent / "models" / "second"
_SESS2 = None


def read_cells(crops):
    """[grey crop] -> [(text, confidence, alternatives)]. The main reader decides; a second reader (other training data),
    when present, adds its reading as the first alternative, so a row that fails its checksums can take it."""
    global _SESS2
    out = _read_cells(crops, reader())
    if (SECOND_DIR / "digits.onnx").exists() and out:
        if _SESS2 is None:
            import json
            import onnxruntime as ort
            so = ort.SessionOptions()
            so.intra_op_num_threads = 2
            _SESS2 = (ort.InferenceSession(str(SECOND_DIR / "digits.onnx"), so, providers=["CPUExecutionProvider"]),
                      json.load(open(SECOND_DIR / "charset.json")))
        out2 = _read_cells(crops, _SESS2)
        merged = []
        for (t, c, alts), (t2, c2, alts2) in zip(out, out2):
            extra = [x for x in [t2] + alts2 if x and x != t and re.fullmatch(r"\d{1,7}", x)]
            seen, al = set(), []
            for x in extra + alts:
                if x not in seen:
                    seen.add(x)
                    al.append(x)
            merged.append((t, c if t == t2 else min(c, 0.79), al[:8]))  # disagreement = unsure (pair repairs allowed)
        out = merged
    return out


def _read_cells(crops, model):
    if not crops:
        return []
    sess, chars = model
    ims = [prep_cell(c) for c in crops]
    out = [None] * len(ims)
    order = sorted(range(len(ims)), key=lambda i: ims[i].shape[1])
    for k in range(0, len(order), 256):
        idx = order[k:k + 256]
        W = max(ims[i].shape[1] for i in idx)
        W = (W + 3) // 4 * 4
        x = np.zeros((len(idx), 1, CH, W), np.float32)
        for j, i in enumerate(idx):
            x[j, 0, :, :ims[i].shape[1]] = ims[i]
        y = sess.run(None, {"x": x})[0]                         # B,T,n
        e = np.exp(y - y.max(-1, keepdims=True))
        p = e / e.sum(-1, keepdims=True)
        for j, i in enumerate(idx):
            seq = p[j].argmax(-1)
            s, prev, confs, steps = [], 0, [], []
            for t, kk in enumerate(seq):
                if kk != prev and kk != 0:
                    s.append(chars[kk - 1])
                    confs.append(p[j, t, kk])
                    steps.append(t)
                prev = kk
            text = "".join(s)
            alts = alternatives(text, confs, steps, p[j], chars)
            out[i] = (text, float(min(confs)) if confs else 1.0, alts)
    return out


def alternatives(text, confs, steps, probs, chars, max_alts=6):
    """Other plausible readings of one cell: second-best character at the least sure positions, a doubled digit collapsed,
    a character dropped or added where the model hesitated. Used only to repair rows whose checksums fail."""
    alts = []
    order = sorted(range(len(text)), key=lambda q: confs[q])[:2]
    for q in order:
        t = steps[q]
        ranked = np.argsort(-probs[t])
        for kk in ranked[:3]:
            if kk == 0:
                alts.append(text[:q] + text[q + 1:])
                continue
            c = chars[kk - 1]
            if c != text[q]:
                alts.append(text[:q] + c + text[q + 1:])
    for q in range(len(text) - 1):
        if text[q] == text[q + 1]:
            alts.append(text[:q] + text[q + 1:])
    for q in range(len(text)):
        alts.append(text[:q] + text[q] + text[q:])          # a doubled digit the model collapsed
    seen, out = {text}, []
    for a in alts:
        if a and a not in seen and re.fullmatch(r"\d{1,7}", a):
            seen.add(a)
            out.append(a)
    return out[:max_alts]


def ink(crop):
    if crop.size == 0:
        return 0
    return int((crop < 128).sum())


def cell_crop(g, y0, y1, x0, x1, inset=3, trim=False):
    c = g[max(0, y0 + inset):max(0, y1 - inset), max(0, x0 + inset):max(0, x1 - inset)]
    return tight_rows(c) if trim else c


def tight_rows(c, margin=8):
    """Tall cell: keep only the band of rows that holds the ink (full width, like a normal cell)."""
    if c.size == 0:
        return c
    prof = (c < 140).sum(1)
    on = prof > max(2, 0.01 * c.shape[1])
    runs, start = [], None
    for i, v in enumerate(list(on) + [False]):
        if v and start is None:
            start = i
        elif not v and start is not None:
            runs.append((start, i))
            start = None
    runs = [(a, b) for a, b in runs if b - a >= 6]          # thin runs = line remnants
    if not runs:
        return c
    a, b = max(runs, key=lambda r: prof[r[0]:r[1]].sum())
    return c[max(0, a - margin):min(c.shape[0], b + margin), :]


def tight(c, margin=5):
    """Crop to the ink (tall summary cells hold one short number; resizing the whole cell would shrink it)."""
    if c.size == 0:
        return c
    ink_mask = c < 140
    rows = np.where(ink_mask.sum(1) > 0)[0]
    cols = np.where(ink_mask.sum(0) > 0)[0]
    if len(rows) == 0 or len(cols) == 0:
        return c
    y0, y1 = max(0, rows[0] - margin), min(c.shape[0], rows[-1] + 1 + margin)
    x0, x1 = max(0, cols[0] - margin), min(c.shape[1], cols[-1] + 1 + margin)
    return c[y0:y1, x0:x1]


def column_shifts(hor, cols, ys, max_shift, ref_col=None):
    """Photographed (curved) pages: per column, the vertical shift of its row lines against the reference row lines `ys`.
    Row lines repeat, so a shift is ambiguous by whole rows: start at the reference column (shift 0) and move outwards,
    each column staying within ~0.4 row of its neighbour's shift."""
    H = hor.shape[0]
    ref = np.zeros(H, np.float32)
    for y in ys:
        ref[max(0, y - 2):min(H, y + 3)] = 1.0
    pitch = float(np.median(np.diff(sorted(set(ys))))) if len(set(ys)) > 2 else max_shift
    win = max(4, int(0.4 * pitch))

    def score(c, sh):
        x0, x1 = cols[c]
        p = (hor[:, x0:x1] > 0).sum(1).astype(np.float32)
        if p.max() <= 0:
            return 0.0
        p /= p.max()
        if sh >= 0:
            return float((p[sh:] * ref[:H - sh]).sum())
        return float((p[:H + sh] * ref[-sh:]).sum())

    n = len(cols)
    r0 = ref_col if ref_col is not None else n // 2
    out = [0] * n
    for order in (range(r0 + 1, n), range(r0 - 1, -1, -1)):
        prev = 0
        for c in order:
            best, bs = -1.0, prev
            for sh in range(prev - win, prev + win + 1):
                v = score(c, sh)
                if v > best:
                    best, bs = v, sh
            out[c] = bs
            prev = bs
    return out


def weak_pass(r):
    """Checksums that hold by themselves: fewer than 3 candidates read, votes for fewer than 2, or no total."""
    v = r.get("votes") or []
    return not r.get("total") or len(v) < 3 or sum(1 for x in v if x) < 2


def page_rows(g, k=None, transpose=False, local=False, vthr=0.25, names=False):
    """_page_rows with the false passes turned back into unread rows."""
    rows, info = _page_rows(g, k, transpose, local, vthr, names)
    for r in rows:
        if "votes" in r and weak_pass(r):
            keep = {"raw": r.get("cells") or r.get("raw"), "conf": None, "flags": ["checksum", "weak_pass"], "y": r.get("y")}
            r.clear()
            r.update(keep)
    return rows, info


def _page_rows(g, k=None, transpose=False, local=False, vthr=0.25, names=False):
    """Upright grey page -> (rows, info). Grid cells read by the CRNN; rows checked with the Form 20 checksums.
    transpose=True: polling stations run as columns, candidates as rows (Haryana LS 2024 layout)."""
    g, ang = deskew(g)
    b, hor, ver, ys, xs = grid(g, vthr)
    info = {"h_lines": len(ys), "v_lines": len(xs), "skew": round(ang, 2)}
    if len(xs) < 6 or len(ys) < 4:
        return [], {**info, "error": "no grid"}
    ref_col = None
    clean = g.copy()
    clean[(hor > 0) | (ver > 0)] = 255
    cols = [(xs[c], xs[c + 1]) for c in range(len(xs) - 1) if xs[c + 1] - xs[c] > 20]
    if local and cols:                                          # row lines from the column with the most of them
        profs = [peaks((hor[:, x0:x1] > 0).sum(1), 0.35, 4) for x0, x1 in cols]
        ref_col = max(range(len(profs)), key=lambda i: len(profs[i]))
        ys = profs[ref_col]
    bands = [(ys[r], ys[r + 1]) for r in range(len(ys) - 1) if ys[r + 1] - ys[r] > 12]
    if not bands:
        return [], {**info, "error": "no rows"}
    hs = sorted(y1 - y0 for y0, y1 in bands)
    med = hs[len(hs) // 2]
    tall = {i for i, (y0, y1) in enumerate(bands) if y1 - y0 > 2.2 * med}      # summary rows (Total EVM / Postal / Total)
    keepb = [i for i, (y0, y1) in enumerate(bands) if y1 - y0 <= 7 * med]
    tall = {keepb.index(i) for i in tall if i in keepb}
    bands = [bands[i] for i in keepb]
    thr_ink = max(6, int(0.004 * med * med))
    shifts = column_shifts(hor, cols, [y for b in bands for y in b], int(1.5 * med), ref_col) if local else [0] * len(cols)
    info["shifts"] = shifts if local else None
    crops, where = [], []
    for r, (y0, y1) in enumerate(bands):
        for c, (x0, x1) in enumerate(cols):
            sh = shifts[c]
            cr = cell_crop(clean, max(0, y0 + sh), max(0, y1 + sh), x0, x1, trim=r in tall)
            if ink(cr) >= thr_ink:
                crops.append(cr)
                where.append((r, c))
    reads = read_cells(crops)
    grid_txt = [[("", 1.0, [])] * len(cols) for _ in bands]
    grid_img = [[None] * len(cols) for _ in bands]
    for (r, c), rd, cr in zip(where, reads, crops):
        grid_txt[r][c] = rd
        grid_img[r][c] = cr
    if transpose:                                               # columns become rows
        grid_txt = [list(x) for x in zip(*grid_txt)]
        grid_img = [list(x) for x in zip(*grid_img)]
        bands, cols = [(x0, x1) for x0, x1 in cols], [(y0, y1) for y0, y1 in bands]
        tall = set()
    # numeric columns: most non-empty cells read as confident numbers
    keep = []
    for c in range(len(cols)):
        vals = [grid_txt[r][c] for r in range(len(bands)) if grid_txt[r][c][0]]
        good = [v for v in vals if re.fullmatch(r"\d{1,7}[A-Z]?", v[0]) and v[1] > 0.5]
        if vals and len(good) >= 0.6 * len(vals):
            keep.append(c)
    info["cols"] = len(cols)
    info["num_cols"] = len(keep)
    info["header_names"] = header_names(g, ys, bands, [cols[c] for c in keep]) if names and not transpose else []
    rows = []
    for r, (y0, y1) in enumerate(bands):
        cells = [grid_txt[r][c] for c in keep]
        vals = [t for t, _, _ in cells]
        if sum(1 for v in vals if v) < max(5, len(keep) // 2):
            continue
        row = fit_row(vals, k) if r not in tall else None
        if row is None and vals and (r in tall or not re.fullmatch(r"\d{1,4}[A-Z]?", vals[0] or "")):
            sm = fit_row(["0"] + vals[1:], k)                  # total rows: exact reads only, no repair
            if sm is not None and sm.get("total", 0) == 0:
                sm = None
            if sm is not None:                                  # "Total EVM votes" / "Postal" / "Total": label in cell 1
                sm["ids"] = ["0"]
                sm["flags"] = ["summary"]
                sm["y"] = y0
                rows.append(sm)
                continue
            if r in tall:
                continue
        if row is None:
            row = repair(cells, k)
            if row is not None:
                row["flags"] = ["alt_read"]
                row["y"] = y0
                add_samples(row, [grid_img[r][c] for c in keep])
                rows.append(row)
                continue
            fixed = fix_one(vals, k)
            if fixed:
                lowc = min(range(len(cells)), key=lambda i: cells[i][1])
                fixed["flags"] = ["fixed_by_sum"]
                fixed["y"] = y0
                rows.append(fixed)
                continue
            labs = [lbl for lbl in vals]
            if not re.fullmatch(r"\d", "".join(labs)[:1] or "x"):
                pass
            rows.append({"raw": vals, "conf": [round(c, 3) for _, c, _ in cells], "flags": ["checksum"], "y": y0})
            continue
        row["y"] = y0
        row["min_conf"] = round(min(c for t, c, _ in cells if t), 3) if any(t for t, _, _ in cells) else None
        if r not in tall:
            row["cells"] = vals
            add_samples(row, [grid_img[r][c] for c in keep])
        rows.append(row)
    return rows, info


SAMPLES = []                 # (png bytes, label) of cells in rows that pass both checksums; tabulate exports them when asked


def add_samples(row, imgs):
    """Training data from verified rows: each non-empty cell with the value the checksums accepted."""
    import os
    vals = row.pop("cells", None) or []
    if os.environ.get("DUMP_CROPS") != "1" or len(SAMPLES) > 4000:
        return
    for im, v in zip(imgs, vals):
        if im is not None and v and re.fullmatch(r"\d{1,7}", v):
            ok, buf = cv2.imencode(".png", im)
            if ok:
                SAMPLES.append((buf.tobytes(), v))


def header_names(g, ys, bands, cols):
    """Text above the first data row, per numeric column (candidate names are there). Tesseract, English."""
    if not bands:
        return []
    y_first = bands[0][0]
    above = [y for y in ys if y < y_first - 10]
    y_top = above[-1] if above else max(0, y_first - 6 * (bands[0][1] - bands[0][0]))
    out = []
    for x0, x1 in cols:
        crop = g[y_top + 3:y_first - 3, x0 + 3:x1 - 3]
        if crop.size == 0 or crop.shape[0] < 10:
            out.append("")
            continue
        try:
            t = pytesseract.image_to_string(crop, config="--psm 6")
        except Exception:                                         # noqa: BLE001
            t = ""
        out.append(" ".join(t.split())[:80])
    return out


def repair(cells, k=None, max_try=4000, pairs=True):
    """Row whose checksums fail: try the alternatives of the least sure cells (one cell, then two) and keep the first combination
    that satisfies both Form 20 checksums. The two sums make a wrong repair unlikely; the AC column check tests it again."""
    vals = [t for t, _, _ in cells]
    cand = sorted([i for i, (t, c, a) in enumerate(cells) if a], key=lambda i: cells[i][1])[:6]
    tried = 0
    for i in cand:
        for a in cells[i][2]:
            v = vals[:i] + [a] + vals[i + 1:]
            tried += 1
            r = fit_row(v, k)
            if r:
                r["alt_cells"] = [i]
                r["cells"] = v
                return r
    if not pairs:
        return None
    low = [i for i in cand if cells[i][1] < 0.8]          # two-cell repairs only among unsure cells (two errors can cancel)
    for x in range(len(low)):
        for y in range(x + 1, len(low)):
            i, j = low[x], low[y]
            for a in cells[i][2]:
                for b in cells[j][2]:
                    v = list(vals)
                    v[i], v[j] = a, b
                    tried += 1
                    if tried > max_try:
                        return None
                    r = fit_row(v, k)
                    if r:
                        r["alt_cells"] = [i, j]
                        r["cells"] = v
                        return r
    return None


def dewarp(g):
    """Photographed (curved) page -> flattened page (page-dewarp: text lines fitted to a smooth surface), or None."""
    import shutil
    exe = shutil.which("page-dewarp") or str(Path(sys.executable).parent / "page-dewarp")
    with tempfile.TemporaryDirectory() as d:
        src = Path(d) / "p.png"
        cv2.imwrite(str(src), g)
        r = subprocess.run([exe, "-nb", "1", "-x", "0", "-y", "0", "-z", "1.6", "-o", d, str(src)],
                           capture_output=True, text=True, timeout=300, cwd=d)
        out = Path(d) / "p_thresh.png"
        if r.returncode or not out.exists():
            return None
        return cv2.imread(str(out), cv2.IMREAD_GRAYSCALE)


def choose_layout(raw, need=3, counts=False):
    """(rotation, transpose) with the most rows that pass the checksums on this page; (None, False) when nothing passes
    (a cover page: decide on the next page)."""
    best, pick = 0, (None, False)
    for rot in (0, 90, 270, 180):
        g = apply_rot(raw, rot)
        for tr in (False, True):
            try:
                rows, _ = page_rows(g, None, transpose=tr)
            except Exception:                                   # noqa: BLE001
                continue
            n = sum(1 for r in rows if "votes" in r and "summary" not in (r.get("flags") or []))
            if n > best:
                best, pick = n, (rot, tr)
        if best >= 8 and rot == 0:                              # the page as rendered already reads well
            break
    if best < need:                                             # a chance pass or two decides nothing
        best, pick = 0, (None, False)
    return (pick, best) if counts else pick


PHOTO_SOURCES = ("rj-", "sk-", "mp-ae")           # photographed (curved) sheets: worth the costly fallbacks


def _header_text(pt, g):
    try:
        return pt.image_to_string(g[: g.shape[0] // 4], config="--psm 6")
    except Exception:                                             # noqa: BLE001
        return ""


def ocr_pdf(path, max_pages=400, source=""):
    """Scanned Form 20 PDF -> AC tables (same shape as f20parse.parse_pdf_text). AC number per page from a header OCR."""
    import pytesseract as pt
    from f20parse import page_text_meta

    tables, cur = [], None
    rot = None
    tr = False
    tries = 0
    import collections
    misses = 0                                                  # weak pages in a row where no other direction read better
    fb = {"pages": 0, "wins": collections.Counter()}           # fallbacks that never win on this file stop being tried
    for pno in range(1, min(n_pages(path), max_pages) + 1):
        raw = render(path, pno, dpi=DPI)
        if rot is None and tries < 2:                           # layout: the rotation and reading that check out best
            tries += 1
            rot, tr = choose_layout(raw)
        g = apply_rot(raw, rot or 0)
        meta = page_text_meta(_header_text(pt, g))
        if cur is None or (meta["ac_no"] and meta["ac_no"] != cur["ac_no"]):
            if cur:
                tables.append(cur)
            cur = {**meta, "candidates": [], "rows": [], "summary": [], "pages": [], "bad_lines": 0, "k": None, "ocr": []}
        rows, info = page_rows(g, cur["k"], transpose=tr, names=not cur["candidates"])
        okn = sum(1 for r in rows if "votes" in r)
        if okn < max(5, 0.4 * len(rows)) and misses < 4:            # the layout came from a cover page, or this page lies differently
            (r2, t2), n2 = choose_layout(raw, need=5, counts=True)
            if r2 is not None and n2 >= max(5, 1.3 * okn):
                g2 = apply_rot(raw, r2)
                rows2, info2 = page_rows(g2, None, transpose=t2, names=not cur["candidates"])      # k is open again
                ks2 = [len(r["votes"]) for r in rows2 if "votes" in r]
                k2 = max(set(ks2), key=ks2.count) if ks2 else None
                ok2 = ks2.count(k2) if ks2 else 0
                if ok2 > okn and ok2 >= 5 and (k2 == cur["k"] or len([r for r in cur["rows"] if "votes" in r]) < 2 * ok2):
                    rot, tr, g, rows, info, okn, misses = r2, t2, g2, rows2, info2, ok2, 0
                    m2 = page_text_meta(_header_text(pt, g))
                    if m2["ac_no"] and m2["ac_no"] != cur["ac_no"]:
                        if sum(1 for r in cur["rows"] if "votes" in r) >= 5:
                            tables.append(cur)
                            cur = {**m2, "candidates": [], "rows": [], "summary": [], "pages": [], "bad_lines": 0, "k": None, "ocr": []}
                        else:
                            cur.update(m2)
                    if cur["k"] != k2:                              # the earlier candidate count came from chance passes
                        for r in cur["rows"]:
                            if "votes" in r:
                                keep = {"page": r.get("page"), "raw": r.get("cells"), "conf": None, "flags": ["checksum"]}
                                r.clear()
                                r.update(keep)
                        cur["summary"] = []
                        cur["candidates"] = []
                        cur["k"] = k2
            else:
                misses += 1
        else:
            misses = 0
        if len(rows) >= 5 and okn < 0.7 * len(rows) and not (fb["pages"] >= 3 and not sum(fb["wins"].values())):
            fb["pages"] += 1                                    # weak page: try other readings, keep the best
            modes = ("local", "thin", "dewarp") if source.startswith(PHOTO_SOURCES) else ("thin",)
            for mode in sorted(modes, key=lambda m: -fb["wins"][m]):
                try:
                    if mode == "local":
                        r2, i2 = page_rows(g, cur["k"], local=True)
                    elif mode == "thin":
                        r2, i2 = page_rows(g, cur["k"], vthr=0.15)
                    else:
                        dw = dewarp(g)
                        if dw is None:
                            continue
                        r2, i2 = page_rows(dw, cur["k"], vthr=0.15)
                except Exception:                                   # noqa: BLE001
                    continue
                n2 = sum(1 for r in r2 if "votes" in r)
                if n2 > okn:
                    rows, info, okn = r2, {**i2, "mode": mode}, n2
                    fb["wins"][mode] += 1
                    if tr and n2 >= 5:                          # a straight reading beats the transposed guess: keep it
                        tr = False
                if okn >= 0.9 * len(rows):
                    break
        if cur["k"] is None:
            ks = [len(r["votes"]) for r in rows if "votes" in r]
            if ks and (ks.count(max(set(ks), key=ks.count)) >= 4 or pno >= 3):      # a few chance passes must not fix the candidate count
                cur["k"] = max(set(ks), key=ks.count)
        for r in rows:
            r["page"] = pno
        good = [r for r in rows if "votes" in r and (cur["k"] is None or len(r["votes"]) == cur["k"])]
        hn = info.get("header_names") or []
        if not cur["candidates"] and good and hn and cur["k"]:
            lead = len(good[0]["ids"])
            cur["candidates"] = hn[lead:lead + cur["k"]]
        # a row whose ids are not a station number but the sums hold is a summary row (Total EVM / Postal / Total)
        for r in good:
            if "summary" in (r.get("flags") or []):
                cur["summary"].append(r)
            else:
                cur["rows"].append(r)
        cur["bad_lines"] += sum(1 for r in rows if "votes" not in r)
        cur["rows"] += [{"page": r.get("page"), "raw": r.get("raw"), "conf": r.get("conf"), "flags": r.get("flags")}
                        for r in rows if "votes" not in r]          # kept as read, flagged (no votes)
        cur["pages"].append(pno)
        cur["ocr"].append({"page": pno, **info, "rows_ok": len(good), "rows_bad": sum(1 for r in rows if "votes" not in r)})
    if cur:
        tables.append(cur)
    return [t for t in tables if t["rows"] or t["summary"]]


def fit_row(vals, k=None):
    """Standard layouts for every id count first, then the odd layouts (NOTA twice, NOTA inside the votes)."""
    return _fit_row(vals, k, False) or _fit_row(vals, k, True)


def _fit_row(vals, k=None, fallbacks=True):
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
        if not all(re.fullmatch(r"\d*", x or "") for x in toks[lead:]):
            continue
        rest = [int(x) if x else 0 for x in toks[lead:]]
        while rest and rest[-1] == 0 and len(rest) > 4 and not toks[-1]:
            rest = rest[:-1]
        if sum(1 for x in toks[lead:] if x) < max(3, (len(toks) - lead) // 2):
            continue                                            # mostly blank cells: 0 = 0 proves nothing
        sp = split_row(rest, k, fallbacks)
        if sp:
            votes, d = sp
            if not d.get("total"):
                continue                                        # a station row with no votes at all: not trusted
            if len(votes) < 3 or sum(1 for x in votes if x) < 2:
                continue                                        # one candidate = valid = total passes by itself: proves nothing
            return {"ids": ids, "votes": votes, **d}
    return None


def fix_one(vals, k=None):
    """One vote cell misread: when total = valid + rejected + NOTA holds, set the single cell that makes sum(votes) = valid.
    Only used when exactly one cell differs between two independent readings is not available; we try each cell and accept only
    if exactly one position gives a non-negative value with the same digit count as read."""
    for lead in (1, 2):
        ids = vals[:lead]
        if not all(PSNUM.match(x or "") for x in ids):
            continue
        if not all(re.fullmatch(r"\d*", x or "") for x in vals[lead:]):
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


