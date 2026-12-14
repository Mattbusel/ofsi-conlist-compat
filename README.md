# OFSI ConList.csv, still working

OFSI's Consolidated List of Financial Sanctions Targets closed on 28 January 2026. Its download URLs now answer HTTP 409 (`PublicAccessNotPermitted`):

```
https://ofsistorage.blob.core.windows.net/publishlive/2022format/ConList.csv
https://ofsistorage.blob.core.windows.net/publishlive/ConList.csv
```

A screen that still downloads one of them either fails or, worse, keeps screening against an empty or stale UK list without saying so.

This repo rebuilds `ConList.csv` every day from the official [UK Sanctions List](https://www.gov.uk/government/publications/the-uk-sanctions-list), which is now the only UK list. It keeps the same 36 columns, the `Last Updated,DD/MM/YYYY` first line, the date formats and the one-row-per-name×DOB×address layout, so a parser written for ConList.csv only needs a new URL:

```
https://github.com/Mattbusel/ofsi-conlist-compat/releases/latest/download/ConList.csv
https://raw.githubusercontent.com/Mattbusel/ofsi-conlist-compat/data/ConList.csv      (CORS: usable from a browser)
https://raw.githubusercontent.com/Mattbusel/ofsi-conlist-compat/data/manifest.json   (report date, counts, sha256)
```

Free, no key, no rate limit beyond GitHub's.

## What it contains

- Every UK Sanctions List entry with an asset freeze, the scope OFSI's list had. Entries under a travel ban or trade measures only are left out.
- `Group ID` is OFSI's Group ID wherever the UK Sanctions List still carries it. Entries designated after OFSI stopped assigning IDs get a stable integer derived from their UK Sanctions List reference (`RUS1234` maps to `(R·676 + U·26 + S)·10000 + 1234`, always above 1,000,000 and within a 32-bit int).
- `Other Information` starts with `(UK Sanctions List Ref):` and `(UN Ref):`, and ends with `(UK Statement of Reasons):` and `(Gender):`, as ConList.csv did.
- `Regime` uses ConList.csv's short regime names (`Russia`, `Iran (Nuclear)`, `Counter-Terrorism (Domestic)`, ...).

Checked against the Internet Archive's last copies of ConList.csv (`tests/validate.py`): the header matches exactly, every value of `Group Type`, `Alias Type` and `Alias Quality` is one ConList.csv used, 5,114 of the 5,135 groups in the June 2026 file are still listed (the other 21 have been delisted), and 97.4% of their names carry over unchanged. The rest are spelling and quotation-mark edits the FCDO has made since.

## Raw list data only

This is the list, reformatted. It does not match names, follow ownership (the 50% rule), keep a designation history or cover other countries' lists. For screening across UK, US (OFAC, BIS, 1260H, UFLPA, FCC), EU, UN and other lists, with matching, ownership chains and KYB, see [Tensorust global screening](https://tensorust.com/restricted-parties/checkout?utm_source=ofsi-compat&utm_medium=readme&utm_campaign=global#global).

## Build it yourself

```
python build.py --out dist                 # downloads the UK Sanctions List CSV
python tests/validate.py dist/ConList.csv archived-ConList.csv
```

Standard library only.

## Licence and attribution

Contains public sector information licensed under the [Open Government Licence v3.0](https://www.nationalarchives.gov.uk/doc/open-government-licence/version/3/). Source: UK Sanctions List, Foreign, Commonwealth & Development Office. This is not an official HM Treasury, OFSI or FCDO publication. Not legal advice. Code: MIT.
