#!/usr/bin/env python3
"""pdf_mini: a tiny, dependency-free PDF writer (Python standard library only).

Writes PDF 1.4 with the built-in Helvetica and Helvetica-Bold fonts (no font embedding),
word-wrapped text lines, horizontal rules, automatic page breaks and an optional
large-print base size. Text is encoded as WinAnsi (cp1252); characters those fonts
can't show (emoji, most non-Latin scripts) are replaced so the file always opens.

    from pdf_mini import PDF
    doc = PDF(title="Our treaty", base_size=11)      # base_size=18 for large print
    doc.heading("The Treaty of Apt 4B")              # bold, 1.6x base
    doc.text("A long paragraph that wraps ...")
    doc.text("Indented bullet", indent=14)
    doc.rule()
    doc.save("out.pdf")                               # or doc.to_bytes()

Output is deterministic: the same calls give byte-identical files (no timestamps).
"""
import unicodedata

PAGE_W, PAGE_H = 612, 792  # US Letter, points

# Advance widths (1/1000 em) for WinAnsi codes 32..126, from the standard Adobe AFM files.
_HELV = [278, 278, 355, 556, 556, 889, 667, 191, 333, 333, 389, 584, 278, 333, 278, 278,
         556, 556, 556, 556, 556, 556, 556, 556, 556, 556, 278, 278, 584, 584, 584, 556,
         1015, 667, 667, 722, 722, 667, 611, 778, 722, 278, 500, 667, 556, 833, 722, 778,
         667, 778, 722, 667, 611, 722, 667, 944, 667, 667, 611, 278, 278, 278, 469, 556,
         333, 556, 556, 500, 556, 556, 278, 556, 556, 222, 222, 500, 222, 833, 556, 556,
         556, 556, 333, 500, 278, 556, 500, 722, 500, 500, 500, 334, 260, 334, 584]
_HELV_B = [278, 333, 474, 556, 556, 889, 722, 238, 333, 333, 389, 584, 278, 333, 278, 278,
           556, 556, 556, 556, 556, 556, 556, 556, 556, 556, 333, 333, 584, 584, 584, 611,
           975, 722, 722, 722, 722, 667, 611, 778, 722, 278, 556, 722, 611, 833, 722, 778,
           667, 778, 722, 667, 611, 722, 667, 944, 667, 667, 611, 333, 278, 333, 584, 556,
           333, 556, 611, 556, 611, 556, 333, 611, 611, 278, 278, 556, 278, 889, 611, 611,
           611, 611, 389, 556, 333, 611, 556, 778, 556, 556, 500, 389, 280, 389, 584]

_SUBS = {"\u2192": "->", "\u2190": "<-", "\u2264": "<=", "\u2265": ">=", "\u2713": "v",
         "\u2714": "v", "\u2717": "x", "\u2718": "x", "\u00a0": " ", "\u2212": "-",
         "\u2011": "-", "\u2010": "-", "\u200b": "", "\ufe0f": ""}


def to_winansi(text):
    """Return cp1252 bytes for text, swapping characters Helvetica can't show."""
    out = bytearray()
    for ch in str(text):
        ch = _SUBS.get(ch, ch)
        for c in ch:
            if c in "\t":
                c = " "
            try:
                b = c.encode("cp1252")
            except UnicodeEncodeError:
                base = unicodedata.normalize("NFKD", c).encode("ascii", "ignore")
                if base:
                    out += base
                elif unicodedata.category(c).startswith(("S", "C")) or ord(c) >= 0x1F000:
                    continue  # emoji / symbols / control chars: drop silently
                else:
                    out += b"?"
                continue
            if b[0] < 32 and c not in "\n":
                continue
            out += b
    return bytes(out)


def text_width(raw, size, bold=False):
    table = _HELV_B if bold else _HELV
    w = 0
    for b in raw:
        w += table[b - 32] if 32 <= b <= 126 else 556
    return w * size / 1000.0


def _pdf_str(raw):
    out = []
    for b in raw:
        if b in (0x28, 0x29, 0x5C):  # ( ) backslash
            out.append("\\" + chr(b))
        elif 32 <= b <= 126:
            out.append(chr(b))
        else:
            out.append("\\%03o" % b)
    return "(" + "".join(out) + ")"


def wrap(raw, size, width, bold=False, rest_width=None):
    """Greedy word wrap of cp1252 bytes into lines that fit width points
    (rest_width, if given, for every line after the first)."""
    lines = []
    first_w = width
    for para in raw.split(b"\n"):
        words = para.split(b" ")
        cur = b""
        for wd in words:
            width = first_w if not lines else (rest_width or first_w)
            trial = wd if not cur else cur + b" " + wd
            if text_width(trial, size, bold) <= width or not cur:
                cur = trial
                # a single word longer than the line: hard-break it
                while text_width(cur, size, bold) > width and len(cur) > 1:
                    cut = len(cur)
                    while cut > 1 and text_width(cur[:cut], size, bold) > width:
                        cut -= 1
                    lines.append(cur[:cut])
                    cur = cur[cut:]
            else:
                lines.append(cur)
                cur = wd
        lines.append(cur)
    return lines


