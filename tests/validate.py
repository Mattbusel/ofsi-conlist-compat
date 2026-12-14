#!/usr/bin/env python3
"""Check a built ConList.csv against the format of an archived OFSI ConList.csv.

    python tests/validate.py dist/ConList.csv [archived/ConList.csv]

Without an archive it checks the format rules alone. With one (for example the Internet
Archive copy of ofsistorage.blob.core.windows.net/publishlive/2022format/ConList.csv) it
also checks that the header matches byte for byte, that every column's vocabulary is one
ConList.csv used, and how many of the archived groups and names the build still carries.
"""
import csv
import re
import sys
from collections import defaultdict

sys.path.insert(0, str(__import__("pathlib").Path(__file__).resolve().parents[1]))
from build import CONLIST_HEADER  # noqa: E402

DATE = re.compile(r"^\d{2}/\d{2}/\d{4}$")


def load(path):
    with open(path, encoding="utf-8", newline="") as fh:
        first = fh.readline()
        rows = list(csv.reader(fh))
    return first, rows[0], [dict(zip(rows[0], r)) for r in rows[1:]]


def name_key(r):
    return " ".join(r[f"Name {i}"] for i in (1, 2, 3, 4, 5, 6) if r[f"Name {i}"]).upper()


def main():
    built_path = sys.argv[1]
    first, header, rows = load(built_path)
    errors = []
    if not re.fullmatch(r"Last Updated,\d{2}/\d{2}/\d{4}\r?\n", first):
        errors.append(f"first line is {first!r}")
    if header != CONLIST_HEADER:
        errors.append("header differs from ConList.csv")
    for i, r in enumerate(rows):
        if len(r) != len(CONLIST_HEADER):
            errors.append(f"row {i}: {len(r)} fields")
            break
        for col in ("Listed On", "UK Sanctions List Date Designated", "Last Updated"):
            if r[col] and not DATE.match(r[col]):
                errors.append(f"row {i}: {col}={r[col]!r}")
        if r["DOB"] and not DATE.match(r["DOB"]):
            errors.append(f"row {i}: DOB={r['DOB']!r}")
        if not r["Group ID"].isdigit() or int(r["Group ID"]) >= 2**31:
            errors.append(f"row {i}: Group ID={r['Group ID']!r}")
        if r["Group Type"] not in ("Individual", "Entity", "Ship"):
            errors.append(f"row {i}: Group Type={r['Group Type']!r}")
        if r["Alias Type"] not in ("Primary name", "Primary name variation", "AKA", "FKA"):
            errors.append(f"row {i}: Alias Type={r['Alias Type']!r}")
        if r["Alias Quality"] not in ("", "Good quality", "Low quality"):
            errors.append(f"row {i}: Alias Quality={r['Alias Quality']!r}")
    print(f"{built_path}: {len(rows)} rows, {len({r['Group ID'] for r in rows})} groups")

    if len(sys.argv) > 2:
        afirst, aheader, arows = load(sys.argv[2])
        if aheader != header:
            errors.append("header differs from the archived file")
        if (first.split(",")[0]) != (afirst.split(",")[0]):
            errors.append("first line label differs from the archived file")
        for col in ("Group Type", "Alias Type", "Alias Quality"):
            extra = {r[col] for r in rows} - {r[col] for r in arows}
            if extra:
                errors.append(f"{col}: values the archive never used: {sorted(extra)}")
        new_regimes = {r["Regime"] for r in rows} - {r["Regime"] for r in arows}
        a_groups = {r["Group ID"] for r in arows}
        b_groups = {r["Group ID"] for r in rows}
        a_names, b_names = defaultdict(set), defaultdict(set)
        for r in arows:
            a_names[r["Group ID"]].add(name_key(r))
        for r in rows:
            b_names[r["Group ID"]].add(name_key(r))
        shared = a_groups & b_groups
        kept = sum(len(a_names[g] & b_names[g]) for g in shared)
        total = sum(len(a_names[g]) for g in shared)
        print(f"archive {sys.argv[2]}: {afirst.strip()}, {len(arows)} rows, {len(a_groups)} groups")
        print(f"  archived groups still listed: {len(shared)} of {len(a_groups)} "
              f"({len(a_groups - b_groups)} delisted or no longer asset-frozen)")
        print(f"  groups added since the archive: {len(b_groups - a_groups)}")
        print(f"  names of shared groups carried over: {kept} of {total} ({100 * kept / max(total, 1):.1f}%)")
        if new_regimes:
            print(f"  regimes not in the archive: {sorted(new_regimes)}")

    for e in errors[:20]:
        print("ERROR", e)
    return 1 if errors else 0


if __name__ == "__main__":
    sys.exit(main())
