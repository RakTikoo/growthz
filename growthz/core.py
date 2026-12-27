"""Core LMS z-score logic for growthz.

The method is the CDC's published LMS method (CDC 2000 growth charts,
National Center for Health Statistics):

    Z = ((X / M) ** L - 1) / (L * S)      for L != 0
    Z = ln(X / M) / S                     for L == 0

where X is the measurement and L, M, S are the CDC table values for the
child's sex and age (or, for weight-for-length / weight-for-stature, for
the child's length / height). The percentile is the standard normal CDF
of Z, computed with the standard library's math.erf -- no third-party
dependencies anywhere in this tool.

Age / grid handling (documented policy, following the CDC data-files
page): the CDC tables list age at the half-month point for the whole
month (row 9.5 covers 9.0-9.99 months), and the CDC states that "to
obtain L, M and S values at finer age or length/stature intervals
interpolation could be used". growthz therefore LINEARLY INTERPOLATES
L, M and S between the two surrounding table rows for the requested
age (or length/height). At an exact table grid point the table values
are used verbatim, so CDC's own published worked example reproduces
exactly (see `growthz check`). There is NO extrapolation: a value
outside a table's grid range yields no z-score for that measure, and
the row's notes column says why.

Table choice in the 24-36 month overlap: weight-for-age and
head-circumference-for-age use the birth-to-36-months infant tables up
to and including 36 months and the 2-to-20-years weight table above
36 months. Length-for-age is recumbent length (infant table, to
35.5 months); stature-for-age is standing height (2-to-20-years table,
from 24 months). They are separate input columns on purpose: length
and stature are not interchangeable measurements.

Plausibility flags: when a computed z-score falls outside the range
WHO uses to flag biologically implausible values in survey data
cleaning (weight-for-age -6..+5, length/height-for-age -6..+6,
weight-for-length/height -5..+5, BMI-for-age -5..+5,
head-circumference-for-age -5..+5), the row gets a data-quality flag.
A flag means "check the measurement or the data entry" -- it is a
statement about the data, never a judgement about the child, and this
tool makes no diagnosis or interpretation of any kind.

The WHO reference (selected with reference="who") is a separate,
never-mixed alternative: the WHO Child Growth Standards (0-5 years,
LMS tables on a day grid, 0-1856 days) and the WHO 2007 reference
(5-19 years, LMS tables on a month grid, 61-228 months; weight-for-age
only to 120 months, and no head-circumference table), bundled from
WHO's published expanded tables (see data/SOURCES.md). Three WHO rules
differ from the CDC calculation and are implemented as WHO publishes
them:

* Restricted (modified) z-scores: beyond +/-3 SD the plain LMS formula
  is replaced by a linear extension using the distance between the
  2 SD and 3 SD cut-offs (WHO Child Growth Standards methods book,
  2006, chapter 7; WHO's "Computation of centiles and z-scores" note
  for the 2007 reference states the same procedure).
* The 0.7 cm length/height adjustment: below 731 days the WHO basis
  is recumbent length (a standing measurement has 0.7 cm added); from
  731 days the basis is standing height (a recumbent measurement has
  0.7 cm subtracted). The converted value is used for
  length/height-for-age, for weight-for-length/height, and for
  deriving BMI (WHO AnthroPlus manual, 2009; WHO anthro package
  documentation).
* Age conversion: the standards' grid is in days and this tool takes
  age in months as given, so age_days = age_months * 30.4375
  (365.25/12, the mean month length), with the same linear
  interpolation between grid rows as the CDC side. The 2007 tables
  are looked up on their own month grid directly.
"""

from __future__ import annotations

import csv
import math
from datetime import date
from pathlib import Path

DATA_DIR = Path(__file__).resolve().parent / "data"


class GrowthzError(Exception):
    """A user-facing error: print the message, exit non-zero, no traceback."""


# ---------------------------------------------------------------------------
# LMS mathematics
# ---------------------------------------------------------------------------

