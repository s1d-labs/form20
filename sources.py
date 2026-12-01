"""Where each state's Form 20 files are (recon 2026-12-02; map in sarthak's ecids repo form20/README.md).

One SOURCE = one (state, election) as published. `discover(get, post, src)` returns the file references of a source:
[{"url", "method", "data", "text", "row"}]; `get(url)` / `post(url, data)` return requests responses (or None) through the
task's session, so session-bound links (ASP.NET postbacks, Django CSRF) are downloaded in the same session.

kinds:
  links    fetch `pages`, take <a href> matching `file_re` (and `include` on link text + table row, minus `exclude`);
           `follow`: [{"href": re, "text": re}] = sub-pages to visit first (one level per entry, applied in order)
  urls     fixed file URLs
  pattern  `tpl.format(ac=n)` for n in `range`
  custom   a function in this file (`fn`)
"""
import html as htmlmod
import re
from urllib.parse import urljoin, urlsplit, urlunsplit, quote

from bs4 import BeautifulSoup

PDF_OR_XLS = r"\.(pdf|xlsx?)(\?|#|$)"
UP_AC = r"form[\s_-]*(no\.?\s*)?20|\b\d{1,3}\s*[-–—]\s*[A-Za-zऀ-ॿ]|\bAC\s*[-–]?\s*\d{1,3}|encore|परिणाम|प्रारूप[\s-]*20|फार्म[\s-]*20"


def S(id, state, election, kind, **kw):
    return {"id": id, "state": state, "election": election, "kind": kind, **kw}


