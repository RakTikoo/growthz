"""Tests for growthz.

The expected values are NOT produced by growthz itself. Each oracle
case below was computed by hand arithmetic (shown in the comments)
from the L, M, S values published in the CDC's own data files, and the
headline case is the CDC's own published worked example, verbatim.
A second, independent oracle is built into the tables themselves: the
CDC files carry smoothed percentile columns (P3, P5, ..., P97) next to
the LMS values, so feeding a published percentile value back through
the LMS formula must return that percentile's z-score.
"""

import ast
import csv
import io
import math
import subprocess
import sys
import tempfile
import unittest
from contextlib import redirect_stderr, redirect_stdout
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from growthz import core
from growthz.cli import main

DATA_DIR = ROOT / "growthz" / "data"


def oracle_z(x, l_value, m_value, s_value):
    """The CDC LMS formula, written out again here as the test oracle."""
    if l_value != 0:
        return ((x / m_value) ** l_value - 1.0) / (l_value * s_value)
    return math.log(x / m_value) / s_value


class TestNotesReference(unittest.TestCase):
    def test_readme_covers_calculation_notes(self):
        # Read the source so a new branch cannot silently escape the table.
        tree = ast.parse(Path(core.__file__).read_text(encoding="utf-8"))
        notes = set()
        for node in ast.walk(tree):
            if not isinstance(node, ast.Call) or not isinstance(node.func, ast.Attribute):
                continue
            if node.func.attr != "append" or ast.unparse(node.func.value) != "out['_notes']":
                continue
            message = node.args[0]
            if isinstance(message, ast.JoinedStr):
                # Keep the placeholders and format specifiers of the grid message.
                notes.add(ast.unparse(message)[2:-1])
            else:
                notes.add(ast.literal_eval(message))

        readme = (ROOT / "README.md").read_text(encoding="utf-8")
        section = readme.split("### Reading the `notes` column", 1)[1].split("###", 1)[0]
        rows = [line.split("`")[1] for line in section.splitlines() if line.startswith("| `")]
        self.assertCountEqual(rows, notes)


class TestCdcWorkedExample(unittest.TestCase):
    """CDC data-files page, worked example, verbatim.

    "To obtain the weight-for-age z-score of a 9-month-old male who
    weighs 9.7 kg, we would look up the L, M and S values from the
    WTAGEINF table, which are L=-0.1600954, M=9.476500305, and
    S=0.11218624" -- CDC publishes the result as Z = 0.207, the
    58th percentile.

    Hand arithmetic: 9.7 / 9.476500305 = 1.023585...;
    1.023585 ** -0.1600954 = 0.996277... (so (X/M)^L - 1 = -0.003723);
    L * S = -0.1600954 * 0.11218624 = -0.017960...;
    Z = -0.003723 / -0.017960 = 0.2074 -> 0.207.
    Percentile = 100 * Phi(0.2074) = 58.2 -> the 58th percentile.
    """

    L, M, S = -0.1600954, 9.476500305, 0.11218624

    def test_formula_against_published_values(self):
        z = core.lms_zscore(9.7, self.L, self.M, self.S)
        self.assertAlmostEqual(z, 0.207, places=3)
        self.assertAlmostEqual(core.z_to_percentile(z), 58.2, places=1)

    def test_bundled_table_row_is_the_published_row(self):
        lms = core.table("weight_for_age_infant").lookup(1, 9.5)
        self.assertEqual(lms, (self.L, self.M, self.S))

    def test_full_pipeline_reproduces_example(self):
        z, pct = core.run_known_case()
        self.assertAlmostEqual(z, 0.207, places=3)
        self.assertAlmostEqual(pct, 58.2, places=1)

    def test_check_subcommand_passes(self):
        out = io.StringIO()
        with redirect_stdout(out):
            rc = main(["check"])
        self.assertEqual(rc, 0)
        self.assertIn("PASS", out.getvalue())


