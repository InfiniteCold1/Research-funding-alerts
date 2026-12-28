import json
import re
import sys
import urllib.request
from datetime import date

JINA_URL = "https://r.jina.ai/https://bitmesra.ac.in/Other-Department-Pages/content/1/202/698"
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

    # Trim descriptive suffix after en/em dash only when safe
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
    rest = body[pos:].strip()
    rest = rest[len(token):].strip()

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

    link = extract_link(body)
    return {
        "Scheme": title,
        "Agency": normalize_agency(agency_raw),
        "Deadline": deadline,
        "Link": link,
    }


def fetch_bitmesra():
    text = get(JINA_URL)
    out = []

    # Format A: flat numbered blocks separated by "Active <number>"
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

    # Format B: older arrow blocks "➡ 1 ..."
    if not out and "➡" in text:
        blocks = re.split(r"➡\s*\d+\s*", text)[1:]
        for block in blocks:
            rec = parse_body(block)
            if rec:
                out.append(rec)

    return out


def main():
    try:
        rows = fetch_bitmesra()
    except Exception as e:
        print(f"Fetch failed: {e}")
        rows = []

    if not rows:
        print("No valid active rows fetched; keeping existing calls.json unchanged.")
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

    print(f"Wrote {len(merged)} accurate BIT Mesra calls to {OUT}")
    sys.exit(0)


if __name__ == "__main__":
    main()
