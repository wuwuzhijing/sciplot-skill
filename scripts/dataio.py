"""Source data access for sciplot: tables, anchors, PDF text.

Anchors used across the skill:
  D:<table>            a data table (file stem or 1-based index)
  D:<table>#r3         row 3 (1-based, header excluded)
  D:<table>#cViability column by header text (fuzzy)
  D:<table>#r3cViability  one cell
  T:<file>#p2          page 2 text of a PDF/text source
  T:<file>#p2:"quote"  the quote must occur on that page (whitespace-normalised)

Table headers like "Viability (%)" yield display name "Viability" and unit
"%"; the unit is what axis labels and unit checks use.
"""
from __future__ import annotations

import csv
import json
import os
import re
import unicodedata

UNIT_RE = re.compile(r"^(?P<name>.*?)\s*[\(\[]\s*(?P<unit>[^\)\]]+?)\s*[\)\]]\s*$")
MISSING_TOKENS = {"", "na", "n/a", "nan", "none", "null", "-", "--", "?", "nd", "nr", "blq", "bdl"}

_DATA_EXT = (".csv", ".tsv", ".tab", ".xlsx", ".xls", ".json")
_TEXT_EXT = (".pdf", ".txt", ".md")


class TableError(Exception):
    pass


def norm_header(h) -> str:
    s = unicodedata.normalize("NFKC", str(h or "")).strip()
    return s


def split_unit(header: str):
    """'Viability (%)' -> ('Viability', '%'); 'OD600' -> ('OD600', None)."""
    m = UNIT_RE.match(str(header or "").strip())
    if m:
        unit = m.group("unit").strip()
        # guard against things like "Time (h)" fine, but "IL-6 (pg/mL)" fine too
        if unit and len(unit) <= 24:
            return m.group("name").strip(), unit
    return str(header or "").strip(), None


def _to_float(v):
    if v is None:
        return None
    if isinstance(v, (int, float)):
        return float(v)
    s = str(v).strip()
    if s.lower() in MISSING_TOKENS:
        return None
    s = s.replace(",", "")
    # A trailing percent sign is a unit, not part of the number (v1.8.8):
    # "83.2%" parses as 83.2; the % unit travels in the column header and
    # axis label, so classification, drawing and read-back stay aligned.
    if s.endswith("%"):
        s = s[:-1].strip()
        if not s:
            return None
    try:
        return float(s)
    except ValueError:
        return None


def is_missing(v) -> bool:
    if v is None:
        return True
    return str(v).strip().lower() in MISSING_TOKENS


class Table:
    def __init__(self, name: str, path: str, headers: list, rows: list, fmt: str):
        self.name = name          # anchor name (file stem)
        self.path = path
        self.headers = headers    # raw header strings
        self.rows = rows          # list of dicts keyed by raw header
        self.fmt = fmt
        self._col_index = {}      # normalized header -> raw header
        for h in headers:
            self._col_index[norm_header(h).lower()] = h
            base, _u = split_unit(h)
            self._col_index.setdefault(base.lower(), h)

    # -- column resolution ------------------------------------------------
    def col(self, ref: str) -> str:
        """Resolve a column reference to the raw header; raise TableError."""
        ref = str(ref or "").strip()
        if not ref:
            raise TableError("empty column reference")
        if ref in self.headers:
            return ref
        key = norm_header(ref).lower()
        if key in self._col_index:
            return self._col_index[key]
        # strip units then retry
        base, _u = split_unit(ref)
        key2 = norm_header(base).lower()
        if key2 in self._col_index:
            return self._col_index[key2]
        # fuzzy: unique substring match
        cands = [h for h in self.headers
                 if key.replace("_", " ") in norm_header(h).lower().replace("_", " ")
                 or norm_header(h).lower().replace("_", " ") in key.replace("_", " ")]
        if len(cands) == 1:
            return cands[0]
        raise TableError("column %r not found in table %s (headers: %s)"
                         % (ref, self.name, ", ".join(map(str, self.headers))))

    def unit_of(self, ref: str):
        return split_unit(self.col(ref))[1]

    def display_of(self, ref: str):
        return split_unit(self.col(ref))[0]

    # -- rows ---------------------------------------------------------------
    def row(self, n: int) -> dict:
        """1-based data row (header excluded)."""
        if n < 1 or n > len(self.rows):
            raise TableError("row %d out of range in table %s (1..%d)"
                             % (n, self.name, len(self.rows)))
        return self.rows[n - 1]

    def cell(self, n: int, colref: str):
        c = self.col(colref)
        return self.row(n).get(c)

    def column_values(self, colref: str) -> list:
        c = self.col(colref)
        return [r.get(c) for r in self.rows]

    def preview(self, n=5) -> list:
        return self.rows[:n]

    def values(self):
        """Numeric matrix per column (None for missing/non-numeric)."""
        out = {}
        for h in self.headers:
            out[h] = [_to_float(v) for v in self.column_values(h)]
        return out