class TestOracleCases(unittest.TestCase):
    """More cases computed independently from published LMS rows.

    Each comment block shows the published row and the arithmetic;
    the asserted numbers come from that arithmetic (via oracle_z in
    this file), never from growthz's output.
    """

    def assert_case(self, sex, age, measure_kwargs, key, expected_z,
                    expected_pct):
        result = core.compute_row(sex, age, **measure_kwargs)
        self.assertAlmostEqual(result[f"{key}_z"], expected_z, places=3)
        self.assertAlmostEqual(result[f"{key}_percentile"], expected_pct,
                               places=1)

    def test_female_weight_for_age_infant(self):
        # wtageinf, sex 2, Agemos 12.5: L=-0.15640945, M=9.666089185,
        # S=0.106834517. X=11.0 kg.
        # (11/9.666089185)^-0.15640945 - 1 = -0.019581...;
        # L*S = -0.016710...; Z = 1.1979 -> 1.198; Phi -> 88.5th.
        self.assert_case(2, 12.5, {"weight_kg": 11.0}, "weight_for_age",
                         1.198, 88.5)

    def test_male_length_for_age(self):
        # lenageinf, sex 1, Agemos 12.5: L=-0.753908107, M=76.11837536,
        # S=0.038703461. X=76.0 cm -> Z=-0.040, percentile 48.4.
        self.assert_case(1, 12.5, {"length_cm": 76.0}, "length_for_age",
                         -0.040, 48.4)

    def test_female_head_circ_for_age(self):
        # hcageinf, sex 2, Agemos 6.5: L=-1.046582628, M=42.71033603,
        # S=0.029974303. X=44.0 cm -> Z=0.977, percentile 83.6.
        self.assert_case(2, 6.5, {"head_circ_cm": 44.0},
                         "head_circ_for_age", 0.977, 83.6)

    def test_female_stature_for_age(self):
        # statage, sex 2, Agemos 60.5: L=-0.057729947, M=107.9566031,
        # S=0.044276588. X=112.0 cm -> Z=0.830, percentile 79.7.
        self.assert_case(2, 60.5, {"height_cm": 112.0}, "stature_for_age",
                         0.830, 79.7)

    def test_male_bmi_for_age(self):
        # bmiagerev, sex 1, Agemos 120.5: L=-2.765648008, M=16.64613844,
        # S=0.120112464. X=18.5 -> Z=0.762, percentile 77.7.
        self.assert_case(1, 120.5, {"bmi": 18.5}, "bmi_for_age",
                         0.762, 77.7)

    def test_male_weight_for_age_older(self):
        # wtage, sex 1, Agemos 120.5: L=-1.206688407, M=32.08799062,
        # S=0.17892874. X=32.0 kg -> Z=-0.015, percentile 49.4.
        self.assert_case(1, 120.5, {"weight_kg": 32.0}, "weight_for_age",
                         -0.015, 49.4)

    def test_male_weight_for_length(self):
        # wtleninf, sex 1, Length 85.5: L=-0.81214646, M=12.01610828,
        # S=0.075868383. X=12.5 kg -> Z=0.512, percentile 69.6.
        result = core.compute_row(1, 20.0, weight_kg=12.5, length_cm=85.5)
        self.assertAlmostEqual(result["weight_for_length_z"], 0.512,
                               places=3)
        self.assertAlmostEqual(result["weight_for_length_percentile"],
                               69.6, places=1)

    def test_female_weight_for_stature(self):
        # wtstat, sex 2, Height 100.5: L=-2.563140425, M=15.5737634,
        # S=0.085322654. X=16.0 kg -> Z=0.306, percentile 62.0.
        result = core.compute_row(2, 54.0, weight_kg=16.0, height_cm=100.5)
        self.assertAlmostEqual(result["weight_for_stature_z"], 0.306,
                               places=3)
        self.assertAlmostEqual(result["weight_for_stature_percentile"],
                               62.0, places=1)

    def test_male_weight_for_age_at_36_months_infant(self):
        # wtageinf, sex 1, Agemos 36: L=-0.60333785, M=14.32994444,
        # S=0.111620652. X=16.0 kg.
        # (16/14.32994444) = 1.116543059; 1.116543059**-0.60333785
        # = 0.935653213 (so (X/M)**L - 1 = -0.064346787);
        # L*S = -0.60333785 * 0.111620652 = -0.067344964;
        # Z = -0.064346787 / -0.067344964 = 0.955480 -> 0.955;
        # Phi(0.955480) -> 83.0th percentile.
        self.assert_case(1, 36.0, {"weight_kg": 16.0}, "weight_for_age",
                         0.955, 83.0)

    def test_male_weight_for_age_just_above_36_months_older(self):
        # wtage, sex 1, Agemos 36.5: L=-0.621319726, M=14.40262749,
        # S=0.111874514. X=16.0 kg.
        # (16/14.40262749) = 1.110908410; 1.110908410**-0.621319726
        # = 0.936740289 (so (X/M)**L - 1 = -0.063259711);
        # L*S = -0.621319726 * 0.111874514 = -0.069509842;
        # Z = -0.063259711 / -0.069509842 = 0.910083 -> 0.910;
        # Phi(0.910083) -> 81.9th percentile.
        self.assert_case(1, 36.5, {"weight_kg": 16.0}, "weight_for_age",
                         0.910, 81.9)

    def test_male_head_circ_for_age_at_36_months_infant(self):
        # hcageinf, sex 1, Agemos 36: L=2.910932095, M=49.68393611,
        # S=0.032653934. X=50.0 cm.
        # (50/49.68393611) = 1.006361491; 1.006361491**2.910932095
        # = 1.018630639 (so (X/M)**L - 1 = 0.018630639);
        # L*S = 2.910932095 * 0.032653934 = 0.095053385;
        # Z = 0.018630639 / 0.095053385 = 0.196002 -> 0.196;
        # Phi(0.196002) -> 57.8th percentile.
        #
        # The CDC ships a single head-circumference table (birth-36 mo),
        # so there is no older table to compare against here: the case
        # simply pins the last row of the infant grid.
        self.assert_case(1, 36.0, {"head_circ_cm": 50.0},
                         "head_circ_for_age", 0.196, 57.8)

    def test_at_36_months_weight_reads_the_infant_grid(self):
        # At exactly 36.0 months the infant row (wtageinf Agemos 36,
        # M=14.32994444) and the older row (wtage Agemos 36,
        # M=14.330211835) agree to about 0.0002 in Z, so a z-score
        # assertion alone cannot tell which table was read. Pin the
        # routing itself: the switch must hand 36.0 months to the infant
        # table, so a change from "up to and including 36" to "up to 35"
        # is caught here even though the two rows nearly coincide.
        from unittest import mock
        with mock.patch.object(core, "table", wraps=core.table) as spy:
            core.compute_row(1, 36.0, weight_kg=16.0)
        used = [call.args[0] for call in spy.call_args_list]
        self.assertIn("weight_for_age_infant", used)
        self.assertNotIn("weight_for_age", used)

    def test_bmi_computed_from_weight_and_height(self):
        # Female, 60.5 months, 20.0 kg, 112.0 cm:
        # BMI = 20 / 1.12^2 = 15.943878...
        # bmiagerev sex 2 Agemos 60.5: L=-3.35007771, M=15.15188405,
        # S=0.084300139 -> Z=0.556, percentile 71.1.
        result = core.compute_row(2, 60.5, weight_kg=20.0, height_cm=112.0)
        self.assertAlmostEqual(result["bmi_kg_m2"], 15.94, places=2)
        self.assertAlmostEqual(result["bmi_for_age_z"], 0.556, places=3)
        self.assertAlmostEqual(result["bmi_for_age_percentile"], 71.1,
                               places=1)


