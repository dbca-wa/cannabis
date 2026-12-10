# Legacy certificate import

Imports the historical certificates from the old Access database
(`Cannabis2000.mdb`, table `Cannabis`, 3,984 rows in the final copy) as legacy
cases.

- One case per police reference number, one Priority 3 form per old
  certificate (split into forms of at most five bags), one bag per tag with its
  own content type and result.
- Every case is marked legacy, every form is complete, and no certificate is
  ever made for a legacy form: the old system issued it, and it may have been
  presented in court.
- Every source row is kept unaltered in `LegacySourceRecord` (Django admin,
  searchable by certificate or case number), with the record the import made
  from it, so any mistake found later can be traced and fixed.
- Officer roles follow the certificate rules: "Sworn Officer" and "Unsworn
  Officer" are labels, never ranks; a real rank from the source is kept.

## Sensitive data

The source table, its CSV export, the list of explained differences and the
row-specific officer corrections hold personal data. They live only in
`backend/etl/data/` (gitignored, excluded from the image) and in the upload
bundle. Never commit, email or attach them.

Rules committed with the code must stay general: patterns, rank and station
vocabularies, spelling variants. A rule that names a person or quotes a source
row belongs in `etl/data/rules/` and is read through
`etl/transform/private_rules.py`; add its file name to `NAMES` there so the
bundle carries it and the transform refuses to run without it. Examples in
comments and tests use made-up names, badge numbers and tags.

## Layout

```
etl/
  bundle.py               build and read the upload bundle
  run_transform.py        source table -> certificate records (no merging)
  config.json             column configuration
  transform/              per-field rules (domains/), dates, bags, officers
  verify/
    export_mdb.py         Access table -> JSON (run once, needs access-parser)
    source.py, oracle.py  independent expected values from the source
    app_sweep.mjs         checks every case through the running app
    run_app_sweep.sh      runs the sweep with API throttling off, then restores it
    sweep_settings.py     the unthrottled settings the sweep's backend uses
  data/                   gitignored: raw exports, private rules, outputs, exceptions, reports
cases/legacy_import/      importer, rollback, reconciliation, background tasks
```

## Prepare the data (once, locally)

```bash
cd monorepo/backend
python -m venv /tmp/mdbvenv && /tmp/mdbvenv/bin/pip install access-parser
/tmp/mdbvenv/bin/python etl/verify/export_mdb.py /path/to/Cannabis2000.mdb \
    etl/data/raw/Cannabis2000_mdb.json
# Optional: etl/data/raw/Cannabis2000.csv enables the CSV comparison check.
# Reviewed differences go in etl/data/verify/exceptions.json:
#   [{"check": "botanist", "id": "D491805", "reason": "..."}]
# Row-specific officer corrections go in etl/data/rules/officer_field_corrections.json
# (required; keep the copy from the original working set).
python -m etl.bundle      # writes etl/data/legacy_import_bundle.zip
```

## Staff accounts first

Each old certificate names its approved botanist. The import attaches the case
to an existing account with that name; only a botanist with no account gets an
inactive former-botanist record. So give staff their accounts before importing:

```bash
python manage.py provision_staff \
    "jane.doe@dbca.wa.gov.au:botanist:admin:Jane Doe" \
    "sam.lee@dbca.wa.gov.au:finance::Sam Lee"
```

Each entry is `email:role[:flags[:Name]]`. Roles: botanist, finance, none.
Flags: `admin` (app administrator), `superuser` (Django admin), `maintainer`
(legacy import). Names come from the DBCA directory; the typed name is used
when the directory is unavailable or does not list the person. The command
prepares each account and emails the normal invitation (`--no-email` prints
the links instead, `--dry-run` changes nothing). People who can already sign
in, or have a pending invitation, are left alone, so it is safe to rerun.

If a botanist is invited after the import, accepting the invitation turns
their former-botanist record into their account, so their past cases stay
with them and no second account is made. This only happens for someone
invited as a botanist whose name matches exactly one such record.

To clear a site before importing again:

```bash
python manage.py purge_case_data                                  # report only
python manage.py purge_case_data --confirm --full --reset-counters \
    --staff "jane.doe@dbca.wa.gov.au:botanist:admin:Jane Doe" ...
```

`--full` also removes the stored source rows, import history, bundles, the
import user and former-botanist accounts (never superusers or real staff).
`--staff` then runs `provision_staff`. If anyone listed cannot be given an
account, nothing is deleted.

## Run from the app (staging and production)

Only users with **Maintainer** ticked (Django admin, superusers only) see the
Legacy import section on the Settings page.

1. Upload `legacy_import_bundle.zip`. It is checked (format, checksums, columns,
   unique certificate numbers) before it is kept. It is stored in the database,
   never in file storage, and never served back.
2. **Dry run**: transforms and loads inside a transaction that is rolled back,
   and reports the counts.
3. **Import**: loads for real, then runs the checks. Expected for the final copy:
   2,925 cases, 4,226 forms, 12,196 bags and 0 unexplained differences.
   Results come from the Result column and from Section C (Other Matters),
   where botanists often recorded a bag's result; see
   `etl/transform/section_c.py`.
4. **Check imported data** reruns the checks at any time.
5. **Undo import** removes everything the import created, except records an app
   case still uses. App cases are never touched.
6. Delete the bundle when finished.

Tasks run in the background, one at a time, and show their log and result. The
import is one transaction: a task cut short changes nothing.

## Run locally (development)

```bash
cd monorepo/backend
poetry run python etl/run_transform.py                       # etl/data/modded/cannabis_clean.json
python -m etl.verify.oracle                                  # etl/data/modded/expected.json
poetry run python manage.py load_cannabis_data               # dry run
poetry run python manage.py load_cannabis_data --commit
poetry run python manage.py reconcile_legacy_import          # exits 1 on any unexplained difference
poetry run python manage.py undo_legacy_import --commit
SWEEP_EMAIL=you@dbca.wa.gov.au SWEEP_PASSWORD='...' etl/verify/run_app_sweep.sh
```

To start from empty: `poetry run python manage.py purge_case_data --confirm --full --reset-counters`.
Set `ETL_DEBUG_FILES=1` to let the field rules write their diagnostic files.

## What a person should review after the import

The import reports, and the Settings page shows:

- certificates whose result text does not say which bag had which result; their
  bags hold the legacy value "mixed";
- certificates whose source does not state a result, usually because the
  narrative only describes resealing (bags left pending);
- case numbers already used by cases made in the app (not imported).