SOURCES = [
    # --- Andhra Pradesh
    S("ap-ae2024", "Andhra Pradesh", "AE2024", "links", pages=["https://ceoandhra.nic.in/ceoap_new/ceo/Form20_AC%20-%202024.html"]),
    S("ap-ls2024", "Andhra Pradesh", "LS2024", "links", pages=["https://ceoandhra.nic.in/ceoap_new/ceo/Form20_PC%20-%202024.html",
                                                              "https://ceoandhra.nic.in/ceoap_new/ceo/General%20Elections-2024.html"],
      include=r"\bPC\b|form[\s-]*20", exclude=r"\bAC\.pdf"),
    # --- Arunachal Pradesh (LS 2024 = Part II only; AE 2024 links were 404 at recon)
    S("ar-ls2024-p2", "Arunachal Pradesh", "LS2024", "urls", part="II",
      urls=["http://164.100.149.171/form20ls/PC1.pdf", "http://164.100.149.171/form20ls/PC2.pdf"]),
    S("ar-ae2024", "Arunachal Pradesh", "AE2024", "links", pages=["https://ceoarunachal.nic.in/form20ae2024"], file_re=r"form20ae2024/.*\.pdf"),
    # --- Assam
    S("as-ae2026", "Assam", "AE2026", "links", pages=["https://ceoassam.nic.in/assembly/2026/Form_20/Form_20_AE_2026.html"],
      file_re=r"Form_20\.pdf$"),
    S("as-ls2024", "Assam", "LS2024", "links", pages=["https://ceoassam.nic.in/lok_sabha/2024/form20-Part_I_2024.html"],
      file_re=r"/Form20/.*\.pdf$"),
    # --- Bihar
    S("br-ae2025", "Bihar", "AE2025", "links", pages=["https://ceoelection.bihar.gov.in/BAGE2025_Form20.html"]),
    S("br-ls2024", "Bihar", "LS2024", "links", pages=["https://ceoelection.bihar.gov.in/GELS2024Form20_Part1_Part2.html"]),
    # --- Chhattisgarh
    S("ct-ae2023", "Chhattisgarh", "AE2023", "links", pages=["https://ceochhattisgarh.nic.in/both/Election23-24_Form_20.html"],
      file_re=r"2023Form20Hin/.*\.pdf$"),
    S("ct-ls2024", "Chhattisgarh", "LS2024", "links", pages=["https://ceochhattisgarh.nic.in/both/Election23-24_Form_20.html"],
      file_re=r"2024Form20Hin/.*\.pdf$"),
    # --- Goa (ASP.NET postback; viewer links are session-bound)
    S("ga-ls2024", "Goa", "LS2024", "custom", fn="goa", election_value="ELEPC16042024-1:PC:Y"),
    S("ga-ae2022", "Goa", "AE2022", "custom", fn="goa", election_value="ELEMUN20010222-1:AC:Y"),
    # --- Gujarat (one results page for every election; filter by the section heading)
    S("gj-ae2022", "Gujarat", "AE2022", "custom", fn="gujarat", want=r"(vidhan|assembly|legislative).{0,40}2022|2022.{0,40}(vidhan|assembly|legislative)"),
    S("gj-ls2024", "Gujarat", "LS2024", "custom", fn="gujarat", want=r"(lok\s*sabha|parliament).{0,40}2024|2024.{0,40}(lok\s*sabha|parliament)"),
    # --- Haryana (JSON API)
    S("hr-ae2024", "Haryana", "AE2024", "custom", fn="haryana", election_type=3, year="2024"),
    S("hr-ls2024", "Haryana", "LS2024", "custom", fn="haryana", election_type=2, year="2024"),
    # --- Himachal Pradesh (DNS failed at recon; try the home page)
    S("hp-any", "Himachal Pradesh", "LS2024+AE2022", "links", pages=["https://ceohimachal.gov.in/"],
      follow=[{"href": r".", "text": r"form[\s-]*20|result"}]),
    # --- Jharkhand
    S("jh-ls2024", "Jharkhand", "LS2024", "links", pages=["https://ceo.jharkhand.gov.in/AllForm20LS2024/Form20LS2024.html"]),
    S("jh-ae2024", "Jharkhand", "AE2024", "links", pages=["https://ceo.jharkhand.gov.in/Form20_GLVS2024/Form20/Form20_VS_2024.html"]),
    # --- Karnataka (gallery pages; AC name in the table row)
    S("ka-ls2024", "Karnataka", "LS2024", "links", pages=["https://ceo.karnataka.gov.in/327/_gallery_/en"], file_re=r"/uploads/.*\.pdf",
      include=r"\|\s*\d{1,3}\s*-.*\.pdf"),
    S("ka-ae2023", "Karnataka", "AE2023", "links", pages=["https://ceo.karnataka.gov.in/338/_gallery_/en"], file_re=r"/uploads/.*\.pdf",
      include=r"\|\s*\d{1,3}\s*-.*\.pdf"),
    # --- Kerala (PDFs gave 403 at recon)
    S("kl-ls2024", "Kerala", "LS2024", "links", pages=["https://www.ceo.kerala.gov.in/content/generalelection2024lacwiseresults"],
      follow=[{"href": r"boothwise-result-2024", "text": r"."}], file_re=r"LAC_WISE_RESULTS/.*\.pdf"),
    S("kl-ae2026", "Kerala", "AE2026", "links", pages=["https://www.ceo.kerala.gov.in/legislative-assembly-2026/boothwise-results"],
      file_re=r"form-20/.*\.pdf"),
    # --- Madhya Pradesh
    S("mp-ls2024", "Madhya Pradesh", "LS2024", "pattern", tpl="https://ceoelection.mp.gov.in/Election2024/FORM20AC/FORM20_AC_{ac}.pdf",
      range=[1, 230]),
    S("mp-ae2023", "Madhya Pradesh", "AE2023", "custom", fn="mp_ae2023"),
    # --- Maharashtra
    S("mh-ls2024", "Maharashtra", "LS2024", "links", pages=["https://ceoelection.maharashtra.gov.in/ceo/Form20-PC-Election-2024.aspx"],
      file_re=r"/form20/LS2024/.*\.pdf"),
    S("mh-ae2024", "Maharashtra", "AE2024", "links", pages=["https://ceoelection.maharashtra.gov.in/ceo/Form20-AC-Election-2024.aspx"],
      follow=[{"href": r"^https?://(?!ceoelection\.maharashtra)[a-z0-9.-]+\.(gov|nic)\.in", "text": r"."},
              {"href": r"form-?20|result|election|vidhan", "text": r"form[\s-]*20|result|निकाल|vidhan|assembly|2024", "optional": True}],
      file_re=r"s3waas\.gov\.in/.*\.pdf", include=UP_AC, exclude=r"expenditure|affidavit|खर्च|शपथ"),
    # --- Manipur
    S("mn-ls2024", "Manipur", "LS2024", "links", pages=["https://ceomanipur.nic.in/ResultSheets/LokSabhaElection/ge2024resultsheet.aspx"], file_re=r"/2024/Form.*\.pdf"),
    S("mn-ae2022", "Manipur", "AE2022", "links", pages=["https://ceomanipur.nic.in/ResultSheets/StateLegislativeAssembly/2022/results.aspx"], file_re=r"/2022/\d+\.pdf"),
    # --- Meghalaya
    S("ml-ls2024", "Meghalaya", "LS2024", "links", pages=["https://ceomeghalaya.nic.in/electionconducted/ls2024/form20.html"], file_re=r"/form_20/.*\.pdf"),
    S("ml-ae2023", "Meghalaya", "AE2023", "links", pages=["https://ceomeghalaya.nic.in/electionconducted/mla2023/form20.html"], file_re=r"/form20/.*\.pdf"),
    # --- Mizoram (LS 2024 = Part II only; AE 2023 index link is dead, files are served)
    S("mz-ls2024-p2", "Mizoram", "LS2024", "urls", part="II",
      urls=["https://ceo.mizoram.gov.in/storage/election-results/2024%20LOK%20SABHA/ELECTION_2024_Form%2020_4.pdf"]),
    S("mz-ae2023", "Mizoram", "AE2023", "pattern", tpl="https://ceo.mizoram.gov.in/storage/form_20/Form20-S16_ac_no{ac}.pdf", range=[1, 40]),
    # --- Nagaland (Django form; LS 2024 = Part II only)
    S("nl-ae2023", "Nagaland", "AE2023", "custom", fn="nagaland", category="NLA", year="2023"),
    S("nl-ls2024-p2", "Nagaland", "LS2024", "custom", fn="nagaland", category="LS", year="2024", part="II"),
    # --- Odisha
    S("od-ls2024", "Odisha", "LS2024", "pattern", tpl="https://ceoodisha.nic.in/repo/docs/form20_2024/loksabha/{ac:03d}.pdf", range=[1, 147]),
    S("od-ae2024", "Odisha", "AE2024", "pattern", tpl="https://ceoodisha.nic.in/repo/docs/form20_2024/vidhansabha/{ac:03d}.pdf", range=[1, 147]),
    # --- Punjab
    S("pb-ls2024", "Punjab", "LS2024", "links", pages=["https://ceopunjab.gov.in/pcform20?year=46"], file_re=r"DownLoadDocument\?.*q=formRes"),
    S("pb-ae2022", "Punjab", "AE2022", "links", pages=["https://ceopunjab.gov.in/acform20?year=37"], file_re=r"DownLoadDocument\?.*q=formRes"),
    # --- Rajasthan
    S("rj-ls2024", "Rajasthan", "LS2024", "pattern",
      tpl="https://election.rajasthan.gov.in/Lok_Sabha_Election_2024/ElectionResults/Form20/Form20-{ac}.pdf", range=[1, 200]),
    S("rj-ae2023", "Rajasthan", "AE2023", "pattern",
      tpl="https://election.rajasthan.gov.in/State_Assembly_Election_2023/ElectionResults/Form20/Form20-{ac}.pdf", range=[1, 200]),
    # --- Sikkim (district bundles; LS 2024 = Part II only)
    S("sk-ae2024", "Sikkim", "AE2024", "custom", fn="sikkim", eid=4, type="Assembly"),
    S("sk-ls2024-p2", "Sikkim", "LS2024", "custom", fn="sikkim", eid=4, type="Parlimentary", part="II"),
    # --- Tamil Nadu
    S("tn-ls2024", "Tamil Nadu", "LS2024", "links", pages=["https://www.elections.tn.gov.in/GELS2024_Form20.aspx"],
      file_re=r"GELS2024_Form20/Form20/.*\.pdf"),
    S("tn-ae2026", "Tamil Nadu", "AE2026", "links", pages=["https://www.elections.tn.gov.in/Form20_TNLA2026.aspx"],
      file_re=r"Form20_TNLA2026/.*\.pdf"),
    # --- Telangana
    S("tg-ls2024", "Telangana", "LS2024", "links", pages=["https://ceotelangana.nic.in/HOP-2024/INDEX_2024.html"], file_re=r"Form-20/.*\.pdf"),
    S("tg-ae2023", "Telangana", "AE2023", "links", pages=["https://ceotelangana.nic.in/GE_2023/FORM-20/INDEX.html"]),
    # --- Tripura (one state-wide AE file; LS 2024 = Part II only)
    S("tr-ae2023", "Tripura", "AE2023", "urls", urls=["https://ceotripura.nic.in/sites/default/files/2024-01/Form20AE%25202023.pdf"]),
    S("tr-ls2024-p2", "Tripura", "LS2024", "urls", part="II", urls=["https://ceotripura.nic.in/sites/default/files/2025-04/Form20_PC0102.pdf"]),
    # --- Uttarakhand
    S("uk-ls2024", "Uttarakhand", "LS2024", "links",
      pages=["https://ceo.uk.gov.in/document-category/form-20-loksabha-2024-ac-wise/"] +
            [f"https://ceo.uk.gov.in/document-category/form-20-loksabha-2024-ac-wise/page/{n}/" for n in range(2, 9)],
      file_re=r"s3waas\.gov\.in/.*\.pdf"),
    S("uk-ae2022", "Uttarakhand", "AE2022", "links", pages=["https://election.uk.gov.in/CEO-Website/VidhanSabha2022/Form20/form20_2022.htm"]),
    # --- Uttar Pradesh
    S("up-ls2024", "Uttar Pradesh", "LS2024", "links", pages=["https://ceouttarpradesh.nic.in/Form20_2024.aspx"],
      follow=[{"href": r"^https?://[a-z0-9-]+\.nic\.in/(?!.*\.pdf)", "text": r".", "keep_files": True},
              {"href": r"form-?20|from-20|format-20|draft-20|result|election", "text": r"form[\s-]*20|result|परिणाम|lok\s*sabha|2024",
               "optional": True}],
      file_re=r"s3waas\.gov\.in/.*\.pdf", include=UP_AC, exclude=r"expenditure|affidavit|व्यय|शपथ|nomination"),
    S("up-ae2022", "Uttar Pradesh", "AE2022", "custom", fn="up_ae", year="2022"),
    # --- West Bengal
    S("wb-ae2026", "West Bengal", "AE2026", "links", pages=["https://ceowestbengal.wb.gov.in/Candidate/939"], file_re=r"Form20/.*\.pdf"),
    S("wb-ls2024", "West Bengal", "LS2024", "links", pages=["https://ceowestbengal.wb.gov.in/Candidate/164"], file_re=r"GE2024/Form.?20.*\.pdf"),
    # --- Union Territories
    S("dl-ls2024", "NCT of Delhi", "LS2024", "links", pages=["https://ceodelhi.gov.in/Final_Result_Sheet_Form20_Lok_Sabha_Election_2024.aspx"],
      file_re=r"Form21EDetailsLS2024\.aspx\?|FORM_20_2024/.*\.pdf"),
    S("dl-ae2025", "NCT of Delhi", "AE2025", "links", pages=["https://www.ceodelhi.gov.in/PSWiseVotersAss2025.aspx"],
      file_re=r"Form20DetailsAss-2025\.aspx\?|FORM20_2025/.*\.pdf"),
    S("py-ls2024", "Puducherry", "LS2024", "urls",
      urls=["https://ceopuducherry.py.gov.in/admin/stationwisevotes/202411280659581799131692.pdf"]),
    S("py-ae2026", "Puducherry", "AE2026", "urls",
      urls=["https://ceopuducherry.py.gov.in/admin/stationwisevotes/202605111333321182079393.pdf"]),
    S("ch-ls2024", "Chandigarh", "LS2024", "urls",
      urls=["https://ceochandigarh.gov.in/cadmin/uploads/filemanagers/FORM_20N_FINAL_GELS-2024.pdf"]),
    S("dd-ls2024", "Dadra & Nagar Haveli and Daman & Diu", "LS2024", "urls",
      urls=["https://ceodaman.nic.in/form-20/DMN-%202024-Form%20-20%20Final%20Result%20Sheet.pdf",
            "https://ceodaman.nic.in/form-20/Final_Result_form_20_DNH.pdf"]),
    S("ld-ls2024", "Lakshadweep", "LS2024", "links", pages=["https://ceolakshadweep.gov.in/Users/final_result_sheet_2024"],
      file_re=r"download_pdf/"),
    S("an-ls2024", "Andaman & Nicobar Islands", "LS2024", "links", pages=["https://www.ceoandaman.nic.in/election/index.php"],
      file_re=r"\.pdf", include=r"form\s*-?\s*20"),
]