def lms_zscore(x, l_value, m_value, s_value):
    """Z-score of measurement x under LMS parameters (CDC formula)."""
    if not math.isfinite(x):
        raise GrowthzError(f"measurement must be finite, got {x}")
    if x <= 0:
        raise GrowthzError(f"measurement must be positive, got {x}")
    if m_value <= 0 or s_value <= 0:
        raise GrowthzError("table M and S values must be positive")
    try:
        if l_value != 0:
            return ((x / m_value) ** l_value - 1.0) / (l_value * s_value)
        return math.log(x / m_value) / s_value
    except OverflowError:
        # (x/M)**L overflowed the float range: the true z-score is
        # beyond float range in the direction of sign(L) (S > 0).
        # Return a signed infinity instead of crashing -- callers flag
        # it as outside every plausibility range, like any other
        # extreme value. (Review fix: a single extreme row previously
        # aborted a whole batch convert with a raw OverflowError.)
        return math.copysign(math.inf, l_value)


def z_to_percentile(z):
    """Percentile (0-100) of a z-score, via the standard normal CDF."""
    return 100.0 * 0.5 * (1.0 + math.erf(z / math.sqrt(2.0)))


def lms_value(z, l_value, m_value, s_value):
    """Inverse LMS: the measurement whose plain z-score is z."""
    if l_value != 0:
        return m_value * (1.0 + l_value * s_value * z) ** (1.0 / l_value)
    return m_value * math.exp(s_value * z)


def lms_zscore_who(x, l_value, m_value, s_value):
    """Z-score under the WHO restricted (modified) LMS method.

    Within +/-3 SD this is the plain LMS formula. Beyond +/-3 SD the
    z-score continues linearly from the 3 SD cut-off with the fixed
    spread between the 2 SD and 3 SD cut-offs, exactly as WHO
    publishes it (WHO Child Growth Standards methods book, 2006,
    chapter 7; WHO, "Computation of centiles and z-scores for
    height-for-age, weight-for-age and BMI-for-age", 2007 reference):

        z* =  3 + (x - SD3pos) / SD23pos     when z >  3
        z* = -3 + (x - SD3neg) / SD23neg     when z < -3

    where SD23pos = SD(3) - SD(2) and SD23neg = SD(-2) - SD(-3) are
    computed from the same LMS row.
    """
    z = lms_zscore(x, l_value, m_value, s_value)
    if z > 3.0:
        sd3 = lms_value(3.0, l_value, m_value, s_value)
        sd2 = lms_value(2.0, l_value, m_value, s_value)
        return 3.0 + (x - sd3) / (sd3 - sd2)
    if z < -3.0:
        sd3neg = lms_value(-3.0, l_value, m_value, s_value)
        sd2neg = lms_value(-2.0, l_value, m_value, s_value)
        return -3.0 + (x - sd3neg) / (sd2neg - sd3neg)
    return z


# ---------------------------------------------------------------------------
# CDC LMS tables (bundled verbatim; see data/SOURCES.md)
# ---------------------------------------------------------------------------

class LMSTable:
    """One LMS table: rows keyed by sex, on an age/length/height grid."""

    def __init__(self, filename, grid_column, source_label="CDC"):
        self.filename = filename
        self.grid_column = grid_column
        self.source_label = source_label
        self.rows = {1: [], 2: []}  # sex -> sorted [(grid, L, M, S), ...]
        path = DATA_DIR / filename
        with open(path, newline="", encoding="utf-8-sig") as handle:
            for row in csv.DictReader(handle):
                sex = (row.get("Sex") or "").strip()
                if sex not in ("1", "2"):
                    # The CDC files repeat their header row between the
                    # male and female blocks in some tables; skip anything
                    # that is not a data row.
                    continue
                self.rows[int(sex)].append((
                    float(row[grid_column]),
                    float(row["L"]), float(row["M"]), float(row["S"])))
        for sex in self.rows:
            self.rows[sex].sort()
            if not self.rows[sex]:
                raise GrowthzError(f"{source_label} table {filename} "
                                   f"has no rows for sex {sex}")

    def grid_range(self, sex):
        rows = self.rows[sex]
        return rows[0][0], rows[-1][0]

    def lookup(self, sex, grid_value):
        """(L, M, S) at grid_value, linearly interpolated between rows.

        Returns None when grid_value is outside the table's grid range
        (no extrapolation, ever).
        """
        rows = self.rows[sex]
        lo, hi = rows[0][0], rows[-1][0]
        if grid_value < lo or grid_value > hi:
            return None
        for i, (grid, l_v, m_v, s_v) in enumerate(rows):
            if grid_value == grid:
                return (l_v, m_v, s_v)
            if grid_value < grid:
                g0, l0, m0, s0 = rows[i - 1]
                frac = (grid_value - g0) / (grid - g0)
                return (l0 + frac * (l_v - l0),
                        m0 + frac * (m_v - m0),
                        s0 + frac * (s_v - s0))
        return None  # unreachable given the range check


