#!/usr/bin/env python3
"""Build an OFSI ConList.csv compatible file from the official UK Sanctions List.

OFSI's Consolidated List (ConList.csv, "2022 format") closed on 28 January 2026 and its
download URL now answers HTTP 409. The UK Sanctions List published by the FCDO is the
only UK list. This script reads the UK Sanctions List CSV and writes the same 36
columns, date formats and row layout that ConList.csv used, so tools that parsed
ConList.csv keep working by changing one URL.

Only financial sanctions targets are written (entries whose "Sanctions Imposed"
include "Asset freeze"), which is the scope the OFSI list had.

Contains public sector information licensed under the Open Government Licence v3.0.
Source: UK Sanctions List, Foreign, Commonwealth & Development Office.

Standard library only. Usage:
    python build.py [--source UK-Sanctions-List.csv] [--out dist]
"""
from __future__ import annotations

import argparse
import csv
import datetime as dt
import hashlib
import io
import json
import re
import sys
import urllib.request
from collections import OrderedDict
from pathlib import Path

SOURCE_URL = "https://sanctionslist.fcdo.gov.uk/docs/UK-Sanctions-List.csv"
SOURCE_PAGE = "https://www.gov.uk/government/publications/the-uk-sanctions-list"
LICENCE_URL = "https://www.nationalarchives.gov.uk/doc/open-government-licence/version/3/"
ATTRIBUTION = (
    "Contains public sector information licensed under the Open Government Licence v3.0. "
    "Source: UK Sanctions List, Foreign, Commonwealth & Development Office."
)
REPO = "Mattbusel/ofsi-conlist-compat"
GLOBAL_SCREENING_URL = (
    "https://tensorust.com/restricted-parties/checkout"
    "?utm_source=ofsi-compat&utm_medium=manifest&utm_campaign=global#global"
)

# The header row of ConList.csv (2022 format), verbatim.
CONLIST_HEADER = [
    "Name 6", "Name 1", "Name 2", "Name 3", "Name 4", "Name 5", "Title",
    "Name Non-Latin Script", "Non-Latin Script Type", "Non-Latin Script Language",
    "DOB", "Town of Birth", "Country of Birth", "Nationality", "Passport Number",
    "Passport Details", "National Identification Number", "National Identification Details",
    "Position", "Address 1", "Address 2", "Address 3", "Address 4", "Address 5", "Address 6",
    "Post/Zip Code", "Country", "Other Information", "Group Type", "Alias Type",
    "Alias Quality", "Regime", "Listed On", "UK Sanctions List Date Designated",
    "Last Updated", "Group ID",
]

# Regime names as ConList.csv printed them, keyed by the UK Sanctions List's regulation title.
REGIME_NAMES = {
    "Isil (Da'esh) and Al-Qaeda (United Nations Sanctions) (EU Exit) Regulations 2019": "ISIL (Da'esh) and Al-Qaida",
    "The Counter-Terrorism (International Sanctions) (EU Exit) Regulations 2019": "Counter-Terrorism (International)",
    "The Counter-Terrorism (Sanctions) (EU Exit) Regulations 2019": "Counter-Terrorism (Domestic)",
    "The Iran (Sanctions) (Nuclear) (EU Exit) Regulations 2019": "Iran (Nuclear)",
    "The Iran (Sanctions) Regulations 2023": "Iran",
    "The Republic of Belarus (Sanctions) (EU Exit) Regulations 2019": "Belarus",
    "The Republic of Guinea-Bissau (Sanctions) (EU Exit) Regulations 2019": "Guinea-Bissau",
    "The Global Anti-Corruption Sanctions Regulations 2021": "Global Anti-Corruption",
    "The Global Human Rights Sanctions Regulations 2020": "Global Human Rights",
    "The Global Irregular Migration and Trafficking in Persons Sanctions Regulations 2025": "Global Irregular Migration and Trafficking in Persons",
}