class PDF:
    def __init__(self, title="", base_size=11, margin=54, line_gap=1.3):
        self.title = title
        self.base = float(base_size)
        self.margin = margin
        self.gap = line_gap
        self.pages = []
        self._ops = None
        self.y = 0
        self._new_page()

    # -- layout -------------------------------------------------------
    @property
    def width(self):
        return PAGE_W - 2 * self.margin

    def _new_page(self):
        self._ops = []
        self.pages.append(self._ops)
        self.y = PAGE_H - self.margin

    def _need(self, h):
        if self.y - h < self.margin:
            self._new_page()

    def text(self, s, size=None, bold=False, indent=0, align="left", after=None, hang=0):
        """Add wrapped text. size defaults to the base size; hang indents wrapped lines further
        (for "1. ..." or "- ..." items). Returns the number of lines."""
        size = float(size or self.base)
        lead = size * self.gap
        lines = wrap(to_winansi(s), size, self.width - indent, bold, rest_width=self.width - indent - hang)
        font = "F2" if bold else "F1"
        for i, ln in enumerate(lines):
            self._need(lead)
            self.y -= lead
            x = self.margin + indent + (hang if i else 0)
            if align == "center":
                x = self.margin + (self.width - text_width(ln, size, bold)) / 2
            if ln:
                self._ops.append("BT /%s %.2f Tf %.2f %.2f Td %s Tj ET" % (font, size, x, self.y + size * 0.22, _pdf_str(ln)))
        self.space(size * 0.35 if after is None else after)
        return len(lines)

    def heading(self, s, scale=1.6, align="left"):
        return self.text(s, size=self.base * scale, bold=True, align=align, after=self.base * 0.4)

    def space(self, pts):
        self.y -= pts
        if self.y < self.margin:
            self._new_page()

    def rule(self, thickness=1.0):
        self._need(self.base * 0.6)
        self.y -= self.base * 0.3
        self._ops.append("%.2f w %.2f %.2f m %.2f %.2f l S" % (thickness, self.margin, self.y, PAGE_W - self.margin, self.y))
        self.y -= self.base * 0.3

    def box_text(self, s, size=None, bold=True, pad=None, thickness=3.0):
        """Text inside a thick border (for verdicts / warnings)."""
        size = float(size or self.base * 2)
        pad = self.base * 0.6 if pad is None else pad
        lead = size * self.gap
        lines = wrap(to_winansi(s), size, self.width - 2 * pad, bold)
        h = lead * len(lines) + 2 * pad
        self._need(h)
        top = self.y
        self._ops.append("%.2f w %.2f %.2f %.2f %.2f re S" % (thickness, self.margin, top - h, self.width, h))
        self.y -= pad
        for ln in lines:
            self.y -= lead
            x = self.margin + (self.width - text_width(ln, size, bold)) / 2
            self._ops.append("BT /%s %.2f Tf %.2f %.2f Td %s Tj ET" % ("F2" if bold else "F1", size, x, self.y + size * 0.22, _pdf_str(ln)))
        self.y = top - h - self.base * 0.6

    # -- output -------------------------------------------------------
    def to_bytes(self):
        objs = []  # index i -> object number i+1

        def add(body):
            objs.append(body)
            return len(objs)

        catalog = add(None)
        pages = add(None)
        f1 = add(b"<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica /Encoding /WinAnsiEncoding >>")
        f2 = add(b"<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica-Bold /Encoding /WinAnsiEncoding >>")
        info = add(b"<< /Title " + _pdf_str(to_winansi(self.title)).encode("ascii") + b" /Producer (pdf_mini) >>")
        kids = []
        for ops in self.pages:
            stream = ("\n".join(ops) + "\n").encode("ascii")
            content = add(b"<< /Length %d >>\nstream\n" % len(stream) + stream + b"endstream")
            page = add(("<< /Type /Page /Parent %d 0 R /MediaBox [0 0 %d %d] /Resources << /Font << /F1 %d 0 R /F2 %d 0 R >> >> /Contents %d 0 R >>"
                        % (pages, PAGE_W, PAGE_H, f1, f2, content)).encode("ascii"))
            kids.append(page)
        objs[catalog - 1] = b"<< /Type /Catalog /Pages %d 0 R >>" % pages
        objs[pages - 1] = ("<< /Type /Pages /Kids [%s] /Count %d >>" % (" ".join("%d 0 R" % k for k in kids), len(kids))).encode("ascii")

        out = bytearray(b"%PDF-1.4\n%\xe2\xe3\xcf\xd3\n")
        offsets = []
        for i, body in enumerate(objs, 1):
            offsets.append(len(out))
            out += b"%d 0 obj\n" % i + body + b"\nendobj\n"
        xref = len(out)
        out += b"xref\n0 %d\n0000000000 65535 f \n" % (len(objs) + 1)
        for off in offsets:
            out += b"%010d 00000 n \n" % off
        out += b"trailer\n<< /Size %d /Root %d 0 R /Info %d 0 R >>\nstartxref\n%d\n%%%%EOF\n" % (len(objs) + 1, catalog, info, xref)
        return bytes(out)

    def save(self, path):
        data = self.to_bytes()
        with open(path, "wb") as fh:
            fh.write(data)
        return path


def check_pdf(data):
    """Light structural check used by the tests: header, EOF, xref offsets. Returns a list of problems."""
    probs = []
    if not data.startswith(b"%PDF-"):
        probs.append("no %PDF- header")
    if not data.rstrip().endswith(b"%%EOF"):
        probs.append("no %%EOF")
    try:
        sx = data.rindex(b"startxref")
        off = int(data[sx + 9:].split()[0])
        if not data[off:].startswith(b"xref"):
            probs.append("startxref offset doesn't point at xref")
        else:
            lines = data[off:].split(b"\n")
            count = int(lines[1].split()[1])
            for i in range(1, count):
                o = int(lines[2 + i][:10])
                if not data[o:].startswith(b"%d 0 obj" % i):
                    probs.append("xref entry %d is off" % i)
    except (ValueError, IndexError):
        probs.append("unparseable xref")
    return probs