BY_ID = {s["id"]: s for s in SOURCES}


# ------------------------------------------------------------------ helpers

def clean_url(base, href):
    href = htmlmod.unescape(href or "").strip().replace("\\", "/")
    if not href or href.startswith(("javascript:", "mailto:", "#", "tel:")):
        return None
    u = urljoin(base, href)
    p = urlsplit(u)
    path = p.path.replace("/index.php/sites/", "/sites/")              # Tripura's broken listing prefix
    path = quote(path, safe="/%:@!$&'()*+,;=-._~")                       # spaces and the like
    return urlunsplit((p.scheme, p.netloc, path, p.query, ""))


def anchors(base, page_html):
    """[(url, link text, row text)] for every <a href> (row = the enclosing table row, list item or paragraph)."""
    soup = BeautifulSoup(page_html, "html.parser")
    out = []
    for a in soup.find_all("a", href=True):
        u = clean_url(base, a["href"])
        if not u:
            continue
        text = " ".join(a.get_text(" ").split()) or a.get("title", "")
        row_el = a.find_parent(["tr", "li", "p"])
        row = " ".join(row_el.get_text(" ").split())[:400] if row_el else ""
        out.append((u, text[:300], row))
    return out


def _match(rx, s):
    return re.search(rx, s or "", re.I) is not None