class TestInterpolation(unittest.TestCase):
    """Documented policy: linear interpolation of L, M, S between rows.

    Male weight-for-age at exactly 9.0 months sits halfway between the
    published Agemos 8.5 row (L=-0.1334091, M=9.081119817,
    S=0.113217163) and the 9.5 row (L=-0.1600954, M=9.476500305,
    S=0.11218624). Interpolated: L=-0.14675225, M=9.278810061,
    S=0.1127017015. For X=9.7: Z=0.393, percentile 65.3 (hand
    arithmetic via the same LMS formula on the interpolated values).
    """

    def test_midpoint_interpolation(self):
        lms = core.table("weight_for_age_infant").lookup(1, 9.0)
        self.assertAlmostEqual(lms[0], -0.14675225, places=8)
        self.assertAlmostEqual(lms[1], 9.278810061, places=8)
        self.assertAlmostEqual(lms[2], 0.1127017015, places=9)
        result = core.compute_row(1, 9.0, weight_kg=9.7)
        self.assertAlmostEqual(result["weight_for_age_z"], 0.393, places=3)
        self.assertAlmostEqual(result["weight_for_age_percentile"], 65.3,
                               places=1)

    def test_no_extrapolation(self):
        tbl = core.table("weight_for_age_infant")
        self.assertIsNone(tbl.lookup(1, -0.5))
        self.assertIsNone(tbl.lookup(1, 36.5))
        self.assertIsNotNone(tbl.lookup(1, 36.0))


class TestFormulaBranches(unittest.TestCase):
    def test_l_zero_branch(self):
        # No CDC row has L exactly 0, so the ln branch is tested with
        # synthetic parameters: ln(11/10)/0.1 = 0.953102, Phi -> 83.0.
        z = core.lms_zscore(11.0, 0.0, 10.0, 0.1)
        self.assertAlmostEqual(z, 0.953102, places=6)
        self.assertAlmostEqual(core.z_to_percentile(z), 83.0, places=1)

    def test_median_gives_zero(self):
        result = core.compute_row(1, 9.5, weight_kg=9.476500305)
        self.assertAlmostEqual(result["weight_for_age_z"], 0.0, places=9)
        self.assertAlmostEqual(result["weight_for_age_percentile"], 50.0,
                               places=9)

    def test_nonpositive_measurement_rejected(self):
        with self.assertRaises(core.GrowthzError):
            core.lms_zscore(0.0, 1.0, 10.0, 0.1)
        with self.assertRaises(core.GrowthzError):
            core.lms_zscore(-1.0, 1.0, 10.0, 0.1)


class TestBundledTablesAgainstCdcPercentileColumns(unittest.TestCase):
    """Independent oracle: the CDC's own smoothed percentile columns.

    For sampled rows of every bundled table, feeding the published P5
    value through the LMS formula must give z ~= -1.645, P50 z ~= 0,
    and P97 z ~= +1.881 (tolerance covers the files' rounding).
    """

    EXPECTED_ROWS = {
        "wtageinf.csv": 76, "lenageinf.csv": 74, "wtleninf.csv": 120,
        "hcageinf.csv": 76, "wtage.csv": 436, "statage.csv": 436,
        "bmiagerev.csv": 438, "wtstat.csv": 92,
    }

    def test_row_counts(self):
        for filename, expected in self.EXPECTED_ROWS.items():
            with open(DATA_DIR / filename, newline="",
                      encoding="utf-8-sig") as handle:
                rows = [r for r in csv.DictReader(handle)
                        if r["Sex"] in ("1", "2")]
            self.assertEqual(len(rows), expected, filename)

    def test_percentile_columns_agree_with_lms(self):
        for filename in self.EXPECTED_ROWS:
            with open(DATA_DIR / filename, newline="",
                      encoding="utf-8-sig") as handle:
                rows = [r for r in csv.DictReader(handle)
                        if r["Sex"] in ("1", "2")]
            for row in rows[::17]:  # sample across sexes and grid
                l_v, m_v, s_v = (float(row["L"]), float(row["M"]),
                                 float(row["S"]))
                self.assertAlmostEqual(
                    oracle_z(float(row["P50"]), l_v, m_v, s_v), 0.0,
                    places=6, msg=filename)
                self.assertAlmostEqual(
                    oracle_z(float(row["P5"]), l_v, m_v, s_v), -1.645,
                    delta=0.01, msg=filename)
                self.assertAlmostEqual(
                    oracle_z(float(row["P97"]), l_v, m_v, s_v), 1.881,
                    delta=0.01, msg=filename)


class TestFlagsAndRanges(unittest.TestCase):
    def test_extreme_value_flagged_as_data_quality(self):
        # Male, 9.5 months, 30 kg: Z = 9.38 (hand arithmetic on the
        # published row), outside the WHO plausibility range -6..+5.
        result = core.compute_row(1, 9.5, weight_kg=30.0)
        self.assertAlmostEqual(result["weight_for_age_z"], 9.380, places=2)
        self.assertTrue(any("weight_for_age" in f
                            for f in result["data_quality_flags"]))

    def test_normal_row_has_no_flags(self):
        result = core.compute_row(1, 9.5, weight_kg=9.7)
        self.assertEqual(result["data_quality_flags"], [])

    def test_out_of_range_age_gives_note_not_crash(self):
        result = core.compute_row(1, 300.0, weight_kg=80.0)
        self.assertNotIn("weight_for_age_z", result)
        self.assertTrue(any("weight_for_age" in n
                            for n in result["notes"]))

    def test_sex_parsing(self):
        for text in ("M", "m", "male", "Male", "1"):
            self.assertEqual(core.parse_sex(text), 1)
        for text in ("F", "f", "female", "Female", "2"):
            self.assertEqual(core.parse_sex(text), 2)
        with self.assertRaises(core.GrowthzError):
            core.parse_sex("X")


