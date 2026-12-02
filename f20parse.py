"""Parse Form 20 result sheets into tables. Pure functions over files on disk (no network).

ENCORE "FINAL RESULT SHEET" layout (text-layer PDFs): per page a header (Total No. of Electors ..., Name of Assembly/segment
...<ac>-<name>), a candidate header row, then one row per polling station:
    <serial> [<ps no>] <votes per candidate ...> <total valid> [<rejected>] <NOTA> <total> [<tendered>]
then summary rows (Total EVM votes, Postal votes, Total votes polled ...).
Rows are accepted only when the checksums hold: sum(candidate votes) == total valid, total valid + rejected + NOTA == total.
"""
import re
import statistics

NUM = re.compile(r"^\d{1,7}$")
PSNUM = re.compile(r"^\d{1,4}[A-Za-z]{0,2}(\(\w+\))?$")
TAILS = [("valid", "rejected", "nota", "total", "tendered"), ("valid", "nota", "total", "tendered"),
         ("valid", "rejected", "nota", "total"), ("valid", "nota", "total")]
AC_RE = re.compile(r"Name\s+of\s+Assembly\s*(?:Constituency)?\s*/?\s*(?:segment)?\s*[-–.:…\s]*\s*(\d{1,3})\s*[-–—.]?\s*([^\n]+?)"
                   r"(?:\s+Assembly(?:\s+Election|\s+Constituency|\s+Segment)?|\s*(?=\n|$))", re.I)
ELECTORS_RE = re.compile(r"Total\s+No\.?\s*of\s+Electors[^\n]*?[.:…\s]+(\d[\d,]{2,})", re.I)
PC_RE = re.compile(r"Name\s+of\s+(?:Parliamentary|Parliament)\s+Constituency[^\n]*?[.:…\s]+(\d{1,3})\s*[-–—.]\s*([^\n]+)", re.I)
KIND_RE = re.compile(r"ELECTION\s+TO\s+THE\s+(HOUSE\s+OF\s+(THE\s+)?PEOPLE|HOUSE\s+OF\s+PARLIAMENT|LEGISLATIVE\s+ASSEMBLY)[^\n]*", re.I)
SUMMARY_RE = re.compile(r"total|postal|evm|grand|votes?\s+polled|proxy|tender", re.I)


TAILS_NOTA_IN = [("valid", "rejected", "total", "tendered"), ("valid", "rejected", "total")]


TAIL_NOTA_TWICE = ("nota0", "valid", "rejected", "nota", "total", "tendered")   # Punjab: NOTA also right after the candidates


def split_row(nums, k=None, fallbacks=True):
    """nums: ints after the polling-station id(s). -> (votes, tail dict) when a tail layout makes the checksums hold.
    Last resort: NOTA printed as the last candidate row/column (Haryana LS), so valid + rejected = total."""
    best = _split(nums, k)
    if not fallbacks:
        return best
    if best is None and len(nums) >= 8:
        votes, d = nums[:-6], dict(zip(TAIL_NOTA_TWICE, nums[-6:]))
        if ((k is None or len(votes) == k) and d["nota0"] == d["nota"] and sum(votes) == d["valid"]
                and d["valid"] + d["rejected"] + d["nota"] == d["total"]):
            return votes, {x: v for x, v in d.items() if x != "nota0"} | {"nota_twice": True}
    if best is None:
        for tail in TAILS_NOTA_IN:
            t = len(tail)
            if len(nums) < t + 2:
                continue
            votes, d = nums[:-t], dict(zip(tail, nums[-t:]))
            if (k is None or len(votes) == k) and sum(votes) == d["valid"] and d["valid"] + d["rejected"] == d["total"]:
                return votes, {**d, "nota": None, "nota_in_votes": True}
    return best


