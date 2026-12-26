---
name: growthz
description: Batch-compute growth z-scores and percentiles for a CSV of child measurements (weight, length, height, head circumference, BMI) using the published LMS tables bundled with the tool — CDC 2000 by default, or the WHO Child Growth Standards (0-5 years) and WHO 2007 reference (5-19 years) with --reference who. Use when asked to compute growth z-scores or percentiles for a measurements file, analyse growth-chart data for a cohort or survey, or run LMS calculations across many rows at once. Not for eGFR calculation (use egfr-batch), lab-unit conversion (use labunits), de-identification checks (use safeharbor-check), or randomisation lists (use blockrandom). Research and educational tool only; not a medical device.
license: MIT
compatibility: Requires Python 3.10+, standard library only, no dependencies. Installing needs network access to GitHub; the tool itself runs fully offline (CDC and WHO tables bundled).
---

# growthz

## What this tool does

growthz computes growth z-scores and percentiles for a whole CSV of
child measurements at once, using the LMS method and the reference's
own published LMS tables. Two references are bundled, chosen once per
run and never mixed: the CDC 2000 charts (default) and the WHO Child
Growth Standards / WHO 2007 reference (`--reference who`). For every
measure a row has enough inputs for (weight-, length-, stature-,
head-circumference- and BMI-for-age, weight-for-length/stature) it
appends a z-score and a percentile.
Arithmetic against published tables only: no diagnosis, no assessment, no categories, no advice.

## Install

```bash
pip install growthz
```

From source: `pip install git+https://github.com/RakTikoo/growthz`

This provides the `growthz` command. Verify an install with
`growthz check` (reproduces the CDC's published worked example, PASS)
or `growthz check --reference who` (verifies WHO mode against WHO's
own published cut-off values, PASS).

## Run

```bash
growthz convert measurements.csv --out measurements_growthz.csv
growthz convert measurements.csv --reference who --out measurements_who.csv
```

- Required columns: `sex` (`M`/`F`, `male`/`female`, or CDC codes
  `1`/`2`) and `age_months` (decimals fine), or the optional ISO date
  columns `birth_date` and `visit_date` (`YYYY-MM-DD`) instead of
  `age_months`; age from dates is whole days / 30.4375 (an
  approximation of the average month length). Optional: `weight_kg`,
  `length_cm` (recumbent length), `height_cm` (standing stature),
  `head_circ_cm`, `bmi`. Other columns pass through untouched.
- `--reference cdc|who` picks the reference for the whole run
  (default `cdc`). In WHO mode the output gains a `reference` column
  naming the reference each row used (the 0-5 standards route by age
  up to 1856 days; the 2007 reference takes over from 61 months).
- Length and stature are separate columns on purpose. In CDC mode
  they use different tables and are never mixed; BMI is computed from
  weight + standing height when no `bmi` column is given, never from
  recumbent length. In WHO mode the WHO rules apply instead: below
  731 days the basis is length (a standing measurement gets +0.7 cm),
  from 731 days the basis is height (a recumbent measurement gets
  −0.7 cm), the converted value also feeds the BMI derivation, and
  z-scores beyond ±3 SD use WHO's restricted (modified) formula.
- L, M and S are linearly interpolated between table rows for the
  exact age (or length/height); at exact grid points the published
  values are used verbatim. No extrapolation, ever. WHO age-based
  lookups in the 0-5 standards convert age at 30.4375 days per month
  (the standards are gridded in days); the 2007 tables are gridded
  in months directly.

## Reading the results

Exit code `0` means the file was processed. The output keeps every
input column and appends `<measure>_z` and `<measure>_percentile` per
computable measure, plus `data_quality_flags` and `notes` (and, in
WHO mode, `reference` first). An empty
z-score cell means that measure was not computable for that row; when
an input was present but out of the table's range, `notes` says so.
Rows with z-scores outside the WHO plausibility ranges are counted in
the summary and named in `data_quality_flags` (for example
`weight_for_age_z_outside_plausibility_range(-6..+5)`). A flag is a
statement about the data — check the measurement or its entry — not a judgement about the child, and no interpretation is attached.

A bad row (unrecognised sex, non-numeric age, invalid or half-missing
dates, dates disagreeing with `age_months` by more than half a month,
non-positive measurement) does not abort the run: the row is written
out with the problem in its `notes` column and a console warning. Exit
code `2` is a structurally broken file — missing `sex`, or neither
`age_months` nor both `birth_date` and `visit_date`; an empty or
missing file — one clean error, no output written.

## Limits

- **Research and educational tool only. Not a medical device.**
  growthz does arithmetic against published CDC and WHO tables; it does not
  diagnose, interpret, or recommend anything, and its output must be verified before any clinical use.
- One reference per run: CDC 2000 (US reference population) or WHO
  (standards 0-5 years, 2007 reference 5-19 years) — different
  references give different z-scores for the same child, by design.
  The WHO 2007 reference has no head-circumference table and its
  weight-for-age stops at 120 months.
- Age is taken as given, or computed from `birth_date`/`visit_date`
  when both are supplied and `age_months` is empty (whole days /
  30.4375, an approximation of the average month length); no
  correction for gestational age or prematurity. The WHO days
  conversion (30.4375 days/month) is a stated policy; WHO software
  using exact ages in days can differ in the third decimal.
- Interpolation between grid points is a policy, not a published
  value; systems using the whole-month row will differ slightly
  between grid points.
- Extreme z-scores: the CDC calculation is the plain LMS formula
  (not modified beyond ±3 SD, so extreme measurements give extreme
  z-scores); the WHO calculation applies WHO's restricted method
  beyond ±3 SD. The plausibility flags exist for both.
- The reference is a reference: a percentile is a position in that
  reference population, nothing more.