class TestCli(unittest.TestCase):
    def run_cli(self, argv):
        out, err = io.StringIO(), io.StringIO()
        with redirect_stdout(out), redirect_stderr(err):
            rc = main(argv)
        return rc, out.getvalue(), err.getvalue()

    def write_csv(self, directory, name, text):
        path = Path(directory) / name
        path.write_text(text, encoding="utf-8")
        return path

    def test_convert_end_to_end(self):
        with tempfile.TemporaryDirectory() as tmp:
            src = self.write_csv(
                tmp, "in.csv",
                "id,sex,age_months,weight_kg,length_cm,head_circ_cm\n"
                "a1,M,9.5,9.7,72.0,45.0\n"
                "a2,F,12.5,11.0,,44.5\n")
            out_path = Path(tmp) / "out.csv"
            rc, out, _ = self.run_cli(
                ["convert", str(src), "--out", str(out_path)])
            self.assertEqual(rc, 0)
            self.assertIn("processed 2 rows", out)
            with open(out_path, newline="") as handle:
                rows = list(csv.DictReader(handle))
            self.assertEqual(rows[0]["weight_for_age_z"], "0.207")
            self.assertEqual(rows[0]["weight_for_age_percentile"], "58.2")
            self.assertEqual(rows[0]["id"], "a1")  # columns carried through
            self.assertEqual(rows[1]["weight_for_age_z"], "1.198")

    def test_bad_row_is_noted_not_fatal(self):
        with tempfile.TemporaryDirectory() as tmp:
            src = self.write_csv(
                tmp, "in.csv",
                "sex,age_months,weight_kg\n"
                "M,9.5,9.7\n"
                "X,9.5,9.7\n"
                "F,notanumber,9.0\n")
            out_path = Path(tmp) / "out.csv"
            rc, out, _ = self.run_cli(
                ["convert", str(src), "--out", str(out_path)])
            self.assertEqual(rc, 0)
            self.assertIn("computed z-scores for 1 rows", out)
            with open(out_path, newline="") as handle:
                rows = list(csv.DictReader(handle))
            self.assertIn("unrecognised sex", rows[1]["notes"])
            self.assertIn("not a number", rows[2]["notes"])

    def test_missing_required_column_is_clean_error(self):
        with tempfile.TemporaryDirectory() as tmp:
            src = self.write_csv(tmp, "in.csv", "sex,weight_kg\nM,9.7\n")
            rc, _, err = self.run_cli(["convert", str(src)])
            self.assertEqual(rc, 2)
            self.assertIn("age_months", err)
            self.assertNotIn("Traceback", err)

    def test_missing_and_empty_files_are_clean_errors(self):
        rc, _, err = self.run_cli(["convert", "/nonexistent/nope.csv"])
        self.assertEqual(rc, 2)
        self.assertIn("not found", err)
        with tempfile.TemporaryDirectory() as tmp:
            src = self.write_csv(tmp, "empty.csv", "")
            rc, _, err = self.run_cli(["convert", str(src)])
            self.assertEqual(rc, 2)
            self.assertNotIn("Traceback", err)

    def test_no_subcommand_prints_help(self):
        rc, _, _ = self.run_cli([])
        self.assertEqual(rc, 2)

    def test_module_invocation(self):
        proc = subprocess.run(
            [sys.executable, "-m", "growthz", "check"],
            cwd=ROOT, capture_output=True, text=True)
        self.assertEqual(proc.returncode, 0)
        self.assertIn("PASS", proc.stdout)


class TestAdversarialReviewRegressions(unittest.TestCase):
    """Regressions from the independent adversarial review (REVIEW.md).

    Each test pins a defect the review actually reproduced against the
    pre-fix code: non-finite values flowing into z-scores, one extreme
    row aborting a whole batch via OverflowError, and surplus CSV
    fields aborting the run at write time.
    """

    def run_cli(self, argv):
        out, err = io.StringIO(), io.StringIO()
        with redirect_stdout(out), redirect_stderr(err):
            rc = main(argv)
        return rc, out.getvalue(), err.getvalue()

    def write_csv(self, directory, name, text):
        path = Path(directory) / name
        path.write_text(text, encoding="utf-8")
        return path

    def test_lms_zscore_rejects_nonfinite(self):
        for bad in (float("nan"), float("inf"), float("-inf")):
            with self.assertRaises(core.GrowthzError):
                core.lms_zscore(bad, 1.0, 10.0, 0.1)

    def test_lms_zscore_overflow_is_signed_inf_not_crash(self):
        # (1e200 / 3.53) ** 1.815 overflows a float; the true z is
        # beyond range in the + direction (L > 0). Used to raise a raw
        # OverflowError out of compute_row.
        z = core.lms_zscore(1e200, 1.815151075, 3.530203168, 0.152385273)
        self.assertEqual(z, math.inf)
        self.assertEqual(core.z_to_percentile(z), 100.0)

    def test_compute_row_rejects_bad_sex_and_nonfinite(self):
        with self.assertRaises(core.GrowthzError):
            core.compute_row(3, 9.5, weight_kg=9.7)
        with self.assertRaises(core.GrowthzError):
            core.compute_row(1, float("nan"), weight_kg=9.7)
        with self.assertRaises(core.GrowthzError):
            core.compute_row(1, 9.5, weight_kg=float("inf"))

    def test_nonfinite_csv_values_are_bad_rows_not_nan_output(self):
        with tempfile.TemporaryDirectory() as tmp:
            src = self.write_csv(
                tmp, "in.csv",
                "sex,age_months,weight_kg\n"
                "M,9.5,nan\n"
                "M,inf,9.7\n"
                "F,12.5,11.0\n")
            out_path = Path(tmp) / "out.csv"
            rc, out, _ = self.run_cli(
                ["convert", str(src), "--out", str(out_path)])
            self.assertEqual(rc, 0)
            self.assertIn("computed z-scores for 1 rows", out)
            with open(out_path, newline="") as handle:
                rows = list(csv.DictReader(handle))
            self.assertIn("not a finite number", rows[0]["notes"])
            self.assertIn("not a finite number", rows[1]["notes"])
            self.assertEqual(rows[2]["weight_for_age_z"], "1.198")
            self.assertNotIn("nan", rows[0]["weight_for_age_z"])

    def test_extreme_row_does_not_abort_batch(self):
        with tempfile.TemporaryDirectory() as tmp:
            src = self.write_csv(
                tmp, "in.csv",
                "sex,age_months,weight_kg\n"
                "M,0,1e200\n"
                "F,9.5,9.0\n")
            out_path = Path(tmp) / "out.csv"
            rc, out, _ = self.run_cli(
                ["convert", str(src), "--out", str(out_path)])
            self.assertEqual(rc, 0)
            with open(out_path, newline="") as handle:
                rows = list(csv.DictReader(handle))
            # Extreme row: flagged as a data-quality problem, not fatal.
            self.assertIn("weight_for_age", rows[0]["data_quality_flags"])
            # The ordinary row behind it is still computed.
            self.assertEqual(rows[1]["weight_for_age_z"], "0.316")

    def test_extra_fields_beyond_header_are_ignored_with_warning(self):
        with tempfile.TemporaryDirectory() as tmp:
            src = self.write_csv(
                tmp, "in.csv",
                "sex,age_months,weight_kg\n"
                "M,9.5,9.7,EXTRA\n")
            out_path = Path(tmp) / "out.csv"
            rc, out, _ = self.run_cli(
                ["convert", str(src), "--out", str(out_path)])
            self.assertEqual(rc, 0)
            self.assertIn("extra field(s)", out)
            with open(out_path, newline="") as handle:
                rows = list(csv.DictReader(handle))
            self.assertEqual(rows[0]["weight_for_age_z"], "0.207")


