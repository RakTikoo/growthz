# growthz — batch-compute growth z-scores and percentiles from a CSV (CDC or WHO)

[![Ask DeepWiki](https://deepwiki.com/badge.svg)](https://deepwiki.com/RakTikoo/growthz)

> **Research and educational tool only. Not a medical device.**
> growthz does arithmetic against published CDC tables. It does not
> diagnose, interpret, or recommend anything, and its output must be
> verified before any clinical use.

**Batch-compute growth z-scores and percentiles for a whole CSV of
child measurements at once — offline, with the reference's own LMS
tables: CDC 2000, or the WHO Child Growth Standards / WHO 2007
reference.**

Growth z-scores are how growth-chart data is actually analysed in
research and survey work, but the tooling is awkward: the WHO/CDC
reference programs are desktop or R/Stata affairs, and the one Python
attempt is abandoned and accuracy-disclaimed. `growthz` is the file-level
tool: give it a CSV with a sex, an age in months, and whatever
measurements you have (weight, length, height, head circumference, BMI),
and it writes the same CSV back with a z-score and percentile for every
measure it can compute — using the LMS method and the reference's own
published LMS tables, bundled so everything runs offline and
every number can be checked against the source file it came from.

**Two references, never mixed.** The default is the CDC 2000 growth
charts for the United States, exactly as in v0.1.0. With
`--reference who` a run instead uses the WHO Child Growth Standards
(0–5 years) and the WHO 2007 reference (5–19 years), with the WHO
rules that differ from CDC (see *The WHO reference* below). A run
uses one reference only; WHO output names its reference on every row.

**Quick install:** `pip install growthz`
(Python 3.10+, no dependencies, runs offline). Details under
[Install](#install).


![growthz terminal demo](docs/demo.gif)

## Demo

```console
$ growthz convert examples/measurements.csv --out examples/measurements_growthz.csv
processed 7 rows from examples/measurements.csv
  computed z-scores for 7 rows; 0 rows carry a data-quality flag (see README)
  reference : CDC 2000 growth charts (LMS)
  output    : examples/measurements_growthz.csv
```

Input (`examples/measurements.csv`):

```csv
id,sex,age_months,birth_date,visit_date,weight_kg,length_cm,height_cm,head_circ_cm
ex1,M,9.5,,,9.7,72.0,,45.0
ex2,F,12.5,,,11.0,79.0,,44.5
ex3,F,60.5,,,20.0,,112.0,
ex4,M,120.5,,,32.0,,138.0,
ex5,M,9.0,,,9.7,71.0,,44.0
ex6,M,,2024-01-01,2024-07-01,7.5,66.0,,42.0
ex7,F,12.5,2024-01-01,2025-01-15,11.0,79.0,,44.5
```

The output keeps every input column and appends one z-score and
percentile per measure. A few of the appended columns:

```csv
id,...,weight_for_age_z,weight_for_age_percentile,length_for_age_z,length_for_age_percentile,bmi_for_age_z,bmi_for_age_percentile,weight_for_length_z,weight_for_length_percentile
ex1,...,0.207,58.2,-0.125,45.0,,,1.018,84.6
ex2,...,1.198,88.5,1.597,94.5,,,0.726,76.6
ex3,...,0.690,75.5,,,,0.556,71.1,,
ex5,...,0.393,65.3,-0.237,40.6,,,1.316,90.6
ex6,...,-0.427,33.5,-0.373,35.4,,,0.113,54.5
ex7,...,1.198,88.5,1.597,94.5,,,0.726,76.6
```

(The full output, including stature, head-circumference and
weight-for-stature columns plus `data_quality_flags` and `notes`, is in
`examples/measurements_growthz.csv`. Empty cells mean that measure was
not computable for that row — the `notes` column says why when an input
was present but out of range.)

The last two rows show the optional date columns. `ex6` gives only
`birth_date` and `visit_date` (2024-01-01 to 2024-07-01 is 182 days;
182 / 30.4375 = 5.979466 months) and gets its z-scores from that age.
`ex7` repeats `ex2`'s `age_months` with dates that agree, and gets the
same z-scores as `ex2`.

The first row is the CDC's own published worked example — a 9-month-old
male at 9.7 kg — and the tool reproduces the CDC's published answer
exactly (see *Verify your install*).

**Web page:** https://raktikoo.github.io/tools/growthz/

## Install

```console
$ pip install growthz
```

From source: `pip install git+https://github.com/RakTikoo/growthz`

Requires Python ≥ 3.10. **No third-party dependencies** — standard
library only — and everything runs **offline**: the CDC and WHO tables
are bundled in `growthz/data/` (see `growthz/data/SOURCES.md` for the
source pages, download dates, and file-by-file provenance).

Or install the wheel straight from this repo's release assets (no package
registry involved):

```sh
pip install https://github.com/RakTikoo/growthz/releases/download/v0.2.0/growthz-0.2.0-py3-none-any.whl
```

Or install from the git repo with pipx or uv:

```sh
pipx install git+https://github.com/RakTikoo/growthz.git@v0.2.0
uv tool install --from git+https://github.com/RakTikoo/growthz.git@v0.2.0 growthz
```

With Homebrew (macOS/Linux):

```sh
brew tap RakTikoo/tools
brew install RakTikoo/tools/growthz
```

With Scoop (Windows):

```powershell
scoop bucket add RakTikoo https://github.com/RakTikoo/scoop-bucket
scoop install growthz
```

**For agent users:** this repository ships a `SKILL.md` for AI agents. Install it with `npx skills add RakTikoo/growthz`.

## Usage

```
growthz convert FILE [--out FILE] [--reference cdc|who]
growthz check [--reference cdc|who]
```

`--reference` defaults to `cdc`. Everything below describes the CDC
default unless it says WHO; the WHO differences are collected in
*The WHO reference*.

Input CSV columns:

- `sex` — **required**: `M`/`F`, `male`/`female`, or the CDC codes
  `1`/`2`.
- `age_months` — age in months; decimals are fine (see *Age handling*
  below). Required unless both `birth_date` and `visit_date` are
  given.
- `birth_date`, `visit_date` — optional ISO dates (`YYYY-MM-DD`). When
  a row has both dates and no `age_months`, the age is computed from
  them and used. A row with only one of the two dates is an error, and
  so is a row whose `age_months` disagrees with its dates by more than
  half a month (see *Age handling* below).
- `weight_kg`, `length_cm` (recumbent length), `height_cm` (standing
  stature), `head_circ_cm`, `bmi` — optional measurements. Each measure
  with enough inputs gets a z-score and a percentile.
- Any other columns are carried through untouched.

Measures computed, and the CDC table behind each:

| Output | Inputs | CDC table | Grid range |
|---|---|---|---|
| `weight_for_age` | weight, age | wtageinf / wtage | 0–36 mo / 24–240 mo |
| `length_for_age` | recumbent length, age | lenageinf | 0–35.5 mo |
| `stature_for_age` | standing height, age | statage | 24–240 mo |
| `head_circ_for_age` | head circumference, age | hcageinf | 0–36 mo |
| `bmi_for_age` | bmi, or weight + standing height, age | bmiagerev | 24–240.5 mo |
| `weight_for_length` | weight, recumbent length | wtleninf | length 45–103.5 cm |
| `weight_for_stature` | weight, standing height | wtstat | height 77–121.5 cm |

Length and stature are separate columns on purpose: recumbent length
and standing height are different measurements with different tables,
and silently mixing them is a classic source of wrong z-scores.

If `bmi` is not given but both `weight_kg` and `height_cm` are, BMI is
computed as kg/m² and reported in the `bmi_kg_m2` column. BMI is never
computed from recumbent length: CDC BMI-for-age starts at 24 months and
is defined on stature.

Rows with a bad value (an unrecognised sex, a non-numeric or
non-finite age, an invalid or half-missing date, dates that disagree
with `age_months` by more than half a month, a non-positive or
non-finite measurement) do not abort the run: the row is written out
with the problem described in its `notes` column and a warning on the
console. A structurally broken file (missing `sex`, or neither
`age_months` nor both `birth_date` and `visit_date`; empty file) is an
error with a clean message, never a traceback.

### Reading the `notes` column

The calculation can add more than one note to a row. The CSV joins them
with a semicolon and a space. Braces below mark values filled in for that
row. For example, `{grid_value:g}` is the input as printed by the tool.

| Calculation note | What to check |
| --- | --- |
| `{measure} not computed: {grid_label} {grid_value:g} is outside the {source_label} grid range {lo:g}-{hi:g}` | The table does not cover this input, so check the value and units against the range shown. |
| `no WHO z-scores computed: age_months is required to select the WHO reference and grid` | A direct call to `compute_row` lacked an age, so supply the age in months. |
| `no age-based WHO z-scores computed: age falls between the standards day grid (to 1856 days) and the 2007 reference month grid (from 61 months)` | Neither grid covers this age, so verify the dates and expect blank age-based results if they are correct. |
| `length derived from standing height (+0.7 cm) per the WHO length/height adjustment for under-2s` | The tool used standing height to derive length, so check that the source measurement was recorded in the right column. |
| `height derived from recumbent length (-0.7 cm) per the WHO length/height adjustment for 2 years and over` | The tool used recumbent length to derive height, so check that the source measurement was recorded in the right column. |
| `head_circ_for_age not computed: the WHO 2007 reference (5-19 years) has no head-circumference table` | The selected reference lacks this table, so expect empty head-circumference results even with a measurement. |
| `weight_for_length/weight_for_stature not computed: those are WHO 0-5 years indicators and are not part of the WHO 2007 reference` | The selected reference lacks these indicators, so expect both sets of output cells to be blank. |

An omitted measurement can leave cells blank without adding a note.
If the CSV reader rejects the row before calculation, the column instead
contains the row number and the input error described above.

### Verify your install

```
$ growthz check
growthz check -- CDC published worked example
  input   : 9-month-old male, weight 9.7 kg (CDC WTAGEINF row Agemos 9.5: L=-0.1600954, M=9.476500305, S=0.11218624)
  computed: Z 0.207, percentile 58.2
  expected: Z 0.207, percentile 58.2 (CDC data-files page: Z = 0.207, 58th percentile)
  result  : PASS
```

This is the worked example published on the CDC's data-files page,
verbatim: for a 9-month-old male weighing 9.7 kg, the CDC looks up
L = −0.1600954, M = 9.476500305, S = 0.11218624 in the WTAGEINF table
and publishes Z = 0.207, the 58th percentile. The test suite pins this
example, nine further cases computed by hand from published LMS rows
(arithmetic shown in the test comments), and a cross-check of every
bundled table against the CDC's own smoothed percentile columns printed
in the same files.

For the WHO reference, `growthz check --reference who` does the same
job against WHO's own published values:

```
$ growthz check --reference who
growthz check -- WHO published table values
  input   : WHO weight-for-age boys, expanded-table row at Day 365: L=0.0645, M=9.646, S=0.10925; WHO publishes that row's cut-offs SD3 = 13.341 kg and SD2neg = 7.741 kg
  computed: Z 3.000 at the published SD3 value, Z -2.000 at the published SD2neg value
  expected: Z 3.000 and Z -2.000 (WHO's own published cut-offs for that row)
  result  : PASS
```

The WHO tables carry their own cross-check, and the test suite runs
it over every bundled WHO file: WHO publishes SD cut-off columns
(−4 SD … +4 SD) next to the L, M, S values, and feeding a published
cut-off back through the WHO method must return its z-score.

## Method

The LMS method. For a measurement X and the table values L
(Box-Cox power), M (median) and S (generalised coefficient of
variation) for the child's sex and age (or length/height, for the
weight-for-length/stature tables):

```
Z = ((X/M)^L − 1) / (L·S)    for L ≠ 0
Z = ln(X/M) / S              for L = 0
```

The percentile is the standard normal CDF of Z, computed with
`math.erf` from the standard library.

### Age handling

The CDC tables list age at the **half-month point for the whole
month**: the row at Agemos 9.5 covers children aged 9.0–9.99 months,
which is why the CDC's worked example for a "9-month-old" uses the 9.5
row. The CDC also states that "to obtain L, M and S values at finer
age or length/stature intervals interpolation could be used".

growthz follows that directly: **L, M and S are linearly interpolated
between the two surrounding table rows** for the requested age (or
length/height). Consequences, stated plainly:

- At an exact table grid point (…, 8.5, 9.5, 10.5, …) the published
  table values are used verbatim — that is how `growthz check`
  reproduces the CDC example exactly.
- Between grid points the result is an interpolation, not a published
  CDC number. It is smooth and close to either neighbour, but if you
  need to match a system that instead uses the whole-month row
  (floor(age) + 0.5), your results will differ slightly between grid
  points.
- **No extrapolation, ever.** Outside a table's grid range the measure
  is left blank and the row's `notes` column says so.

Optional date columns: `birth_date` and `visit_date` (ISO `YYYY-MM-DD`).
When a row has both dates and no `age_months`, the age is the **whole
days between the dates divided by 30.4375** — the average month length
(365.25/12). This is an approximation, not a calendar-month count: for
example 2024-01-01 to 2024-07-01 is 182 days, 182 / 30.4375 ≈ 5.9795
months. If a row has both dates *and* `age_months` and they differ by
more than half a month (0.5), the row is an error rather than a guess
at which value is right; within half a month the given `age_months` is
used. A row with only one of the two dates is an error. No
gestational-age or prematurity correction is applied.

In the 24–36 month overlap where both the infant (birth–36 mo) and the
older-children (2–20 y) charts exist, weight-for-age and
head-circumference use the infant tables up to and including 36
months, and the older weight table above 36 months. The switch is
pinned by tests at exactly 36.0 months and just past it, so moving the
boundary fails the suite.

### Data-quality flags (WHO plausibility ranges)

When a computed z-score falls outside the range the WHO uses to flag
biologically implausible values during survey data cleaning —
weight-for-age −6…+5, length/height-for-age −6…+6,
weight-for-length/height −5…+5, BMI-for-age −5…+5,
head-circumference-for-age −5…+5 — the row's `data_quality_flags`
column names the measure, e.g.
`weight_for_age_z_outside_plausibility_range(-6..+5)`.

A flag is a statement about the **data** — "check this measurement or
its data entry" — in the spirit of the WHO flagging practice it is
borrowed from. It is **not a judgement about the child**, and growthz
attaches no interpretation, category, or recommendation to any z-score,
flagged or not.

## The WHO reference

```console
$ growthz convert examples/measurements.csv --reference who --out examples/measurements_who.csv
processed 7 rows from examples/measurements.csv
  computed z-scores for 7 rows; 0 rows carry a data-quality flag (see README)
  reference : WHO Child Growth Standards (0-5 years) / WHO 2007 reference (5-19 years), routed per row -- see the reference column
  output    : examples/measurements_who.csv
```

With `--reference who`, each row is routed by its age: the **WHO
Child Growth Standards** (0–5 years) up to the end of their day grid
(1856 days), and the **WHO 2007 reference** (5–19 years) from
61 months. The output gains a `reference` column naming the reference
each row used, so a mixed-age file can never mix the two up. The
routing switch is pinned by tests at both edges: the last standards
day (1856 days) and the first 2007 month (61 months). The
bundled tables are WHO's published expanded tables (see
`growthz/data/SOURCES.md`).

