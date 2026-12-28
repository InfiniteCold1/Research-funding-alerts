import json
import re
import urllib.request
from datetime import date

JINA_URL = "https://r.jina.ai/https://bitmesra.ac.in/Other-Department-Pages/content/1/202/698"
OUT = "calls.json"
UA = {"User-Agent": "Mozilla/5.0"}

ROLLING_RE = re.compile(
    r"(throughout the year|rolling call|always open|open\s*/\s*rolling)",
    re.I,
)
EXPIRED_RE = re.compile(r"\b(expired|closed|inactive)\b", re.I)


def get(url):
    req = urllib.request.Request(url, headers=UA)
    with urllib.request.urlopen(req, timeout=60) as r:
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
    links = re.findall(r"\[[^\]]*\]\((https?://[^)\s]+)\)", block)
    return links[0].rstrip(".,;)") if links else ""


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


def normalize_agency(raw):
    s = clean(raw)
    low = s.lower()
    for key, val in [
        ("icssr", "ICSSR"), ("icmr", "ICMR"), ("anrf", "ANRF"),
        ("birac", "BIRAC"), ("drdo", "DRDO"), ("csir", "CSIR"),
        ("embo", "EMBO"), ("igstc", "IGSTC"), ("dbt", "DBT"),
        ("dst", "DST"), ("swiss", "DST-SNSF"), ("snsf", "DST-SNSF"),
        ("dfg", "ICSSR-DFG"), ("adbi", "ICSSR & ADBI"),
        ("neograf", "NeoGraf"), ("bilink", "BILINK"),
        ("steel", "Ministry of Steel"), ("mospi", "MoSPI"),
        ("ncpor", "NCPOR"), ("ugc", "UGC"),
    ]:
        if key in low:
            return val
    m = re.search(r"\(([A-Z][A-Z0-9&./-]{1,12})\)", s)
    return m.group(1) if m else (s[:60] if s else "—")


def main():
    text = get(JINA_URL)
    blocks = re.split(r"➡\s*\d+\s*", text)[1:]
    out = []

    for block in blocks:
        block = clean(block)
        if not block or EXPIRED_RE.search(block):
            continue

        m_date = re.search(r"\b(\d{4}-\d{2}-\d{2})\b", block)
        m_roll = ROLLING_RE.search(block)
        m_ns = re.search(r"Not specified", block, re.I)

        if m_date:
            pos = m_date.start()
            deadline = m_date.group(1)
            if deadline < date.today().isoformat():
                continue  # hide expired
        elif m_roll:
            pos = m_roll.start()
            deadline = "Rolling"
        elif m_ns:
            pos = m_ns.start()
            deadline = "Not specified"
        else:
            continue  # unknown format, skip

        agency_raw = block[:pos].strip()
        rest = block[pos:].strip()

        # remove date/rolling token from start of rest
        rest = re.sub(r"^\d{4}-\d{2}-\d{2}\s*", "", rest)
        rest = re.sub(r"^(Throughout the year|Rolling call|Always Open|Open\s*/\s*Rolling|Not specified)\s*", "", rest, flags=re.I)

        title = clean_title(rest)
        if not title or len(title) < 5:
            continue

        out.append({
            "Scheme": title,
            "Agency": normalize_agency(agency_raw),
            "Deadline": deadline,
            "Link": extract_link(block),
        })

    # dedupe by normalized title
    seen = set()
    merged = []
    for r in out:
        key = norm(r["Scheme"])[:80]
        if key in seen:
            continue
        seen.add(key)
        merged.append(r)

    def sort_key(x):
        if re.match(r"^\d{4}-\d{2}-\d{2}$", x["Deadline"]):
            return (0, x["Deadline"], x["Scheme"].lower())
        if x["Deadline"].lower() == "not specified":
            return (2, "", x["Scheme"].lower())
        return (1, "", x["Scheme"].lower())

    merged.sort(key=sort_key)

    with open(OUT, "w", encoding="utf-8") as f:
        json.dump(merged, f, indent=2, ensure_ascii=False)

    print(f"Wrote {len(merged)} calls to {OUT}")


if __name__ == "__main__":
    main()
