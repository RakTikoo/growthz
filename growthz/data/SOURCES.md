# Data sources

This directory holds two references, kept strictly separate: the CDC
tables (the default) and the WHO tables (selected with
`--reference who`). A run uses one reference only.

## CDC tables

All CDC LMS tables in this directory are the official CDC percentile data
files, downloaded **verbatim** (byte-for-byte, including the CDC's own
percentile columns) on **2026-11-17** from the CDC page
"Growth Charts — Percentile Data Files with LMS Values":
https://www.cdc.gov/growthcharts/cdc-data-files.htm

Base URL for every file below:
`https://www.cdc.gov/growthcharts/data/zscore/<file>`

| File | CDC chart | Grid | Range in file |
|---|---|---|---|
| `wtageinf.csv` | Weight-for-age, birth to 36 months | Agemos | 0–36 months |
| `lenageinf.csv` | Length-for-age, birth to 36 months | Agemos | 0–35.5 months |
| `wtleninf.csv` | Weight-for-recumbent length, birth to 36 months | Length (cm) | 45–103.5 cm |
| `hcageinf.csv` | Head circumference-for-age, birth to 36 months | Agemos | 0–36 months |
| `wtage.csv` | Weight-for-age, 2 to 20 years | Agemos | 24–240 months |
| `statage.csv` | Stature-for-age, 2 to 20 years | Agemos | 24–240 months |
| `bmiagerev.csv` | BMI-for-age, 2 to 20 years | Agemos | 24–240.5 months |
| `wtstat.csv` | Weight-for-stature | Height (cm) | 77–121.5 cm |

Sex coding in the files is the CDC's: 1 = male, 2 = female. The CDC
states the data "remain unchanged from the initial release on May 30,
2000 of the growth charts". The files are US Government public data,
redistributed here unchanged so the tool works fully offline and every
number it uses can be inspected.

Reference for the method: Kuczmarski RJ et al. *2000 CDC Growth Charts
for the United States: Methods and Development.* Vital Health Stat
11(246), 2002; and Flegal KM, Cole TJ. *Construction of LMS parameters
for the Centers for Disease Control and Prevention 2000 growth chart.*
Natl Health Stat Report 63, 2013.

## WHO tables

The WHO files are the official WHO **expanded tables** ("Expanded
tables for constructing national health cards"), downloaded on
**2026-12-20** from WHO's Child Growth Standards and Growth Reference
pages on who.int:

- Standards (0–5 years): https://www.who.int/tools/child-growth-standards
  (one page per indicator, "Expanded tables" downloads)
- 2007 reference (5–19 years):
  https://www.who.int/tools/growth-reference-data-for-5to19-years

WHO publishes these tables as .xlsx workbooks, one per sex. Each CSV
here merges the boys' and girls' workbooks for one indicator into the
same layout as the CDC files (a leading `Sex` column, 1 = male,
2 = female, then the grid column, L, M, S, and WHO's own published SD
columns verbatim: SD4neg…SD4, plus StDev/SD5neg where WHO publishes
them). **Every value is exactly the value in the WHO workbook** — the
conversion changed the container (xlsx → CSV, two files → one), never
a number; the test suite re-derives every published SD column from the
bundled L, M, S values and checks the row counts below.

| File | WHO table | Grid | Range in file | Rows (both sexes) |
|---|---|---|---|---|
| `who_wfa.csv` | Weight-for-age, standards | Day | 0–1856 days | 3714 |
| `who_lhfa.csv` | Length/height-for-age, standards | Day | 0–1856 days | 3714 |
| `who_bfa.csv` | BMI-for-age, standards | Day | 0–1856 days | 3714 |
| `who_hcfa.csv` | Head circumference-for-age, standards | Day | 0–1856 days | 3714 |
| `who_wfl.csv` | Weight-for-length, standards | Length (cm) | 45–110 cm | 1302 |
| `who_wfh.csv` | Weight-for-height, standards | Height (cm) | 65–120 cm | 1102 |
| `who2007_wfa.csv` | Weight-for-age, 2007 reference | Month | 61–120 months | 120 |
| `who2007_hfa.csv` | Height-for-age, 2007 reference | Month | 61–228 months | 336 |
| `who2007_bfa.csv` | BMI-for-age, 2007 reference | Month | 61–228 months | 336 |

Source workbooks (all on cdn.who.int, paths under
`media/docs/default-source/child-growth/`):

- Standards: `child-growth-standards/indicators/<indicator>/expanded-tables/`
  (length/height-for-age sits under `expandable-tables/` instead):
  `wfa-{boys,girls}-zscore-expanded-tables.xlsx`,
  `lhfa-{boys,girls}-zscore-expanded-tables.xlsx`,
  `bfa-{boys,girls}-zscore-expanded-tables.xlsx`,
  `hcfa-{boys,girls}-zscore-expanded-tables.xlsx`,
  `wfl-{boys,girls}-zscore-expanded-table.xlsx`,
  `wfh-{boys,girls}-zscore-expanded-tables.xlsx`.
  Note: the weight-for-age (5–10 years) workbooks on the 2007 pages
  are misnamed `hfa-...` in WHO's own file names; their contents are
  the weight-for-age tables (verified against their sheet titles and
  values before use).
- 2007 reference: `growth-reference-5-19-years/<indicator>/`:
  `bmi-{boys,girls}-z-who-2007-exp.xlsx`,
  `hfa-{boys,girls}-z-who-2007-exp.xlsx`,
  `hfa-{boys,girls}-z-who-2007-exp_<guid>.xlsx` (weight-for-age).

Method references for the WHO rules implemented in `growthz/core.py`:
WHO Multicentre Growth Reference Study Group. *WHO Child Growth
Standards: length/height-for-age, weight-for-age, weight-for-length,
weight-for-height and body mass index-for-age: methods and
development.* Geneva: WHO, 2006 (chapter 7: the LMS method and its
restricted application beyond ±3 SD); WHO. *Computation of centiles
and z-scores for height-for-age, weight-for-age and BMI-for-age*
(2007 reference computation note, who.int — states the same
restricted procedure for the 2007 reference); de Onis M et al.
*Development of a WHO growth reference for school-aged children and
adolescents.* Bull World Health Organ 2007;85:660–667; WHO.
*WHO AnthroPlus for personal computers: manual.* Geneva: WHO, 2009
(the 0.7 cm length/height adjustment at 731 days, and deriving BMI
from the converted measurement); WHO `anthro` R package
documentation (the same adjustment rule).