def load_table(path: str) -> Table:
    path = os.path.abspath(path)
    ext = os.path.splitext(path)[1].lower()
    stem = os.path.splitext(os.path.basename(path))[0]
    if ext in (".csv", ".tsv", ".tab"):
        delim = "\t" if ext in (".tsv", ".tab") else ","
        if ext == ".csv":
            # sniff the delimiter from the header row: a semicolon/pipe/tab
            # separated file beats a comma only if it occurs more often there
            with open(path, newline="", encoding="utf-8-sig", errors="replace") as f:
                head = f.readline()
            if head.strip():
                counts = {d: head.count(d) for d in (",", ";", "\t", "|")}
                best = max(counts, key=lambda d: counts[d])
                if counts[best] > counts[","]:
                    delim = best
        with open(path, newline="", encoding="utf-8-sig", errors="replace") as f:
            rdr = csv.reader(f, delimiter=delim)
            rows = [r for r in rdr if any(str(c).strip() for c in r)]
        if not rows:
            raise TableError("empty table %s" % path)
        width = max(len(r) for r in rows)
        headers = [norm_header(rows[0][i]) if i < len(rows[0]) else "col%d" % (i + 1)
                   for i in range(width)]
        # de-duplicate empty headers
        seen = {}
        for i, h in enumerate(headers):
            if not h:
                headers[i] = "col%d" % (i + 1)
            key = headers[i].lower()
            seen[key] = seen.get(key, 0) + 1
            if seen[key] > 1:
                headers[i] = "%s_%d" % (headers[i], seen[key])
        data = []
        for r in rows[1:]:
            r = list(r) + [""] * (width - len(r))
            data.append({headers[i]: r[i] for i in range(width)})
        return Table(stem, path, headers, data, "csv")
    if ext == ".json":
        with open(path, encoding="utf-8", errors="replace") as f:
            obj = json.load(f)
        if isinstance(obj, dict):
            # {column: [values]} or single record
            if obj and all(isinstance(v, list) for v in obj.values()):
                n = max(len(v) for v in obj.values())
                headers = [norm_header(k) for k in obj]
                data = [{headers[i]: (obj[k][j] if j < len(obj[k]) else None)
                         for i, k in enumerate(obj)} for j in range(n)]
                return Table(stem, path, headers, data, "json")
            obj = [obj]
        if isinstance(obj, list) and obj and isinstance(obj[0], dict):
            headers = []
            for rec in obj:
                for k in rec:
                    k = norm_header(k)
                    if k not in headers:
                        headers.append(k)
            data = [{h: rec.get(h) for h in headers} for rec in obj]
            return Table(stem, path, headers, data, "json")
        raise TableError("unsupported JSON table shape: %s" % path)
    if ext in (".xlsx", ".xls"):
        sheets = load_table_sheets(path)
        for t in sheets:
            if t.name == stem:
                return t
        return sheets[0]
    raise TableError("not a table file: %s" % path)


