import json
import re
import sys
import urllib.request
from datetime import date
from html.parser import HTMLParser

# Sources
JINA_BITMESRA = "https://r.jina.ai/https://bitmesra.ac.in/Other-Department-Pages/content/1/202/698"
PHDPTALKS_URL = "https://phdtalks.org/call-for-proposals"
OUT = "calls.json"
UA = {"User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36"}

EXPIRED_RE = re.compile(r"\b(link\s*expired|expired|closed|inactive)\b", re.I)
ROLLING_RE = re.compile(
    r"(throughout\s+the\s+year|rolling\s+call|rolling|always\s+open|open\s*/\s*rolling)",
    re.I,
)
DATE_ISO_RE = re.compile(r"\b(20\d{2})-(\d{2})-(\d{2})\b")
DATE_DMY_RE = re.compile(r"\b(\d{1,2})-(\d{1,2})-(20\d{2})\b")
NOT_SPEC_RE = re.compile(r"\bNot\s+specified\b", re.I)


class TableParser(HTMLParser):
    def __init__(self):
        super().__init__()
        self.tables = []
        self._cur_table = None
        self._cur_row = None
        self._cur_cell = None
        self._in_table = False
        self._in_cell = False

    def handle_starttag(self, tag, attrs):
        tag = tag.lower()
        if tag == "table":
            self._in_table = True
            self._cur_table = []
        elif tag == "tr" and self._in_table:
            self._cur_row = []
        elif tag in ("td", "th") and self._in_table:
            self._in_cell = True
            self._cur_cell = {"text": "", "links": []}
        elif tag == "a" and self._in_cell:
            href = dict(attrs).get("href", "").strip()
            if href:
                self._cur_cell["links"].append(href)

    def handle_endtag(self, tag):
        tag = tag.lower()
        if tag in ("td", "th") and self._in_cell:
            self._in_cell = False
            if self._cur_row is not None:
                self._cur_row.append(self._cur_cell)
            self._cur_cell = None
        elif tag == "tr" and self._cur_row is not None:
            if self._cur_table is not None:
                self._cur_table.append(self._cur_row)
            self._cur_row = None
        elif tag == "table" and self._in_table:
            self._in_table = False
            if self._cur_table:
                self.tables.append(self._cur_table)
            self._cur_table = None

    def handle_data(self, data):
        if self._in_cell and self._cur_cell is not None:
            self._cur_cell["text"] += data


def get(url, timeout=60):
    req = urllib.request.Request(url, headers=UA)
    with urllib.request.urlopen(req, timeout=timeout) as r:
        return r.read().decode("utf-8-sig", errors="ignore")


def clean(s):
    return re.sub(r"\s+", " ", str(s or "")).strip()


def norm(s):
    return re.sub(r"[^a-z0-9]+", " ", clean(s).lower()).strip()


def balance_brackets(s):
    out, depth = [], 0
    for ch in s:
        if ch == "(":
            depth += 1
            out.append(ch)
        elif ch == ")":
            if depth > 0:
                depth -= 1
                out.append(ch)
        else:
            out.append(ch)
    if depth > 0:
        out.append(")" * depth)
    return "".join(out)


def extract_link(block):
    links = re.findall(r"\[([^\]]+)\]\((https?://[^)\s]+)\)", block)
    for label, url in links:
        if re.search(r"apply|submit|portal|letter of intent", label, re.I):
            return url.rstrip(".,;)")
    if links:
        return links[0][1].rstrip(".,;)")
    raw = re.search(r"https?://[^\s<>)\]\"']+", block)
    return raw.group(0).rstrip(".,;)") if raw else ""


def clean_title(raw):
    t = clean(raw)
    t = re.split(r"\[", t, maxsplit=1)[0].strip()
    t = re.sub(r"\s*(Active|Expired|Apply Now|View Official.*)$", "", t, flags=re.I)
    t = re.split(r"\.\s+(?=[A-Z])", t, maxsplit=1)[0].strip()
    m = re.match(r"^(.+?)\s+[–-]\s+((?:[a-z].*|Rolling.*|Grant.*|Phase.*))$", t)
    if m and len(m.group(1)) >= 10:
        t = m.group(1).strip()
    t = balance_brackets(t)
    if len(t) > 140:
        t = t[:137].rsplit(" ", 1)[0] + "…"
    return clean(t)


def normalize_agency(raw):
    s = clean(raw)
    low = s.lower()
    if ("icssr" in low or "social science" in low) and ("dfg" in low or "german research" in low):
        return "ICSSR-DFG"
    if ("icssr" in low or "social science" in low) and ("adbi" in low or "asian development bank" in low):
        return "ICSSR & ADBI"
    if ("dst" in low or "science" in low) and ("snsf" in low or "swiss" in low):
        return "DST-SNSF"
    if "icmr" in low or "medical research" in low:
        return "ICMR"
    if "icssr" in low or "social science" in low:
        return "ICSSR"
    if "anrf" in low or "anusandhan" in low:
        return "ANRF"
    if "birac" in low or "biotechnology industry research" in low:
        return "BIRAC"
    if "drdo" in low or "defence research" in low:
        return "DRDO"
    if "csir" in low:
        return "CSIR"
    if "embo" in low or "molecular biology" in low:
        return "EMBO"
    if "igstc" in low or "indo-german science" in low:
        return "IGSTC"
    if "nbhm" in low or "atomic energy" in low:
        return "NBHM"
    if "brns" in low or "nuclear" in low:
        return "BRNS"
    if "mospi" in low or "statistics" in low:
        return "MoSPI"
    if "neograf" in low:
        return "NeoGraf"
    if "bilink" in low or "industry linkage" in low:
        return "BILINK"
    if "steel" in low:
        return "Ministry of Steel"
    if "dbt" in low or "department of biotechnology" in low:
        return "DBT"
    if "dst" in low or "department of science" in low:
        return "DST"
    if "meity" in low:
        return "MeitY"
    if "mnre" in low:
        return "MNRE"
    if "ugc" in low:
        return "UGC"
    if "ncpor" in low or "polar" in low:
        return "NCPOR"
    m = re.search(r"\(([A-Z][A-Z0-9&./-]{1,12})\)", s)
    return m.group(1) if m else (s[:60] if s else "—")