def _split(nums, k=None):
    best = None
    for tail in TAILS:
        t = len(tail)
        if len(nums) < t + 1:
            continue
        votes, rest = nums[:-t], nums[-t:]
        d = dict(zip(tail, rest))
        if k is not None and len(votes) != k:
            continue
        if sum(votes) != d["valid"]:
            continue
        if d["valid"] + d.get("rejected", 0) + d["nota"] != d["total"]:
            continue
        cand = (votes, d)
        if best is None or len(tail) > len(best[1]):
            best = cand
    return best


def parse_numeric_line(tokens, k=None):
    """tokens of one text line -> dict(ps..., votes, valid, ...) or None. Leading 1-3 tokens are the station id(s)."""
    toks = [t.replace(",", "") for t in tokens if t not in ("|",)]
    variants = [toks]
    if toks and len(toks[0]) % 2 == 0 and len(toks[0]) >= 2 and toks[0][:len(toks[0]) // 2] == toks[0][len(toks[0]) // 2:]:
        h = len(toks[0]) // 2                              # serial and station number printed touching: "100100"
        variants.append([toks[0][:h], toks[0][h:]] + toks[1:])   # tried only when the line as printed does not fit
    if toks and re.fullmatch(r"\d{2,8}[A-Za-z]{1,2}", toks[0]):      # serial + auxiliary station touching: "156150A"
        for i in range(1, len(re.match(r"\d+", toks[0]).group())):
            a, b = toks[0][:i], toks[0][i:]
            if PSNUM.match(b) and not b.startswith("0"):
                variants.append([a, b] + toks[1:])
    for fallbacks in (False, True):                      # standard layouts for every id count before odd layouts
        for v in variants:
            row = _numeric_line(v, k, fallbacks)
            if row:
                return row
    return None


def _numeric_line(toks, k, fallbacks):
    for lead in (1, 2, 3):
        if len(toks) <= lead + 3:
            break
        ids, rest = toks[:lead], toks[lead:]
        if not all(PSNUM.match(x) for x in ids):
            continue
        name = []
        if not all(NUM.match(x) for x in rest):
            # a polling-station name between the ids and the numbers (Tamil Nadu, Nagaland layouts)
            j = max(i for i, x in enumerate(rest) if not NUM.match(x))
            name, rest = rest[:j + 1], rest[j + 1:]
            if len(rest) < 4 or not NUM.match(rest[0] if rest else "x"):
                continue
        nums = [int(x) for x in rest]
        for extra in ((0, 1, 2) if name or k else (0,)):  # an electors column (or a number ending the name) before the votes
            sp = split_row(nums[extra:], k, fallbacks)
            if sp:
                votes, d = sp
                row = {"ids": ids, "votes": votes, **d}
                if name:
                    row["ps_name"] = " ".join(name)
                if extra:
                    row["electors"] = nums[0]
                return row
    return None


def lines_of(words, tol=3.0):
    """pdfplumber words -> lines (list of word lists sorted by x), grouped by `top`."""
    out = []
    for w in sorted(words, key=lambda w: (round(w["top"]), w["x0"])):
        if out and abs(out[-1][0] - w["top"]) <= tol:
            out[-1][1].append(w)
        else:
            out.append([w["top"], [w]])
    return [sorted(ws, key=lambda w: w["x0"]) for _, ws in out]


HEADER_WORDS = {"serial", "no", "no.", "of", "polling", "station", "total", "valid", "votes", "rejected", "nota", "tendered",
                "cast", "in", "favour", "sl.", "sl", "ps", "name", "for", "votes)", "(votes", "candidates"}


def candidate_names(lines, first_row_idx, vote_xs):
    """Header words between the 'Votes Cast in favour of' line and the first data row, assigned to vote columns by x."""
    if not vote_xs:
        return []
    start = max(0, first_row_idx - 12)
    for i in range(first_row_idx - 1, start - 1, -1):
        if any(re.search(r"favou?r|serial", w["text"], re.I) for w in lines[i]):
            start = i
            break
    gaps = [b - a for a, b in zip(vote_xs, vote_xs[1:])] or [80]
    half = min(gaps) / 2 if gaps else 40
    bounds = [vote_xs[0] - half] + [(a + b) / 2 for a, b in zip(vote_xs, vote_xs[1:])] + [vote_xs[-1] + half]
    cols = [[] for _ in vote_xs]
    for ln in lines[start:first_row_idx]:
        for w in ln:
            t = w["text"]
            if re.fullmatch(r"\d+", t) or t.lower() in HEADER_WORDS or re.search(r"favou?r", t, re.I):
                continue
            xc = (w["x0"] + w["x1"]) / 2
            for j in range(len(vote_xs)):
                if bounds[j] <= xc < bounds[j + 1]:
                    cols[j].append((round(w["top"]), w["x0"], t))
                    break
    return [" ".join(t for _, _, t in sorted(c)) for c in cols]


AC_RE2 = re.compile(r"Name\s+of\s+the\s+Assembly\s+Constituency\s*[:.]\s*(\d{1,3})\s*[.\-–]\s*([^\n]+)", re.I)
# Kruti Dev (Hindi) header of UP sheets: "fo/kku lHkk [k.M dk uke (...) 302&..." or "... la[;k o uke&101& ..." (विधान सभा ... नाम)
AC_KRUTI = re.compile(r"fo/kku\s*lHkk[^\n]{0,100}?uke[^\n]{0,90}?(?<!\d)(\d{1,3})(?=\s*[&'A-Za-z])")
ELECTORS_RE2 = re.compile(r"Total\s+No\.?\s*of\s+Electors[^\n:]*:\s*(\d[\d,]{2,})", re.I)


def page_text_meta(text):
    m = AC_RE.search(text) or AC_RE2.search(text)
    if not m:
        mk = AC_KRUTI.search(text)
        if mk and 1 <= int(mk.group(1)) <= 403:
            m = mk
    e = ELECTORS_RE.search(text) or ELECTORS_RE2.search(text)
    p = PC_RE.search(text)
    k = KIND_RE.search(text)
    return {"ac_no": int(m.group(1)) if m else None, "ac_name": m.group(2).strip(" .") if m and m.re is not AC_KRUTI else None,
            "electors": int(e.group(1).replace(",", "")) if e else None,
            "pc_no": int(p.group(1)) if p else None, "pc_name": p.group(2).strip(" .") if p else None,
            "kind": k.group(0).strip() if k else None}


def drop_footer(page):
    """Remove the 'Page N' footer characters (ENCORE prints them over the last table row, and in some files its letters are
    interleaved with the row's digits in the character stream). Found by geometry: chars of one font, size and baseline,
    sorted by x, reading 'Page', plus the digits right after it."""
    groups = {}
    for c in page.chars:
        groups.setdefault((c["fontname"], round(c["size"], 1), round(c["top"])), []).append(c)
    bad = set()
    for (font, size, top), cs in groups.items():
        cs = sorted(cs, key=lambda c: c["x0"])
        txt = "".join(c["text"] for c in cs)
        j = txt.find("Page")
        while j >= 0:
            bad.update(id(c) for c in cs[j:j + 4])
            k = j + 4
            while k < len(cs) and cs[k]["text"].strip() == "":
                bad.add(id(cs[k]))                                 # the footer's space splits the row's numbers otherwise
                k += 1
            while k < len(cs) and cs[k]["text"].isdigit() and cs[k]["x0"] - cs[k - 1]["x1"] < 2 * size:
                bad.add(id(cs[k]))
                k += 1
            j = txt.find("Page", j + 4)
    if not bad:
        return page
    return page.filter(lambda o: id(o) not in bad)


def parse_pdf_text(path):
    """Text-layer PDF -> list of AC tables: {ac_no, ac_name, electors, candidates, rows, summary, pages, bad_lines}."""
    import pdfplumber

    tables = []
    cur = None
    with pdfplumber.open(path) as pdf:
        for pno, page in enumerate(pdf.pages, 1):
            text = page.extract_text() or ""
            meta = page_text_meta(text)
            if cur is None or (meta["ac_no"] and meta["ac_no"] != cur["ac_no"]):
                if cur:
                    tables.append(cur)
                cur = {**meta, "candidates": [], "rows": [], "summary": [], "pages": [], "bad_lines": 0, "k": None}
            elif meta["electors"] and not cur.get("electors"):
                cur["electors"] = meta["electors"]
            cur["pages"].append(pno)
            page = drop_footer(page)
            words = page.extract_words(keep_blank_chars=False, use_text_flow=False, x_tolerance=0.8)
            lines = lines_of(words)
            first = None
            for i, ln in enumerate(lines):
                toks = [w["text"] for w in ln]
                if any("|" in t for t in toks):          # "1913|185519": two cells printed without a gap
                    toks = [p for t in toks for p in t.split("|") if p]
                if sum(1 for t in toks if NUM.match(t.replace(",", ""))) >= 6:
                    # stray marks inside a number row: rotated "No." label (".oN"), lone "." or ":", a quote before a digit
                    junk = [t for t in toks if re.fullmatch(r"[.:;'`,]+|\.?oN\.?|No\.?", t)]
                    if junk:
                        keep = [i for i, t in enumerate(toks) if t not in junk]
                        toks = [toks[i].strip("'`") for i in keep]
                        ln = [ln[i] for i in keep] if len(ln) == len(keep) + len(junk) else ln
                    toks = [t.lstrip("'`") if re.fullmatch(r"['`]\d+", t) else t for t in toks]
                if "Page" in toks:                       # footer "Page N" printed on the last row's line
                    j = toks.index("Page")
                    toks = toks[:j] + toks[j + 2:]
                    ln = ln[:j] + ln[j + 2:]
                row = parse_numeric_line(toks, cur["k"])
                if row is None and cur["k"] is None:
                    row = parse_numeric_line(toks)
                if row:
                    if cur["k"] is None:
                        cur["k"] = len(row["votes"])
                    if first is None:
                        first = i
                        lead = len(row["ids"])
                        xs = [(w["x0"] + w["x1"]) / 2 for w in ln[lead:lead + len(row["votes"])]]
                        if not cur["candidates"]:
                            cur["candidates"] = candidate_names(lines, i, xs)
                    row["page"] = pno
                    cur["rows"].append(row)
                    continue
                allnum = [t.replace(",", "") for t in toks]
                if cur["k"] and all(NUM.match(t) for t in allnum):
                    sp = split_row([int(t) for t in allnum], cur["k"])
                    if sp:
                        near = [" ".join(w["text"] for w in lines[j]) for j in (i - 1, i + 1) if 0 <= j < len(lines)
                                and not any(NUM.match(w["text"].replace(",", "")) for w in lines[j])]
                        cur["summary"].append({"label": " ".join(near)[:80], "page": pno, "votes": sp[0], **sp[1]})
                        continue
                label = " ".join(t for t in toks if not NUM.match(t.replace(",", "")))
                nums = [int(t.replace(",", "")) for t in toks if NUM.match(t.replace(",", ""))]
                sp = split_row(nums, cur["k"]) if cur["k"] and len(nums) >= 3 else None
                if sp or (label and SUMMARY_RE.search(label) and len(nums) >= 3):
                    sp = sp or split_row(nums)
                    if not SUMMARY_RE.search(label):
                        label = " ".join([label] + [" ".join(w["text"] for w in lines[j]) for j in (i - 1, i + 1)
                                                    if 0 <= j < len(lines) and not any(NUM.match(w["text"]) for w in lines[j])])
                    cur["summary"].append({"label": label[:80], "page": pno, "nums": nums,
                                           **({"votes": sp[0], **sp[1]} if sp else {})})
                elif len(nums) >= 6 and len(nums) >= len(toks) - 2:
                    cur["bad_lines"] += 1
    if cur:
        tables.append(cur)
    return [t for t in tables if t["rows"] or t["summary"]]


def has_text(path, min_chars=200):
    import pdfplumber

    with pdfplumber.open(path) as pdf:
        n = 0
        for page in pdf.pages[:3]:
            t = page.extract_text() or ""
            n += len(re.findall(r"\d", t))
        return n >= min_chars


# ------------------------------------------------------------------ Excel (UP AE 2022 layout and similar)

class _Cell:
    def __init__(self, v):
        self.value = "" if v is None else v


class _Sheet:
    """The few xlrd sheet methods parse_xls uses, over an openpyxl worksheet (.xlsx files)."""
    def __init__(self, ws):
        self.name = ws.title
        self._rows = [[c for c in r] for r in ws.iter_rows(values_only=True)]
        self.nrows = len(self._rows)
        self.ncols = max((len(r) for r in self._rows), default=0)

    def row(self, r):
        return [_Cell(v) for v in self._rows[r]]

    def row_values(self, r):
        return [("" if v is None else (float(v) if isinstance(v, int) else v)) for v in self._rows[r]]


class _Book:
    def __init__(self, sheets):
        self._s = sheets

    def sheets(self):
        return self._s


def open_book(path):
    with open(path, "rb") as f:
        head = f.read(4)
    if head.startswith(b"PK"):
        import openpyxl
        wb = openpyxl.load_workbook(path, read_only=True, data_only=True)
        return _Book([_Sheet(ws) for ws in wb.worksheets])
    import xlrd
    return xlrd.open_workbook(path)


def _num(x):
    """A count from a spreadsheet cell: 12, 12.0, '12', '6+1' (= 7); None when empty or not a number."""
    if isinstance(x, (int, float)):
        return int(x)
    t = str(x).strip()
    if t in ("", "-"):
        return None
    if re.fullmatch(r"\d+(\s*\+\s*\d+)+", t):
        return sum(int(p) for p in re.split(r"\s*\+\s*", t))
    try:
        return int(float(t))
    except ValueError:
        return None


def parse_xls(path):
    """Workbook with one sheet per AC (UP 2022): header rows, then rows AC | PS no | PS name | electors | turnout M F O T | ...
    | per candidate: S.No | party | votes. Returns AC tables like parse_pdf_text (plus turnout by gender)."""
    book = open_book(path)
    out = []
    for sh in book.sheets():
        if sh.nrows < 6:
            continue
        hdr = None
        for r in range(min(12, sh.nrows)):
            vals = [str(c.value).strip() for c in sh.row(r)]
            if any("polling" in v.lower() for v in vals) and any("party" in v.lower() for v in [str(c.value) for c in sh.row(r + 1)]):
                hdr = r
                break
        if hdr is None:
            continue
        top = [str(c.value).strip() for c in sh.row(hdr)]
        sub = [str(c.value).strip() for c in sh.row(hdr + 1)]
        votes_cols = [j for j, v in enumerate(sub) if v.lower().startswith("votes")]
        names = []
        for j in votes_cols:
            nm = next((top[i] for i in (j - 2, j - 1, j) if 0 <= i < len(top) and top[i]), "")
            party = sub[j - 1] if j >= 1 else ""
            names.append(nm)
        rows = []
        party_by_col = {}
        for r in range(hdr + 2, sh.nrows):
            v = sh.row_values(r)
            if not v or v[0] in ("", None):
                continue
            if all(isinstance(x, float) and int(x) == i + 1 for i, x in enumerate(v[:6])):
                continue                                   # the column-number row under the header
            if isinstance(v[0], str) and not v[0].strip().replace(".", "").isdigit():
                if "total" in v[0].lower():
                    out_summary = v
                continue
            try:
                ps = str(v[1]).rstrip("0").rstrip(".") if isinstance(v[1], float) else str(v[1])
                votes = [_num(v[j]) or 0 for j in votes_cols]
            except (ValueError, IndexError):
                continue
            for j in votes_cols:
                if v[j - 1] and j not in party_by_col:
                    party_by_col[j] = str(v[j - 1])
            num = _num
            rows.append({"ids": [ps], "ps_name_raw": str(v[2]), "electors": num(v[3]), "turnout_m": num(v[4]),
                         "turnout_f": num(v[5]), "turnout_o": num(v[6]), "turnout": num(v[7]), "col8": num(v[8]),
                         "col9": num(v[9]), "votes": votes, "valid": sum(votes)})
        ac_no = None
        try:
            ac_no = int(float(sh.row_values(hdr + 3)[0]))
        except (ValueError, IndexError):
            m = re.match(r"\d+", sh.name)
            ac_no = int(m.group()) if m else None
        out.append({"ac_no": ac_no, "ac_name": str(sh.row_values(0)[0]).strip(), "sheet": sh.name, "electors": None,
                    "candidates": names, "parties": [party_by_col.get(j, "") for j in votes_cols], "rows": rows,
                    "header_top": top[:12], "header_sub": sub[:12], "summary": [], "k": len(votes_cols)})
    return out


def column_check(t):
    """Compare per-candidate sums of the station rows with the sheet's own 'Total EVM votes' row (independent of the row
    checksums: a misread that still satisfies its row sums shows up here). -> {"evm_row": bool, "match": bool, "diff": [...]}"""
    rows = [r for r in t["rows"] if "votes" in r]
    if not rows:
        return None
    k = max(len(r["votes"]) for r in rows)
    sums = [sum(r["votes"][j] for r in rows if len(r["votes"]) == k) for j in range(k)]
    valid = sum(r["valid"] for r in rows if len(r["votes"]) == k)
    evm = None
    for s in t.get("summary", []):
        if s.get("votes") and len(s["votes"]) == k and re.search(r"evm", s.get("label") or "", re.I):
            evm = s
            break
    if evm is None:                          # no labelled EVM row: a summary row whose valid equals the rows' valid sum
        evm = next((s for s in t.get("summary", []) if s.get("votes") and len(s["votes"]) == k and s.get("valid") == valid), None)
    if evm is None:                          # EVM = total polled - postal, when both rows were read
        sm = [s for s in t.get("summary", []) if s.get("votes") and len(s["votes"]) == k]
        tot = next((s for s in sm if re.search(r"total\s+votes\s+polled|votes\s+polled", s.get("label") or "", re.I)), None)
        post = next((s for s in sm if re.search(r"postal", s.get("label") or "", re.I)), None)
        if tot and post:
            evm = {"votes": [a - b for a, b in zip(tot["votes"], post["votes"])], "valid": tot["valid"] - post["valid"],
                   "label": "derived: total - postal"}
    if evm is None:
        return {"evm_row": False, "match": None, "rows_valid": valid}
    diff = [a - b for a, b in zip(sums, evm["votes"])]
    return {"evm_row": True, "match": not any(diff) and valid == evm.get("valid"), "diff": diff, "rows_valid": valid,
            "evm_valid": evm.get("valid")}


def quality(t):
    """Per-table quality numbers."""
    rows = t["rows"]
    ok = [r for r in rows if "votes" in r]
    return {"rows": len(rows), "rows_ok": len(ok), "k": t.get("k"), "bad_lines": t.get("bad_lines", 0),
            "candidates_named": sum(1 for c in t.get("candidates") or [] if c), "valid_sum": sum(r["valid"] for r in ok),
            "flags": {f: sum(1 for r in rows if f in (r.get("flags") or [])) for f in ("reread", "fixed_by_sum", "checksum")},
            "column_check": column_check(t)}