def discover_links(get, src, log):
    file_re = src.get("file_re", PDF_OR_XLS)
    inc, exc = src.get("include"), src.get("exclude")
    pages = list(src["pages"])
    files, seen_pages = {}, set()

    def take(base, html_text):
        for u, text, row in anchors(base, html_text):
            if not _match(file_re, u):
                continue
            ctx = f"{text} | {row}"
            if inc and not _match(inc, ctx):
                continue
            if exc and _match(exc, ctx):
                continue
            files.setdefault(u, {"url": u, "method": "GET", "data": None, "text": text, "row": row, "from": base})

    level = []
    for p in pages:
        r = get(p)
        if r is None or r.status_code != 200:
            log(f"page {p}: {getattr(r, 'status_code', 'no answer')}")
            continue
        seen_pages.add(p)
        level.append((p, r.text))
        take(p, r.text)
    for step in src.get("follow", []):
        nxt = []
        for base, h in level:
            for u, text, row in anchors(base, h):
                if u in seen_pages or _match(file_re, u) or not _match(step["href"], u) or not _match(step["text"], f"{text} {row}"):
                    continue
                seen_pages.add(u)
                r = get(u)
                if r is None or r.status_code != 200 or "html" not in r.headers.get("content-type", "html"):
                    log(f"sub-page {u}: {getattr(r, 'status_code', 'no answer')}")
                    continue
                nxt.append((u, r.text))
                take(u, r.text)
        if step.get("optional"):
            level = level + nxt
        else:
            level = nxt
    return list(files.values())


