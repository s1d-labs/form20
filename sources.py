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


UP_LS2024_DISTRICT_PAGES = ['https://affidavitarchive.eci.nic.in/', 'https://saharanpur.nic.in/election/lok-sabha-general-election-2024/', 'https://muzaffarnagar.nic.in/general-election-2024-format-20/', 'https://meerut.nic.in/loksabha24prarup20-1/', 'https://ghaziabad.nic.in/en/lok-sabha-general-election-2024-format-20-part-1/', 'https://bulandshahar.nic.in/from-20/', 'https://gbnagar.nic.in/27948-2/', 'https://bagpat.nic.in/lok-sabha-general-election-2024-draft-20-part-1-11-baghpat-lok-sabha-assembly-wise/', 'https://agra.nic.in/lok-sabha-general-election-2024-form-20-part-1/', 'https://aligarh.nic.in/loksabha-general-election-form-20-part-1-2/', 'https://mathura.nic.in/lok-sabha-general-election-2024-format-20-part-1/', 'https://firozabad.nic.in/general-election-2024-form-20-ac-wise/', 'https://etah.nic.in/loksabha-general-election-2024-form-20-part-1/', 'https://hathras.nic.in/deo-hathras/', 'https://bareilly.nic.in/assembly-constituency-wise-form-20/', 'https://budaun.nic.in/document-category/election/page/2/', 'https://shahjahanpur.nic.in/deo-portal/', 'https://pilibhit.nic.in/deo-portal/', 'https://moradabad.nic.in/loksabha-ge-2024-praroop-20-bhaag-1/', 'https://rampur.nic.in/document-category/district-election-office-rampur/', 'https://bijnor.nic.in/%E0%A4%B5%E0%A4%BF%E0%A4%A7%E0%A4%BE%E0%A4%A8%E0%A4%B8%E0%A4%AD%E0%A4%BE-%E0%A4%B5%E0%A4%BE%E0%A4%B0-%E0%A4%B2%E0%A5%8B%E0%A4%95%E0%A4%B8%E0%A4%AD%E0%A4%BE-%E0%A4%B8%E0%A4%BE%E0%A4%AE%E0%A4%BE/', 'https://amroha.nic.in/2024_form_20/', 'https://kanpurnagar.nic.in/form-20-ge-loksabha-2024/', 'https://kanpurdehat.nic.in/general-election-2024-format-20-part-1/', 'https://etawah.nic.in/loksabha-election-result-form-20/', 'https://farrukhabad.nic.in/loksabha-general-election-praroop-20-part-1/', 'https://kannauj.nic.in/lok-sabha-general-election-2024-form-20/', 'https://prayagraj.nic.in/list2024/', 'https://fatehpur.nic.in/lok-sabha-general-election-2024-election-result-form-20/', 'https://jhansi.nic.in/deo-portal/form-20-general-election-lok-sabha-2024/', 'https://lalitpur.nic.in/en/deo/', 'https://hamirpur.nic.in/lok-sabha-general-election-2024-part1/', 'https://banda.nic.in/deo-portal/', 'https://chitrakoot.nic.in/deo-portal/', 'https://varanasi.nic.in/form-20/', 'https://jaunpur.nic.in/lok-sabha-general-election-2024-praroop-20part-2/', 'https://ghazipur.nic.in/lok-sabha-general-election-2024-form-20-part-1/', 'https://chandauli.nic.in/general-election-lok-sabha-2024-form-20/', 'https://mirzapur.nic.in/79-mirzapur-lok-sabha-election-2024-form-20-part-1/', 'https://sonbhadra.nic.in/80-robertsganj-sc-lok-sabha-general-election-2024-summary-of-election-expenditure-statement-part-i-to-part-iv-and-schedule-1-to-11/', 'https://bhadohi.nic.in/lok-sabha-general-election-2024-counting-result/', 'https://azamgarh.nic.in/lok-sabha-general-election-2024-draft-20-part-1/', 'https://mau.nic.in/%e0%a4%aa%e0%a5%8d%e0%a4%b0%e0%a4%be%e0%a4%b0%e0%a5%82%e0%a4%aa-20-%e0%a4%b2%e0%a5%8b%e0%a4%95-%e0%a4%b8%e0%a4%ad%e0%a4%be-%e0%a4%b8%e0%a4%be%e0%a4%ae%e0%a4%be%e0%a4%a8%e0%a5%8d%e0%a4%af-%e0%a4%a8/', 'https://ballia.nic.in/lok-sabha-general-election-2024-form-20-part-1/', 'https://gorakhpur.nic.in/lokhsabh-general-election-2024-form-20/', 'https://maharajganj.nic.in/lok-sabha-general-election-2024-form-20-part-1/', 'https://deoria.nic.in/details-of-assembly-wise-form-20-part-1-after-counting-of-votes-of-lok-sabha-general-election-2024/', 'https://kushinagar.nic.in/supplementary-list-3/', 'https://basti.nic.in/lok-sabha-samanya-nirvachan-2024-form-20/', 'https://siddharthnagar.nic.in/lok-sabha-general-election-2024-draft-20-part-1/', 'https://sknagar.nic.in/forms/', 'https://lucknow.nic.in/form-20-final-result-sheet-election-to-the-house-of-parliament-constituency/', 'https://unnao.nic.in/general-lok-sabha-election-2024-33-unnao-form-20/', 'https://raebareli.nic.in/lok-sabha-general-election-2024-praroop-20-part-1/', 'https://sitapur.nic.in/lok-sabha-general-election-2024-draft-20-part-1/', 'https://kheri.nic.in/%e0%a4%b2%e0%a5%8b%e0%a4%95-%e0%a4%b8%e0%a4%ad%e0%a4%be-%e0%a4%b8%e0%a4%be%e0%a4%ae%e0%a4%be%e0%a4%a8%e0%a5%8d%e0%a4%af-%e0%a4%a8%e0%a4%bf%e0%a4%b0%e0%a5%8d%e0%a4%b5%e0%a4%be%e0%a4%9a%e0%a4%a8-2024/', 'https://gonda.nic.in/lok-sabha-general-election-2024-form_20-part_1/', 'https://bahraich.nic.in/hi/format-20-part-i-2024/', 'https://balrampur.nic.in/lok-sabha-general-election-2024-58-sharawasti-parliamentary-constituency-form_20-part_1/', 'https://ayodhya.nic.in/deo-portal/loksabha-genaral-election-2024-form-20-part-1/', 'https://sultanpur.nic.in/lok-sabha-general-election-2024-praroop-20part-1/', 'https://barabanki.nic.in/loksabha-genaral-election-2024-form-20-part-1/', 'https://ambedkarnagar.nic.in/result-lok-sabha-general-election-2024-form-20/', 'https://kasganj.nic.in/deo-portal-kasganj/', 'https://amethi.nic.in/form-20-lok-sabha-election-2024/', 'https://hapur.nic.in/lok-sabha-general-election-2024-format-20-part-1/', 'https://shamli.nic.in/lok-sabha-general-election-2024-format-20-part-1/', 'https://sambhal.nic.in/form-20/']
UP_LS2024_DIRECT_PDFS = ['https://cdn.s3waas.gov.in/s3f718499c1c8cef6730f9fd03c8125cab/uploads/2024/09/2024091311.pdf', 'https://cdn.s3waas.gov.in/s369adc1e107f7f7d035d7baf04342e1ca/uploads/2024/09/2024091784.pdf', 'https://cdn.s3waas.gov.in/s34c5bde74a8f110656874902f07378009/uploads/2025/03/2025030332.pdf', 'https://cdn.s3waas.gov.in/s311b9842e0a271ff252c1903e7132cd68/uploads/2024/09/2024091395.pdf', 'https://cdn.s3waas.gov.in/s338af86134b65d0f10fe33d30dd76442e/uploads/2024/09/2024091341.pdf']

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
    S("gj-ae2022", "Gujarat", "AE2022", "custom", fn="gujarat", year="2022", house="AE"),
    S("gj-ls2024", "Gujarat", "LS2024", "custom", fn="gujarat", year="2024", house="LS"),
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
    # the CEO index page refuses the runners and the proxies; its district links (taken 2026-12-02) are the start pages
    S("up-ls2024", "Uttar Pradesh", "LS2024", "links", pages=UP_LS2024_DISTRICT_PAGES,
      follow=[{"href": r"form-?20|from-20|format-20|draft-20|result|election", "text": r"form[\s-]*20|result|परिणाम|lok\s*sabha|2024",
               "optional": True}],
      file_re=r"s3waas\.gov\.in/.*\.pdf", include=UP_AC, exclude=r"expenditure|affidavit|व्यय|शपथ|nomination"),
    # districts whose pages list "Khair – 71", "343 Atrauliya", "43 Siwalkhas" (UP_AC wants "71 - Khair"): found 3 Dec 2026
    S("up-ls2024-b", "Uttar Pradesh", "LS2024", "links",
      pages=[u for u in UP_LS2024_DISTRICT_PAGES if re.search(r"//(aligarh|amroha|azamgarh|ballia|banda|basti|bijnor|ghaziabad|hamirpur|jhansi|kannauj|"
             r"kanpurdehat|maharajganj|meerut|mirzapur|sknagar|sonbhadra|unnao)\.nic\.in", u)],
      file_re=r"s3waas\.gov\.in/.*/uploads/(2024/(0[6-9]|1[0-2])|2025/\d\d)/.*\.pdf", include=r"(?<!\d)\d{1,3}(?!\d)|form[\s-]*s?\s*20|प्रारूप[\s-]*20",
      exclude=r"expenditure|affidavit|व्यय|शपथ|nomination|ganga|calendar|tender|census|transfer|holiday|form[\s-]*(9|10|11|11a|11b)\b|\bparty\b|independent|minutes|press release"),
    # found 3 Dec 2026: link text is the bare AC number (Mumbai Suburban), and two Washim ACs
    S("mh-ae2024-b", "Maharashtra", "AE2024", "links", pages=['https://mumbaisuburban.gov.in/election-2024/', 'https://washim.gov.in/en/notice/assembly-general-election-2024-form-20-33-risod-constituency/', 'https://washim.gov.in/en/notice/assembly-general-election-2024-form-20-form-20-34-washim-sc-constituency/'],
      file_re=r"s3waas\.gov\.in/.*/uploads/2024/12/.*\.pdf", include=r"^\s*1[5-7]\d\s*\||Form\s*[-–]?\s*20\s*-\s*3[34]\b"),
    S("up-ls2024-pdfs", "Uttar Pradesh", "LS2024", "urls", urls=UP_LS2024_DIRECT_PDFS),   # districts whose CEO link is a PDF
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
    if not seen_pages:
        raise RuntimeError("no index page answered: " + "; ".join(str(x) for x in pages)[:200])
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
    """One results page with an accordion per election: heading = year, table head says Assembly or Parliament."""
    url = "https://ceo.gujarat.gov.in/Home/ElectionResult"
    r = get(url, timeout=(20, 240))
    if r is None or r.status_code != 200:
        raise RuntimeError("Gujarat results page did not load")
    soup = BeautifulSoup(r.text, "html.parser")
    out = {}
    for acc in soup.select("div.acc-content"):
        sib = acc.find_previous_sibling()
        year = " ".join((sib.get_text(" ") if sib else "").split())
        thead = acc.find("thead")
        th = " ".join(thead.get_text(" ").split()) if thead else ""
        is_pc = "parliament" in th.lower()
        if year != src["year"] or is_pc != (src["house"] == "LS") or "bye" in th.lower():
            continue
        for a in acc.find_all("a", href=True):
            u = clean_url(url, a["href"])
            if not u or "ViewFile" not in u:
                continue
            tr = a.find_parent("tr")
            row = " ".join(tr.get_text(" ").split())[:400] if tr else ""
            out.setdefault(u, {"url": u, "method": "GET", "data": None, "text": row[:120], "row": row, "section": f"{year} | {th[:100]}"})
    if not out:
        raise RuntimeError("Gujarat: no ViewFile link in the wanted section")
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