class TestWhoBundledTablesAgainstPublishedSdColumns(unittest.TestCase):
    """Independent oracle for the WHO tables: WHO's own SD cut-offs.

    Every bundled WHO file carries WHO's published SD columns
    (SD4neg..SD4) next to the LMS values. Feeding a published SDk
    value back through the WHO method (plain LMS within +/-3 SD, the
    restricted linear extension beyond) must return z ~= k. The
    tolerance covers the files' 3-decimal rounding of the SD columns.
    """

    EXPECTED_ROWS = {
        "who_wfa.csv": 3714, "who_lhfa.csv": 3714, "who_bfa.csv": 3714,
        "who_hcfa.csv": 3714, "who_wfl.csv": 1302, "who_wfh.csv": 1102,
        "who2007_wfa.csv": 120, "who2007_hfa.csv": 336,
        "who2007_bfa.csv": 336,
    }

    def _rows(self, filename):
        with open(DATA_DIR / filename, newline="",
                  encoding="utf-8-sig") as handle:
            return [r for r in csv.DictReader(handle)
                    if r["Sex"] in ("1", "2")]

    def test_row_counts(self):
        for filename, expected in self.EXPECTED_ROWS.items():
            self.assertEqual(len(self._rows(filename)), expected,
                             filename)

    def test_sd_columns_agree_with_who_method(self):
        cases = (("SD3neg", -3.0), ("SD2neg", -2.0), ("SD1neg", -1.0),
                 ("SD0", 0.0), ("SD1", 1.0), ("SD2", 2.0), ("SD3", 3.0),
                 ("SD4neg", -4.0), ("SD4", 4.0))
        for filename in self.EXPECTED_ROWS:
            rows = self._rows(filename)
            sample = rows[::37] + [rows[0], rows[-1]]
            for row in sample:
                l_v, m_v, s_v = (float(row["L"]), float(row["M"]),
                                 float(row["S"]))
                for column, expected_z in cases:
                    z = core.lms_zscore_who(float(row[column]),
                                            l_v, m_v, s_v)
                    self.assertAlmostEqual(
                        z, expected_z, delta=0.01,
                        msg=f"{filename} {column} row {row}")
                if "SD5neg" in row:  # WHO 2007 height-for-age only
                    z = core.lms_zscore_who(float(row["SD5neg"]),
                                            l_v, m_v, s_v)
                    self.assertAlmostEqual(z, -5.0, delta=0.01,
                                           msg=filename)


class TestWhoPublishedExamples(unittest.TestCase):
    """WHO-mode checks against values published from the WHO tables.

    The headline check is WHO's own published cut-offs for a named
    table row (the same style as the CDC worked example). The three
    weight-for-age cases are worked examples computed from WHO's
    published *monthly* z-score tables for boys -- month 12:
    L=0.0644, M=9.6479, S=0.10925, so 9.0 kg -> Z=-0.63; month 6:
    L=0.1257, M=7.934, S=0.10958, so 7.6 kg -> Z=-0.39; month 9:
    L=0.0917, M=8.9014, S=0.10881, so 8.6 kg -> Z=-0.32 (examples as
    published in the "Everyday Knowhow Health" series, which works
    the arithmetic from the WHO tables). growthz bundles the *daily*
    expanded tables, so agreement is to the tables' rounding.
    """

    def test_bundled_row_is_the_published_row(self):
        lms = core.who_table("who_weight_for_age").lookup(1, 365)
        self.assertEqual(lms, core.WHO_KNOWN_LMS)

    def test_who_known_case(self):
        _lms, z_sd3, z_sd2neg = core.run_who_known_case()
        self.assertAlmostEqual(z_sd3, 3.0, delta=0.005)
        self.assertAlmostEqual(z_sd2neg, -2.0, delta=0.005)

    def test_check_who_subcommand_passes(self):
        out = io.StringIO()
        with redirect_stdout(out):
            rc = main(["check", "--reference", "who"])
        self.assertEqual(rc, 0)
        self.assertIn("PASS", out.getvalue())

    def test_monthly_table_worked_examples(self):
        # The oracle arithmetic on the published monthly rows first:
        self.assertAlmostEqual(oracle_z(9.0, 0.0644, 9.6479, 0.10925),
                               -0.63, delta=0.01)
        self.assertAlmostEqual(oracle_z(7.6, 0.1257, 7.934, 0.10958),
                               -0.39, delta=0.01)
        self.assertAlmostEqual(oracle_z(8.6, 0.0917, 8.9014, 0.10881),
                               -0.32, delta=0.01)
        # Then the full WHO pipeline (daily tables) against them:
        for age, weight, expected in ((12.0, 9.0, -0.63),
                                      (6.0, 7.6, -0.39),
                                      (9.0, 8.6, -0.32)):
            result = core.compute_row(1, age, weight_kg=weight,
                                      reference="who")
            self.assertAlmostEqual(result["weight_for_age_z"],
                                   expected, delta=0.01)
            self.assertEqual(result["reference"],
                             core.WHO_STANDARDS_LABEL)


