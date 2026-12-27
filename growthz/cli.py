"""Command-line interface for growthz.

Subcommands:
  growthz convert FILE [--out FILE] [--reference cdc|who]
                                      -- append z-scores/percentiles
  growthz check [--reference cdc|who]
                                      -- verify against the reference's
                                         own published values

Input CSV columns:
  sex          required: M/F, male/female, or CDC codes 1/2
  age_months   age in months (decimal is fine; L, M, S are linearly
               interpolated between table rows -- see README "Age
               handling"); required unless both dates are supplied
  birth_date, visit_date
               optional ISO dates (YYYY-MM-DD); when both are present
               and age_months is empty, age is whole days / 30.4375
               (average month length -- an approximation). Date and
               age_months disagreeing by more than 0.5 month is a row
               error, as is a row with only one of the two dates.
  weight_kg, length_cm (recumbent), height_cm (standing stature),
  head_circ_cm, bmi   -- optional measurements; every measure with
               enough inputs gets a z-score and percentile

The reference is chosen once per run (--reference, default cdc) and
never mixed: CDC 2000, or the WHO Child Growth Standards (0-5 years)
with the WHO 2007 reference (5-19 years). WHO output carries a
`reference` column naming the reference each row used.

All other columns are carried through untouched. Rows with a bad value
do not abort the run: the row is written with a note explaining the
problem. Structural problems (missing required columns, empty file)
are errors.
"""

from __future__ import annotations

import argparse
import csv
import math
import sys
from pathlib import Path

from . import core
from .core import GrowthzError

REQUIRED_COLUMNS = ("sex",)
DATE_COLUMNS = ("birth_date", "visit_date")
MEASURE_COLUMNS = ("weight_kg", "length_cm", "height_cm", "head_circ_cm",
                   "bmi")

RESULT_COLUMNS = (
    "bmi_kg_m2",
    "weight_for_age_z", "weight_for_age_percentile",
    "length_for_age_z", "length_for_age_percentile",
    "stature_for_age_z", "stature_for_age_percentile",
    "head_circ_for_age_z", "head_circ_for_age_percentile",
    "bmi_for_age_z", "bmi_for_age_percentile",
    "weight_for_length_z", "weight_for_length_percentile",
    "weight_for_stature_z", "weight_for_stature_percentile",
    "data_quality_flags", "notes",
)


def build_parser():
    parser = argparse.ArgumentParser(
        prog="growthz",
        description="Compute growth z-scores and percentiles for a "
                    "CSV of child measurements (LMS method; CDC 2000 "
                    "by default, or the WHO Child Growth Standards / "
                    "WHO 2007 reference with --reference who). "
                    "Research and education only -- not a medical "
                    "device.")
    sub = parser.add_subparsers(dest="command")

    conv = sub.add_parser(
        "convert", help="append z-scores/percentiles to a measurements CSV")
    conv.add_argument("file", help="input CSV (columns: sex, age_months, "
                                   "and any of weight_kg, length_cm, "
                                   "height_cm, head_circ_cm, bmi)")
    conv.add_argument("--out", default=None,
                      help="output file (default: <input>_growthz.csv)")
    conv.add_argument("--reference", choices=("cdc", "who"),
                      default="cdc",
                      help="growth reference: cdc (default, CDC 2000) "
                           "or who (WHO standards 0-5 years / WHO 2007 "
                           "reference 5-19 years)")

    chk = sub.add_parser(
        "check", help="verify the calculator against the reference's "
                      "own published values")
    chk.add_argument("--reference", choices=("cdc", "who"), default="cdc",
                     help="which reference to verify (default: cdc)")
    return parser


def _parse_float(text, column, row_number):
    if text is None or str(text).strip() == "":
        return None
    try:
        value = float(text)
    except ValueError:
        raise GrowthzError(f"row {row_number}: column '{column}' value "
                           f"{text!r} is not a number")
    if not math.isfinite(value):
        # float() happily parses 'nan', 'inf', '1e999' -- none of those
        # is a measurement, and a NaN used to flow through into NaN
        # z-scores that were silently counted as computed.
        raise GrowthzError(f"row {row_number}: column '{column}' value "
                           f"{text!r} is not a finite number")
    return value


