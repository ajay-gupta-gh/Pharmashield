"""Extract factual, district-scoped observations from public IDSP weekly PDFs.

No clinical narrative or personal data is retained. PDF extraction is deliberately
conservative: ambiguous rows are quarantined, never guessed or filled with zero.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import logging
import re
from concurrent.futures import ProcessPoolExecutor
from datetime import date, datetime, timedelta, timezone
from pathlib import Path

REGIONS = {
    "mumbai": ("Maharashtra", "Mumbai"), "mumbaicity": ("Maharashtra", "Mumbai"),
    "mumbaisuburban": ("Maharashtra", "Mumbai"),
    "hyderabad": ("Telangana", "Hyderabad"),
    "bengaluruurban": ("Karnataka", "Bengaluru"), "bangaloreurban": ("Karnataka", "Bengaluru"),
    "bbmp": ("Karnataka", "Bengaluru"),
}
DISEASES = {
    "acutediarrhealdisease": "Acute diarrhoeal disease", "acutediarrhoealdisease": "Acute diarrhoeal disease",
    "foodpoisoning": "Food poisoning", "suspectedfoodpoisoning": "Suspected food poisoning",
    "chickenpox": "Chickenpox", "dengue": "Dengue", "measles": "Measles",
    "chikungunya": "Chikungunya", "malaria": "Malaria", "hepatitisa": "Hepatitis A",
    "fever": "Fever (unspecified)", "feverwithrash": "Fever with rash", "typhoid": "Typhoid",
}


def compact(value):
    return re.sub(r"[^a-z0-9]", "", str(value or "").lower())


def parse_date(value):
    try:
        return datetime.strptime(re.sub(r"\s+", "", str(value)), "%d-%m-%Y").date().isoformat()
    except ValueError:
        return None


def parse_report(item):
    import pdfplumber
    logging.getLogger("pdfminer").setLevel(logging.ERROR)
    path, url, year = Path(item["file"]), item["url"], item["year"]
    report = {"url": url, "sha256": hashlib.sha256(path.read_bytes()).hexdigest(), "status": "parsed", "week": None}
    observations, rejected = [], []
    try:
        with pdfplumber.open(path) as pdf:
            header = pdf.pages[0].extract_text() or ""
            match = re.search(r"\b(\d{1,2})\s*(?:st|nd|rd|th)\s*week", header, re.I)
            if not match or str(year) not in header:
                raise ValueError("Report year/week could not be verified")
            week = int(match[1]); week_end = date.fromisocalendar(year, week, 7)
            created = re.search(r"D:(\d{8})", str(pdf.metadata.get("CreationDate", "")))
            created_date = datetime.strptime(created[1], "%Y%m%d").date() if created else None
            # PDF creation is not proof of public publication. Preserve this limitation.
            available = max(week_end + timedelta(days=7), created_date or week_end)
            report.update(week=week, year=year, week_end=week_end.isoformat(), pdf_created_at=created_date.isoformat() if created_date else None,
                          assumed_available_at=available.isoformat(), pages=len(pdf.pages))
            for page_number, page in enumerate(pdf.pages, 1):
                for table in page.extract_tables():
                    for row in table:
                        if len(row) < 7:
                            continue
                        district = compact(row[2])
                        if district not in REGIONS:
                            continue
                        state, region = REGIONS[district]
                        event_id = re.sub(r"\s+", "", str(row[0] or ""))
                        reason = None
                        if compact(row[1]) != compact(state): reason = "State/district mismatch"
                        if not re.fullmatch(r"[A-Z]{2}/[A-Z]{2,5}/\d{4}/\d{1,2}/\d+", event_id): reason = "Invalid outbreak ID"
                        cases = re.sub(r"[\s,]+", "", str(row[4] or ""))
                        deaths = re.sub(r"[\s,]+", "", str(row[5] or ""))
                        if not cases.isdigit() or (deaths and not deaths.isdigit()): reason = "Ambiguous numeric cells"
                        onset = parse_date(row[6])
                        reported = parse_date(row[7]) if len(row) >= 10 else None
                        if not onset: reason = "Invalid onset date"
                        if reason:
                            rejected.append({"source_url": url, "source_page": page_number, "district": str(row[2]), "reason": reason})
                            continue
                        raw_disease = " ".join(str(row[3] or "").split())
                        if not raw_disease: continue
                        observations.append({"event_id": event_id, "region": region, "state": state,
                                             "district": " ".join(str(row[2]).split()),
                                             "disease": DISEASES.get(compact(raw_disease), raw_disease),
                                             "reported_cases": int(cases), "reported_deaths": int(deaths) if deaths else None,
                                             "onset_date": onset, "district_reported_date": reported,
                                             "report_week": week, "report_year": year, "report_week_end": week_end.isoformat(),
                                             "assumed_available_at": max(available.isoformat(), reported or available.isoformat()),
                                             "source_url": url, "source_page": page_number, "source_sha256": report["sha256"],
                                             "data_origin": "official_idsp"})
    except Exception as error:
        report.update(status="parse_failed", error=type(error).__name__)
    return report, observations, rejected


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--manifest", type=Path, required=True, help="JSON download manifest with url, file and status")
    parser.add_argument("--year", type=int, default=2025)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    items = [{**item, "year": args.year} for item in json.loads(args.manifest.read_text()) if item.get("status") == "downloaded"]
    reports, observations, quarantine = [], [], []
    with ProcessPoolExecutor(max_workers=2) as pool:
        for report, rows, rejected in pool.map(parse_report, items):
            reports.append(report); observations.extend(rows); quarantine.extend(rejected)
            if len(reports) % 5 == 0: print(f"Parsed {len(reports)}/{len(items)} official reports", flush=True)
    unique = {(row["event_id"], row["source_url"], row["reported_cases"]): row for row in observations}
    observations = sorted(unique.values(), key=lambda row: (row["assumed_available_at"], row["event_id"]))
    bundle = {"format_version": 1, "year": args.year, "retrieved_at": datetime.now(timezone.utc).isoformat(),
              "source_index": "https://idsp.mohfw.gov.in/index4.php?lang=1&level=0&lid=3689&linkid=406",
              "geography": {"Mumbai": "Mumbai City and Mumbai Suburban districts; excludes Thane and the wider metro",
                            "Hyderabad": "Hyderabad district; excludes Rangareddy and Medchal-Malkajgiri",
                            "Bengaluru": "Bengaluru Urban/BBMP; excludes Bengaluru Rural"},
              "availability_policy": "Assumed available no earlier than max(PDF creation date, reporting week end + 7 days, district report date). Public publication timestamps are unverified; this is not a verified point-in-time production backtest.",
              "coverage_note": "Only fetched, successfully parsed reports are covered. Missing reports/district mentions mean unknown incidence, not zero cases. Observations may revise the same outbreak; deduplicate by event ID.",
              "reports": reports, "observations": observations, "quarantine": quarantine}
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(json.dumps(bundle, indent=2, ensure_ascii=False))
    print(json.dumps({"reports": len(reports), "observations": len(observations), "events": len({r['event_id'] for r in observations}),
                      "regions": {region: len({r['event_id'] for r in observations if r['region'] == region}) for region in ['Mumbai','Hyderabad','Bengaluru']}, "quarantined": len(quarantine)}))


if __name__ == "__main__": main()
