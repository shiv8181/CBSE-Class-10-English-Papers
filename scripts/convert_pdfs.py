#!/usr/bin/env python3
"""Extract CBSE Class 10 English PDFs into searchable Markdown files."""
from pathlib import Path
import hashlib, re, sys, io
import fitz
from PIL import Image
import pytesseract

ROOT = Path(".")
OUT = ROOT / "converted"
OUT.mkdir(exist_ok=True)

def norm(s):
    s = s.replace("\x00", "")
    s = re.sub(r"[ \t]+", " ", s)
    s = re.sub(r"\n{3,}", "\n\n", s)
    return s.strip()

def academic_session(text, filename):
    head = "\n".join(text.splitlines()[:100])
    m = re.search(r"(?:academic\s+session|session)\s*[:\-]?\s*(20\d{2})\s*[-–/]\s*(\d{2,4})", head, re.I)
    if m:
        a, b = int(m.group(1)), m.group(2)
        end = int(b) if len(b) == 4 else (a // 100) * 100 + int(b)
        if end == a + 1:
            return f"{a}-{str(end)[-2:]}", "Explicit academic session printed in paper"
    m = re.search(r"(?:board\s+)?(?:examination|exam|annual\s+examination)\s*(?:held\s+in\s*)?(20\d{2})", head, re.I)
    if not m:
        m = re.search(r"\b(20(?:0[9]|1\d|2[0-9]))\b", filename)
    if m:
        y = int(m.group(1))
        start = y - 1
        return f"{start}-{str(y)[-2:]}", f"Exam year {y}; academic session inferred"
    return "Unclassified", "No reliable examination year found"

def paper_code(filename, text):
    m = re.search(r"(?<!\d)(\d)[-_](\d)[-_](\d)(?!\d)", filename)
    if m:
        return "/".join(m.groups()), "Filename pattern; verify against printed paper code"
    m = re.search(r"\b(?:paper\s*code|code\s*no\.?)\s*[:\-]?\s*([A-Z0-9/-]{3,})", "\n".join(text.splitlines()[:80]), re.I)
    if m:
        return m.group(1).strip(" ."), "Printed paper-code label"
    return "Not identified", "No reliable paper code detected"

def extract_pdf(pdf):
    doc = fitz.open(pdf)
    pages = []
    for i, page in enumerate(doc, 1):
        text = norm(page.get_text("text"))
        if len(text) < 45:
            pix = page.get_pixmap(matrix=fitz.Matrix(2.5, 2.5), alpha=False)
            img = Image.open(io.BytesIO(pix.tobytes("png")))
            ocr = norm(pytesseract.image_to_string(img, lang="eng"))
            if len(ocr) > len(text):
                text = ocr
        pages.append(f"## Page {i}\n\n{text or '[No readable text extracted from this page.]'}")
    doc.close()
    return "\n\n---\n\n".join(pages)

def main():
    pdfs = sorted(ROOT.glob("*.pdf"))
    if not pdfs:
        print("No PDFs found in repository root.")
        return 0
    index = ["# Converted CBSE Class 10 English Papers", "",
             "Automatically extracted from repository PDFs. Verify classification notes where marked uncertain.", "",
             "| Source PDF | Session | Document type | Paper code | Set | Markdown file | Classification note |",
             "|---|---|---|---|---|---|"]
    seen = {}
    converted = 0
    for pdf in pdfs:
        print(f"Processing: {pdf.name}", flush=True)
        body = extract_pdf(pdf)
        first = "\n".join(body.splitlines()[:120])
        session, year_note = academic_session(first, pdf.name)
        code, code_note = paper_code(pdf.name, first)
        code_parts = code.split("/")
        set_no = code_parts[-1] if len(code_parts) == 3 else "Not identified"
        set_note = "Inferred from final component of filename-derived code; verify" if len(code_parts) == 3 else "No reliable set number detected"
        doc_type = "Marking Scheme" if re.search(r"\bMS\b|_MS\d+|marking\s+scheme|marking\s+guideline", pdf.name + " " + first, re.I) else "Question Paper"
        folder = OUT / session / ("Marking-Schemes" if doc_type == "Marking Scheme" else "Question-Papers")
        folder.mkdir(parents=True, exist_ok=True)
        digest = hashlib.sha256(body.encode("utf-8")).hexdigest()
        if digest in seen:
            md_rel = seen[digest]
            index.append(f"| {pdf.name} | {session} | {doc_type} | {code} | {set_no} | Same as {md_rel} | Duplicate text; not duplicated |")
            continue
        safe = re.sub(r"[^A-Za-z0-9._-]+", "-", pdf.stem).strip("-")[:100]
        target = folder / f"{safe}.md"
        if target.exists():
            target = folder / f"{safe}-{digest[:8]}.md"
        md = (
            f"---\n"
            f"title: {pdf.stem}\n"
            f"subject: CBSE Class 10 English Language and Literature\n"
            f"academic_session: {session}\n"
            f"document_type: {doc_type}\n"
            f"paper_code: \"{code}\"\n"
            f"set_number: \"{set_no}\"\n"
            f"source_pdf: \"{pdf.name}\"\n"
            f"year_classification: \"{year_note}\"\n"
            f"paper_code_classification: \"{code_note}\"\n"
            f"---\n\n"
            f"# {pdf.stem}\n\n"
            f"- **Subject:** CBSE Class 10 English Language and Literature\n"
            f"- **Academic session:** {session}\n"
            f"- **Document type:** {doc_type}\n"
            f"- **Paper code:** {code}\n"
            f"- **Set number:** {set_no} ({set_note})\n"
            f"- **Original PDF:** {pdf.name}\n"
            f"- **Year evidence:** {year_note}\n"
            f"- **Paper-code evidence:** {code_note}\n\n"
            f"> Extracted text may contain OCR errors. Compare uncertain passages with the original PDF.\n\n"
            f"---\n\n{body}\n"
        )
        target.write_text(md, encoding="utf-8")
        rel = target.as_posix()
        seen[digest] = rel
        converted += 1
        index.append(f"| {pdf.name} | {session} | {doc_type} | {code} | {set_no} | [{target.name}]({rel}) | {year_note}; {code_note}; {set_note} |")
    (OUT / "INDEX.md").write_text("\n".join(index) + "\n", encoding="utf-8")
    print(f"Done. PDFs found: {len(pdfs)}; unique Markdown files created: {converted}.")
    return 0

if __name__ == "__main__":
    sys.exit(main())