class TestWhoRules(unittest.TestCase):
    """The WHO rules that differ from CDC, each pinned to its source."""

    def test_restricted_zscore_beyond_3sd(self):
        # WHO weight-for-age boys, Day 365 row (L=0.0645, M=9.646,
        # S=0.10925): WHO publishes SD4 = 14.700 and SD4neg = 6.111
        # for this row. The restricted method must return exactly
        # +/-4 there; the plain LMS formula returns 3.909 at SD4 --
        # the difference IS the WHO modification.
        lms = core.WHO_KNOWN_LMS
        self.assertAlmostEqual(core.lms_zscore_who(14.700, *lms), 4.0,
                               delta=0.01)
        self.assertAlmostEqual(core.lms_zscore_who(6.111, *lms), -4.0,
                               delta=0.01)
        self.assertGreater(
            abs(core.lms_zscore(14.700, *lms) - 4.0), 0.05)
        # Same through the full pipeline (365 days in months):
        result = core.compute_row(1, 365 / core.DAYS_PER_MONTH,
                                  weight_kg=14.700, reference="who")
        self.assertAlmostEqual(result["weight_for_age_z"], 4.0,
                               delta=0.01)

    def test_length_height_adjustment_under_2(self):
        # Under 731 days the basis is length: a standing measurement
        # of 76.0 cm is converted to a length of 76.7 cm (+0.7).
        converted = core.compute_row(1, 12.0, height_cm=76.0,
                                     reference="who")
        direct = core.compute_row(1, 12.0, length_cm=76.7,
                                  reference="who")
        self.assertAlmostEqual(converted["length_for_age_z"],
                               direct["length_for_age_z"], places=9)
        self.assertTrue(any("+0.7 cm" in n
                            for n in converted["notes"]))

    def test_length_height_adjustment_over_2(self):
        # From 731 days the basis is height: a recumbent measurement
        # of 100.0 cm is converted to a height of 99.3 cm (-0.7).
        converted = core.compute_row(1, 30.0, length_cm=100.0,
                                     reference="who")
        direct = core.compute_row(1, 30.0, height_cm=99.3,
                                  reference="who")
        self.assertAlmostEqual(converted["stature_for_age_z"],
                               direct["stature_for_age_z"], places=9)
        self.assertTrue(any("-0.7 cm" in n
                            for n in converted["notes"]))

    def test_bmi_derived_from_converted_measurement(self):
        # Girl, 30 months, 14.0 kg, recumbent length 100.0 cm: WHO
        # derives BMI from the converted height 99.3 cm, so
        # BMI = 14 / 0.993^2 = 14.198..., and a BMI-for-age z exists
        # even though no standing height was supplied.
        result = core.compute_row(2, 30.0, weight_kg=14.0,
                                  length_cm=100.0, reference="who")
        self.assertAlmostEqual(result["bmi_kg_m2"], 14.20, places=2)
        self.assertIn("bmi_for_age_z", result)

    def test_2007_routing_and_gaps(self):
        # Boy, 120 months, height exactly at the WHO 2007 median for
        # month 120 (M=137.7795 in the published table): z = 0.
        result = core.compute_row(1, 120.0, height_cm=137.7795,
                                  head_circ_cm=55.0, reference="who")
        self.assertEqual(result["reference"], core.WHO_2007_LABEL)
        self.assertAlmostEqual(result["stature_for_age_z"], 0.0,
                               places=9)
        # No head-circumference table exists in the 2007 reference.
        self.assertNotIn("head_circ_for_age_z", result)
        self.assertTrue(any("head_circ_for_age" in n
                            for n in result["notes"]))
        # Weight-for-age in the 2007 reference stops at 120 months.
        older = core.compute_row(1, 130.0, weight_kg=35.0,
                                 reference="who")
        self.assertNotIn("weight_for_age_z", older)
        self.assertTrue(any("weight_for_age" in n
                            for n in older["notes"]))

    def test_invalid_reference_rejected(self):
        with self.assertRaises(core.GrowthzError):
            core.compute_row(1, 9.5, weight_kg=9.7, reference="XX")