# ------------------------------------------------------------------ custom sources

def _hidden(h):
    soup = BeautifulSoup(h, "html.parser")
    d = {}
    for i in soup.find_all("input"):
        if i.get("name") and i.get("type", "").lower() == "hidden":
            d[i["name"]] = i.get("value", "")
    return d


def _options(h, name):
    soup = BeautifulSoup(h, "html.parser")
    sel = soup.find("select", attrs={"name": name})
    if not sel:
        return []
    return [(o.get("value", ""), " ".join(o.get_text(" ").split())) for o in sel.find_all("option")]


def _select_names(h):
    soup = BeautifulSoup(h, "html.parser")
    return [s.get("name") for s in soup.find_all("select") if s.get("name")]


def postback(post, url, h, target, values, extra=None):
    d = _hidden(h)
    d.update({"__EVENTTARGET": target, "__EVENTARGUMENT": ""})
    d.update(values)
    d.update(extra or {})
    return post(url, d)


def up_ae(get, post, src, log):
    url = "https://ceouttarpradesh.nic.in/rollpdf/form20.aspx"
    Y, D = "ctl00$ContentPlaceHolder1$DropDownList2", "ctl00$ContentPlaceHolder1$DropDownList1"
    r = get(url)
    if r is None or r.status_code != 200:
        raise RuntimeError("UP form20.aspx did not load")
    r = postback(post, url, r.text, Y, {Y: src["year"], D: "Select District"})
    h = r.text
    out = {}
    for val, name in _options(h, D)[1:]:
        r2 = postback(post, url, h, D, {Y: src["year"], D: val})
        if r2 is None or r2.status_code != 200:
            log(f"district {name}: no answer")
            continue
        for u, text, row in anchors(url, r2.text):
            if _match(PDF_OR_XLS, u) and "Form20" in u:
                out.setdefault(u, {"url": u, "method": "GET", "data": None, "text": text, "row": f"{name} | {row}"})
    return list(out.values())