def _excel_rows_to_table(rows, name, path):
    if not rows:
        raise TableError("empty sheet in %s" % path)
    headers = [norm_header(h) or "col%d" % (i + 1) for i, h in enumerate(rows[0])]
    data = []
    for r in rows[1:]:
        r = list(r) + [""] * (len(headers) - len(r))
        data.append({headers[i]: r[i] for i in range(len(headers))})
    return Table(name, path, headers, data, "excel")


def load_table_sheets(path: str):
    """All sheets of an Excel workbook as separate tables: the active sheet
    keeps the plain file stem, the others get a `stem__SheetName` alias, so a
    multi-sheet source file never hides its data."""
    path = os.path.abspath(path)
    ext = os.path.splitext(path)[1].lower()
    if ext not in (".xlsx", ".xls"):
        return [load_table(path)]
    try:
        import openpyxl
    except ImportError:
        raise TableError("openpyxl not installed; cannot read %s" % path)
    stem = os.path.splitext(os.path.basename(path))[0]
    wb = openpyxl.load_workbook(path, data_only=True, read_only=True)
    out = []
    try:
        active_title = getattr(getattr(wb, "active", None), "title", None)
        for ws in wb.worksheets:
            rows = [[("" if c is None else str(c)) for c in r]
                    for r in ws.iter_rows(values_only=True)]
            rows = [r for r in rows if any(str(c).strip() for c in r)]
            if not rows:
                continue
            name = stem if ws.title == active_title else "%s__%s" % (stem, ws.title)
            name = re.sub(r"[^\w.-]+", "_", name)
            out.append(_excel_rows_to_table(rows, name, path))
    finally:
        try:
            wb.close()
        except Exception:
            pass
    if not out:
        raise TableError("no readable sheets in %s" % path)
    return out


def index_tables(input_dir: str) -> dict:
    """Return {anchor_name: Table} for data files under input_dir."""
    tables = {}
    order = []
    for root, dirs, files in os.walk(input_dir):
        dirs[:] = [d for d in dirs if d not in (".git", "node_modules", "__pycache__")]
        for f in sorted(files):
            ext = os.path.splitext(f)[1].lower()
            if ext not in _DATA_EXT:
                continue
            p = os.path.join(root, f)
            if f.lower() == "case.json":
                continue
            if f.lower().endswith(".json") and "workorder" in f.lower():
                continue  # task metadata (instructions), not data
            try:
                ext0 = os.path.splitext(f)[1].lower()
                ts = (load_table_sheets(p) if ext0 in (".xlsx", ".xls")
                      else [load_table(p)])
            except Exception:
                continue
            for t in ts:
                name = t.name
                if name in tables:
                    name = "%s__%d" % (name, len(order))
                    t.name = name
                tables[name] = t
                order.append(name)
    # numeric aliases
    for i, name in enumerate(order, 1):
        tables.setdefault(str(i), tables[name])
    return tables


# ---------------------------------------------------------------- text sources

def _pdf_text(path: str):
    """Return list of page texts. Tries pymupdf, then pdftotext binary."""
    try:
        import fitz  # pymupdf
        doc = fitz.open(path)
        pages = [doc[i].get_text("text") for i in range(doc.page_count)]
        doc.close()
        return pages
    except Exception:
        pass
    try:
        import subprocess
        out = subprocess.run(["pdftotext", "-layout", path, "-"],
                             capture_output=True, text=True, timeout=60)
        if out.returncode == 0 and out.stdout.strip():
            return out.stdout.split("\f")
    except Exception:
        pass
    return []


def read_text_source(path: str):
    ext = os.path.splitext(path)[1].lower()
    if ext == ".pdf":
        return _pdf_text(path)
    if ext in (".txt", ".md"):
        with open(path, encoding="utf-8", errors="replace") as f:
            return [f.read()]
    return []