_TABLES = {}


def table(name):
    if name not in _TABLES:
        filename, grid_column = TABLE_FILES[name]
        _TABLES[name] = LMSTable(filename, grid_column)
    return _TABLES[name]


TABLE_FILES = {
    "weight_for_age_infant": ("wtageinf.csv", "Agemos"),   # birth-36 mo
    "weight_for_age": ("wtage.csv", "Agemos"),             # 2-20 y
    "length_for_age": ("lenageinf.csv", "Agemos"),         # birth-35.5 mo
    "stature_for_age": ("statage.csv", "Agemos"),          # 2-20 y
    "head_circ_for_age": ("hcageinf.csv", "Agemos"),       # birth-36 mo
    "bmi_for_age": ("bmiagerev.csv", "Agemos"),            # 2-20 y
    "weight_for_length": ("wtleninf.csv", "Length"),       # by length, cm
    "weight_for_stature": ("wtstat.csv", "Height"),        # by height, cm
}

# ---------------------------------------------------------------------------
# WHO LMS tables (bundled from WHO's published expanded tables;
# see data/SOURCES.md). Standards tables are on a day grid (age-based)
# or a length/height grid; the 2007 tables are on a month grid.
# ---------------------------------------------------------------------------

_WHO_TABLES = {}


def who_table(name):
    if name not in _WHO_TABLES:
        filename, grid_column = WHO_TABLE_FILES[name]
        _WHO_TABLES[name] = LMSTable(filename, grid_column,
                                     source_label="WHO")
    return _WHO_TABLES[name]


WHO_TABLE_FILES = {
    # WHO Child Growth Standards, 0-5 years (day grid 0-1856).
    "who_weight_for_age": ("who_wfa.csv", "Day"),
    "who_length_height_for_age": ("who_lhfa.csv", "Day"),
    "who_bmi_for_age": ("who_bfa.csv", "Day"),
    "who_head_circ_for_age": ("who_hcfa.csv", "Day"),
    "who_weight_for_length": ("who_wfl.csv", "Length"),    # 45-110 cm
    "who_weight_for_height": ("who_wfh.csv", "Height"),    # 65-120 cm
    # WHO 2007 reference, 5-19 years (month grid 61-228).
    "who2007_weight_for_age": ("who2007_wfa.csv", "Month"),   # 61-120 mo
    "who2007_height_for_age": ("who2007_hfa.csv", "Month"),
    "who2007_bmi_for_age": ("who2007_bfa.csv", "Month"),
}

# Human-readable sources for out-of-range notes in WHO mode.
WHO_TABLE_LABELS = {
    "who_weight_for_age": "WHO weight-for-age standards (0-5 years)",
    "who_length_height_for_age":
        "WHO length/height-for-age standards (0-5 years)",
    "who_bmi_for_age": "WHO BMI-for-age standards (0-5 years)",
    "who_head_circ_for_age":
        "WHO head-circumference-for-age standards (0-5 years)",
    "who_weight_for_length": "WHO weight-for-length standards",
    "who_weight_for_height": "WHO weight-for-height standards",
    "who2007_weight_for_age": "WHO 2007 weight-for-age reference",
    "who2007_height_for_age": "WHO 2007 height-for-age reference",
    "who2007_bmi_for_age": "WHO 2007 BMI-for-age reference",
}