def haryana(get, post, src, log):
    base = "https://ceoharyana.gov.in"
    r = post(base + "/WebCMS/GetYearListByElectionType", {"ElectionType": src["election_type"]})
    years = r.json() if r is not None and r.status_code == 200 else []
    ids = [y.get("YearId") for y in years if str(src["year"]) in str(y.get("YearName", ""))]
    if not ids:
        raise RuntimeError(f"Haryana: no year {src['year']} for type {src['election_type']}: {str(years)[:200]}")
    out = []
    for yid in ids:
        r = post(base + "/WebCMS/FindBoothWiseResult", {"electionType": src["election_type"], "yearId": yid})
        rows = r.json() if r is not None and r.status_code == 200 else []
        if isinstance(rows, dict):
            rows = rows.get("data") or rows.get("Data") or []
        for x in rows:
            fn = x.get("FileName") or x.get("fileName")
            if not fn:
                continue
            u = clean_url(base + "/BoothWiseResult/", fn)
            out.append({"url": u, "method": "GET", "data": None,
                        "text": f"{x.get('AssemblyConstituencyId', '')}-{x.get('AssemblyConstituencyName', '')}",
                        "row": f"{x.get('DistrictName', '')} | {x}"[:400]})
    return out


def gujarat(get, post, src, log):
    """The results page lists every election in sections; keep ViewFile links whose section heading matches `want`."""
    url = "https://ceo.gujarat.gov.in/Home/ElectionResult"
    r = get(url)
    if r is None or r.status_code != 200:
        raise RuntimeError("Gujarat results page did not load")
    soup = BeautifulSoup(r.text, "html.parser")
    out = {}
    for a in soup.find_all("a", href=True):
        u = clean_url(url, a["href"])
        if not u or "ViewFile" not in u:
            continue
        heads = []
        for el in a.find_all_previous(["h1", "h2", "h3", "h4", "h5", "button", "th", "caption", "legend"], limit=6):
            heads.append(" ".join(el.get_text(" ").split()))
        sect = " || ".join(heads)
        card = a.find_parent(["div"], class_=re.compile("card|panel|tab-pane|collapse|accordion", re.I))
        ctx = (card.get("id", "") + " " + " ".join(card.get_text(" ").split())[:300]) if card else ""
        if not (_match(src["want"], sect) or _match(src["want"], ctx)):
            continue
        tr = a.find_parent("tr")
        row = " ".join(tr.get_text(" ").split())[:400] if tr else ""
        out.setdefault(u, {"url": u, "method": "GET", "data": None, "text": " ".join(a.get_text(" ").split()), "row": row,
                           "section": sect[:300]})
    if not out:
        raise RuntimeError("Gujarat: no ViewFile link matched the section filter")
    return list(out.values())