def index_text_sources(input_dir: str) -> dict:
    out = {}
    for root, dirs, files in os.walk(input_dir):
        dirs[:] = [d for d in dirs if d not in (".git", "node_modules", "__pycache__")]
        for f in sorted(files):
            ext = os.path.splitext(f)[1].lower()
            if ext in _TEXT_EXT:
                p = os.path.join(root, f)
                try:
                    pages = read_text_source(p)
                except Exception:
                    continue
                if pages:
                    out.setdefault(f, pages)
    return out


def _norm_ws(s: str) -> str:
    return re.sub(r"\s+", " ", str(s or "")).strip()


class AnchorResolver:
    """Resolve anchors like D:viability#r3cValue or T:paper.pdf#p2:"quote"."""

    def __init__(self, tables: dict, texts: dict, input_dir: str):
        self.tables = tables
        self.texts = texts
        self.input_dir = input_dir

    def find_table(self, ref: str) -> Table:
        ref = str(ref or "").strip()
        if ref in self.tables:
            return self.tables[ref]
        low = ref.lower()
        if low in self.tables:
            return self.tables[low]
        for name, t in self.tables.items():
            if name.lower() == low:
                return t
        # fuzzy on stem
        cands = [n for n, t in self.tables.items()
                 if low and (low in n.lower() or n.lower() in low)]
        if len(cands) == 1:
            return self.tables[cands[0]]
        raise TableError("table %r not found (available: %s)"
                         % (ref, ", ".join(sorted(self.tables))))

    def resolve(self, anchor: str):
        """Return a dict describing what the anchor points at, plus content."""
        anchor = str(anchor or "").strip()
        m = re.match(r"^D:(.+?)(#(r(\d+))?(c(.+))?)?$", anchor)
        if m:
            tref, _rest, _h, rno, colref = m.group(1), m.group(2), m.group(3), m.group(4), m.group(6)
            t = self.find_table(tref)
            info = {"kind": "table", "table": t.name, "path": t.path}
            if rno:
                info["row"] = int(rno)
                if colref:
                    c = t.col(colref)
                    info["column"] = c
                    info["value"] = t.row(int(rno)).get(c)
                else:
                    info["row_values"] = t.row(int(rno))
            elif colref:
                c = t.col(colref)
                info["column"] = c
                info["unit"] = split_unit(c)[1]
                info["values"] = t.column_values(c)
            else:
                info["headers"] = t.headers
                info["n_rows"] = len(t.rows)
            return info
        m = re.match(r'^T:(.+?\.pdf|.+?\.txt|.+?\.md)#p(\d+)(?::"(.*)")?$', anchor)
        if m:
            fname, pno, quote = m.group(1), int(m.group(2)), m.group(3)
            pages = self.texts.get(os.path.basename(fname))
            if pages is None:
                # try full path given
                p = fname if os.path.isabs(fname) else os.path.join(self.input_dir, fname)
                if os.path.exists(p):
                    pages = read_text_source(p)
                    self.texts[os.path.basename(fname)] = pages
            if not pages:
                raise TableError("text source %r not found or unreadable" % fname)
            if pno < 1 or pno > len(pages):
                raise TableError("page %d out of range for %s (1..%d)" % (pno, fname, len(pages)))
            page_text = pages[pno - 1]
            info = {"kind": "text", "file": fname, "page": pno, "text": page_text}
            if quote is not None:
                found = _norm_ws(quote) in _norm_ws(page_text)
                info["quote"] = quote
                info["quote_found"] = found
                if not found:
                    raise TableError("quote not found on %s p%d: %r" % (fname, pno, quote[:60]))
                info["snippet"] = _snippet(page_text, quote)
            return info
        raise TableError("unparseable anchor: %r" % anchor)


def _snippet(text: str, quote: str, width: int = 160) -> str:
    nt, nq = _norm_ws(text), _norm_ws(quote)
    i = nt.find(nq)
    if i < 0:
        return nt[:width]
    s = max(0, i - width // 3)
    return nt[s:s + width]