def _convert_row(row, row_number, reference="cdc"):
    """Return (result_dict, problem_or_None) for one input row."""
    try:
        sex = core.parse_sex(row.get("sex", ""))
    except GrowthzError as exc:
        return None, f"row {row_number}: {exc}"
    values = {}
    for column in ("age_months",) + MEASURE_COLUMNS:
        try:
            values[column] = _parse_float(row.get(column), column,
                                          row_number)
        except GrowthzError as exc:
            return None, str(exc)
    dates = {}
    for column in DATE_COLUMNS:
        try:
            dates[column] = core.parse_iso_date(row.get(column), column)
        except GrowthzError as exc:
            return None, f"row {row_number}: {exc}"
    birth_date = dates["birth_date"]
    visit_date = dates["visit_date"]
    if (birth_date is None) != (visit_date is None):
        missing_date = "visit_date" if visit_date is None else "birth_date"
        return None, (f"row {row_number}: only one of birth_date and "
                      f"visit_date is given ({missing_date} is empty)")
    age_months = values["age_months"]
    if birth_date is not None:
        try:
            dated_age = core.age_months_from_dates(birth_date, visit_date)
        except GrowthzError as exc:
            return None, f"row {row_number}: {exc}"
        if age_months is None:
            age_months = dated_age
        elif abs(age_months - dated_age) > 0.5:
            return None, (f"row {row_number}: age_months "
                          f"{age_months:g} disagrees with birth_date/"
                          f"visit_date ({dated_age:.3f} months) by more "
                          "than half a month")
    if age_months is None:
        return None, f"row {row_number}: age_months is empty"
    if age_months < 0:
        return None, f"row {row_number}: age_months is negative"
    for column in MEASURE_COLUMNS:
        if values[column] is not None and values[column] <= 0:
            return None, (f"row {row_number}: {column} must be positive, "
                          f"got {values[column]:g}")
    try:
        result = core.compute_row(
            sex, age_months,
            weight_kg=values["weight_kg"], length_cm=values["length_cm"],
            height_cm=values["height_cm"],
            head_circ_cm=values["head_circ_cm"], bmi=values["bmi"],
            reference=reference)
    except (GrowthzError, ArithmeticError, ValueError) as exc:
        # A single row's numeric surprise must never abort the batch.
        return None, f"row {row_number}: {exc}"
    return result, None


def _format_result(result, columns=RESULT_COLUMNS):
    formatted = {}
    for column in columns:
        if column == "reference":
            formatted[column] = result.get("reference", "")
        elif column == "data_quality_flags":
            formatted[column] = "; ".join(result.get("data_quality_flags",
                                                     []))
        elif column == "notes":
            formatted[column] = "; ".join(result.get("notes", []))
        elif column == "bmi_kg_m2":
            value = result.get(column)
            formatted[column] = "" if value is None else f"{value:.2f}"
        else:
            value = result.get(column)
            if value is None:
                formatted[column] = ""
            elif column.endswith("_percentile"):
                formatted[column] = f"{value:.1f}"
            else:
                formatted[column] = f"{value:.3f}"
    return formatted