def goa(get, post, src, log):
    url = "https://ceogoa.nic.in/appln/UIL/Form20n21.aspx?UOlevK=Qb25UcGilDg="
    E, A, B = "ctl00$Main$drpElection", "ctl00$Main$drpAC", "ctl00$Main$btniSearch"
    r = get(url)
    if r is None or r.status_code != 200:
        raise RuntimeError("Goa page did not load")
    r = postback(post, url, r.text, E, {E: src["election_value"]})
    h = r.text
    out = {}
    for val, name in _options(h, A):
        if not val or val in ("0", "-1") or "select" in name.lower():
            continue
        r2 = postback(post, url, h, "", {E: src["election_value"], A: val}, {B: "Search"})
        if r2 is None or r2.status_code != 200:
            log(f"Goa {name}: no answer")
            continue
        for u, text, row in anchors(url, r2.text):
            if "Viewer.aspx" in u and "Form20" in u:
                out.setdefault(u, {"url": u, "method": "GET", "data": None, "text": f"{val}-{name}", "row": f"{text} | {row}"})
        h = r2.text
    return list(out.values())


def mp_ae2023(get, post, src, log):
    url = "https://ceoelection.mp.gov.in/AssemblyElection2023.aspx"
    r = get(url)
    if r is None or r.status_code != 200:
        raise RuntimeError("MP AE 2023 page did not load")
    h = r.text
    names = _select_names(h)
    dist = next((n for n in names if "ddlDist" in n), None)
    acn = next((n for n in names if "ddlAC" in n), None)
    if not dist or not acn:
        raise RuntimeError(f"MP: selects not found: {names}")
    out = {}
    for dval, dname in _options(h, dist):
        if not dval or dval in ("0", "-1") or "select" in dname.lower():
            continue
        rd = postback(post, url, h, dist, {dist: dval})
        if rd is None or rd.status_code != 200:
            continue
        hd = rd.text
        btn = next((i.get("name") for i in BeautifulSoup(hd, "html.parser").find_all("input")
                    if "btnForm20" in (i.get("name") or "")), None)
        for aval, aname in _options(hd, acn):
            if not aval or aval in ("0", "-1") or "select" in aname.lower():
                continue
            ra = postback(post, url, hd, acn, {dist: dval, acn: aval})
            if ra is None or ra.status_code != 200:
                continue
            ha = ra.text
            found = [(u, t, rw) for u, t, rw in anchors(url, ha) if "Form20" in u and u.lower().endswith(".pdf")]
            if btn:
                rb = postback(post, url, ha, "", {dist: dval, acn: aval}, {btn: "Form 20"})
                if rb is not None and rb.status_code == 200:
                    found += [(u, t, rw) for u, t, rw in anchors(url, rb.text) if "Form20" in u and u.lower().endswith(".pdf")]
                    if rb.url.lower().endswith(".pdf"):
                        found.append((rb.url, aname, ""))
            for u, t, rw in found:
                out.setdefault(u, {"url": u, "method": "GET", "data": None, "text": f"{aval}-{aname}", "row": f"{dname} | {t}"})
    return list(out.values())