WHO_STANDARDS_LABEL = "WHO Child Growth Standards (0-5 years)"
WHO_2007_LABEL = "WHO 2007 reference (5-19 years)"

# WHO age conventions: the standards' day grid ends at 1856 days; the
# length/height basis switches at 731 days (24 months); the tool takes
# age in months, converted at the mean month length 365.25/12 days.
WHO_MAX_DAY = 1856
WHO_HEIGHT_BASIS_FROM_DAY = 731
DAYS_PER_MONTH = 365.25 / 12.0
LENGTH_HEIGHT_ADJUSTMENT_CM = 0.7


# WHO biologically-implausible-value ranges, used ONLY as data-quality
# flags: (lower, upper) z-score bounds per measure.
PLAUSIBILITY_RANGES = {
    "weight_for_age": (-6.0, 5.0),
    "length_for_age": (-6.0, 6.0),
    "stature_for_age": (-6.0, 6.0),
    "weight_for_length": (-5.0, 5.0),
    "weight_for_stature": (-5.0, 5.0),
    "head_circ_for_age": (-5.0, 5.0),
    "bmi_for_age": (-5.0, 5.0),
}


DAYS_PER_MONTH = 30.4375


def parse_iso_date(text, column="date"):
    """Parse an optional ISO date (YYYY-MM-DD); empty text means None."""
    raw = "" if text is None else str(text).strip()
    if raw == "":
        return None
    parts = raw.split("-")
    if (len(parts) != 3 or len(parts[0]) != 4 or len(parts[1]) != 2
            or len(parts[2]) != 2
            or not all(part.isdigit() for part in parts)):
        raise GrowthzError(f"column '{column}' value {text!r} is not a "
                           "valid ISO date (YYYY-MM-DD)")
    try:
        return date(int(parts[0]), int(parts[1]), int(parts[2]))
    except ValueError:
        raise GrowthzError(f"column '{column}' value {text!r} is not a "
                           "valid calendar date (YYYY-MM-DD)")


def age_months_from_dates(birth_date, visit_date):
    """Age in months from two dates: whole days divided by 30.4375.

    30.4375 is the average month length (365.25/12); this is an
    approximation, not a calendar-month count.
    """
    days = (visit_date - birth_date).days
    if days < 0:
        raise GrowthzError("visit_date is before birth_date")
    return days / DAYS_PER_MONTH


def parse_sex(text):
    """Parse a sex value: M/male/1 -> 1, F/female/2 -> 2 (CDC coding)."""
    value = str(text).strip().lower()
    if value in ("1", "m", "male"):
        return 1
    if value in ("2", "f", "female"):
        return 2
    raise GrowthzError(f"unrecognised sex value {text!r}: use M/F, "
                       "male/female, or the CDC codes 1/2")


# ---------------------------------------------------------------------------
# Per-row computation
# ---------------------------------------------------------------------------

MEASURES = (
    # (output prefix, table name or chooser, grid source, value source)
    "weight_for_age", "length_for_age", "stature_for_age",
    "head_circ_for_age", "bmi_for_age", "weight_for_length",
    "weight_for_stature",
)


def _add_result(out, flags, measure, table_name, grid_value, x, grid_label,
                *, get_table=None, zscore_fn=None, source_label=None):
    """Compute one z-score/percentile pair into `out`, or record why not."""
    if x is None or grid_value is None:
        return
    if get_table is None:
        get_table = table
    if zscore_fn is None:
        zscore_fn = lms_zscore
    if source_label is None:
        source_label = f"CDC {table_name}"
    lms = get_table(table_name).lookup(out["_sex"], grid_value)
    if lms is None:
        lo, hi = get_table(table_name).grid_range(out["_sex"])
        out["_notes"].append(
            f"{measure} not computed: {grid_label} {grid_value:g} is "
            f"outside the {source_label} grid range {lo:g}-{hi:g}")
        return
    z = zscore_fn(x, *lms)
    out[f"{measure}_z"] = z
    out[f"{measure}_percentile"] = z_to_percentile(z)
    lo_z, hi_z = PLAUSIBILITY_RANGES[measure]
    if z < lo_z or z > hi_z:
        flags.append(
            f"{measure}_z_outside_plausibility_range({lo_z:g}..{hi_z:g})")