class TestWhoRoutingBoundary(unittest.TestCase):
    """Pin the WHO standards / WHO 2007 routing switch at both edges.

    A future change to the switch condition (age_days <= 1856, then
    age_months >= 61) or to either edge (1856 days, 61 months) must
    make one of these cases fail. Height-for-age is measured at the
    same 115.0 cm on purpose: weight-for-age rows nearly coincide at
    the join here (a boy of 18.5 kg scores 0.001 on the standards day
    1856 row and -0.002 on the 2007 month 61 row), while the
    height-for-age answers differ visibly (0.964 against 1.031).
    """

    def test_last_standards_day_1856_is_pinned(self):
        # 1856 / 30.4375 = 60.9774... months, which converts back to
        # exactly 1856.0 days -- the last day on the standards grid,
        # routed to the standards because age_days <= 1856.
        # who_lhfa.csv, sex 1, Day 1856: L=1, M=110.4969, S=0.04226.
        # X=115.0 cm.
        # 115 / 110.4969 = 1.040753...; (X/M)^1 - 1 = 0.040753...;
        # L*S = 1 * 0.04226 = 0.04226;
        # Z = 0.040753 / 0.04226 = 0.964344 -> 0.964;
        # Phi(0.964344) -> 83.3rd percentile.
        age_months = 1856 / core.DAYS_PER_MONTH
        result = core.compute_row(1, age_months, height_cm=115.0,
                                  reference="who")
        self.assertEqual(result["reference"], core.WHO_STANDARDS_LABEL)
        self.assertAlmostEqual(result["stature_for_age_z"], 0.964,
                               places=3)
        self.assertAlmostEqual(result["stature_for_age_percentile"],
                               83.3, places=1)

    def test_first_2007_month_61_is_pinned(self):
        # 61 months = 1856.6875 days, just past the standards grid:
        # routed to the 2007 reference because age_months >= 61.
        # who2007_hfa.csv, sex 1, Month 61: L=1, M=110.2647, S=0.04164.
        # X=115.0 cm.
        # 115 / 110.2647 = 1.042944...; (X/M)^1 - 1 = 0.042944...;
        # L*S = 1 * 0.04164 = 0.04164;
        # Z = 0.042944 / 0.04164 = 1.031336 -> 1.031;
        # Phi(1.031336) -> 84.9th percentile.
        result = core.compute_row(1, 61.0, height_cm=115.0,
                                  reference="who")
        self.assertEqual(result["reference"], core.WHO_2007_LABEL)
        self.assertAlmostEqual(result["stature_for_age_z"], 1.031,
                               places=3)
        self.assertAlmostEqual(result["stature_for_age_percentile"],
                               84.9, places=1)


class TestWhoCli(unittest.TestCase):
    def run_cli(self, argv):
        out, err = io.StringIO(), io.StringIO()
        with redirect_stdout(out), redirect_stderr(err):
            rc = main(argv)
        return rc, out.getvalue(), err.getvalue()

    def write_csv(self, directory, name, text):
        path = Path(directory) / name
        path.write_text(text, encoding="utf-8")
        return path

    def test_convert_who_end_to_end(self):
        with tempfile.TemporaryDirectory() as tmp:
            src = self.write_csv(
                tmp, "in.csv",
                "id,sex,age_months,weight_kg,height_cm\n"
                "w1,M,12,9.0,\n"
                "w2,M,120,,137.7795\n")
            out_path = Path(tmp) / "out.csv"
            rc, out, _ = self.run_cli(
                ["convert", str(src), "--out", str(out_path),
                 "--reference", "who"])
            self.assertEqual(rc, 0)
            self.assertIn("WHO Child Growth Standards", out)
            with open(out_path, newline="") as handle:
                rows = list(csv.DictReader(handle))
            self.assertEqual(rows[0]["reference"],
                             "WHO Child Growth Standards (0-5 years)")
            self.assertEqual(rows[0]["weight_for_age_z"], "-0.635")
            self.assertEqual(rows[1]["reference"],
                             "WHO 2007 reference (5-19 years)")
            self.assertEqual(rows[1]["stature_for_age_z"], "0.000")

    def test_cdc_default_output_unchanged(self):
        # The same input under the default reference: CDC values, and
        # no reference column -- CDC output is byte-for-byte the
        # v0.1.0 shape.
        with tempfile.TemporaryDirectory() as tmp:
            src = self.write_csv(
                tmp, "in.csv",
                "id,sex,age_months,weight_kg\n"
                "a1,M,9.5,9.7\n")
            out_path = Path(tmp) / "out.csv"
            rc, _out, _ = self.run_cli(
                ["convert", str(src), "--out", str(out_path)])
            self.assertEqual(rc, 0)
            with open(out_path, newline="") as handle:
                reader = csv.DictReader(handle)
                self.assertNotIn("reference", reader.fieldnames)
                rows = list(reader)
            self.assertEqual(rows[0]["weight_for_age_z"], "0.207")