ALIAS_TYPES = {"primary name": "Primary name", "primary name variation": "Primary name variation"}
ALIAS_QUALITY = {"good quality a.k.a": "Good quality", "low quality a.k.a": "Low quality"}


def regime_name(title: str) -> str:
    title = clean(title)
    if title in REGIME_NAMES:
        return REGIME_NAMES[title]
    name = re.sub(r"^The ", "", title)
    name = re.sub(r" \(Sanctions\).*$", "", name)
    name = re.sub(r" Sanctions Regulations.*$", "", name)
    return name


def clean(value: str | None) -> str:
    if value is None:
        return ""
    value = value.replace("\r", " ").replace("\n", " ")
    return re.sub(r"\s+", " ", value).strip().lstrip("'").strip()


def dob(value: str) -> str:
    """UK Sanctions List writes unknown parts as dd/mm; ConList.csv wrote 00."""
    value = clean(value)
    if not value:
        return ""
    value = value.replace("dd", "00").replace("mm", "00")
    if re.fullmatch(r"\d{4}", value):
        return "00/00/" + value
    # A part the source leaves open ("19yy") has no ConList.csv form.
    return value if re.fullmatch(r"\d{2}/\d{2}/\d{4}", value) else ""


def numbered(values: list[str]) -> str:
    """One value as is; several as "(1) a (2) b", as ConList.csv did."""
    values = [v for v in values if v]
    if len(values) <= 1:
        return values[0] if values else ""
    return " ".join(f"({i}) {v}" for i, v in enumerate(values, 1))


def synthetic_group_id(unique_id: str) -> str:
    """A stable integer for entries designated after OFSI stopped assigning Group IDs.

    The three-letter regime prefix is read as a base-26 number and the serial is appended:
    RUS1234 -> (R*676 + U*26 + S) * 10000 + 1234. Values start above 1,000,000, so they can
    not collide with OFSI's own Group IDs, and they fit a 32-bit integer column.
    """
    m = re.fullmatch(r"([A-Z]{3})(\d{1,4})", unique_id)
    if not m:
        digest = int(hashlib.sha256(unique_id.encode()).hexdigest(), 16)
        return str(180_000_000 + digest % 100_000_000)
    letters, serial = m.groups()
    base = 0
    for ch in letters:
        base = base * 26 + (ord(ch) - ord("A"))
    return str(base * 10_000 + int(serial))


def uniq(seq):
    return list(OrderedDict.fromkeys(seq))


def read_source(path: Path | None) -> tuple[str, list[dict]]:
    if path:
        raw = path.read_bytes()
    else:
        req = urllib.request.Request(SOURCE_URL, headers={"User-Agent": "ofsi-conlist-compat (+https://github.com/%s)" % REPO})
        with urllib.request.urlopen(req, timeout=300) as resp:
            raw = resp.read()
    text = raw.decode("utf-8-sig")
    first, _, rest = text.partition("\n")
    m = re.search(r"Report Date:\s*(\d{1,2})-([A-Za-z]{3})-(\d{4})", first)
    if not m:
        raise SystemExit("UK Sanctions List CSV: first line is not 'Report Date: DD-Mon-YYYY'")
    report = dt.datetime.strptime("-".join(m.groups()), "%d-%b-%Y").date()
    rows = list(csv.DictReader(io.StringIO(rest)))
    return report.strftime("%d/%m/%Y"), rows