Measures under WHO, and where each stops:

| Output | WHO table | Range |
|---|---|---|
| `weight_for_age` | standards, then 2007 reference | 0–1856 days; 61–120 months |
| `length_for_age` / `stature_for_age` | length/height-for-age standards, then 2007 height-for-age | 0–1856 days; 61–228 months |
| `head_circ_for_age` | standards only (no 2007 table exists) | 0–1856 days |
| `bmi_for_age` | standards, then 2007 reference | 0–1856 days; 61–228 months |
| `weight_for_length` | standards | length 45–110 cm |
| `weight_for_stature` | weight-for-height standards | height 65–120 cm |

Three WHO rules differ from the CDC calculation, each implemented as
WHO publishes it (sources in `growthz/core.py` and `SOURCES.md`):

- **Modified z-scores beyond ±3 SD.** The plain LMS formula is used
  only within ±3 SD. Beyond that, the z-score continues linearly
  from the 3 SD cut-off with the fixed spread between the 2 SD and
  3 SD cut-offs (WHO's *restricted application* of the LMS method).
  So a measurement at a row's published +4 SD cut-off scores exactly
  +4 — the plain formula would say 3.909 there.
- **The 0.7 cm length/height adjustment.** Below 731 days (24
  months) the WHO basis is recumbent length: if the row supplies a
  standing `height_cm` instead, 0.7 cm is **added**. From 731 days
  the basis is standing height: a supplied recumbent `length_cm`
  has 0.7 cm **subtracted**. The converted value feeds
  length/height-for-age, weight-for-length/height, and the BMI
  derivation (WHO derives BMI from the converted measurement, so in
  WHO mode a BMI is also computed when only the other posture was
  measured). A `notes` entry records every conversion. If both
  `length_cm` and `height_cm` are supplied, the age-appropriate one
  is used.
- **Age in days.** The standards' tables are gridded in days and
  this tool takes age in months as given, so age is converted at
  30.4375 days per month (365.25/12), then L, M, S are interpolated
  between day rows exactly as on the CDC side. The 2007 tables are
  gridded in months and are looked up directly. No extrapolation,
  ever, on either grid.

## Honest limits

- **One reference per run, and the two are different references.**
  CDC 2000 describes the US reference population; the WHO standards
  describe a prescriptive international standard population and the
  WHO 2007 reference a reconstructed reference for 5–19 years. The
  same child gets different z-scores under each — that is expected,
  and it is why a run never mixes them and WHO output names its
  reference on every row.
- **Numbers only, by design.** No diagnosis, no growth assessment, no
  categories, no advice. A z-score is reported; what it means for a
  child is a clinical judgement this tool does not make.
- **Age is taken as given, or from dates only when you supply them.**
  You supply `age_months`, or both `birth_date` and `visit_date`, in
  which case age is whole days divided by 30.4375 — an approximation
  of the average month length (365.25/12), not a calendar-month count.
  growthz does not correct for gestational age or prematurity. In CDC
  mode the 0.7 cm
  length/height adjustment is not applied either — length and stature
  are separate columns with separate tables, by design. In WHO mode
  the adjustment *is* applied, as WHO's method requires (see *The
  WHO reference*), and the days conversion (30.4375 days/month) is a
  stated policy: WHO software that takes exact ages in days from
  dates will differ in the third decimal for some rows. Garbage age
  in, garbage z-score out.