def cmd_convert(args):
    path = Path(args.file)
    if not path.is_file():
        raise GrowthzError(f"input file not found: {args.file}")
    if path.stat().st_size == 0:
        raise GrowthzError(f"input file is empty: {args.file}")
    try:
        with open(path, newline="", encoding="utf-8-sig") as handle:
            reader = csv.DictReader(handle)
            fieldnames = reader.fieldnames or []
            rows = list(reader)
    except Exception as exc:
        raise GrowthzError(f"could not read {args.file} as CSV: {exc}")
    missing = [c for c in REQUIRED_COLUMNS if c not in fieldnames]
    if "age_months" not in fieldnames and not all(
            c in fieldnames for c in DATE_COLUMNS):
        missing.append("age_months (or both birth_date and visit_date)")
    if missing:
        raise GrowthzError(
            f"{args.file} is missing required column(s): "
            + ", ".join(missing)
            + f". Available columns: {', '.join(fieldnames)}")
    if not rows:
        raise GrowthzError(f"{args.file} contains no data rows: "
                           "nothing to compute.")
    reference = args.reference
    if reference == "who":
        # WHO output names its reference on every row: the standards
        # and the 2007 reference route by age, so the label is data,
        # not just a run header.
        result_columns = ["reference"] + list(RESULT_COLUMNS)
    else:
        result_columns = list(RESULT_COLUMNS)
    collisions = [c for c in result_columns if c in fieldnames]
    if collisions:
        raise GrowthzError(
            "the input already has column(s) this tool would write: "
            + ", ".join(collisions)
            + ". Rename or remove them first.")

    out_path = Path(args.out) if args.out else path.with_name(
        path.stem + "_growthz.csv")
    problems = []
    computed = 0
    flagged = 0
    out_rows = []
    for i, row in enumerate(rows, start=2):  # line 1 is the header
        if None in row:
            # DictReader parks fields beyond the header under the None
            # key; they used to abort the whole run at write time with
            # a cryptic DictWriter error. Ignore the surplus, warn.
            problems.append(f"row {i}: extra field(s) beyond the "
                            "header were ignored")
            row = {k: v for k, v in row.items() if k is not None}
        result, problem = _convert_row(row, i, reference=reference)
        new_row = dict(row)
        if problem is not None:
            problems.append(problem)
            formatted = _format_result({}, result_columns)
            if reference == "who":
                formatted["reference"] = (
                    "WHO Child Growth Standards (0-5 years) / "
                    "WHO 2007 reference (5-19 years)")
            formatted["notes"] = problem
            new_row.update(formatted)
        else:
            if any(key.endswith("_z") for key in result):
                computed += 1
            if result.get("data_quality_flags"):
                flagged += 1
            new_row.update(_format_result(result, result_columns))
        out_rows.append(new_row)
    try:
        with open(out_path, "w", newline="", encoding="utf-8") as handle:
            writer = csv.DictWriter(handle,
                                    fieldnames=fieldnames + result_columns)
            writer.writeheader()
            writer.writerows(out_rows)
    except Exception as exc:
        raise GrowthzError(f"could not write output file {out_path}: {exc}")

    print(f"processed {len(rows)} rows from {args.file}")
    print(f"  computed z-scores for {computed} rows; "
          f"{flagged} rows carry a data-quality flag (see README)")
    if reference == "who":
        print(f"  reference : WHO Child Growth Standards (0-5 years) / "
              f"WHO 2007 reference (5-19 years), routed per row -- "
              f"see the reference column")
    else:
        print(f"  reference : CDC 2000 growth charts (LMS)")
    print(f"  output    : {out_path}")
    for problem in problems:
        print(f"  warning   : {problem}")
    return 0


def cmd_check(args):
    if args.reference == "who":
        return _cmd_check_who()
    computed_z, computed_pct = core.run_known_case()
    print("growthz check -- CDC published worked example")
    print("  input   : 9-month-old male, weight 9.7 kg "
          "(CDC WTAGEINF row Agemos 9.5: L=-0.1600954, M=9.476500305, "
          "S=0.11218624)")
    print(f"  computed: Z {computed_z:.3f}, percentile {computed_pct:.1f}")
    print(f"  expected: Z {core.KNOWN_Z:.3f}, percentile "
          f"{core.KNOWN_PERCENTILE:.1f} (CDC data-files page: Z = 0.207, "
          "58th percentile)")
    if (abs(computed_z - core.KNOWN_Z) < 0.0005
            and abs(computed_pct - core.KNOWN_PERCENTILE) < 0.05):
        print("  result  : PASS")
        return 0
    print("  result  : FAIL")
    return 1


def _cmd_check_who():
    lms, z_sd3, z_sd2neg = core.run_who_known_case()
    print("growthz check -- WHO published table values")
    print("  input   : WHO weight-for-age boys, expanded-table row at "
          "Day 365: L=0.0645, M=9.646, S=0.10925; WHO publishes that "
          "row's cut-offs SD3 = 13.341 kg and SD2neg = 7.741 kg")
    print(f"  computed: Z {z_sd3:.3f} at the published SD3 value, "
          f"Z {z_sd2neg:.3f} at the published SD2neg value")
    print("  expected: Z 3.000 and Z -2.000 (WHO's own published "
          "cut-offs for that row)")
    if (lms == core.WHO_KNOWN_LMS
            and abs(z_sd3 - 3.0) < 0.005
            and abs(z_sd2neg - (-2.0)) < 0.005):
        print("  result  : PASS")
        return 0
    print("  result  : FAIL")
    return 1


def main(argv=None):
    parser = build_parser()
    args = parser.parse_args(argv)
    if args.command is None:
        parser.print_help(sys.stderr)
        return 2
    try:
        if args.command == "convert":
            return cmd_convert(args)
        if args.command == "check":
            return cmd_check(args)
    except GrowthzError as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 2
    except Exception as exc:  # user errors must never show a traceback
        print(f"error: {exc}", file=sys.stderr)
        return 2
    return 2


if __name__ == "__main__":
    sys.exit(main())