def compute_row(sex, age_months, weight_kg=None, length_cm=None,
                height_cm=None, head_circ_cm=None, bmi=None,
                reference="cdc"):
    """Compute every applicable z-score for one child.

    Returns a dict with one `<measure>_z` and `<measure>_percentile`
    entry per computed measure, plus `bmi_kg_m2` when BMI was computed
    from weight and standing height, `data_quality_flags` (a list --
    data-quality statements only), and `notes` (a list of reasons any
    requested measure was not computed).

    reference="cdc" (the default) uses the CDC 2000 tables and method
    exactly as in v0.1.0. reference="who" uses the WHO standards /
    2007 reference with the WHO rules (see the module docstring) and
    adds a `reference` entry naming the WHO reference the row's age
    routed to. A run uses one reference only; the two are never mixed.
    """
    if reference not in ("cdc", "who"):
        raise GrowthzError(f"reference must be 'cdc' or 'who', "
                           f"got {reference!r}")
    if sex not in (1, 2):
        raise GrowthzError(f"sex must be 1 (male) or 2 (female), "
                           f"got {sex!r}")
    for name, value in (("age_months", age_months),
                        ("weight_kg", weight_kg), ("length_cm", length_cm),
                        ("height_cm", height_cm),
                        ("head_circ_cm", head_circ_cm), ("bmi", bmi)):
        if value is not None and not math.isfinite(value):
            raise GrowthzError(f"{name} must be finite, got {value}")
    if reference == "who":
        return _compute_row_who(sex, age_months, weight_kg, length_cm,
                                height_cm, head_circ_cm, bmi)
    out = {"_sex": sex, "_notes": []}
    flags = []

    # BMI: an explicit bmi value wins; otherwise compute it from weight
    # and standing height only (CDC BMI-for-age starts at 24 months and
    # is defined on stature, not recumbent length).
    bmi_value = bmi
    if bmi_value is None and weight_kg is not None and height_cm is not None:
        bmi_value = weight_kg / (height_cm / 100.0) ** 2
        out["bmi_kg_m2"] = bmi_value

    # Weight-for-age: infant table to 36 months inclusive, older table
    # above 36 months (documented overlap policy, see module docstring).
    if weight_kg is not None and age_months is not None:
        wfa_table = ("weight_for_age_infant" if age_months <= 36
                     else "weight_for_age")
        _add_result(out, flags, "weight_for_age", wfa_table, age_months,
                    weight_kg, "age_months")
    if length_cm is not None and age_months is not None:
        _add_result(out, flags, "length_for_age", "length_for_age",
                    age_months, length_cm, "age_months")
    if height_cm is not None and age_months is not None:
        _add_result(out, flags, "stature_for_age", "stature_for_age",
                    age_months, height_cm, "age_months")
    if head_circ_cm is not None and age_months is not None:
        _add_result(out, flags, "head_circ_for_age", "head_circ_for_age",
                    age_months, head_circ_cm, "age_months")
    if bmi_value is not None and age_months is not None:
        _add_result(out, flags, "bmi_for_age", "bmi_for_age", age_months,
                    bmi_value, "age_months")
    if weight_kg is not None and length_cm is not None:
        _add_result(out, flags, "weight_for_length", "weight_for_length",
                    length_cm, weight_kg, "length_cm")
    if weight_kg is not None and height_cm is not None:
        _add_result(out, flags, "weight_for_stature", "weight_for_stature",
                    height_cm, weight_kg, "height_cm")

    out["data_quality_flags"] = flags
    out["notes"] = out.pop("_notes")
    del out["_sex"]
    return out