def nagaland(get, post, src, log):
    url = "https://ceo.nagaland.gov.in/election-archive"
    r = get(url)
    if r is None or r.status_code != 200:
        raise RuntimeError("Nagaland archive did not load")
    tok = _hidden(r.text).get("csrfmiddlewaretoken", "")
    r = post(url, {"csrfmiddlewaretoken": tok, "election_category": src["category"], "election_type": "G", "year": src["year"]})
    if r is None or r.status_code != 200:
        raise RuntimeError("Nagaland list did not load")
    soup = BeautifulSoup(r.text, "html.parser")
    out = []
    for f in soup.find_all("form"):
        idi = f.find("input", attrs={"name": "id"})
        if not idi:
            continue
        label = " ".join(f.find_parent(["tr", "li", "div"]).get_text(" ").split())[:300] if f.find_parent(["tr", "li", "div"]) else ""
        if not re.search(r"form\s*-?\s*20|result", label, re.I):
            continue
        t = (f.find("input", attrs={"name": "csrfmiddlewaretoken"}) or {}).get("value", tok)
        out.append({"url": url, "method": "POST", "data": {"csrfmiddlewaretoken": t, "id": idi.get("value"), "download": ""},
                    "text": label[:200], "row": label})
    return out


def sikkim(get, post, src, log):
    """The Form 20 list is an AJAX fragment of the election page: open the page first (session), then ask like the page does."""
    page = f"https://ceo.sikkim.gov.in/Election/ElectionDetails?EleID={src['eid']}&Election=Form%2020"
    r = get(page)
    if r is None or r.status_code != 200:
        raise RuntimeError("Sikkim election page did not load")
    out = {}
    for u, text, row in anchors(page, r.text):
        if _match(r"UploadedFiles/Form20" + src["type"][:4], u):
            out.setdefault(u, {"url": u, "method": "GET", "data": None, "text": text, "row": row})
    frag = f"https://ceo.sikkim.gov.in/Election/Form20Details?EID={src['eid']}&Type={src['type']}"
    r = get(frag, headers={"X-Requested-With": "XMLHttpRequest", "Referer": page})
    if r is not None and r.status_code == 200:
        for u, text, row in anchors(frag, r.text):
            if _match(PDF_OR_XLS, u):
                out.setdefault(u, {"url": u, "method": "GET", "data": None, "text": text, "row": row})
    else:
        log(f"fragment: {getattr(r, 'status_code', None)}")
    return list(out.values())


CUSTOM = {"sikkim": sikkim, "up_ae": up_ae, "haryana": haryana, "gujarat": gujarat, "goa": goa, "mp_ae2023": mp_ae2023, "nagaland": nagaland}


def discover(get, post, src, log=print):
    k = src["kind"]
    if k == "links":
        return discover_links(get, src, log)
    if k == "urls":
        return [{"url": u, "method": "GET", "data": None, "text": "", "row": ""} for u in src["urls"]]
    if k == "pattern":
        a, b = src["range"]
        return [{"url": src["tpl"].format(ac=n), "method": "GET", "data": None, "text": f"AC {n}", "row": "", "ac": n}
                for n in range(a, b + 1)]
    if k == "custom":
        return CUSTOM[src["fn"]](get, post, src, log)
    raise ValueError(k)
