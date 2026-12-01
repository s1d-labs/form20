"""Training crops for the Form 20 digit reader, from text-layer ENCORE PDFs (the scans are printouts of the same sheets).

For each page: render at 300 dpi, take every number word of the table (pdfplumber gives the exact text and box), crop it with
cell-like padding. Labels are exact. Scan effects (low resolution, JPEG, blur, binarisation, line remnants, skew) are added at
training time.

python f20synth.py OUT_DIR file1.pdf file2.pdf ...   -> OUT_DIR/crops/*.png + OUT_DIR/labels.jsonl
"""
import json
import os
import random
import re
import subprocess
import sys
import tempfile
from pathlib import Path

import cv2

DPI = 300
TOKEN = re.compile(r"^\d{1,7}[A-Za-z]?$")


def render(pdf, page, dpi=DPI):
    with tempfile.TemporaryDirectory() as d:
        subprocess.run(["pdftoppm", "-r", str(dpi), "-gray", "-f", str(page), "-l", str(page), "-png", pdf, f"{d}/p"],
                       check=True, capture_output=True, timeout=300)
        return cv2.imread(str(next(Path(d).glob("p*.png"))), cv2.IMREAD_GRAYSCALE)


def crops_of(pdf, out, tag, max_pages=40, per_page=400, rnd=random.Random(0)):
    import pdfplumber

    n = 0
    labels = []
    with pdfplumber.open(pdf) as doc:
        for pno, page in enumerate(doc.pages[:max_pages], 1):
            words = [w for w in page.extract_words(x_tolerance=1.5) if TOKEN.match(w["text"])]
            if len(words) < 20:
                continue
            img = render(pdf, pno)
            sx, sy = img.shape[1] / float(page.width), img.shape[0] / float(page.height)
            rnd.shuffle(words)
            for w in words[:per_page]:
                x0, x1 = w["x0"] * sx, w["x1"] * sx
                y0, y1 = w["top"] * sy, w["bottom"] * sy
                h = y1 - y0
                pl, pr = rnd.uniform(0.1, 2.5) * h, rnd.uniform(0.1, 1.0) * h
                pt, pb = rnd.uniform(0.05, 0.35) * h, rnd.uniform(0.05, 0.35) * h
                X0, X1 = int(max(0, x0 - pl)), int(min(img.shape[1], x1 + pr))
                Y0, Y1 = int(max(0, y0 - pt)), int(min(img.shape[0], y1 + pb))
                crop = img[Y0:Y1, X0:X1]
                if crop.size == 0:
                    continue
                name = f"{tag}_{pno}_{n}.png"
                cv2.imwrite(str(out / "crops" / name), crop)
                labels.append({"img": name, "text": w["text"], "src": tag})
                n += 1
    return labels


def main(out, pdfs):
    out = Path(out)
    (out / "crops").mkdir(parents=True, exist_ok=True)
    with open(out / "labels.jsonl", "a") as f:
        for i, p in enumerate(pdfs):
            tag = f"f{i}_" + re.sub(r"\W+", "", Path(p).stem)[:20]
            try:
                for r in crops_of(p, out, tag):
                    f.write(json.dumps(r) + "\n")
            except Exception as e:                       # noqa: BLE001
                print("skip", p, e, file=sys.stderr)


if __name__ == "__main__":
    main(sys.argv[1], sys.argv[2:])
