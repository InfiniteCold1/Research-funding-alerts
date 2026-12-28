import json
import re
import sys
import urllib.request
from datetime import date

JINA_URL = "https://r.jina.ai/https://bitmesra.ac.in/Other-Department-Pages/content/1/202/698"
OUT = "calls.json"
UA = {"User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36"}

ROLLING_RE = re.compile(
    r"(throughout\s+the\s+year|rolling\s+call|rolling|always\s+open|open\s*/\s*rolling)",
    re.I,
)
EXPIRED_RE = re.compile(r"\b(link\s*expired|expired|closed|inactive)\b", re.I)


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
        if re.search(r"apply|submit|application|portal|login|pdf|notification", label, re.I):
            return url.rstrip(".,;)")
    if md_links:
        return md_links[0][1].rstrip(".,;)")
    raw = re.search(r"https?://[^\s<>)\]\"']+", block)
    return raw.group(0).rstrip(".,;)") if raw else ""


def clean_title(raw):
    t = clean(raw)
    t = re.split(r"\[", t, maxsplit=1)[0].strip()
    t = re.sub(r"\s*Active\s*$", "", t, flags=re.I).strip(" -|.")
    t = re.split(r"\.\s+(?=[A-Z])", t, maxsplit=1)[0].strip()
    t = re.sub(r"\s*(Active|Expired|Apply Now|View Official.*)$", "", t, flags=re.I)
    t = balance_brackets(t)
    if len(t) > 140:
        t = t[:137].rsplit(" ", 1)[0] + "…"
    return clean(t)


def normalize_agency(raw, title="", link=""):
    blob = f"{raw} {title} {link}".lower()
    if ("icssr" in blob or "social science" in blob) and ("adbi" in blob or "asian development bank" in blob):
        return "ICSSR & ADBI"
    if ("icssr" in blob or "social science" in blob) and ("dfg" in blob or "german research" in blob):
        return "ICSSR-DFG"
    if ("dst" in blob or "science" in blob) and ("snsf" in blob or "swiss" in blob):
        return "DST-SNSF"
    for key, val in [
        ("icmr", "ICMR"), ("birac", "BIRAC"), ("anrf", "ANRF"),
        ("drdo", "DRDO"), ("csir", "CSIR"), ("embo", "EMBO"),
        ("igstc", "IGSTC"), ("nbhm", "NBHM"), ("brns", "BRNS"),
        ("dbt", "DBT"), ("dst", "DST"), ("meity", "MeITy"),
        ("mnre", "MNRE"), ("neograf", "NeoGraf"), ("bilink", "BILINK"),
        ("steel", "Ministry of Steel"), ("mospi", "MoSPI"),
        ("ncpor", "NCPOR"), ("ugc", "UGC"),
    ]:
        if key in blob:
            return val
    m = re.search(r"\(([A-Z][A-Z0-9&./-]{1,12})\)", clean(raw))
    return m.group(1) if m else (clean(raw)[:60] if clean(raw) else "—")


def parse_dd_mm_yyyy(s):
    """
    Strictly parse DD-MM-YYYY as Day-Month-Year.
    Returns ISO YYYY-MM-DD or None.
    """
    m = re.search(r"\b(\d{1,2})-(\d{1,2})-(\d{4})\b", clean(s))
    if not m:
        return None
    day, month, year = int(m.group(1)), int(m.group(2)), int(m.group(3))
    if not (1 <= month <= 12 and 1 <= day <= 31):
        return None
    try:
        return date(year, month, day).isoformat()
    except ValueError:
        return None


def fetch_bitmesra():
    text = get(JINA_URL)
    blocks = re.split(r"➡\s*\d+\s*", text)[1:]
    out = []

    for block in blocks:
        block = clean(block)
        if not block or EXPIRED_RE.search(block):
            continue

        m_date = re.search(r"\b(\d{1,2}-\d{1,2}-\d{4})\b", block)
        m_roll = ROLLING_RE.search(block)
        m_ns = re.search(r"Not\s+specified", block, re.I)

        pos = 10**9
        deadline = None

        if m_date and m_date.start() < pos:
            pos = m_date.start()
            iso = parse_dd_mm_yyyy(m_date.group(1))
            if not iso or iso < date.today().isoformat():
                continue  # Drop expired dates
            deadline = iso

        if m_roll and m_roll.start() < pos:
            pos = m_roll.start()
            deadline = "Rolling"

        if m_ns and m_ns.start() < pos:
            pos = m_ns.start()
            deadline = "Not specified"

        if pos == 10**9 or not deadline:
            continue

        agency_raw = block[:pos].strip()
        rest = block[pos:].strip()
        rest = re.sub(r"^\d{1,2}-\d{1,2}-\d{4}\s*", "", rest)
        rest = re.sub(
            r"^(Throughout\s+the\s+year|Rolling\s+call|Rolling|Always\s+Open|Open\s*/\s*Rolling|Not\s+specified)\s*",
            "", rest, flags=re.I
        )

        title = clean_title(rest)
        if not title or len(title) < 5:
            continue

        link = extract_link(block)
        out.append({
            "Scheme": title,
            "Agency": normalize_agency(agency_raw, title, link),
            "Deadline": deadline,
            "Link": link,
        })
    return out


def main():
    try:
        rows = fetch_bitmesra()
    except Exception as e:
        print(f"Scrape failed: {e}")
        rows = []

    if not rows:
        print("No valid active rows fetched; keeping existing calls.json unchanged.")
        sys.exit(0)

    # Deduplicate by normalized title
    seen = set()
    merged = []
    for r in rows:
        key = norm(r["Scheme"])[:80]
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

    print(f"Wrote {len(merged)} accurate calls to {OUT}")
    sys.exit(0)


if __name__ == "__main__":
    main()
