import json
import re
import sys
import urllib.request
from datetime import date, datetime

JINA_URL = "https://r.jina.ai/https://bitmesra.ac.in/Other-Department-Pages/content/1/202/698"
OUT = "calls.json"
UA = {
    "User-Agent": (
        "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
        "AppleWebKit/537.36 (KHTML, like Gecko) "
        "Chrome/120.0.0.0 Safari/537.36"
    )
}

EXPIRED_RE = re.compile(r"\b(link\s*expired|expired|closed|inactive)\b", re.I)
ROLLING_RE = re.compile(
    r"(throughout\s+the\s+year|rolling\s+call|rolling|always\s+open|open\s*/\s*rolling)",
    re.I,
)
NOT_SPEC_RE = re.compile(r"\bnot\s+specified\b", re.I)

DATE_ISO_RE = re.compile(r"\b(20\d{2})-(\d{2})-(\d{2})\b")
DATE_DMY_RE = re.compile(r"\b(\d{1,2})-(\d{1,2})-(20\d{2})\b")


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
    md_links = re.findall(r"\[([^\]]+)\]\((https?://[^)\s]+)\)", block)
    for label, url in md_links:
        if re.search(r"apply|submit|portal|letter of intent|pdf", label, re.I):
            return url.rstrip(".,;)")
    if md_links:
        return md_links[0][1].rstrip(".,;)")
    raw = re.search(r"https?://[^\s<>)\]\"']+", block)
    return raw.group(0).rstrip(".,;)") if raw else ""


def clean_title(raw):
    t = clean(raw)
    t = re.split(r"\[", t, maxsplit=1)[0].strip()
    t = re.sub(r"\s*(Active|Expired|Apply Now|View Official.*)$", "", t, flags=re.I)
    t = re.split(r"\.\s+(?=[A-Z])", t, maxsplit=1)[0].strip()
    t = balance_brackets(t)
    if len(t) > 140:
        t = t[:137].rsplit(" ", 1)[0] + "…"
    return clean(t)


def normalize_agency(raw, title="", link=""):
    blob = f"{raw} {title} {link}".lower()

    if ("icssr" in blob or "social science" in blob) and ("dfg" in blob or "german research" in blob):
        return "ICSSR-DFG"
    if ("icssr" in blob or "social science" in blob) and ("adbi" in blob or "asian development bank" in blob):
        return "ICSSR & ADBI"
    if ("dst" in blob or "science" in blob) and ("snsf" in blob or "swiss" in blob):
        return "DST-SNSF"

    for key, val in [
        ("icmr", "ICMR"), ("birac", "BIRAC"), ("anrf", "ANRF"),
        ("drdo", "DRDO"), ("csir", "CSIR"), ("embo", "EMBO"),
        ("igstc", "IGSTC"), ("nbhm", "NBHM"), ("brns", "BRNS"),
        ("dbt", "DBT"), ("dst", "DST"), ("meity", "MeitY"),
        ("mnre", "MNRE"), ("neograf", "NeoGraf"), ("bilink", "BILINK"),
        ("steel", "Ministry of Steel"), ("mospi", "MoSPI"),
        ("ncpor", "NCPOR"), ("ugc", "UGC"),
    ]:
        if key in blob:
            return val

    m = re.search(r"\(([A-Z][A-Z0-9&./-]{1,12})\)", clean(raw))
    return m.group(1) if m else (clean(raw)[:60] if clean(raw) else "—")


def parse_deadline_token(body):
    """
    Find the first deadline token in a BIT Mesra block.
    Returns (pos, kind, iso_or_token, raw_match) or None.
    """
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

    if kind == "iso":
        iso = m.group(0)
        if iso < date.today().isoformat():
            return None
        return pos, kind, iso, m.group(0)

    if kind == "dmy":
        day, month, year = map(int, m.groups())
        try:
            iso = date(year, month, day).isoformat()
        except ValueError:
            return None
        if iso < date.today().isoformat():
            return None
        return pos, kind, iso, m.group(0)

    if kind == "rolling":
        return pos, "rolling", "Rolling", m.group(0)

    if kind == "ns":
        return pos, "ns", "Not specified", m.group(0)

    return None


