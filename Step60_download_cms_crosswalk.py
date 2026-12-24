"""Download Medicare specialty mappings and check them against the Step 40 NUCC data."""
import csv
import json
import re
import sys
from collections import defaultdict
from pathlib import Path
from tempfile import TemporaryDirectory

import requests

# This is the CMS series endpoint. Individual releases have different dataset IDs.
CMS_URL = "https://data.cms.gov/data-api/v1/dataset/113eb0bc-0c9a-4d91-9f93-3f6b28c0bf6b/data"
PAGE_SIZE = 5000
SPECIALTY = "MEDICARE SPECIALTY CODE"
PROVIDER = "MEDICARE PROVIDER/SUPPLIER TYPE DESCRIPTION"
TAXONOMY = "PROVIDER TAXONOMY CODE"
DESCRIPTION = "PROVIDER TAXONOMY DESCRIPTION:  TYPE, CLASSIFICATION, SPECIALIZATION"
STEM = "cms_taxonomy_crosswalk"


def download(session):
    """Use the CMS count to catch partial downloads before replacing any files."""
    stats = session.get(f"{CMS_URL}/stats", timeout=30)
    stats.raise_for_status()
    meta = stats.json()
    count = meta.get("total_rows") if isinstance(meta, dict) else None
    if type(count) is not int or count < 1:
        raise ValueError(f"Invalid CMS total_rows: {count!r}")

    rows = []
    while len(rows) < count:
        params = {"size": PAGE_SIZE, "offset": len(rows)}
        response = session.get(CMS_URL, params=params, timeout=60)
        response.raise_for_status()
        page = response.json()
        if not isinstance(page, list) or not page or len(rows) + len(page) > count:
            raise ValueError(f"Inconsistent CMS page at offset {len(rows)} of {count}")
        rows.extend(page)
    return rows


def read_nucc(path):
    """Index taxonomy codes only. Grouping nodes have no combined_code."""
    with path.open(encoding="utf-8-sig", newline="") as source:
        reader = csv.DictReader(source)
        required = {"combined_code", "scraped_code_id", "scraped_deactivation_date"}
        if not required.issubset(reader.fieldnames or []):
            raise ValueError(f"Expected Step 40 columns in {path}")
        by_code = {}
        for row in reader:
            if any(row.get(key) is None for key in required):
                raise ValueError(f"Incomplete NUCC row at line {reader.line_num} in {path}")
            code = row["combined_code"].strip()
            if code:
                if code in by_code:
                    raise ValueError(f"Duplicate NUCC code {code} in {path}")
                by_code[code] = row
    if not by_code:
        raise ValueError(f"No NUCC codes in {path}")
    return by_code


def normalize(rows, nucc):
    """Keep one record per CMS row, including repeated pairs and uncoded specialties."""
    for number, row in enumerate(rows, 1):
        if not isinstance(row, dict) or not all(
            key in row and (row[key] is None or isinstance(row[key], str))
            for key in (SPECIALTY, PROVIDER, TAXONOMY, DESCRIPTION)
        ):
            raise ValueError(f"Unexpected CMS columns or values in row {number}")

        raw = row[SPECIALTY] or ""
        # CMS uses bracketed footnotes, e.g. A0[7]. Keep leading zeros in codes.
        specialty = re.sub(r"(?:\s*\[\d+\])+$", "", raw.strip())
        code = (row[TAXONOMY] or "").strip()
        if specialty and not re.fullmatch(r"[0-9A-Z]{2}", specialty):
            raise ValueError(f"Unexpected Medicare specialty {raw!r} in row {number}")
        if not (specialty or code):
            raise ValueError(f"No codes in CMS row {number}")

        node = nucc.get(code, {})
        status = "matched" if node else "unmatched"
        if not code:
            status = "no_taxonomy"
        yield {
            "medicare_specialty_code": specialty,
            "medicare_specialty_code_raw": raw,
            "medicare_provider_supplier_type_description": (row[PROVIDER] or "").strip(),
            "nucc_taxonomy_code": code,
            "cms_taxonomy_description": (row[DESCRIPTION] or "").strip(),
            "nucc_match": status,
            "nucc_code_id": node.get("scraped_code_id", ""),
            "nucc_deactivation_date": node.get("scraped_deactivation_date", ""),
        }


def summary(rows):
    by_taxonomy = defaultdict(set)
    specialties, taxonomies = set(), set()
    uncoded, unmatched, dated = [], set(), set()
    for row in rows:
        code, specialty = row["nucc_taxonomy_code"], row["medicare_specialty_code"]
        if specialty:
            specialties.add(specialty)
        if not code:
            uncoded.append(specialty)
            continue
        taxonomies.add(code)
        if specialty:
            by_taxonomy[code].add(specialty)
        if row["nucc_match"] == "unmatched":
            unmatched.add(code)
        if row["nucc_deactivation_date"]:
            dated.add(code)
    lines = [
        "CMS Medicare Provider and Supplier Taxonomy Crosswalk",
        f"Source: {CMS_URL}",
        f"CMS rows: {len(rows)}",
        f"Distinct Medicare specialties: {len(specialties)}",
        f"Distinct nonblank taxonomy codes: {len(taxonomies)}",
        f"Taxonomy codes with multiple Medicare specialties: {sum(len(s) > 1 for s in by_taxonomy.values())}",
    ]
    for label, values in [
        ("Rows without a taxonomy code (Medicare specialties)", uncoded),
        ("Taxonomy codes absent from the NUCC merge", unmatched),
        ("Taxonomy codes with a NUCC deactivation date", dated),
    ]:
        suffix = " — " + ", ".join(sorted(values)) if values else ""
        lines.append(f"{label}: {len(values)}{suffix}")
    return "\n".join(lines) + "\n"


def refresh(session, data_dir):
    nucc = read_nucc(data_dir / "merged_nucc_data.csv")
    raw = download(session)
    rows = list(normalize(raw, nucc))
    report = summary(rows)

    # Finish parsing and writing all three files before publishing the first one.
    with TemporaryDirectory(dir=data_dir) as temp:
        stage = Path(temp)
        (stage / f"{STEM}.json").write_text(
            json.dumps(raw, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
        )
        with (stage / f"{STEM}.csv").open("w", newline="", encoding="utf-8") as output:
            writer = csv.DictWriter(output, fieldnames=rows[0].keys(), lineterminator="\n")
            writer.writeheader()
            writer.writerows(rows)
        (stage / f"{STEM}_summary.txt").write_text(report, encoding="utf-8")
        for path in stage.iterdir():
            path.replace(data_dir / path.name)
    return report


if __name__ == "__main__":
    try:
        with requests.Session() as session:
            print(refresh(session, Path(__file__).resolve().parent / "data"), end="")
    except (requests.RequestException, OSError, ValueError, csv.Error) as exc:
        sys.exit(f"CMS crosswalk refresh failed: {exc}")