def parse_body(body):
    body = clean(body)
    if not body or EXPIRED_RE.search(body):
        return None

    candidates = []
    for m in DATE_ISO_RE.finditer(body):
        candidates.append((m.start(), "iso", m))
    for m in DATE_DMY_RE.finditer(body):
        candidates.append((m.start(), "dmy", m))
    for m in ROLLING_RE.finditer(body):
        candidates.append((m.start(), "rolling", m))
    for m in NOT_SPEC_RE.finditer(body):
        candidates.append((m.start(), "ns", m))

    if not candidates:
        return None

    candidates.sort(key=lambda x: x[0])
    pos, kind, m = candidates[0]

    agency_raw = body[:pos].strip()
    token = m.group(0)
    rest = body[pos:].strip()[len(token):].strip()

    if kind == "iso":
        deadline = token
        if deadline < date.today().isoformat():
            return None
    elif kind == "dmy":
        day, month, year = map(int, m.groups())
        try:
            deadline = date(year, month, day).isoformat()
        except ValueError:
            return None
        if deadline < date.today().isoformat():
            return None
    elif kind == "rolling":
        deadline = "Rolling"
    else:
        deadline = "Not specified"

    title = clean_title(rest)
    if not title or len(title) < 5:
        return None

    return {
        "Scheme": title,
        "Agency": normalize_agency(agency_raw),
        "Deadline": deadline,
        "Link": extract_link(body),
    }


def fetch_bitmesra():
    text = get(JINA_BITMESRA)
    out = []
    t = re.sub(r"\s+", " ", text)
    chunks = re.split(r"\s*Active\s+(?=\d+\s)", t)
    for chunk in chunks:
        if "Markdown Content:" in chunk:
            chunk = chunk.split("Markdown Content:", 1)[1]
        chunk = chunk.strip()
        m = re.match(r"^(\d+)\s+(.*)$", chunk)
        if not m:
            continue
        rec = parse_body(m.group(2))
        if rec:
            out.append(rec)
    if not out and "➡" in text:
        blocks = re.split(r"➡\s*\d+\s*", text)[1:]
        for block in blocks:
            rec = parse_body(block)
            if rec:
                out.append(rec)
    return out


def fetch_phdtalks():
    html = get(PHDPTALKS_URL)
    parser = TableParser()
    parser.feed(html)
    out = []
    for table in parser.tables:
        for row in table:
            if len(row) < 3:
                continue
            title = clean_title(row[0]["text"])
            agency_raw = clean(row[1]["text"])
            deadline_raw = clean(row[2]["text"])
            links = row[0]["links"] or row[1]["links"] or row[2]["links"]
            link = next((u for u in links if u.startswith("http")), "")
            if not title:
                continue

            # Parse date from deadline_raw
            kind = None
            iso = None
            m_iso = DATE_ISO_RE.search(deadline_raw)
            m_dmy = DATE_DMY_RE.search(deadline_raw)
            if m_iso:
                kind, iso = "date", m_iso.group(0)
            elif m_dmy:
                d, mo, y = map(int, m_dmy.groups())
                try:
                    kind, iso = "date", date(y, mo, d).isoformat()
                except ValueError:
                    pass
            elif ROLLING_RE.search(deadline_raw):
                kind = "rolling"
            elif NOT_SPEC_RE.search(deadline_raw):
                kind = "ns"

            if kind == "rolling":
                deadline = "Rolling"
            elif kind == "date" and iso >= date.today().isoformat():
                deadline = iso
            elif kind == "ns":
                deadline = "Not specified"
            else:
                continue

            out.append({
                "Scheme": title,
                "Agency": normalize_agency(agency_raw),
                "Deadline": deadline,
                "Link": link,
            })
    return out


def main():
    rows = []
    try:
        rows.extend(fetch_bitmesra())
    except Exception as e:
        print(f"BIT Mesra fetch failed: {e}")
    try:
        rows.extend(fetch_phdtalks())
    except Exception as e:
        print(f"PhDTalks fetch failed: {e}")

    if not rows:
        print("No valid rows fetched; keeping existing calls.json unchanged.")
        sys.exit(0)

    seen = set()
    merged = []
    for r in rows:
        key = norm(r["Scheme"])[:80] + "|" + norm(r["Agency"])
        if key in seen:
            continue
        seen.add(key)
        merged.append(r)

    def sort_key(x):
        dl = x["Deadline"]
        if re.match(r"^\d{4}-\d{2}-\d{2}$", dl):
            return (0, dl, x["Scheme"].lower())
        if dl.lower() == "not specified":
            return (2, "", x["Scheme"].lower())
        return (1, "", x["Scheme"].lower())

    merged.sort(key=sort_key)

    with open(OUT, "w", encoding="utf-8") as f:
        json.dump(merged, f, indent=2, ensure_ascii=False)

    print(f"Wrote {len(merged)} merged calls to {OUT}")
    sys.exit(0)


if __name__ == "__main__":
    main()
