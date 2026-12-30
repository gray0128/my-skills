import gzip
import json
import pathlib
import subprocess
import sys
import tempfile
import unittest

SCRIPT_PATH = pathlib.Path(__file__).resolve().parent.parent / "scripts" / "mpe_ledger.py"


def run_cli(*args: str) -> subprocess.CompletedProcess:
    return subprocess.run(
        [sys.executable, str(SCRIPT_PATH), *args],
        capture_output=True,
        text=True,
        check=False,
    )


class TestMpeLedgerGovernance(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp = tempfile.TemporaryDirectory()
        self.audit_dir = pathlib.Path(self.tmp.name) / "audit"
        res = run_cli("init", "--dir", str(self.audit_dir))
        self.assertEqual(res.returncode, 0, res.stderr)

    def tearDown(self) -> None:
        self.tmp.cleanup()

    def test_happy_path_bakeoff_graft_climb_and_converge(self) -> None:
        # Stage 0: Dual baseline
        r0 = run_cli(
            "record", "--dir", str(self.audit_dir),
            "--round", "0", "--stage", "baseline", "--path", "path0_obf", "--iter-id", "base",
            "--hypothesis", "Obfuscated main-thread baseline",
            "--limiter", "Base64 tax + JSON.parse", "--runs", "5",
            "--after", "3032.9ms [3010..3060] dig=a0b1",
            "--dim-scores", "S1=0,S2=0,S3=0,S4=85,S5=20,S6=85",
            "--hard-gates", "H1=PASS,H2=PASS,H3=PASS,H4=FAIL",
            "--verdict", "BASELINE", "--commit", "ab0663a",
        )
        self.assertEqual(r0.returncode, 0, r0.stderr)

        # Stage 1: Path A pruned, Path C grafted, Path B promoted with H1 blockers
        ra = run_cli(
            "record", "--dir", str(self.audit_dir),
            "--round", "1", "--stage", "stage1", "--path", "pathA_js", "--iter-id", "r1-js",
            "--hypothesis", "JS Worker + byte scanner",
            "--limiter", "2.14x obfuscator tax", "--runs", "5",
            "--before", "3032.9ms", "--after", "1491.3ms [1470..1510] dig=a0b1", "--delta-pct", "-50.8",
            "--dim-scores", "S1=45,S2=95,S3=30,S4=100,S5=25,S6=85",
            "--hard-gates", "H1=PASS,H2=PASS,H3=PASS,H4=PASS",
            "--verdict", "PRUNE", "--commit", "8fb4f92",
            "--note", "cli-worker:Grade-A",
        )
        self.assertEqual(ra.returncode, 0, ra.stderr)

        rc = run_cli(
            "record", "--dir", str(self.audit_dir),
            "--round", "1", "--stage", "stage1", "--path", "pathC_overlap", "--iter-id", "r1-pipe",
            "--hypothesis", "1-ahead fetch+compute overlap",
            "--limiter", "RTT wait", "--runs", "5",
            "--before", "2242ms", "--after", "863.9ms [850..880] dig=a0b1", "--delta-pct", "-61.5",
            "--dim-scores", "S1=85,S2=95,S3=60,S4=100,S5=25,S6=70",
            "--hard-gates", "H1=PASS,H2=PASS,H3=PASS,H4=NA",
            "--verdict", "GRAFT", "--commit", "8fb4f92",
        )
        self.assertEqual(rc.returncode, 0, rc.stderr)

        rb1 = run_cli(
            "record", "--dir", str(self.audit_dir),
            "--round", "1", "--stage", "stage1", "--path", "pathB_wasm", "--iter-id", "r1-wasm",
            "--hypothesis", "Pure Rust WASM + Worker",
            "--limiter", "ring copy+sort", "--runs", "5",
            "--before", "3032.9ms", "--after", "465.5ms [460..471] dig=a0b1", "--delta-pct", "-84.7",
            "--dim-scores", "S1=85,S2=100,S3=95,S4=85,S5=100,S6=60",
            "--hard-gates", "H1=FAIL,H2=PASS,H3=PASS,H4=PASS",
            "--verdict", "PROMOTE_WITH_BLOCKERS", "--commit", "75fbe61",
        )
        self.assertEqual(rb1.returncode, 0, rb1.stderr)

        # Stage 2 commit 1: Fix H1 blockers (0 score delta allowed because H1 recovered FAIL -> PASS)
        rb2_fix = run_cli(
            "record", "--dir", str(self.audit_dir),
            "--round", "2", "--stage", "stage2", "--path", "pathB_wasm", "--iter-id", "r2-fix-h1",
            "--hypothesis", "Fix 50K boundary end drop",
            "--limiter", "H1 parity", "--runs", "5",
            "--before", "H1:FAIL", "--after", "465.2ms [461..470] dig=a0b1", "--delta-pct", "0.0",
            "--dim-scores", "S1=85,S2=100,S3=95,S4=85,S5=100,S6=60",
            "--hard-gates", "H1=PASS,H2=PASS,H3=PASS,H4=PASS",
            "--verdict", "KEEP", "--commit", "3379146",
        )
        self.assertEqual(rb2_fix.returncode, 0, rb2_fix.stderr)

        # Not converged yet because 0 optimization climb rounds completed
        st_mid = json.loads(run_cli("check-stop", "--dir", str(self.audit_dir), "--path", "pathB_wasm", "--json").stdout)
        self.assertEqual(st_mid["decision"], "CONTINUE")

        # Stage 2 commit 2: Sorted sliding ring (-39.8% latency, score 88.5 -> 90.0)
        rb2_opt1 = run_cli(
            "record", "--dir", str(self.audit_dir),
            "--round", "2", "--stage", "stage2", "--path", "pathB_wasm", "--iter-id", "r2-opt1",
            "--hypothesis", "Sorted sliding ring + select_nth",
            "--limiter", "Hampel sort", "--runs", "5",
            "--before", "465.2ms", "--after", "278.0ms [277..279] dig=a0b1", "--delta-pct", "-39.8",
            "--dim-scores", "S1=90,S2=100,S3=95,S4=85,S5=100,S6=60",
            "--hard-gates", "H1=PASS,H2=PASS,H3=PASS,H4=PASS",
            "--verdict", "KEEP", "--commit", "32ce177",
        )
        self.assertEqual(rb2_opt1.returncode, 0, rb2_opt1.stderr)

        # Stage 2 commit 3: Graft 1-ahead overlap (-10.2% multi-chunk RTT, score plateaus at 90.0)
        rb2_opt2 = run_cli(
            "record", "--dir", str(self.audit_dir),
            "--round", "2", "--stage", "stage2", "--path", "pathB_wasm", "--iter-id", "r2-opt2",
            "--hypothesis", "Graft Path C 1-ahead overlap",
            "--limiter", "Multi-chunk RTT", "--runs", "5",
            "--before", "3556ms", "--after", "3192ms [3180..3205] dig=a0b1", "--delta-pct", "-10.2",
            "--dim-scores", "S1=90,S2=100,S3=95,S4=85,S5=100,S6=60",
            "--hard-gates", "H1=PASS,H2=PASS,H3=PASS,H4=PASS",
            "--verdict", "KEEP", "--commit", "f9bcd3f",
        )
        self.assertEqual(rb2_opt2.returncode, 0, rb2_opt2.stderr)

        st_done = json.loads(run_cli("check-stop", "--dir", str(self.audit_dir), "--path", "pathB_wasm", "--json").stdout)
        self.assertEqual(st_done["decision"], "STOP_CONVERGED")
        self.assertEqual(st_done["rule"], "R1_TARGET_AND_PLATEAU")

    def test_negative_controls_veto_runs_floor_regression_and_noise(self) -> None:
        # 1. Hard-gate veto blocks PROMOTE/KEEP when H1=FAIL
        bad_veto = run_cli(
            "record", "--dir", str(self.audit_dir),
            "--round", "1", "--stage", "stage1", "--path", "p1", "--iter-id", "i1",
            "--hypothesis", "Fast but wrong", "--limiter", "parse", "--runs", "5",
            "--after", "100ms [99..101] dig=1111",
            "--dim-scores", "S1=100,S2=100,S3=100,S4=100,S5=100,S6=100",
            "--hard-gates", "H1=FAIL,H2=PASS,H3=PASS,H4=PASS",
            "--verdict", "PROMOTE",
        )
        self.assertNotEqual(bad_veto.returncode, 0)
        self.assertIn("MPE_HARD_GATE_VETO", bad_veto.stderr)

        # 2. Low run count (< 5) or missing digest rejected
        bad_runs = run_cli(
            "record", "--dir", str(self.audit_dir),
            "--round", "1", "--stage", "stage1", "--path", "p1", "--iter-id", "i1",
            "--hypothesis", "Single lucky run", "--limiter", "parse", "--runs", "1",
            "--after", "100ms [100..100] dig=1111",
            "--dim-scores", "S1=85,S2=85,S3=85,S4=85,S5=85,S6=85",
            "--hard-gates", "H1=PASS,H2=PASS,H3=PASS,H4=PASS",
            "--verdict", "PROMOTE",
        )
        self.assertNotEqual(bad_runs.returncode, 0)
        self.assertIn("MPE_UNTUNED_OR_LOW_RUNS", bad_runs.stderr)

        bad_proof = run_cli(
            "record", "--dir", str(self.audit_dir),
            "--round", "1", "--stage", "stage1", "--path", "p1", "--iter-id", "i1",
            "--hypothesis", "No DCE hash", "--limiter", "parse", "--runs", "5",
            "--after", "100ms",
            "--dim-scores", "S1=85,S2=85,S3=85,S4=85,S5=85,S6=85",
            "--hard-gates", "H1=PASS,H2=PASS,H3=PASS,H4=PASS",
            "--verdict", "PROMOTE",
        )
        self.assertNotEqual(bad_proof.returncode, 0)
        self.assertIn("MPE_MISSING_MEASUREMENT_PROOF", bad_proof.stderr)

        # Seed valid PROMOTE on p1
        ok_seed = run_cli(
            "record", "--dir", str(self.audit_dir),
            "--round", "1", "--stage", "stage1", "--path", "p1", "--iter-id", "i1",
            "--hypothesis", "Valid seed", "--limiter", "parse", "--runs", "5",
            "--after", "500ms [495..505] dig=abcd",
            "--dim-scores", "S1=80,S2=90,S3=80,S4=85,S5=85,S6=70",
            "--hard-gates", "H1=PASS,H2=PASS,H3=PASS,H4=PASS",
            "--verdict", "PROMOTE",
        )
        self.assertEqual(ok_seed.returncode, 0, ok_seed.stderr)

        # 3. Dimension floor breach (< 60) rejected on KEEP
        bad_floor = run_cli(
            "record", "--dir", str(self.audit_dir),
            "--round", "2", "--stage", "stage2", "--path", "p1", "--iter-id", "i2",
            "--hypothesis", "Blow up memory for speed", "--limiter", "alloc", "--runs", "5",
            "--after", "300ms [295..305] dig=abcd", "--delta-pct", "-40.0",
            "--dim-scores", "S1=95,S2=90,S3=45,S4=85,S5=85,S6=70",
            "--hard-gates", "H1=PASS,H2=PASS,H3=PASS,H4=PASS",
            "--verdict", "KEEP",
        )
        self.assertNotEqual(bad_floor.returncode, 0)
        self.assertIn("MPE_DIM_FLOOR_BREACH", bad_floor.stderr)

        # 4. Single-dimension regression (> 2 pts drop) rejected on KEEP
        bad_drop = run_cli(
            "record", "--dir", str(self.audit_dir),
            "--round", "2", "--stage", "stage2", "--path", "p1", "--iter-id", "i2",
            "--hypothesis", "Bundle bloat hurt S4 by 10 pts", "--limiter", "loop", "--runs", "5",
            "--after", "400ms [395..405] dig=abcd", "--delta-pct", "-20.0",
            "--dim-scores", "S1=90,S2=90,S3=80,S4=75,S5=85,S6=70",
            "--hard-gates", "H1=PASS,H2=PASS,H3=PASS,H4=PASS",
            "--verdict", "KEEP",
        )
        self.assertNotEqual(bad_drop.returncode, 0)
        self.assertIn("MPE_DIM_REGRESSION", bad_drop.stderr)

        # 5. Noise-floor gain (+0.1% SIMD without intrinsics) rejected on KEEP
        bad_noise = run_cli(
            "record", "--dir", str(self.audit_dir),
            "--round", "2", "--stage", "stage2", "--path", "p1", "--iter-id", "i2",
            "--hypothesis", "Enable +simd128 without intrinsics", "--limiter", "scalar", "--runs", "5",
            "--after", "499.5ms [494..506] dig=abcd", "--delta-pct", "-0.1",
            "--dim-scores", "S1=80,S2=90,S3=80,S4=85,S5=85,S6=70",
            "--hard-gates", "H1=PASS,H2=PASS,H3=PASS,H4=PASS",
            "--verdict", "KEEP",
        )
        self.assertNotEqual(bad_noise.returncode, 0)
        self.assertIn("MPE_BELOW_NOISE_GAIN", bad_noise.stderr)

    def test_circuit_breakers_budget_and_wall(self) -> None:
        # Two consecutive REVERTs + two cli-worker:Grade-C notes trip both circuit breakers
        for idx in (1, 2):
            r = run_cli(
                "record", "--dir", str(self.audit_dir),
                "--round", str(idx), "--stage", "stage2", "--path", "p_fail", "--iter-id", f"rev-{idx}",
                "--hypothesis", "Broken attempt", "--limiter", "io", "--runs", "1",
                "--after", "timeout", "--hard-gates", "H1=FAIL,H2=PASS,H3=PASS,H4=PASS",
                "--verdict", "REVERT", "--note", "cli-worker:Grade-C",
            )
            self.assertEqual(r.returncode, 0, r.stderr)

        st = json.loads(run_cli("check-stop", "--dir", str(self.audit_dir), "--path", "p_fail", "--json").stdout)
        self.assertEqual(st["decision"], "STOP_CIRCUIT_BREAKER")
        self.assertTrue(st["cli_worker_circuit_open"])

        # Third delegated CLI worker call is blocked outright
        blocked_cli = run_cli(
            "record", "--dir", str(self.audit_dir),
            "--round", "3", "--stage", "stage2", "--path", "p_other", "--iter-id", "rev-3",
            "--hypothesis", "Try CLI worker again", "--limiter", "io", "--runs", "1",
            "--after", "n/a", "--hard-gates", "H1=FAIL,H2=PASS,H3=PASS,H4=PASS",
            "--verdict", "PRUNE", "--note", "cli-worker:Grade-B",
        )
        self.assertNotEqual(blocked_cli.returncode, 0)
        self.assertIn("MPE_CLI_WORKER_CIRCUIT_OPEN", blocked_cli.stderr)

        # Structural wall stops immediately
        rw = run_cli(
            "record", "--dir", str(self.audit_dir),
            "--round", "1", "--stage", "stage1", "--path", "p_wall", "--iter-id", "w1",
            "--hypothesis", "Network RTT accounts for 94% of E2E", "--limiter", "WAN RTT", "--runs", "1",
            "--after", "7050ms", "--hard-gates", "H1=PASS,H2=PASS,H3=PASS,H4=PASS",
            "--verdict", "WALL", "--note", "Amdahl ceiling < 1.06x",
        )
        self.assertEqual(rw.returncode, 0, rw.stderr)
        st_wall = json.loads(run_cli("check-stop", "--dir", str(self.audit_dir), "--path", "p_wall", "--json").stdout)
        self.assertEqual(st_wall["decision"], "STOP_STRUCTURAL_WALL")


class TestDifferentialOracleAndHygiene(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp = tempfile.TemporaryDirectory()
        self.root = pathlib.Path(self.tmp.name)

    def tearDown(self) -> None:
        self.tmp.cleanup()

    def test_diff_json_ulp_pass_and_planted_schema_int_float_mutants(self) -> None:
        ora = self.root / "oracle.json"
        dut = self.root / "dut.json"
        base = {
            "rawPointCount": 55457,
            "lastTsNs": 1798127953303000001,
            "zeroVal": 0.0,
            "mean": 0.1 + 0.2,  # 0.30000000000000004 (1 ULP away from 0.3)
            "analysis": {"slope": 1.25, "responseUnit": "m/s2"},
        }
        ora.write_text(json.dumps(base), encoding="utf-8")
        # DUT has JS integer 0 for 0.0 and 0.3 (1 ULP diff from 0.1 + 0.2) -> MUST PASS
        dut_good = dict(base, zeroVal=0, mean=0.3)
        dut.write_text(json.dumps(dut_good), encoding="utf-8")
        ok = run_cli("diff-json", "--dut", str(dut), "--oracle", str(ora), "--abs-tol", "0", "--rel-tol", "0", "--max-ulp", "2")
        self.assertEqual(ok.returncode, 0, ok.stdout + ok.stderr)

        # Mutant 1: Missing UI unit schema key (like T2C-11 missing responseUnit) -> MUST FAIL
        dut_missing_key = dict(base, analysis={"slope": 1.25})
        dut.write_text(json.dumps(dut_missing_key), encoding="utf-8")
        m1 = run_cli("diff-json", "--dut", str(dut), "--oracle", str(ora), "--json")
        self.assertNotEqual(m1.returncode, 0)
        self.assertIn("MPE_SCHEMA_KEY_MISMATCH", m1.stdout)

        # Mutant 2: Off-by-one boundary point drop on integer count (55456 vs 55457) -> MUST FAIL
        dut_off_by_one = dict(base, rawPointCount=55456)
        dut.write_text(json.dumps(dut_off_by_one), encoding="utf-8")
        m2 = run_cli("diff-json", "--dut", str(dut), "--oracle", str(ora), "--json")
        self.assertNotEqual(m2.returncode, 0)
        self.assertIn("MPE_EXACT_VALUE_MISMATCH", m2.stdout)

        # Mutant 3: 19-digit nanosecond integer truncated to float64 -> MUST FAIL
        dut_ns_trunc = dict(base, lastTsNs=float(1798127953303000001))
        dut.write_text(json.dumps(dut_ns_trunc), encoding="utf-8")
        m3 = run_cli("diff-json", "--dut", str(dut), "--oracle", str(ora), "--json")
        self.assertNotEqual(m3.returncode, 0)
        self.assertIn("MPE_LARGE_INT_PRECISION_LOSS", m3.stdout)

        # Mutant 4: Wrong ddof / quantile formula causing float drift > 1e-12 -> MUST FAIL
        dut_wrong_math = dict(base, mean=0.300001)
        dut.write_text(json.dumps(dut_wrong_math), encoding="utf-8")
        m4 = run_cli("diff-json", "--dut", str(dut), "--oracle", str(ora), "--json")
        self.assertNotEqual(m4.returncode, 0)
        self.assertIn("MPE_FLOAT_TOLERANCE_EXCEEDED", m4.stdout)

    def test_audit_hygiene_penetrates_gzip_and_detects_retired_symbols(self) -> None:
        evals_dir = self.root / "evals"
        evals_dir.mkdir()
        clean_gz = evals_dir / "cassette-01.json.gz"
        clean_gz.write_bytes(gzip.compress(b'{"device":"DEV-S16-01","timestamps":[1798041305251000000]}'))
        doc_file = evals_dir / "handoff.html"
        doc_file.write_text("<h1>Template Single-Domain Porting</h1>", encoding="utf-8")

        ok = run_cli("audit-hygiene", "--target", str(evals_dir), "--forbid-token", "AlgoDataProcessService")
        self.assertEqual(ok.returncode, 0, ok.stdout)

        # Plant leaked RFC1918 IP inside .gz cassette and retired class in handoff HTML
        dirty_gz = evals_dir / "cassette-dirty.json.gz"
        dirty_gz.write_bytes(gzip.compress(b'{"upstream":"http://10.26.9.16/api/busout"}'))
        doc_file.write_text("<p>Please implement AlgoDataProcessService</p>", encoding="utf-8")

        bad = run_cli("audit-hygiene", "--target", str(evals_dir), "--forbid-token", "AlgoDataProcessService", "--json")
        self.assertNotEqual(bad.returncode, 0)
        out = json.loads(bad.stdout)
        codes = {f["code"] for f in out["findings"]}
        self.assertIn("MPE_SANITIZATION_LEAK", codes)
        self.assertIn("MPE_RETIRED_SYMBOL_RESIDUE", codes)


if __name__ == "__main__":
    unittest.main()
