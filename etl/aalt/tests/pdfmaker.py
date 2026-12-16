"""A PDF written by hand, so a test needs neither PyMuPDF nor reportlab.

Neither was installed in this project's interpreters on 9 November 2026, and
test_ocr_pdf.py skips itself without PyMuPDF, so the PDF front end had no test
that ran here while it reported "0 entries" for every book.
"""


def _esc(s: str) -> str:
    return s.replace("\\", "\\\\").replace("(", "\\(").replace(")", "\\)")


def minimal_pdf(pages: list) -> bytes:
    """`pages` is a list of pages, each a list of lines. A line is a string,
    set in reading order down the page, or `(x, y, size, text)`. An empty page
    carries no text layer at all, as an image-only scan does."""
    objs = ["<< /Type /Catalog /Pages 2 0 R >>",
            "<< /Type /Pages /Kids [%s] /Count %d >>" % (
                " ".join(f"{4 + 2 * i} 0 R" for i in range(len(pages))), len(pages)),
            "<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica >>"]
    for i, lines in enumerate(pages):
        ops, y = [], 790
        for line in lines:
            if isinstance(line, str):
                x, size, text = 40, 10, line
                y -= 13
            else:
                x, y, size, text = line
            ops.append(f"BT /F1 {size} Tf {x} {y} Td ({_esc(text)}) Tj ET")
        content = "\n".join(ops)
        objs.append(f"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 612 842]"
                    f" /Resources << /Font << /F1 3 0 R >> >> /Contents {5 + 2 * i} 0 R >>")
        objs.append(f"<< /Length {len(content)} >>\nstream\n{content}\nendstream")
    out, offsets = "%PDF-1.4\n", []
    for k, o in enumerate(objs, 1):
        offsets.append(len(out.encode("latin-1")))
        out += f"{k} 0 obj\n{o}\nendobj\n"
    xref = len(out.encode("latin-1"))
    out += f"xref\n0 {len(objs) + 1}\n0000000000 65535 f \n"
    out += "".join(f"{o:010d} 00000 n \n" for o in offsets)
    out += f"trailer\n<< /Size {len(objs) + 1} /Root 1 0 R >>\nstartxref\n{xref}\n%%EOF\n"
    return out.encode("latin-1")