def build(report_date: str, rows: list[dict]) -> tuple[list[list[str]], dict]:
    for col in ("Unique ID", "OFSI Group ID", "Name 6", "Designation Type", "Sanctions Imposed", "Regime Name"):
        if rows and col not in rows[0]:
            raise SystemExit(f"UK Sanctions List CSV: column {col!r} is missing; the format changed")

    by_uid: "OrderedDict[str, list[dict]]" = OrderedDict()
    skipped = 0
    for r in rows:
        if "asset freeze" not in clean(r.get("Sanctions Imposed")).lower():
            skipped += 1
            continue
        by_uid.setdefault(clean(r["Unique ID"]), []).append(r)

    groups: "OrderedDict[str, list[str]]" = OrderedDict()
    for uid, rs in by_uid.items():
        gid = uniq(clean(r["OFSI Group ID"]) for r in rs)
        gid = [g for g in gid if g]
        groups.setdefault(gid[0] if gid else synthetic_group_id(uid), []).append(uid)

    out: list[list[str]] = []
    counts = {"Individual": 0, "Entity": 0, "Ship": 0}
    synthetic = 0
    for gid, uids in groups.items():
        rs = [r for uid in uids for r in by_uid[uid]]
        if not any(clean(r["OFSI Group ID"]) for r in rs):
            synthetic += 1
        f = lambda col: uniq(clean(r.get(col)) for r in rs)

        names = uniq(
            (
                clean(r["Name 6"]), clean(r["Name 1"]), clean(r["Name 2"]), clean(r["Name 3"]),
                clean(r["Name 4"]), clean(r["Name 5"]), clean(r["Title"]),
                clean(r["Name non-latin script"]), clean(r["Non-latin script type"]),
                clean(r["Non-latin script language"]),
                ALIAS_TYPES.get(clean(r["Name type"]).lower(), "AKA"),
                ALIAS_QUALITY.get(clean(r["Alias strength"]).lower(), ""),
            )
            for r in rs
        )
        names = [n for n in names if any(n[:6]) or n[7]] or [("",) * 10 + ("Primary name", "")]
        dobs = uniq(dob(r["D.O.B"]) for r in rs)
        dobs = [d for d in dobs if d] or [""]
        addresses = uniq(
            tuple(clean(r[c]) for c in (
                "Address Line 1", "Address Line 2", "Address Line 3", "Address Line 4",
                "Address Line 5", "Address Line 6", "Address Postal Code", "Address Country"))
            for r in rs
        )
        addresses = [a for a in addresses if any(a)] or [("",) * 8]

        un_refs = [v for v in f("UN Reference Number") if v]
        other = [v for v in f("Other Information") if v]
        reasons = [v for v in f("UK Statement of Reasons") if v]
        gender = [v for v in f("Gender") if v]
        regimes = uniq(regime_name(by_uid[u][0]["Regime Name"]) for u in uids)
        info = [f"(UK Sanctions List Ref):{' and '.join(uids)}."]
        if len(regimes) > 1:
            info.append(f"Listed under the {' and '.join(regimes)} sanctions regimes.")
        if un_refs:
            info.append(f"(UN Ref):{' and '.join(un_refs)}.")
        info.extend(other)
        if reasons:
            info.append(f"(UK Statement of Reasons):{' '.join(reasons)}")
        if gender:
            info.append(f"(Gender):{'/'.join(gender)}")
        other_information = " ".join(info)

        shared = {
            "Town of Birth": numbered(f("Town of birth")),
            "Country of Birth": numbered(f("Country of birth")),
            "Nationality": numbered(f("Nationality(/ies)")),
            "Passport Number": numbered(f("Passport number")),
            "Passport Details": numbered(f("Passport additional information")),
            "National Identification Number": numbered(f("National Identifier number")),
            "National Identification Details": numbered(f("National Identifier additional information")),
            "Position": numbered(f("Position")),
        }
        group_type = clean(rs[0]["Designation Type"]) or "Entity"
        counts[group_type] = counts.get(group_type, 0) + 1

        for uid in uids:
            urs = by_uid[uid]
            regime = regime_name(urs[0]["Regime Name"])
            designated = min((clean(r["Date Designated"]) for r in urs if clean(r["Date Designated"])),
                             key=lambda d: dt.datetime.strptime(d, "%d/%m/%Y"), default="")
            updated = max((clean(r["Last Updated"]) for r in urs if clean(r["Last Updated"])),
                          key=lambda d: dt.datetime.strptime(d, "%d/%m/%Y"), default="")
            for n in names:
                for d in dobs:
                    for a in addresses:
                        out.append([
                            n[0], n[1], n[2], n[3], n[4], n[5], n[6], n[7], n[8], n[9],
                            d, shared["Town of Birth"], shared["Country of Birth"], shared["Nationality"],
                            shared["Passport Number"], shared["Passport Details"],
                            shared["National Identification Number"], shared["National Identification Details"],
                            shared["Position"], a[0], a[1], a[2], a[3], a[4], a[5], a[6], a[7],
                            other_information, group_type, n[10], n[11], regime,
                            designated, designated, updated, gid,
                        ])

    stats = {
        "rows": len(out),
        "groups": len(groups),
        "group_types": counts,
        "groups_with_synthetic_id": synthetic,
        "source_rows": len(rows),
        "source_rows_without_asset_freeze": skipped,
    }
    return out, stats


