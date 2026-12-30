#!/usr/bin/env python3
"""Zero-dependency governance CLI for multi-path-engineering.

Subcommands:
  init           Initialize rubric.json and eval-ledger.tsv in an audit directory.
  record         Validate an iteration against hard-gate, measurement, and noise rules, then append to eval-ledger.tsv.
  check-stop     Evaluate the 5 formal stopping & circuit-breaker predicates on eval-ledger.tsv.
  diff-json      Compare DUT vs clean-room Oracle JSON outputs (strict schema/int/ns parity + IEEE-754 ULP/tol).
  audit-hygiene  Deep-scan text, binaries, and .gz/.zip archives for unsanitized IPs/paths and retired symbols.
"""

from __future__ import annotations

import argparse
import csv
import gzip
import io
import json
import math
import os
import pathlib
import re
import struct
import sys
import zipfile
from typing import Any, Dict, List, Optional, Sequence, Tuple

LEDGER_COLUMNS = [
    "round",
    "stage",
    "path",
    "iter_id",
    "hypothesis",
    "limiter_targeted",
    "runs",
    "before_metric",
    "after_metric",
    "delta_pct",
    "dim_scores",
    "total_score",
    "hard_gates",
    "verdict",
    "commit",
    "note",
]

VALID_VERDICTS = {
    "BASELINE",
    "PROMOTE",
    "PROMOTE_WITH_BLOCKERS",
    "GRAFT",
    "PRUNE",
    "KEEP",
    "REVERT",
    "WALL",
}

ACCEPTED_VERDICTS = {"PROMOTE", "PROMOTE_WITH_BLOCKERS", "KEEP"}
MEASURED_VERDICTS = {"BASELINE", "PROMOTE", "PROMOTE_WITH_BLOCKERS", "GRAFT", "KEEP"}
MAX_SAFE_JS_INT = (1 << 53) - 1

DEFAULT_RUBRIC: Dict[str, Any] = {
    "hard_gates": ["H1", "H2", "H3", "H4"],
    "dimensions": {
        "S1": 30.0,
        "S2": 20.0,
        "S3": 15.0,
        "S4": 15.0,
        "S5": 10.0,
        "S6": 10.0,
    },
    "stop_policy": {
        "target_score": 85.0,
        "min_dimension_floor": 60.0,
        "max_single_dim_drop": 2.0,
        "min_runs": 5,
        "require_digest_and_range": True,
        "min_meaningful_score_delta": 2.0,
        "min_meaningful_pct_gain": 5.0,
        "min_climb_rounds_after_promote": 1,
        "diminishing_patience": 2,
        "max_consecutive_reverts": 2,
        "max_rounds_per_path": 4,
        "max_total_records": 10,
        "max_cli_worker_grade_c": 2,
    },
}

RE_RANGE = re.compile(r"(\[[^\]]+\.\.[^\]]+\]|range=)", re.IGNORECASE)
RE_DIGEST = re.compile(r"\b(dig|digest|hash|work)=", re.IGNORECASE)
RE_RFC1918 = re.compile(
    r"(?<![0-9.])("
    r"10\.(?:25[0-5]|2[0-4]\d|1?\d?\d)\.(?:25[0-5]|2[0-4]\d|1?\d?\d)\.(?:25[0-5]|2[0-4]\d|1?\d?\d)"
    r"|192\.168\.(?:25[0-5]|2[0-4]\d|1?\d?\d)\.(?:25[0-5]|2[0-4]\d|1?\d?\d)"
    r"|172\.(?:1[6-9]|2\d|3[0-1])\.(?:25[0-5]|2[0-4]\d|1?\d?\d)\.(?:25[0-5]|2[0-4]\d|1?\d?\d)"
    r")(?![0-9.])"
)
RE_LOCAL_PATH = re.compile(
    r"(/Users/[A-Za-z0-9._-]+/|/home/[A-Za-z0-9._-]+/|[A-Za-z]:\\Users\\[A-Za-z0-9._-]+\\|/tmp/[A-Za-z0-9._-]+)"
)


class MpeError(Exception):
    def __init__(self, code: str, message: str) -> None:
        super().__init__(f"[{code}] {message}")
        self.code = code
        self.message = message