def _compute_row_who(sex, age_months, weight_kg, length_cm, height_cm,
                     head_circ_cm, bmi):
    """WHO-reference computation for one row (see module docstring)."""
    out = {"_sex": sex, "_notes": []}
    flags = []

    def add(measure, table_name, grid_value, x, grid_label):
        _add_result(out, flags, measure, table_name, grid_value, x,
                    grid_label, get_table=who_table,
                    zscore_fn=lms_zscore_who,
                    source_label=WHO_TABLE_LABELS[table_name])

    if age_months is None:
        out["reference"] = (f"{WHO_STANDARDS_LABEL} / {WHO_2007_LABEL}")
        out["_notes"].append(
            "no WHO z-scores computed: age_months is required to "
            "select the WHO reference and grid")
        out["data_quality_flags"] = flags
        out["notes"] = out.pop("_notes")
        del out["_sex"]
        return out

    age_days = age_months * DAYS_PER_MONTH
    standards = age_days <= WHO_MAX_DAY
    ref2007 = (not standards) and age_months >= 61
    if standards:
        out["reference"] = WHO_STANDARDS_LABEL
    elif ref2007:
        out["reference"] = WHO_2007_LABEL
    else:
        # A hairline between the two grids (age in days just past
        # 1856, age in months just below 61): no WHO table covers it
        # and there is no extrapolation, so nothing age-based is
        # computed for this row.
        out["reference"] = (f"{WHO_STANDARDS_LABEL} / {WHO_2007_LABEL}")
        out["_notes"].append(
            "no age-based WHO z-scores computed: age falls between "
            "the standards day grid (to 1856 days) and the 2007 "
            "reference month grid (from 61 months)")

    # Length/height on the WHO basis, with the 0.7 cm adjustment when
    # the supplied measurement is not the age-appropriate one (WHO
    # AnthroPlus manual, 2009; WHO anthro package documentation).
    # Below 731 days the basis is recumbent length; from 731 days it
    # is standing height. `lh_cm` is the converted value, `lh_basis`
    # the output measure it feeds ("length_for_age" or
    # "stature_for_age").
    lh_cm = None
    lh_basis = None
    if age_days < WHO_HEIGHT_BASIS_FROM_DAY:
        lh_basis = "length_for_age"
        if length_cm is not None:
            lh_cm = length_cm
        elif height_cm is not None:
            lh_cm = height_cm + LENGTH_HEIGHT_ADJUSTMENT_CM
            out["_notes"].append(
                "length derived from standing height (+0.7 cm) per "
                "the WHO length/height adjustment for under-2s")
    else:
        lh_basis = "stature_for_age"
        if height_cm is not None:
            lh_cm = height_cm
        elif length_cm is not None:
            lh_cm = length_cm - LENGTH_HEIGHT_ADJUSTMENT_CM
            out["_notes"].append(
                "height derived from recumbent length (-0.7 cm) per "
                "the WHO length/height adjustment for 2 years and over")

    # BMI: an explicit bmi value wins; otherwise WHO derives it from
    # weight and the converted length/height above (WHO AnthroPlus
    # manual: BMI and BMI-for-age are derived from the converted
    # measurement). bmi_kg_m2 is reported on the same basis.
    bmi_value = bmi
    if bmi_value is None and weight_kg is not None and lh_cm is not None:
        bmi_value = weight_kg / (lh_cm / 100.0) ** 2
        out["bmi_kg_m2"] = bmi_value

    if standards:
        if weight_kg is not None:
            add("weight_for_age", "who_weight_for_age", age_days,
                weight_kg, "age_days")
        if lh_cm is not None:
            add(lh_basis, "who_length_height_for_age", age_days,
                lh_cm, "age_days")
        if head_circ_cm is not None:
            add("head_circ_for_age", "who_head_circ_for_age", age_days,
                head_circ_cm, "age_days")
        if bmi_value is not None:
            add("bmi_for_age", "who_bmi_for_age", age_days,
                bmi_value, "age_days")
        if weight_kg is not None and lh_cm is not None:
            if lh_basis == "length_for_age":
                add("weight_for_length", "who_weight_for_length",
                    lh_cm, weight_kg, "length_cm")
            else:
                add("weight_for_stature", "who_weight_for_height",
                    lh_cm, weight_kg, "height_cm")
    elif ref2007:
        if weight_kg is not None:
            add("weight_for_age", "who2007_weight_for_age", age_months,
                weight_kg, "age_months")
        if lh_cm is not None:
            add("stature_for_age", "who2007_height_for_age",
                age_months, lh_cm, "age_months")
        if head_circ_cm is not None:
            out["_notes"].append(
                "head_circ_for_age not computed: the WHO 2007 "
                "reference (5-19 years) has no head-circumference "
                "table")
        if bmi_value is not None:
            add("bmi_for_age", "who2007_bmi_for_age", age_months,
                bmi_value, "age_months")
        if weight_kg is not None and lh_cm is not None:
            out["_notes"].append(
                "weight_for_length/weight_for_stature not computed: "
                "those are WHO 0-5 years indicators and are not part "
                "of the WHO 2007 reference")

    out["data_quality_flags"] = flags
    out["notes"] = out.pop("_notes")
    del out["_sex"]
    return out


