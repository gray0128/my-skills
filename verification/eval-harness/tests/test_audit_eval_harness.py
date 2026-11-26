import importlib.util
from pathlib import Path
import tempfile
import unittest

SCRIPT_PATH = Path(__file__).resolve().parents[1] / "scripts" / "audit-eval-harness.py"
spec = importlib.util.spec_from_file_location("audit_eval_harness", SCRIPT_PATH)
assert spec and spec.loader
mod = importlib.util.module_from_spec(spec)
spec.loader.exec_module(mod)


def write(root: Path, rel: str, content: str) -> None:
    target = root / rel
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(content, encoding="utf-8")


class AuditEvalHarnessTests(unittest.TestCase):
    def test_refuses_missing_or_empty_directory(self) -> None:
        code, report = mod.audit_repository(Path("/tmp/non-existent-eval-repo-99999"))
        self.assertEqual(code, 2)
        self.assertEqual(report["error"], "INVALID_REPO_PATH")

        with tempfile.TemporaryDirectory() as tmp:
            code2, report2 = mod.audit_repository(Path(tmp))
            self.assertEqual(code2, 2)
            self.assertEqual(report2["error"], "EMPTY_OR_UNREADABLE_REPO")

    def test_clean_deterministic_repo_with_archived_stat_eval_passes(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            write(root, "crates/core/src/lib.rs", "pub fn sync_ops() -> bool { true }\n")
            write(root, "cloud-cf/wrangler.toml", 'name = "sync-relay"\n')
            write(root, "cloud-cf/test/scenarios.test.ts", "// workerd shared conformance test\n")
            write(root, "evals/seeds/regression_seeds.txt", "42\n")
            write(root, "evals/archive/scorecard.json", '{"mcnemar": true, "rogan_gladen": true}\n')
            write(
                root,
                ".github/workflows/ci.yml",
                "steps:\n  - run: |\n      if echo \"$PR_TITLE\" | grep -q '^\\[eval-only\\]'; then true; fi\n      git checkout main -- evals/\n",
            )

            code, report = mod.audit_repository(root)
            self.assertEqual(code, 0)
            self.assertEqual(report["counts"]["FAIL"], 0)
            by_code = {c["code"]: c["status"] for c in report["checks"]}
            self.assertEqual(by_code["CHECK-01:IMMUTABLE_VERIFIER"], "PASS")
            self.assertEqual(by_code["CHECK-04:PREMATURE_STAT_CEREMONY"], "PASS")
            self.assertEqual(by_code["CHECK-05:MUTATION_OR_PLANTED_GATE"], "PASS")

    def test_catches_missing_immutable_verifier_guard(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            write(root, "src/main.go", "package main\nfunc main() {}\n")
            write(root, "evals/invariants_test.go", "package evals\n")
            write(root, ".github/workflows/ci.yml", "steps:\n  - run: go test ./...\n")

            code, report = mod.audit_repository(root)
            self.assertEqual(code, 1)
            by_code = {c["code"]: c["status"] for c in report["checks"]}
            self.assertEqual(by_code["CHECK-01:IMMUTABLE_VERIFIER"], "FAIL")

    def test_catches_fake_pass_power_k_and_twin_bloat(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            write(root, "services/gw/index.ts", "fetch('https://api.example/v1/chat/completions');\n")
            write(root, "evals/run.mjs", "const mode = options.mode ?? 'inproc';\nconst x = 'passPowerK';\n")
            write(
                root,
                "evals/runners/inproc-runner.mjs",
                "const u = { estimatedCostUsd: 0.0024 };\n" + "// twin line\n" * 850,
            )
            write(root, "evals/planted-error-traces.json", "[]\n")
            write(root, ".github/workflows/ci.yml", "run: git checkout origin/main -- evals/\n")

            code, report = mod.audit_repository(root)
            self.assertEqual(code, 1)
            by_code = {c["code"]: c["status"] for c in report["checks"]}
            self.assertEqual(by_code["CHECK-02:FAKE_PASS_POWER_K"], "FAIL")
            self.assertEqual(by_code["CHECK-03:TWIN_DRIFT_RISK"], "FAIL")

    def test_catches_contract_driver_repeat_and_swallowed_exception(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            write(root, "cmd/cli/main.go", "package main\n")
            write(root, "skills/cli/SKILL.md", "---\nname: cli\ndescription: d\n---\n")
            write(root, "Makefile", "eval-agent:\n\tpython3 evals/harness.py --driver contract --repeat 3\n")
            write(
                root,
                "evals/harness.py",
                "def smoke():\n    try:\n        run()\n    except Exception as exc:\n        print(exc)\n        return 0\n",
            )
            write(root, ".github/workflows/ci.yml", "run: git checkout main -- evals/\n")

            code, report = mod.audit_repository(root)
            self.assertEqual(code, 1)
            by_code = {c["code"]: c["status"] for c in report["checks"]}
            self.assertEqual(by_code["CHECK-02:FAKE_PASS_POWER_K"], "FAIL")
            self.assertEqual(by_code["CHECK-06:SWALLOWED_ERROR_EXIT_ZERO"], "FAIL")

    def test_catches_premature_stat_ceremony_and_uncalibrated_judge(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            write(root, "src/store.rs", "pub fn put() {}\n")
            write(root, "evals/stats.py", "def rogan_gladen(): pass\ndef mcnemar(): pass\n")
            write(root, "evals/llm_judge.py", "def grade(chat_text): return True\n")
            write(root, "evals/gold.json", '[{"humanPass": true}]\n')
            write(root, ".github/workflows/ci.yml", "run: git checkout main -- evals/\n")

            code, report = mod.audit_repository(root)
            self.assertEqual(code, 1)
            by_code = {c["code"]: c["status"] for c in report["checks"]}
            self.assertEqual(by_code["CHECK-04:PREMATURE_STAT_CEREMONY"], "FAIL")
            self.assertEqual(by_code["CHECK-08:JUDGE_CALIBRATION_AND_TRACE"], "FAIL")


if __name__ == "__main__":
    unittest.main()