def load_rubric(audit_dir: pathlib.Path) -> Dict[str, Any]:
    rubric_path = audit_dir / "rubric.json"
    if not rubric_path.is_file():
        raise MpeError("MPE_MISSING_RUBRIC", f"Missing rubric.json in {audit_dir}")
    try:
        data = json.loads(rubric_path.read_text(encoding="utf-8"))
    except Exception as exc:
        raise MpeError("MPE_INVALID_RUBRIC", f"Invalid JSON in {rubric_path}: {exc}") from exc

    gates = data.get("hard_gates")
    dims = data.get("dimensions")
    if not isinstance(gates, list) or not gates or not all(isinstance(g, str) for g in gates):
        raise MpeError("MPE_INVALID_RUBRIC", "hard_gates must be a non-empty string list")
    if not isinstance(dims, dict) or not dims:
        raise MpeError("MPE_INVALID_RUBRIC", "dimensions must be a non-empty mapping of ID -> weight")
    weight_sum = sum(float(w) for w in dims.values())
    if abs(weight_sum - 100.0) > 1e-6:
        raise MpeError("MPE_INVALID_RUBRIC", f"dimension weights must sum to 100.0 (got {weight_sum})")
    return data


def load_ledger(audit_dir: pathlib.Path) -> List[Dict[str, str]]:
    ledger_path = audit_dir / "eval-ledger.tsv"
    if not ledger_path.is_file():
        raise MpeError("MPE_MISSING_LEDGER", f"Missing eval-ledger.tsv in {audit_dir}")
    with ledger_path.open("r", encoding="utf-8", newline="") as f:
        reader = csv.DictReader(f, delimiter="\t")
        if reader.fieldnames != LEDGER_COLUMNS:
            raise MpeError(
                "MPE_INVALID_LEDGER_HEADER",
                f"Expected columns {LEDGER_COLUMNS}, got {reader.fieldnames}",
            )
        return list(reader)


def parse_kv_Floats(raw: str, expected_keys: Sequence[str]) -> Dict[str, float]:
    out: Dict[str, float] = {}
    if raw.strip() == "-":
        return out
    for token in raw.split(","):
        token = token.strip()
        if not token:
            continue
        if "=" not in token and ":" not in token:
            raise MpeError("MPE_PARSE_ERROR", f"Invalid dimension score entry '{token}'")
        sep = "=" if "=" in token else ":"
        k, v = token.split(sep, 1)
        k = k.strip()
        try:
            val = float(v.strip())
        except ValueError as exc:
            raise MpeError("MPE_PARSE_ERROR", f"Non-numeric score for '{k}': '{v}'") from exc
        if val < 0.0 or val > 100.0:
            raise MpeError("MPE_PARSE_ERROR", f"Score for '{k}' must be in [0, 100], got {val}")
        out[k] = val
    missing = [k for k in expected_keys if k not in out]
    extra = [k for k in out if k not in expected_keys]
    if missing or extra:
        raise MpeError(
            "MPE_INVALID_DIMENSIONS",
            f"Dimension mismatch: missing={missing}, unexpected={extra}",
        )
    return out


def parse_hard_gates(raw: str, expected_gates: Sequence[str]) -> Dict[str, str]:
    out: Dict[str, str] = {}
    for token in re.split(r"[,\s]+", raw.strip()):
        if not token:
            continue
        sep = "=" if "=" in token else (":" if ":" in token else "")
        if not sep:
            raise MpeError("MPE_PARSE_ERROR", f"Invalid hard gate token '{token}'")
        k, v = token.split(sep, 1)
        k = k.strip()
        v = v.strip().upper()
        if not any(v.startswith(prefix) for prefix in ("PASS", "FAIL", "COND", "NA", "-")):
            raise MpeError("MPE_PARSE_ERROR", f"Invalid gate status '{v}' for '{k}'")
        out[k] = v
    missing = [g for g in expected_gates if g not in out]
    if missing:
        raise MpeError("MPE_MISSING_HARD_GATES", f"Missing required hard gates: {missing}")
    return out


def all_gates_pass(gates: Dict[str, str], required: Sequence[str]) -> bool:
    return all(gates.get(g) == "PASS" for g in required)


