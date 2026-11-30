#!/usr/bin/env python3
"""Audit every source PDF and extract it to Markdown without guessing from question text."""
from pathlib import Path
import csv, hashlib, re, io, sys
import fitz
from PIL import Image
import pytesseract

ROOT = Path(".")
OUT = ROOT / "converted"

def clean(s):
    s = (s or "").replace("\x00", "")
    s = re.sub(r"[ \t]+", " ", s)
    s = re.sub(r"\n{3,}", "\n\n", s)
    return s.strip()

def extract_page(page):
    text = clean(page.get_text("text"))
    if len(text) < 60:
        pix = page.get_pixmap(matrix=fitz.Matrix(2.5, 2.5), alpha=False)
        img = Image.open(io.BytesIO(pix.tobytes("png")))
        ocr = clean(pytesseract.image_to_string(img, lang="eng"))
        if len(ocr) > len(text):
            text = ocr
    return text

def classify_year(cover, filename):
    patterns = [
        r"(?:academic\s+session|session)\s*[:\-]?\s*(20\d{2})\s*[-–/]\s*(\d{2,4})",
        r"(?:board\s+)?(?:annual\s+)?(?:examination|exam)\s*(?:held\s+in\s*)?[:\-]?\s*(20\d{2})",
        r"(?:march|february|july|october|november|december)\s+(20\d{2})",
        r"\b(20(?:1[0-9]|2[0-9]))\s+(?:CLASS\s+X|CLASS-X|SECONDARY\s+SCHOOL|ALL INDIA SECONDARY)",
    ]
    for pat in patterns:
        m = re.search(pat, cover, re.I)
        if not m:
            continue
        if len(m.groups()) == 2:
            a, b = int(m.group(1)), m.group(2)
            end = int(b) if len(b) == 4 else (a // 100) * 100 + int(b)
            if end == a + 1:
                return f"{a}-{str(end)[-2:]}", "Explicit academic session on cover", "High"
            return "Unclassified", f"Unclear session text: {m.group(0)}", "Review"
        y = int(m.group(1))
        return f"{y-1}-{str(y)[-2:]}", f"Exam year {y} printed on cover; session mapped to {y-1}-{str(y)[-2:]}", "Medium"
    if re.search(r"\b(20(?:1[0-9]|2[0-9]))\b", filename):
        return "Unclassified", "Filename year is a lead only; verify against cover", "Review"
    return "Unclassified", "No reliable year on first three pages", "Review"

def get_code(cover):
    patterns = [
        r"\b(?:paper\s*code|question\s*paper\s*code|q\.?\s*p\.?\s*code|code\s*no\.?)\s*[:\-]?\s*([A-Z0-9][A-Z0-9 /-]{1,20})",
        r"(?m)^\s*(\d\s*/\s*\d\s*/\s*\d)\s*$",
    ]
    for pat in patterns:
        m = re.search(pat, cover, re.I | re.M)
        if m:
            return re.sub(r"\s+", "", m.group(1)).strip("-/"), "Printed on first three pages"
    return "Not identified", "No printed code detected in first three pages"

def get_set(cover):
    m = re.search(r"\bset\s*(?:no\.?|number)?\s*[:#-]?\s*([A-Z0-9-]+)", cover, re.I)
    if m:
        return m.group(1).strip(), "Explicit set label on first three pages"
    return "Not identified", "No explicit set label found"

def doc_type(cover, filename):
    s = (cover + " " + filename).lower()
    if re.search(r"marking\s+scheme|marking\s+guidelines|\bms\d*\b|_ms", s):
        return "Marking Scheme"
    if "sample question paper" in s or "sample paper" in s:
        return "Sample Paper"
    if "compartment" in s or "supplementary" in s:
        return "Compartment/Supplementary Question Paper"
    return "Question Paper"

def safe_name(stem):
    return re.sub(r"[^A-Za-z0-9._-]+", "-", stem).strip("-")[:110] or "paper"

def main():
    OUT.mkdir(exist_ok=True)
    pdfs = sorted(p for p in ROOT.rglob("*") if p.is_file() and p.suffix.lower() == ".pdf"
                  and not any(part in {"converted", ".git"} for part in p.parts))
    audit_rows, index_rows = [], []
    for n, pdf in enumerate(pdfs, 1):
        print(f"[{n}/{len(pdfs)}] {pdf}", flush=True)
        try:
            doc = fitz.open(pdf)
            pages = [extract_page(p) for p in doc]
            doc.close()
            cover = "\n\n".join(pages[:3])
            session, year_evidence, confidence = classify_year(cover, pdf.name)
            code, code_evidence = get_code(cover)
            set_no, set_evidence = get_set(cover)
            kind = doc_type(cover, pdf.name)
            digest = hashlib.sha256(pdf.read_bytes()).hexdigest()
            source = pdf.as_posix()
            folder = OUT / session / ("Marking-Schemes" if kind == "Marking Scheme" else
                    "Sample-Papers" if kind == "Sample Paper" else "Question-Papers")
            folder.mkdir(parents=True, exist_ok=True)
            target = folder / (safe_name(pdf.stem) + ".md")
            if target.exists():
                target = folder / (safe_name(pdf.stem) + "-" + digest[:8] + ".md")
            body = "\n\n---\n\n".join(f"## Page {i}\n\n{txt or '[No readable text extracted.]'}"
                                       for i, txt in enumerate(pages, 1))
            md = f"""---
title: "{pdf.stem.replace('"', "'")}"
subject: CBSE Class 10 English Language and Literature
academic_session: "{session}"
document_type: "{kind}"
paper_code: "{code}"
set_number: "{set_no}"
source_pdf: "{source}"
source_sha256: "{digest}"
classification_confidence: "{confidence}"
---

# {pdf.stem}

- **Academic session:** {session}
- **Document type:** {kind}
- **Printed paper code:** {code} — {code_evidence}
- **Set number:** {set_no} — {set_evidence}
- **Year evidence:** {year_evidence}
- **Original PDF:** {source}

> Text extraction may contain OCR errors. Verify against the original PDF where needed.

---

{body}
"""
            target.write_text(md, encoding="utf-8")
            audit_rows.append([source, len(pages), session, confidence, year_evidence, kind,
                               code, code_evidence, set_no, set_evidence, digest, target.as_posix(), "Converted"])
            index_rows.append((source, session, kind, code, set_no, target.as_posix()))
        except Exception as exc:
            audit_rows.append([pdf.as_posix(), 0, "Unclassified", "Error", str(exc), "Unknown",
                               "Not identified", "", "Not identified", "", "", "", "ERROR"])
    with (OUT / "audit.csv").open("w", newline="", encoding="utf-8-sig") as f:
        w = csv.writer(f)
        w.writerow(["source_pdf","pages","academic_session","confidence","year_evidence","document_type",
                    "printed_paper_code","code_evidence","printed_set","set_evidence","source_sha256",
                    "markdown_file","status"])
        w.writerows(audit_rows)
    lines = ["# PDF Audit and Conversion Index", "",
             f"**PDFs discovered:** {len(pdfs)}  ",
             f"**Converted:** {sum(r[-1] == 'Converted' for r in audit_rows)}  ",
             f"**Errors:** {sum(r[-1] == 'ERROR' for r in audit_rows)}", "",
             "Year is assigned only when supported by the first three pages. Uncertain papers remain in Unclassified for review.", "",
             "| Source PDF | Session | Type | Printed code | Printed set | Markdown |",
             "|---|---|---|---|---|---|"]
    for r in index_rows:
        lines.append(f"| {r[0]} | {r[1]} | {r[2]} | {r[3]} | {r[4]} | [{Path(r[5]).name}]({r[5]}) |")
    (OUT / "INDEX.md").write_text("\n".join(lines) + "\n", encoding="utf-8")
    (OUT / "AUDIT.md").write_text(
        "# Audit instructions\n\nThe audit.csv file is the complete inventory of source PDFs. "
        "It records evidence from the first three pages, detected printed paper code and set, year confidence, "
        "and Markdown output. Unclassified means the cover did not provide sufficient evidence; no year is "
        "guessed from dates inside questions.\n\n"
        f"PDFs discovered: **{len(pdfs)}**. Conversion errors: **{sum(r[-1] == 'ERROR' for r in audit_rows)}**.\n",
        encoding="utf-8")
    print(f"Finished: {len(pdfs)} PDFs audited; {sum(r[-1] == 'Converted' for r in audit_rows)} converted; "
          f"{sum(r[-1] == 'ERROR' for r in audit_rows)} errors.", flush=True)
    return 0

if __name__ == "__main__":
    sys.exit(main())