def parse_block(block):
    block = clean(block)
    if not block or EXPIRED_RE.search(block):
        return None

    found = parse_deadline_token(block)
    if not found:
        return None

    pos, kind, deadline_iso, token = found

    agency_raw = block[:pos].strip()
    rest = block[pos + len(token):].strip()
    rest = re.sub(r"^[:\-|•>\s]+", "", rest)

    title = clean_title(rest)
    if not title or len(title) < 5:
        return None

    link = extract_link(block)
    agency = normalize_agency(agency_raw, title, link)

    return {
        "Scheme": title,
        "Agency": agency,
        "Deadline": deadline_iso,
        "Link": link,
    }


def fetch_bitmesra():
    text = get(JINA_URL)
    out = []

    # 1) Parse Markdown tables if present
    lines = text.splitlines()
    i = 0
    while i < len(lines) - 1:
        if "|" in lines[i] and re.match(r"^\s*\|?\s*:?-{2,}", lines[i + 1]):
            def split_row(line):
                return [clean(c) for c in line.strip().strip("|").split("|")]

            headers = [h.lower() for h in split_row(lines[i])]
            j = i + 2
            while j < len(lines) and "|" in lines[j] and lines[j].strip():
                if re.match(r"^\s*\|?\s*:?-{2,}", lines[j]):
                    j += 1
                    continue
                cells = split_row(lines[j])
                combined = " ".join(cells)

                found = parse_deadline_token(combined)
                if found:
                    pos, kind, dl, token = found
                    # Try to pull title from longest cell that is not date/agency
                    title = ""
                    agency = ""
                    for c in cells:
                        if not c:
                            continue
                        if parse_deadline_token(c):
                            if not agency and len(c) <= 60:
                                agency = c
                            continue
                        if len(c) > len(title):
                            title = c

                    title = clean_title(title)
                    if title and len(title) >= 5:
                        link = extract_link(combined)
                        out.append({
                            "Scheme": title,
                            "Agency": normalize_agency(agency, title, link),
                            "Deadline": dl,
                            "Link": link,
                        })
                j += 1
            i = j
        else:
            i += 1

    # 2) Parse flat "Active <n>" blocks (current Jina format for BIT Mesra)
    flat = re.sub(r"\s+", " ", text)
    chunks = re.split(r"\s*Active\s+(?=\d+\s)", flat)
    for chunk in chunks:
        if "Markdown Content:" in chunk:
            chunk = chunk.split("Markdown Content:", 1)[1]
        chunk = chunk.strip()
        m = re.match(r"^(\d+)\s+(.*)$", chunk)
        if not m:
            continue
        rec = parse_block(m.group(2))
        if rec:
            out.append(rec)

    # 3) Parse arrow blocks "➡ 1 ..." (older Jina format)
    if not out and "➡" in text:
        for block in re.split(r"➡\s*\d+\s*", text)[1:]:
            rec = parse_block(block)
            if rec:
                out.append(rec)

    return out


def dedupe(records):
    seen = set()
    result = []
    for r in records:
        key = norm(r["Scheme"])[:80] + "|" + norm(r["Agency"])
        if key in seen:
            continue
        seen.add(key)
        result.append(r)

    def sort_key(x):
        dl = x["Deadline"]
        if re.match(r"^\d{4}-\d{2}-\d{2}$", dl):
            return (0, dl, x["Scheme"].lower())
        if dl.lower() == "not specified":
            return (2, "", x["Scheme"].lower())
        return (1, "", x["Scheme"].lower())

    result.sort(key=sort_key)
    return result


def main():
    try:
        rows = fetch_bitmesra()
    except Exception as e:
        print(f"BIT Mesra fetch failed: {e}")
        rows = []

    if not rows:
        print("No valid active rows fetched; keeping existing calls.json unchanged.")
        sys.exit(0)

    merged = dedupe(rows)

    with open(OUT, "w", encoding="utf-8") as f:
        json.dump(merged, f, indent=2, ensure_ascii=False)

    print(f"Wrote {len(merged)} BIT Mesra calls to {OUT}")
    sys.exit(0)


if __name__ == "__main__":
    main()