def cmd_init(args: argparse.Namespace) -> int:
    audit_dir = pathlib.Path(args.dir)
    audit_dir.mkdir(parents=True, exist_ok=True)
    rubric_path = audit_dir / "rubric.json"
    ledger_path = audit_dir / "eval-ledger.tsv"
    if (rubric_path.exists() or ledger_path.exists()) and not args.force:
        raise MpeError("MPE_ALREADY_EXISTS", f"Files already exist in {audit_dir}; pass --force to overwrite")
    rubric_path.write_text(json.dumps(DEFAULT_RUBRIC, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    with ledger_path.open("w", encoding="utf-8", newline="") as f:
        writer = csv.writer(f, delimiter="\t", lineterminator="\n")
        writer.writerow(LEDGER_COLUMNS)
    print(f"Initialized {rubric_path} and {ledger_path}")
    return 0


def cmd_record(args: argparse.Namespace) -> int:
    audit_dir = pathlib.Path(args.dir)
    rubric = load_rubric(audit_dir)
    rows = load_ledger(audit_dir)
    policy = rubric.get("stop_policy", {})
    dims_spec: Dict[str, float] = rubric["dimensions"]
    req_gates: List[str] = rubric["hard_gates"]

    verdict = args.verdict.upper()
    if verdict not in VALID_VERDICTS:
        raise MpeError("MPE_INVALID_VERDICT", f"Verdict '{verdict}' not in {sorted(VALID_VERDICTS)}")

    stage = args.stage.lower()
    gates = parse_hard_gates(args.hard_gates, req_gates)
    dim_scores = parse_kv_Floats(args.dim_scores, list(dims_spec.keys()))
    total_score = 0.0
    if dim_scores:
        total_score = round(sum(dim_scores[k] * float(dims_spec[k]) / 100.0 for k in dims_spec), 2)

    # Check CLI worker circuit breaker before accepting another delegated Grade-C/task
    max_grade_c = int(policy.get("max_cli_worker_grade_c", 2))
    trailing_c = 0
    for r in reversed(rows):
        note_txt = r.get("note", "")
        if "cli-worker:Grade-C" in note_txt:
            trailing_c += 1
        elif "cli-worker:Grade-" in note_txt:
            break
    if trailing_c >= max_grade_c and "cli-worker:" in (args.note or ""):
        raise MpeError(
            "MPE_CLI_WORKER_CIRCUIT_OPEN",
            f"CLI worker delegation tripped circuit breaker after {trailing_c} consecutive Grade-C results",
        )

    # 1. Hard-Gate Veto Law
    if verdict in ("PROMOTE", "KEEP") and not all_gates_pass(gates, req_gates):
        failing = {g: gates[g] for g in req_gates if gates.get(g) != "PASS"}
        raise MpeError(
            "MPE_HARD_GATE_VETO",
            f"Verdict {verdict} forbidden while hard gates are not all PASS: {failing}",
        )
    if verdict == "PROMOTE_WITH_BLOCKERS" and stage not in ("stage1", "s1"):
        raise MpeError(
            "MPE_HARD_GATE_VETO",
            f"PROMOTE_WITH_BLOCKERS is only permitted in stage1, got stage='{args.stage}'",
        )

    # 2. Measurement Integrity Law
    min_runs = int(policy.get("min_runs", 5))
    require_meta = bool(policy.get("require_digest_and_range", True))
    if verdict in MEASURED_VERDICTS:
        if args.runs < min_runs:
            raise MpeError(
                "MPE_UNTUNED_OR_LOW_RUNS",
                f"Verdict {verdict} requires runs >= {min_runs} alternating runs (got {args.runs})",
            )
        if require_meta and (not RE_RANGE.search(args.after) or not RE_DIGEST.search(args.after)):
            raise MpeError(
                "MPE_MISSING_MEASUREMENT_PROOF",
                "after_metric must report run range ([min..max] or range=) and digest/work proof (dig=/work=)",
            )

    # Find prior accepted row on same path
    prior_accepted: Optional[Dict[str, str]] = None
    for r in reversed(rows):
        if r["path"] == args.path and r["verdict"] in ACCEPTED_VERDICTS:
            prior_accepted = r
            break

    # 3. Dimension Floor, Single-Dimension Regression, and Noise-Floor Guards for KEEP
    if verdict == "KEEP":
        if not dim_scores:
            raise MpeError("MPE_INVALID_DIMENSIONS", "KEEP requires full --dim-scores")
        floor = float(policy.get("min_dimension_floor", 60.0))
        below_floor = {k: v for k, v in dim_scores.items() if v < floor}
        if below_floor:
            raise MpeError(
                "MPE_DIM_FLOOR_BREACH",
                f"KEEP forbidden when dimension(s) fall below floor {floor}: {below_floor}",
            )

        if prior_accepted is not None:
            prior_dims = parse_kv_Floats(prior_accepted["dim_scores"], list(dims_spec.keys()))
            prior_gates = parse_hard_gates(prior_accepted["hard_gates"], req_gates)
            prior_score = float(prior_accepted["total_score"])
            max_drop = float(policy.get("max_single_dim_drop", 2.0))

            if prior_dims:
                regressions = {
                    k: round(dim_scores[k] - prior_dims[k], 2)
                    for k in dims_spec
                    if (prior_dims[k] - dim_scores[k]) > max_drop + 1e-9
                }
                if regressions:
                    raise MpeError(
                        "MPE_DIM_REGRESSION",
                        f"Single-dimension drop exceeds {max_drop} pts: {regressions}",
                    )

            gate_recovered = (not all_gates_pass(prior_gates, req_gates)) and all_gates_pass(gates, req_gates)
            score_delta = total_score - prior_score
            pct_gain = abs(float(args.delta_pct)) if args.delta_pct is not None else 0.0
            min_s_delta = float(policy.get("min_meaningful_score_delta", 2.0))
            min_p_gain = float(policy.get("min_meaningful_pct_gain", 5.0))
            if not gate_recovered and score_delta < min_s_delta - 1e-9 and pct_gain < min_p_gain - 1e-9:
                raise MpeError(
                    "MPE_BELOW_NOISE_GAIN",
                    f"KEEP rejected as within noise (score_delta={score_delta:+.2f} < {min_s_delta}, "
                    f"|delta_pct|={pct_gain:.2f}% < {min_p_gain}%); revert and record REVERT/PRUNE",
                )

    ledger_path = audit_dir / "eval-ledger.tsv"
    pct_str = "-" if args.delta_pct is None else f"{args.delta_pct:+.2f}%"
    score_str = "-" if not dim_scores else f"{total_score:.2f}"
    row = [
        str(args.round),
        args.stage,
        args.path,
        args.iter_id,
        args.hypothesis,
        args.limiter,
        str(args.runs),
        args.before,
        args.after,
        pct_str,
        args.dim_scores,
        score_str,
        args.hard_gates,
        verdict,
        args.commit,
        args.note or "",
    ]
    with ledger_path.open("a", encoding="utf-8", newline="") as f:
        writer = csv.writer(f, delimiter="\t", lineterminator="\n")
        writer.writerow(row)

    print(f"Recorded {args.path}/{args.iter_id} -> verdict={verdict} total_score={score_str}")
    return 0


def _parse_pct(raw: str) -> float:
    s = raw.strip().rstrip("%")
    if not s or s == "-":
        return 0.0
    try:
        return abs(float(s))
    except ValueError:
        return 0.0


def evaluate_stop(
    rubric: Dict[str, Any],
    rows: List[Dict[str, str]],
    target_path: Optional[str],
    no_cheap_hypothesis: bool,
) -> Dict[str, Any]:
    policy = rubric.get("stop_policy", {})
    req_gates: List[str] = rubric["hard_gates"]
    dims_spec: Dict[str, float] = rubric["dimensions"]

    non_baseline = [r for r in rows if r["verdict"] != "BASELINE"]
    if target_path is None:
        # Pick active promoted/kept path with highest latest score
        candidates = [r["path"] for r in reversed(non_baseline) if r["verdict"] in ACCEPTED_VERDICTS | {"REVERT", "WALL"}]
        target_path = candidates[0] if candidates else (non_baseline[-1]["path"] if non_baseline else None)

    trailing_cli_c = 0
    for r in reversed(rows):
        if "cli-worker:Grade-C" in r.get("note", ""):
            trailing_cli_c += 1
        elif "cli-worker:Grade-" in r.get("note", ""):
            break
    cli_circuit_open = trailing_cli_c >= int(policy.get("max_cli_worker_grade_c", 2))

    if not target_path:
        return {
            "decision": "CONTINUE",
            "rule": None,
            "path": None,
            "cli_worker_circuit_open": cli_circuit_open,
            "reason": "No candidate iterations recorded yet",
        }

    path_rows = [r for r in non_baseline if r["path"] == target_path]
    if not path_rows:
        return {
            "decision": "CONTINUE",
            "rule": None,
            "path": target_path,
            "cli_worker_circuit_open": cli_circuit_open,
            "reason": f"No iterations recorded for path '{target_path}'",
        }

    # Rule 5: Structural Wall
    if path_rows[-1]["verdict"] == "WALL":
        return {
            "decision": "STOP_STRUCTURAL_WALL",
            "rule": "R5_STRUCTURAL_WALL",
            "path": target_path,
            "cli_worker_circuit_open": cli_circuit_open,
            "reason": f"Structural/Amdahl wall hit on '{target_path}': {path_rows[-1]['note'] or path_rows[-1]['hypothesis']}",
        }

    # Rule 3: Consecutive Reverts Circuit Breaker
    max_reverts = int(policy.get("max_consecutive_reverts", 2))
    trailing_reverts = 0
    for r in reversed(path_rows):
        if r["verdict"] == "REVERT":
            trailing_reverts += 1
        else:
            break
    if trailing_reverts >= max_reverts:
        return {
            "decision": "STOP_CIRCUIT_BREAKER",
            "rule": "R3_TWO_STRIKE_CIRCUIT_BREAKER",
            "path": target_path,
            "cli_worker_circuit_open": cli_circuit_open,
            "reason": f"Path '{target_path}' hit {trailing_reverts} consecutive REVERTs (limit {max_reverts})",
        }

    # Collect accepted trajectory on path
    accepted = [r for r in path_rows if r["verdict"] in ACCEPTED_VERDICTS]
    if accepted:
        latest = accepted[-1]
        latest_gates = parse_hard_gates(latest["hard_gates"], req_gates)
        latest_dims = parse_kv_Floats(latest["dim_scores"], list(dims_spec.keys()))
        latest_score = float(latest["total_score"]) if latest["total_score"] != "-" else 0.0
        target_score = float(policy.get("target_score", 85.0))
        floor = float(policy.get("min_dimension_floor", 60.0))
        min_climbs = int(policy.get("min_climb_rounds_after_promote", 1))
        min_s_delta = float(policy.get("min_meaningful_score_delta", 2.0))
        min_p_gain = float(policy.get("min_meaningful_pct_gain", 5.0))

        # Count non-gate-fix optimization KEEP rounds after initial prototype
        opt_keeps: List[Tuple[float, float]] = []
        for idx in range(1, len(accepted)):
            prev_r, cur_r = accepted[idx - 1], accepted[idx]
            prev_g = parse_hard_gates(prev_r["hard_gates"], req_gates)
            cur_g = parse_hard_gates(cur_r["hard_gates"], req_gates)
            gate_fix_only = (not all_gates_pass(prev_g, req_gates)) and all_gates_pass(cur_g, req_gates)
            s_delta = float(cur_r["total_score"]) - float(prev_r["total_score"])
            p_gain = _parse_pct(cur_r["delta_pct"])
            if not gate_fix_only or p_gain >= min_p_gain:
                opt_keeps.append((s_delta, p_gain))

        score_plateau = bool(opt_keeps) and opt_keeps[-1][0] < min_s_delta
        # Rule 1: Target + Plateau Convergence
        if (
            all_gates_pass(latest_gates, req_gates)
            and latest_score >= target_score
            and latest_dims
            and min(latest_dims.values()) >= floor
            and len(opt_keeps) >= min_climbs
            and (no_cheap_hypothesis or score_plateau)
        ):
            return {
                "decision": "STOP_CONVERGED",
                "rule": "R1_TARGET_AND_PLATEAU",
                "path": target_path,
                "total_score": latest_score,
                "cli_worker_circuit_open": cli_circuit_open,
                "reason": (
                    f"Path '{target_path}' converged at {latest_score:.2f}/100 (>= {target_score}), "
                    f"all hard gates PASS, {len(opt_keeps)} optimization round(s) completed, plateau reached"
                ),
            }

        # Rule 2: Diminishing Returns across consecutive attempts
        patience = int(policy.get("diminishing_patience", 2))
        if len(opt_keeps) >= patience:
            tail = opt_keeps[-patience:]
            if all(sd < min_s_delta and pg < (2.0 * min_p_gain) for sd, pg in tail):
                return {
                    "decision": "STOP_DIMINISHING_RETURNS",
                    "rule": "R2_DIMINISHING_RETURNS",
                    "path": target_path,
                    "total_score": latest_score,
                    "cli_worker_circuit_open": cli_circuit_open,
                    "reason": f"Last {patience} optimization rounds on '{target_path}' yielded < +{min_s_delta} score and < {2.0 * min_p_gain:.1f}% gain",
                }

    # Rule 4: Hard Iteration / Global Budget Cap
    max_path_rounds = int(policy.get("max_rounds_per_path", 4))
    max_total = int(policy.get("max_total_records", 10))
    distinct_iters = len(path_rows)
    if distinct_iters >= max_path_rounds or len(non_baseline) >= max_total:
        return {
            "decision": "STOP_BUDGET_CAP",
            "rule": "R4_HARD_BUDGET_CAP",
            "path": target_path,
            "cli_worker_circuit_open": cli_circuit_open,
            "reason": (
                f"Budget ceiling reached (path_iters={distinct_iters}/{max_path_rounds}, "
                f"global_records={len(non_baseline)}/{max_total}); freeze ledger and report remaining gap"
            ),
        }

    return {
        "decision": "CONTINUE",
        "rule": None,
        "path": target_path,
        "cli_worker_circuit_open": cli_circuit_open,
        "reason": f"Path '{target_path}' eligible for next single-limiter hypothesis ({distinct_iters}/{max_path_rounds} iters used)",
    }


def cmd_check_stop(args: argparse.Namespace) -> int:
    audit_dir = pathlib.Path(args.dir)
    rubric = load_rubric(audit_dir)
    rows = load_ledger(audit_dir)
    verdict = evaluate_stop(rubric, rows, args.path, args.no_cheap_hypothesis)
    if args.json:
        print(json.dumps(verdict, indent=2, ensure_ascii=False))
    else:
        print(f"DECISION: {verdict['decision']} (path={verdict['path']}, rule={verdict['rule']})")
        print(f"REASON:   {verdict['reason']}")
        if verdict["cli_worker_circuit_open"]:
            print("WARNING:  CLI worker circuit breaker is OPEN — do not delegate further tasks to external CLI worker.")
    return 0


def float64_ulp_distance(a: float, b: float) -> int:
    if a == b:
        return 0
    if math.isnan(a) or math.isnan(b) or math.isinf(a) or math.isinf(b):
        return sys.maxsize

    def to_ordered_int(x: float) -> int:
        if x == 0.0:
            return 0
        bits = struct.unpack(">q", struct.pack(">d", x))[0]
        if bits < 0:
            return -0x8000000000000000 - bits
        return bits

    return abs(to_ordered_int(a) - to_ordered_int(b))


def compare_json_values(
    dut: Any,
    oracle: Any,
    jpath: str,
    abs_tol: float,
    rel_tol: float,
    max_ulp: int,
    allow_extra_keys: set[str],
    diffs: List[Dict[str, Any]],
    stats: Dict[str, Any],
) -> None:
    if isinstance(dut, dict) and isinstance(oracle, dict):
        dut_keys = set(dut.keys())
        ora_keys = set(oracle.keys())
        missing = sorted(ora_keys - dut_keys)
        extra = sorted((dut_keys - ora_keys) - allow_extra_keys)
        if missing or extra:
            diffs.append(
                {
                    "code": "MPE_SCHEMA_KEY_MISMATCH",
                    "path": jpath,
                    "missing_in_dut": missing,
                    "unexpected_in_dut": extra,
                }
            )
        for k in sorted(dut_keys & ora_keys):
            compare_json_values(
                dut[k],
                oracle[k],
                f"{jpath}.{k}",
                abs_tol,
                rel_tol,
                max_ulp,
                allow_extra_keys,
                diffs,
                stats,
            )
        return

    if isinstance(dut, list) and isinstance(oracle, list):
        if len(dut) != len(oracle):
            diffs.append(
                {
                    "code": "MPE_LENGTH_MISMATCH",
                    "path": jpath,
                    "dut_len": len(dut),
                    "oracle_len": len(oracle),
                }
            )
        for idx in range(min(len(dut), len(oracle))):
            compare_json_values(
                dut[idx],
                oracle[idx],
                f"{jpath}[{idx}]",
                abs_tol,
                rel_tol,
                max_ulp,
                allow_extra_keys,
                diffs,
                stats,
            )
        return

    # Booleans and None must match strictly before int check (bool is a subclass of int in Python)
    if dut is None or oracle is None or isinstance(dut, bool) or isinstance(oracle, bool):
        if type(dut) is not type(oracle) or dut != oracle:
            diffs.append(
                {
                    "code": "MPE_EXACT_VALUE_MISMATCH",
                    "path": jpath,
                    "dut": dut,
                    "oracle": oracle,
                }
            )
        return

    # Exact arbitrary-precision int check (protects 64-bit / 19-digit nanosecond integers)
    if isinstance(dut, int) and isinstance(oracle, int):
        stats["ints_checked"] += 1
        if dut != oracle:
            diffs.append(
                {
                    "code": "MPE_EXACT_VALUE_MISMATCH",
                    "path": jpath,
                    "dut": dut,
                    "oracle": oracle,
                }
            )
        return

    # Numeric float (or JSON whole-number int vs float, guarding >2^53 precision loss)
    if isinstance(dut, (int, float)) and isinstance(oracle, (int, float)):
        if (isinstance(dut, int) and abs(dut) > MAX_SAFE_JS_INT) or (
            isinstance(oracle, int) and abs(oracle) > MAX_SAFE_JS_INT
        ):
            diffs.append(
                {
                    "code": "MPE_LARGE_INT_PRECISION_LOSS",
                    "path": jpath,
                    "dut": dut,
                    "oracle": oracle,
                }
            )
            return

        fa, fb = float(dut), float(oracle)
        stats["floats_checked"] += 1
        if math.isnan(fa) or math.isnan(fb):
            if not (math.isnan(fa) and math.isnan(fb)):
                diffs.append({"code": "MPE_FLOAT_NAN_MISMATCH", "path": jpath, "dut": dut, "oracle": oracle})
            return
        if math.isinf(fa) or math.isinf(fb):
            if fa != fb:
                diffs.append({"code": "MPE_FLOAT_INF_MISMATCH", "path": jpath, "dut": dut, "oracle": oracle})
            return

        abs_err = abs(fa - fb)
        denom = max(abs(fa), abs(fb))
        rel_err = 0.0 if denom == 0.0 else abs_err / denom
        ulp = float64_ulp_distance(fa, fb)
        if abs_err > stats["max_abs_err"]:
            stats["max_abs_err"] = abs_err
            stats["worst_path"] = jpath
        if rel_err > stats["max_rel_err"]:
            stats["max_rel_err"] = rel_err
        if ulp > stats["max_ulp"]:
            stats["max_ulp"] = ulp

        if not (abs_err <= abs_tol or rel_err <= rel_tol or ulp <= max_ulp):
            diffs.append(
                {
                    "code": "MPE_FLOAT_TOLERANCE_EXCEEDED",
                    "path": jpath,
                    "dut": fa,
                    "oracle": fb,
                    "abs_err": abs_err,
                    "rel_err": rel_err,
                    "ulp": ulp,
                }
            )
        return

    # Strings and any remaining types
    if type(dut) is not type(oracle) or dut != oracle:
        diffs.append(
            {
                "code": "MPE_EXACT_VALUE_MISMATCH",
                "path": jpath,
                "dut": dut,
                "oracle": oracle,
            }
        )


def cmd_diff_json(args: argparse.Namespace) -> int:
    dut_path = pathlib.Path(args.dut)
    ora_path = pathlib.Path(args.oracle)
    if not dut_path.exists() or not ora_path.exists():
        raise MpeError("MPE_PATH_NOT_FOUND", f"Both --dut ({dut_path}) and --oracle ({ora_path}) must exist")

    allow_extra = {k.strip() for k in (args.allow_extra_keys or "").split(",") if k.strip()}
    pairs: List[Tuple[str, pathlib.Path, pathlib.Path]] = []
    diffs: List[Dict[str, Any]] = []

    if dut_path.is_dir() and ora_path.is_dir():
        dut_files = {p.name: p for p in dut_path.glob("*.json")}
        ora_files = {p.name: p for p in ora_path.glob("*.json")}
        missing_cases = sorted(set(ora_files) - set(dut_files))
        extra_cases = sorted(set(dut_files) - set(ora_files))
        if missing_cases or extra_cases:
            diffs.append(
                {
                    "code": "MPE_CASE_SET_MISMATCH",
                    "missing_in_dut": missing_cases,
                    "unexpected_in_dut": extra_cases,
                }
            )
        for name in sorted(set(dut_files) & set(ora_files)):
            pairs.append((name, dut_files[name], ora_files[name]))
    elif dut_path.is_file() and ora_path.is_file():
        pairs.append((dut_path.name, dut_path, ora_path))
    else:
        raise MpeError("MPE_TYPE_MISMATCH", "--dut and --oracle must both be JSON files or both be directories")

    stats: Dict[str, Any] = {
        "cases_compared": len(pairs),
        "ints_checked": 0,
        "floats_checked": 0,
        "max_abs_err": 0.0,
        "max_rel_err": 0.0,
        "max_ulp": 0,
        "worst_path": None,
    }
    for label, dp, op in pairs:
        dut_obj = json.loads(dp.read_text(encoding="utf-8"))
        ora_obj = json.loads(op.read_text(encoding="utf-8"))
        compare_json_values(
            dut_obj,
            ora_obj,
            f"${label}",
            args.abs_tol,
            args.rel_tol,
            args.max_ulp,
            allow_extra,
            diffs,
            stats,
        )

    report = {"ok": len(diffs) == 0, "stats": stats, "failures": diffs[:50], "failure_count": len(diffs)}
    if args.json:
        print(json.dumps(report, indent=2, ensure_ascii=False))
    else:
        status = "PASS" if report["ok"] else "FAIL"
        print(
            f"[{status}] cases={stats['cases_compared']} ints={stats['ints_checked']} "
            f"floats={stats['floats_checked']} maxAbsErr={stats['max_abs_err']:.3e} "
            f"maxRelErr={stats['max_rel_err']:.3e} maxULP={stats['max_ulp']} failures={len(diffs)}"
        )
        for item in diffs[:15]:
            print(f"  - [{item['code']}] {item}")
    return 0 if report["ok"] else 1


def _iter_payloads(target: pathlib.Path) -> List[Tuple[str, str]]:
    files = [target] if target.is_file() else sorted(p for p in target.rglob("*") if p.is_file())
    payloads: List[Tuple[str, str]] = []
    for fp in files:
        if ".git" in fp.parts or "node_modules" in fp.parts:
            continue
        raw = fp.read_bytes()
        label = str(fp)
        if fp.suffix == ".gz":
            decompressed = gzip.decompress(raw)
            payloads.append((f"{label} (gunzip)", decompressed.decode("utf-8", errors="replace")))
        elif fp.suffix == ".zip":
            with zipfile.ZipFile(io.BytesIO(raw)) as zf:
                for name in zf.namelist():
                    if not name.endswith("/"):
                        payloads.append((f"{label}::{name}", zf.read(name).decode("utf-8", errors="replace")))
        else:
            payloads.append((label, raw.decode("utf-8", errors="replace")))
    return payloads


def cmd_audit_hygiene(args: argparse.Namespace) -> int:
    target = pathlib.Path(args.target)
    if not target.exists():
        raise MpeError("MPE_PATH_NOT_FOUND", f"Target path does not exist: {target}")

    forbid_tokens: List[str] = args.forbid_token or []
    findings: List[Dict[str, str]] = []
    payloads = _iter_payloads(target)

    for source_label, text in payloads:
        if not args.skip_sanitization:
            for m in RE_RFC1918.finditer(text):
                findings.append(
                    {
                        "code": "MPE_SANITIZATION_LEAK",
                        "kind": "rfc1918_ip",
                        "source": source_label,
                        "match": m.group(0),
                    }
                )
            for m in RE_LOCAL_PATH.finditer(text):
                findings.append(
                    {
                        "code": "MPE_SANITIZATION_LEAK",
                        "kind": "local_machine_path",
                        "source": source_label,
                        "match": m.group(0),
                    }
                )
        for tok in forbid_tokens:
            if tok and tok in text:
                findings.append(
                    {
                        "code": "MPE_RETIRED_SYMBOL_RESIDUE",
                        "kind": "forbidden_token",
                        "source": source_label,
                        "match": tok,
                    }
                )

    report = {"ok": len(findings) == 0, "scanned_units": len(payloads), "finding_count": len(findings), "findings": findings[:50]}
    if args.json:
        print(json.dumps(report, indent=2, ensure_ascii=False))
    else:
        status = "PASS" if report["ok"] else "FAIL"
        print(f"[{status}] scanned_units={len(payloads)} findings={len(findings)}")
        for f in findings[:20]:
            print(f"  - [{f['code']}] ({f['kind']}) {f['source']} -> {f['match']}")
    return 0 if report["ok"] else 1


def build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(description="Multi-path engineering ledger, stop-gate, and differential oracle CLI.")
    sub = p.add_subparsers(dest="cmd", required=True)

    p_init = sub.add_parser("init", help="Initialize rubric.json and eval-ledger.tsv")
    p_init.add_argument("--dir", required=True, help="Target audit directory")
    p_init.add_argument("--force", action="store_true", help="Overwrite existing files")
    p_init.set_defaults(func=cmd_init)

    p_rec = sub.add_parser("record", help="Validate and record an iteration row")
    p_rec.add_argument("--dir", required=True)
    p_rec.add_argument("--round", type=int, required=True)
    p_rec.add_argument("--stage", required=True, help="baseline | stage1 | stage2 | stage3")
    p_rec.add_argument("--path", required=True)
    p_rec.add_argument("--iter-id", required=True)
    p_rec.add_argument("--hypothesis", required=True)
    p_rec.add_argument("--limiter", required=True)
    p_rec.add_argument("--runs", type=int, required=True)
    p_rec.add_argument("--before", default="-")
    p_rec.add_argument("--after", required=True)
    p_rec.add_argument("--delta-pct", type=float, default=None)
    p_rec.add_argument("--dim-scores", default="-", help="Comma-separated S1=90,S2=100,... or '-'")
    p_rec.add_argument("--hard-gates", required=True, help="Comma-separated H1=PASS,H2=PASS,...")
    p_rec.add_argument("--verdict", required=True, help="BASELINE|PROMOTE|PROMOTE_WITH_BLOCKERS|GRAFT|PRUNE|KEEP|REVERT|WALL")
    p_rec.add_argument("--commit", default="-")
    p_rec.add_argument("--note", default="")
    p_rec.set_defaults(func=cmd_record)

    p_stop = sub.add_parser("check-stop", help="Evaluate the 5 formal stopping predicates")
    p_stop.add_argument("--dir", required=True)
    p_stop.add_argument("--path", default=None)
    p_stop.add_argument("--no-cheap-hypothesis", action="store_true")
    p_stop.add_argument("--json", action="store_true")
    p_stop.set_defaults(func=cmd_check_stop)

    p_diff = sub.add_parser("diff-json", help="Strict schema/int + IEEE-754 ULP differential JSON comparator")
    p_diff.add_argument("--dut", required=True)
    p_diff.add_argument("--oracle", required=True)
    p_diff.add_argument("--abs-tol", type=float, default=1e-12)
    p_diff.add_argument("--rel-tol", type=float, default=1e-12)
    p_diff.add_argument("--max-ulp", type=int, default=4)
    p_diff.add_argument("--allow-extra-keys", default="")
    p_diff.add_argument("--json", action="store_true")
    p_diff.set_defaults(func=cmd_diff_json)

    p_hyg = sub.add_parser("audit-hygiene", help="Deep-scan text and .gz/.zip archives for leaks and retired symbols")
    p_hyg.add_argument("--target", required=True)
    p_hyg.add_argument("--forbid-token", action="append", default=[])
    p_hyg.add_argument("--skip-sanitization", action="store_true")
    p_hyg.add_argument("--json", action="store_true")
    p_hyg.set_defaults(func=cmd_audit_hygiene)

    return p


def main(argv: Optional[Sequence[str]] = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    try:
        return args.func(args)
    except MpeError as err:
        print(f"ERROR: [{err.code}] {err.message}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    sys.exit(main())