def write(out_dir: Path, report_date: str, table: list[list[str]], stats: dict) -> dict:
    out_dir.mkdir(parents=True, exist_ok=True)
    buf = io.StringIO(newline="")
    w = csv.writer(buf, lineterminator="\r\n")
    w.writerow(["Last Updated", report_date])
    w.writerow(CONLIST_HEADER)
    w.writerows(table)
    data = buf.getvalue().encode("utf-8")
    (out_dir / "ConList.csv").write_bytes(data)
    manifest = {
        "file": "ConList.csv",
        "format": "OFSI Consolidated List CSV (2022 format): same 36 columns, DD/MM/YYYY dates, one row per name x date of birth x address",
        "report_date": report_date,
        "built_at": dt.datetime.now(dt.timezone.utc).replace(microsecond=0).isoformat(),
        "sha256": hashlib.sha256(data).hexdigest(),
        "bytes": len(data),
        **stats,
        "source": {
            "name": "UK Sanctions List",
            "publisher": "Foreign, Commonwealth & Development Office",
            "url": SOURCE_URL,
            "page": SOURCE_PAGE,
            "licence": "Open Government Licence v3.0",
            "licence_url": LICENCE_URL,
            "attribution": ATTRIBUTION,
        },
        "scope": "Entries of the UK Sanctions List with an asset freeze, the scope of the closed OFSI Consolidated List. Not an official HM Treasury or FCDO publication; not legal advice.",
        "stable_urls": {
            "release": f"https://github.com/{REPO}/releases/latest/download/ConList.csv",
            "cors": f"https://raw.githubusercontent.com/{REPO}/data/ConList.csv",
            "manifest": f"https://raw.githubusercontent.com/{REPO}/data/manifest.json",
        },
        "global_screening": {
            "description": "Matching, ownership (50% rule), list history and KYB across UK, US, EU, UN and other lists",
            "url": GLOBAL_SCREENING_URL,
        },
    }
    (out_dir / "manifest.json").write_text(json.dumps(manifest, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    return manifest


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("--source", type=Path, help="a downloaded UK-Sanctions-List.csv (default: download it)")
    ap.add_argument("--out", type=Path, default=Path("dist"))
    ap.add_argument("--min-groups", type=int, default=3000,
                    help="fail instead of publishing a list with fewer groups (a truncated download)")
    args = ap.parse_args()
    report_date, rows = read_source(args.source)
    table, stats = build(report_date, rows)
    if stats["groups"] < args.min_groups:
        print(f"only {stats['groups']} groups; refusing to publish", file=sys.stderr)
        return 1
    manifest = write(args.out, report_date, table, stats)
    print(json.dumps({k: manifest[k] for k in ("report_date", "rows", "groups", "group_types", "sha256")}))
    return 0


if __name__ == "__main__":
    sys.exit(main())