class TestDateColumns(unittest.TestCase):
    """Optional birth_date / visit_date columns.

    Hand-checked age: birth 2024-01-01, visit 2024-07-01. 2024 is a
    leap year, so Jan 31 + Feb 29 + Mar 31 + Apr 30 + May 31 + Jun 30
    = 182 whole days. 182 / 30.4375 = 5.979466... months (30.4375 is
    the average month length, 365.25/12: 30.4375 * 6 = 182.625, so
    182 days is just under 6 months).
    """

    def run_cli(self, argv):
        out, err = io.StringIO(), io.StringIO()
        with redirect_stdout(out), redirect_stderr(err):
            rc = main(argv)
        return rc, out.getvalue(), err.getvalue()

    def write_csv(self, directory, name, text):
        path = Path(directory) / name
        path.write_text(text, encoding="utf-8")
        return path

    def convert(self, text, extra_argv=()):
        with tempfile.TemporaryDirectory() as tmp:
            src = self.write_csv(tmp, "in.csv", text)
            out_path = Path(tmp) / "out.csv"
            rc, out, err = self.run_cli(
                ["convert", str(src), "--out", str(out_path)] + list(extra_argv))
            rows = []
            if out_path.exists():
                with open(out_path, newline="") as handle:
                    rows = list(csv.DictReader(handle))
            return rc, out, err, rows

    def test_age_from_dates_hand_checked(self):
        birth = core.parse_iso_date("2024-01-01", "birth_date")
        visit = core.parse_iso_date("2024-07-01", "visit_date")
        self.assertEqual(birth.isoformat(), "2024-01-01")
        self.assertEqual((visit - birth).days, 182)
        self.assertAlmostEqual(core.age_months_from_dates(birth, visit),
                               5.979466, places=6)
        self.assertIsNone(core.parse_iso_date("", "birth_date"))

    def test_dated_row_matches_equivalent_age_months(self):
        rc, out, err, rows = self.convert(
            "id,sex,age_months,birth_date,visit_date,weight_kg,length_cm,head_circ_cm\n"
            "dated,M,,2024-01-01,2024-07-01,7.5,66.0,42.0\n"
            "direct,M,5.979466119096509,,,7.5,66.0,42.0\n")
        self.assertEqual(rc, 0, err)
        self.assertIn("computed z-scores for 2 rows", out)
        self.assertEqual(len(rows), 2)
        self.assertEqual(rows[0]["birth_date"], "2024-01-01")
        self.assertEqual(rows[0]["notes"], "")
        self.assertNotEqual(rows[0]["weight_for_age_z"], "")
        for key in rows[0]:
            if key.endswith("_z") or key.endswith("_percentile"):
                self.assertEqual(rows[0][key], rows[1][key], key)

    def test_dates_can_replace_age_months_column(self):
        rc, out, err, rows = self.convert(
            "id,sex,birth_date,visit_date,weight_kg\n"
            "dated,M,2024-01-01,2024-07-01,7.5\n")
        self.assertEqual(rc, 0, err)
        self.assertEqual(rows[0]["notes"], "")
        self.assertNotEqual(rows[0]["weight_for_age_z"], "")

    def test_agreeing_age_and_dates_use_given_age(self):
        rc, out, err, rows = self.convert(
            "id,sex,age_months,birth_date,visit_date,weight_kg\n"
            "both,F,6.0,2024-01-01,2024-07-01,7.5\n"
            "ageonly,F,6.0,,,7.5\n")
        self.assertEqual(rc, 0, err)
        self.assertEqual(rows[0]["notes"], "")
        self.assertEqual(rows[0]["weight_for_age_z"],
                         rows[1]["weight_for_age_z"])

    def test_disagreeing_age_and_dates_is_row_error(self):
        rc, out, err, rows = self.convert(
            "id,sex,age_months,birth_date,visit_date,weight_kg\n"
            "ok,M,9.5,,,9.7\n"
            "bad,M,7.0,2024-01-01,2024-07-01,7.5\n")
        self.assertEqual(rc, 0, err)
        self.assertIn("computed z-scores for 1 rows", out)
        self.assertEqual(rows[0]["weight_for_age_z"], "0.207")
        self.assertIn("disagrees with birth_date/visit_date",
                      rows[1]["notes"])
        self.assertEqual(rows[1]["weight_for_age_z"], "")

    def test_only_one_date_is_row_error(self):
        rc, out, err, rows = self.convert(
            "id,sex,age_months,birth_date,visit_date,weight_kg\n"
            "ok,M,9.5,,,9.7\n"
            "birthonly,M,6.0,2024-01-01,,7.5\n"
            "visitone,M,6.0,,2024-07-01,7.5\n")
        self.assertEqual(rc, 0, err)
        self.assertIn("computed z-scores for 1 rows", out)
        self.assertIn("only one of birth_date and visit_date",
                      rows[1]["notes"])
        self.assertIn("visit_date is empty", rows[1]["notes"])
        self.assertIn("birth_date is empty", rows[2]["notes"])
        self.assertEqual(rows[1]["weight_for_age_z"], "")
        self.assertEqual(rows[2]["weight_for_age_z"], "")

    def test_invalid_dates_are_row_errors(self):
        rc, out, err, rows = self.convert(
            "id,sex,age_months,birth_date,visit_date,weight_kg\n"
            "badformat,M,,01/07/2024,2024-07-01,7.5\n"
            "badday,M,,2024-02-30,2024-07-01,7.5\n"
            "reversed,M,,2024-07-01,2024-01-01,7.5\n"
            "ok,M,9.5,,,9.7\n")
        self.assertEqual(rc, 0, err)
        self.assertNotIn("Traceback", err)
        self.assertIn("valid ISO date", rows[0]["notes"])
        self.assertIn("valid calendar date", rows[1]["notes"])
        self.assertIn("visit_date is before birth_date", rows[2]["notes"])
        self.assertEqual(rows[0]["weight_for_age_z"], "")
        self.assertEqual(rows[1]["weight_for_age_z"], "")
        self.assertEqual(rows[2]["weight_for_age_z"], "")
        self.assertEqual(rows[3]["weight_for_age_z"], "0.207")

    def test_missing_date_partner_without_age_column_is_structural_error(self):
        rc, out, err, rows = self.convert(
            "sex,birth_date,weight_kg\nM,2024-01-01,7.5\n")
        self.assertEqual(rc, 2)
        self.assertIn("age_months", err)
        self.assertIn("visit_date", err)
        self.assertNotIn("Traceback", err)
        self.assertEqual(rows, [])

    def test_dated_row_under_who_reference_matches_age_months(self):
        # 2024-01-01 to 2025-01-15: 366 (leap year) + 14 = 380 days;
        # 380 / 30.4375 = 12.484599... months.
        rc, out, err, rows = self.convert(
            "id,sex,age_months,birth_date,visit_date,weight_kg,length_cm\n"
            "dated,F,,2024-01-01,2025-01-15,11.0,79.0\n"
            "direct,F,12.484599589322382,,,11.0,79.0\n",
            ["--reference", "who"])
        self.assertEqual(rc, 0, err)
        self.assertEqual(rows[0]["notes"], "")
        self.assertNotEqual(rows[0]["weight_for_age_z"], "")
        self.assertEqual(rows[0]["reference"], rows[1]["reference"])
        for key in rows[0]:
            if key.endswith("_z") or key.endswith("_percentile"):
                self.assertEqual(rows[0][key], rows[1][key], key)


if __name__ == "__main__":
    unittest.main()