- **Interpolation is a policy, not a published value** (see *Age
  handling*). Between grid points, other systems may differ slightly
  depending on their own policy.
- **Extreme z-scores differ by reference, on purpose.** The CDC
  calculation is the plain LMS formula, not modified beyond ±3 SD,
  so very extreme measurements produce very extreme z-scores. The
  WHO calculation applies WHO's restricted (modified) method beyond
  ±3 SD instead. Either way, that is what the plausibility flags
  are for.
- **The reference is a reference.** A percentile is a position in
  the reference population, nothing more.

## Tests

```console
$ python3 run_tests.py
```

66 tests (stdlib `unittest`): the CDC published worked example
verbatim (formula level, table level, full pipeline, and the `check`
subcommand), nine more oracle cases hand-computed from published LMS
rows, the interpolation policy, the L = 0 formula branch, every bundled
CDC table cross-checked against the CDC's own percentile columns and
row counts, plausibility-flag behaviour, out-of-range handling, the
optional `birth_date`/`visit_date` age computation (hand-checked day
arithmetic, dates-only and agreeing rows matching explicit
`age_months`, disagreement and half-missing-date/invalid-date rows
noted rather than fatal), and CLI
end-to-end/adversarial cases (bad rows noted rather than fatal, missing
columns, empty and missing files — all clean errors, no tracebacks),
plus the adversarial-review regressions in `REVIEW.md` (non-finite
values rejected per row, an extreme row that overflowed the LMS
formula no longer aborts the batch, surplus CSV fields ignored with
a warning) — and, for the WHO reference: every bundled WHO table's row
count and a cross-check of its L, M, S against WHO's own published SD
cut-off columns, the WHO `check` case against WHO's published cut-offs
for a named row, worked examples computed from WHO's published monthly
tables, the restricted z-score beyond ±3 SD, the 0.7 cm adjustment in
both directions, BMI derived from a converted measurement, the
2007-reference routing and its gaps, and a byte-for-byte check that
default CDC output is unchanged.

## Use with an AI agent

This repo ships a [SKILL.md](SKILL.md) written to the Agent Skills open
standard. If your coding agent supports skills, point it at this repo and
it can install growthz, run it on your CSVs, and read the results for
you. The skill works as documented when the repo is cloned under its
real name (`growthz`) — the standard matches a skill to its folder
name.

## License

MIT. Free and open source, for science. The bundled CDC data files are
US Government public data, redistributed unchanged. The bundled WHO
tables are the World Health Organization's published expanded tables,
converted from xlsx to CSV without changing any value (see
`growthz/data/SOURCES.md`); WHO asks that products derived from them
carry its disclaimer that the responsibility for the use and
interpretation of the tables lies with the user.