# ---------------------------------------------------------------------------
# Built-in reference case (CDC's own published worked example)
# ---------------------------------------------------------------------------
# CDC data-files page, worked example: a 9-month-old male weighing
# 9.7 kg. CDC looks up the WTAGEINF row at Agemos 9.5 (the half-month
# point for the whole 9th month): L = -0.1600954, M = 9.476500305,
# S = 0.11218624, and publishes Z = 0.207, the 58th percentile.
# Independent arithmetic: (9.7/9.476500305)^-0.1600954 = 1.003723...;
# (1.003723 - 1)/(-0.1600954 * 0.11218624) = 0.2074 -> Z = 0.207,
# percentile = 100 * Phi(0.2074) = 58.2 -> the 58th percentile.
KNOWN_SEX = 1
KNOWN_AGE_MONTHS = 9.5
KNOWN_WEIGHT_KG = 9.7
KNOWN_Z = 0.207
KNOWN_PERCENTILE = 58.2


def run_known_case():
    """Return (computed_z, computed_percentile) for the CDC example."""
    result = compute_row(KNOWN_SEX, KNOWN_AGE_MONTHS,
                         weight_kg=KNOWN_WEIGHT_KG)
    return result["weight_for_age_z"], result["weight_for_age_percentile"]


# ---------------------------------------------------------------------------
# Built-in WHO verification case (WHO's own published table values)
# ---------------------------------------------------------------------------
# WHO Child Growth Standards, weight-for-age boys, expanded table row
# at Day 365: L = 0.0645, M = 9.646, S = 0.10925, and WHO publishes
# the row's SD cut-off values SD2neg = 7.741 and SD3 = 13.341 (the
# values at z = -2 and z = +3). Feeding those published cut-offs back
# through the WHO method must return z = -2 and z = +3 (to within the
# tables' 3-decimal rounding). This is the WHO analogue of the CDC
# worked-example check above: the expected numbers are WHO's own
# published values, not growthz output.
WHO_KNOWN_SEX = 1
WHO_KNOWN_DAY = 365
WHO_KNOWN_LMS = (0.0645, 9.646, 0.10925)
WHO_KNOWN_SD3 = 13.341
WHO_KNOWN_SD2NEG = 7.741


def run_who_known_case():
    """Return (lms_row, z_at_sd3, z_at_sd2neg) for the WHO case."""
    lms = who_table("who_weight_for_age").lookup(WHO_KNOWN_SEX,
                                                 WHO_KNOWN_DAY)
    return (lms,
            lms_zscore_who(WHO_KNOWN_SD3, *lms),
            lms_zscore_who(WHO_KNOWN_SD2NEG, *lms))
