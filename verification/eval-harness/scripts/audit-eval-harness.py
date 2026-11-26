#!/usr/bin/env python3
"""Audit a repository's verification and evaluation harness against anti-deception rules.

Zero external dependencies (Python 3.8+ standard library only).
"""

from __future__ import annotations

import argparse
import json
import os
import re
import sys
from pathlib import Path
from typing import Dict, List, Optional, Sequence, Tuple

SKIP_DIRS = {
    ".git",
    "node_modules",
    "target",
    "dist",
    "build",
    ".next",
    ".venv",
    "venv",
    ".cache",
    ".pnpm-store",
    "vendor",
    "__pycache__",
    ".thinkrail",
    ".archify",
    ".delta",
    ".worktrees",
}

NON_PROD_TOP_DIRS = {
    "evals",
    "eval",
    "test",
    "tests",
    "docs",
    "doc",
    "review",
    "reviews",
    "spikes",
    "examples",
    "archive",
    "benchmarks",
}

TEXT_EXTS = {
    ".py",
    ".mjs",
    ".cjs",
    ".js",
    ".ts",
    ".tsx",
    ".jsx",
    ".rs",
    ".go",
    ".sh",
    ".yml",
    ".yaml",
    ".json",
    ".toml",
    ".md",
    ".txt",
    ".cfg",
    ".tla",
}

PROD_CODE_EXTS = {".py", ".mjs", ".cjs", ".js", ".ts", ".tsx", ".jsx", ".rs", ".go"}

LLM_CALL_PATTERNS = [
    re.compile(r"/v1/chat/completions|/chat/completions"),
    re.compile(r"\bmessages\.create\s*\("),
    re.compile(r"\bgenerateContent(?:Stream)?\s*\("),
    re.compile(r"\b(?:streamText|generateText|generateObject)\s*\("),
    re.compile(r"\bnew\s+(?:OpenAI|Anthropic|GoogleGenAI)\s*\("),
    re.compile(r"\bSystemProviderRegistry\b"),
]

STATEFUL_PATTERNS = [
    re.compile(r"\bDurableObject\b|\bD1Database\b|\bworkerd\b|\bminiflare\b"),
    re.compile(r"\bDatabaseSync\b|\brusqlite\b|\bsqlx\b|\bsqlite3\b"),
    re.compile(r"\bfencing[_T]oken\b|\bTurnLease\b|\bSimCluster\b"),
]

UI_PATTERNS = [
    re.compile(r'"(?:react|vue|svelte|solid-js|@dnd-kit/core|@codemirror/view|echarts)"'),
    re.compile(r"\battachShadow\b|\bShadowRoot\b|\bcreateRoot\b|\bcreateApp\b"),
    re.compile(r"\bdocument\.(?:createElement|querySelector)\b|\bgetContext\(\s*['\"]2d['\"]\s*\)"),
]


def walk_repo_files(repo: Path, max_bytes: int = 600_000) -> List[Path]:
    out: List[Path] = []
    for root, dirs, files in os.walk(repo):
        dirs[:] = [d for d in dirs if d not in SKIP_DIRS]
        root_path = Path(root)
        for name in files:
            p = root_path / name
            if p.suffix.lower() in TEXT_EXTS or name in {"Makefile", "Cargo.toml", "go.mod"}:
                try:
                    if p.stat().st_size <= max_bytes:
                        out.append(p)
                except OSError:
                    continue
    return sorted(out)


def read_text_safe(path: Path) -> str:
    try:
        return path.read_text(encoding="utf-8", errors="ignore")
    except OSError:
        return ""


def rel_str(path: Path, repo: Path) -> str:
    try:
        return path.relative_to(repo).as_posix()
    except ValueError:
        return str(path)


def is_archived_eval_path(rel: str) -> bool:
    parts = rel.split("/")
    return len(parts) >= 2 and parts[0] in {"evals", "eval"} and "archive" in parts[1:]


def is_active_eval_path(rel: str) -> bool:
    parts = rel.split("/")
    return len(parts) >= 2 and parts[0] in {"evals", "eval"} and "archive" not in parts[1:]


def is_prod_code_path(rel: str, suffix: str) -> bool:
    if suffix not in PROD_CODE_EXTS:
        return False
    parts = rel.split("/")
    if parts[0] in NON_PROD_TOP_DIRS or parts[0].startswith("."):
        return False
    if any(seg in {"test", "tests", "__tests__", "fixtures", "mocks", "sim"} for seg in parts):
        return False
    if parts[-1].endswith((".test.ts", ".test.mjs", ".test.js", "_test.go", "_test.py")):
        return False
    return True


def detect_archetypes(repo: Path, files: Sequence[Path]) -> Dict[str, object]:
    prod_llm_hits: List[str] = []
    stateful_hits: List[str] = []
    ui_hits: List[str] = []
    agent_cli_hits: List[str] = []

    for p in files:
        rel = rel_str(p, repo)
        text = read_text_safe(p)
        if not text:
            continue

        if is_prod_code_path(rel, p.suffix.lower()):
            if any(rx.search(text) for rx in LLM_CALL_PATTERNS):
                prod_llm_hits.append(rel)
            if any(rx.search(text) for rx in STATEFUL_PATTERNS):
                stateful_hits.append(rel)
            if any(rx.search(text) for rx in UI_PATTERNS):
                ui_hits.append(rel)

        if p.name == "package.json" and not rel.startswith(("evals/", "tests/")):
            if any(rx.search(text) for rx in UI_PATTERNS):
                ui_hits.append(rel)
        if p.name == "wrangler.toml" or p.name == "wrangler.jsonc":
            stateful_hits.append(rel)
        if re.match(r"^skills/[^/]+/SKILL\.md$", rel):
            agent_cli_hits.append(rel)

    archetypes: List[str] = ["A:deterministic-core-cli"]
    if stateful_hits:
        archetypes.append("B:stateful-control-plane")
    if ui_hits:
        archetypes.append("C:interactive-ui-workbench")
    if prod_llm_hits:
        archetypes.append("D:stochastic-llm-agent")

    if "D:stochastic-llm-agent" in archetypes or agent_cli_hits:
        ceiling = "Layer 4 (允许在真实模型采样边界启用盲测 pass^k 与异构校准评委)"
    elif len(archetypes) > 1:
        ceiling = "Layer 3 (确定性属性/DST + 同场景真服务差分 + CDP/TLA+ 封顶，禁止引入 LLM Judge 与统计仪式)"
    else:
        ceiling = "Layer 2 (静态守卫 + 属性/单测 + CLI 黄金快照封顶，禁止引入 LLM Judge 与统计仪式)"

    return {
        "archetypes": archetypes,
        "ceiling": ceiling,
        "evidence": {
            "product_llm_files": prod_llm_hits[:5],
            "stateful_files": stateful_hits[:5],
            "ui_files": ui_hits[:5],
            "agent_skill_surfaces": agent_cli_hits[:5],
        },
    }


def make_check(code: str, status: str, summary: str, evidence: Optional[List[str]] = None, fix: str = "") -> Dict[str, object]:
    return {
        "code": code,
        "status": status,
        "summary": summary,
        "evidence": evidence or [],
        "fix": fix,
    }


def find_line_number(text: str, pattern: re.Pattern[str]) -> Optional[int]:
    m = pattern.search(text)
    if not m:
        return None
    return text.count("\n", 0, m.start()) + 1


def run_checks(repo: Path, files: Sequence[Path], arch_info: Dict[str, object]) -> List[Dict[str, object]]:
    checks: List[Dict[str, object]] = []
    archetypes: List[str] = list(arch_info["archetypes"])  # type: ignore[arg-type]
    evidence_map: Dict[str, List[str]] = arch_info["evidence"]  # type: ignore[assignment]
    has_evals_dir = (repo / "evals").is_dir() or (repo / "eval").is_dir()

    ci_files = [
        p for p in files
        if rel_str(p, repo).startswith(".github/workflows/") or p.name in {".cnb.yml", ".gitlab-ci.yml"}
    ]
    active_eval_files = [p for p in files if is_active_eval_path(rel_str(p, repo))]
    archived_eval_files = [p for p in files if is_archived_eval_path(rel_str(p, repo))]

    # CHECK-01: Immutable Verifier Guard
    if not has_evals_dir:
        checks.append(
            make_check(
                "CHECK-01:IMMUTABLE_VERIFIER",
                "SKIP",
                "仓库当前无 evals/ 目录（若新建 evals/，需同步配置 CI 主干检出写保护）。",
            )
        )
    else:
        guard_hits: List[str] = []
        guard_rx = re.compile(r"\[eval-only\]|checkout\s+.*--\s+evals/?|CHANGED.*evals/", re.I)
        for p in [*ci_files, repo / "Makefile"]:
            if not p.exists():
                continue
            txt = read_text_safe(p)
            ln = find_line_number(txt, guard_rx)
            if ln:
                guard_hits.append(f"{rel_str(p, repo)}:{ln}")
        if guard_hits:
            checks.append(
                make_check(
                    "CHECK-01:IMMUTABLE_VERIFIER",
                    "PASS",
                    "已配置 evals/ 防篡改检出与独立提交门禁。",
                    guard_hits,
                )
            )
        elif ci_files:
            checks.append(
                make_check(
                    "CHECK-01:IMMUTABLE_VERIFIER",
                    "FAIL",
                    "存在 evals/ 与 CI 流水线，但缺少阻断普通 PR 修改 evals/ 及从 base 分支强制检出的物理守卫。",
                    [rel_str(p, repo) for p in ci_files[:4]],
                    "在 CI 流水线首步拒绝非 [eval-only] PR 修改 evals/，并在测试前执行 git checkout <base> -- evals/。",
                )
            )
        else:
            checks.append(
                make_check(
                    "CHECK-01:IMMUTABLE_VERIFIER",
                    "WARN",
                    "存在 evals/ 目录，但尚未配置 CI 流水线锁死 evals/ 只读边界。",
                    ["evals/"],
                    "接入 CI 时补齐 immutable-verifier-guard 步骤。",
                )
            )

    # CHECK-02: Fake pass^k / Hardcoded Cost / Contract Script Masquerading as Stochastic Eval
    fake_passk_evidence: List[str] = []
    passk_rx = re.compile(r"pass\^[0-9k]|passPowerK|pass_pow_n|Pass\^")
    passk_files: List[str] = []
    for p in active_eval_files:
        rel = rel_str(p, repo)
        if p.suffix.lower() == ".md":
            continue
        txt = read_text_safe(p)
        ln = find_line_number(txt, passk_rx)
        if ln:
            passk_files.append(f"{rel}:{ln}")
        cost_ln = find_line_number(txt, re.compile(r"estimatedCostUsd\s*:\s*0\.[0-9]+"))
        if cost_ln and ("inproc" in rel or "mock" in rel or "fake" in rel):
            fake_passk_evidence.append(f"{rel}:{cost_ln} (内存替身硬编码非零 estimatedCostUsd)")
        if p.name.endswith("baseline-report.json"):
            if '"runnerMode": "inproc"' in txt and '"passPowerK"' in txt:
                fake_passk_evidence.append(f"{rel}:4 (基线报告在 inproc 确定性替身模式下报告 passPowerK)")
        mode_ln = find_line_number(txt, re.compile(r"options\.mode\s*\?\?\s*['\"]inproc['\"]"))
        if mode_ln and '"passPowerK"' in txt:
            fake_passk_evidence.append(f"{rel}:{mode_ln} (评测主入口默认使用 inproc 模式计算 passPowerK)")

    makefile_path = repo / "Makefile"
    if makefile_path.exists():
        mtxt = read_text_safe(makefile_path)
        mln = find_line_number(mtxt, re.compile(r"--driver\s+contract\s+--repeat\s+[2-9]"))
        if mln:
            fake_passk_evidence.append(f"Makefile:{mln} (默认用确定性 --driver contract 循环重跑伪造 Pass^k)")

    if fake_passk_evidence:
        checks.append(
            make_check(
                "CHECK-02:FAKE_PASS_POWER_K",
                "FAIL",
                "检测到在确定性替身或契约脚本上计算 pass^k / 硬编码虚假模型成本。",
                fake_passk_evidence,
                "将确定性契约检查改为单次运行的 Contract Gate（去掉 pass^k 与假成本）；仅在连接真实模型采样时报告 pass^k。",
            )
        )
    elif passk_files:
        checks.append(
            make_check(
                "CHECK-02:FAKE_PASS_POWER_K",
                "PASS",
                "存在 pass^k 度量且未发现默认绑定确定性契约替身或硬编码假成本。",
                passk_files[:4],
            )
        )
    else:
        checks.append(
            make_check(
                "CHECK-02:FAKE_PASS_POWER_K",
                "PASS",
                "未使用伪造的 pass^k 统计包装确定性测试。",
            )
        )

    # CHECK-03: Twin Bloat & Reference-vs-Implementation Conformance
    inproc_files = [
        p for p in active_eval_files
        if p.suffix.lower() in PROD_CODE_EXTS and any(k in p.name.lower() for k in ("inproc", "fake", "sim"))
    ]
    inproc_lines = sum(len(read_text_safe(p).splitlines()) for p in inproc_files)
    conformance_hits: List[str] = []
    conf_rx = re.compile(r"workerd|miniflare|GatewayHttpSseRunner|LocalSubstrate|scenarios\.test|orchestratorPort")
    for p in files:
        rel = rel_str(p, repo)
        if p.suffix.lower() in PROD_CODE_EXTS and (rel.startswith(("evals/", "tests/", "cloud-cf/test"))):
            txt = read_text_safe(p)
            ln = find_line_number(txt, conf_rx)
            if ln:
                conformance_hits.append(f"{rel}:{ln}")

    disconnected_inproc = any("默认使用 inproc 模式" in e for e in fake_passk_evidence)
    if inproc_lines > 800 and (disconnected_inproc or not conformance_hits):
        checks.append(
            make_check(
                "CHECK-03:TWIN_DRIFT_RISK",
                "FAIL",
                f"evals/ 内手写替身代码达 {inproc_lines} 行（{len(inproc_files)} 个文件），且默认评测入口未直连真实生产内核。",
                [rel_str(p, repo) for p in inproc_files[:6]],
                "冻结平行手写状态机替身，改为通过端口注入真实编排内核 + 脱敏实源录制夹具，或用共用场景对真实服务跑差分测试。",
            )
        )
    elif inproc_lines > 400:
        checks.append(
            make_check(
                "CHECK-03:TWIN_DRIFT_RISK",
                "WARN",
                f"evals/ 内含 {inproc_lines} 行替身代码，需持续确保与真实生产服务共用场景做差分核验。",
                conformance_hits[:4] or [rel_str(p, repo) for p in inproc_files[:4]],
            )
        )
    else:
        checks.append(
            make_check(
                "CHECK-03:TWIN_DRIFT_RISK",
                "PASS",
                f"未见膨胀的平行评测替身（当前 evals/ 替身代码 {inproc_lines} 行）。",
                conformance_hits[:3],
            )
        )

    # CHECK-04: Premature Statistical Ceremony on Deterministic Repos
    has_stochastic_need = (
        "D:stochastic-llm-agent" in archetypes
        or bool(evidence_map.get("agent_skill_surfaces"))
    )
    stat_ceremony_rx = re.compile(r"\brogan[_-]?gladen\b|\bmcnemar\b|\bcohen'?s?\s*kappa\b|\bclimb-spec\b|\bbinary-judge\b", re.I)
    stat_hits: List[str] = []
    for p in active_eval_files:
        if p.suffix.lower() == ".md":
            continue
        txt = read_text_safe(p)
        ln = find_line_number(txt, stat_ceremony_rx)
        if ln:
            stat_hits.append(f"{rel_str(p, repo)}:{ln}")

    if not has_stochastic_need and stat_hits:
        checks.append(
            make_check(
                "CHECK-04:PREMATURE_STAT_CEREMONY",
                "FAIL",
                "当前仓库不含业务侧大模型推理或 Agent CLI 表面，但活跃 evals/ 中引入了重型统计检验或评委机制。",
                stat_hits[:5],
                "将统计评测、评委与自动爬山配置移入 evals/archive/，改用属性测试、单种子 DST 与确定性黄金测试。",
            )
        )
    else:
        note = f"（已识别归档隔离资产 {len(archived_eval_files)} 项）" if archived_eval_files else ""
        checks.append(
            make_check(
                "CHECK-04:PREMATURE_STAT_CEREMONY",
                "PASS",
                f"评测复杂度与仓库随机性边界匹配{note}。",
            )
        )

    # CHECK-05: Mutation Gate / Planted Error Traces / Negative Type Locks
    mutant_hits: List[str] = []
    mutant_rx = re.compile(r"planted-error|mutation|--selftest|@ts-expect-error|MG-[0-9]|regression_seeds", re.I)
    for p in files:
        rel = rel_str(p, repo)
        if is_archived_eval_path(rel) or p.suffix.lower() == ".md":
            continue
        if any(k in p.name.lower() for k in ("planted", "mutation", "regression_seeds")):
            mutant_hits.append(rel)
            continue
        if rel.startswith(("evals/", "tests/", "scripts/", "contracts/")):
            txt = read_text_safe(p)
            ln = find_line_number(txt, mutant_rx)
            if ln:
                mutant_hits.append(f"{rel}:{ln}")

    if mutant_hits:
        checks.append(
            make_check(
                "CHECK-05:MUTATION_OR_PLANTED_GATE",
                "PASS",
                "检测到变异测试、植错轨迹自检、回归种子库或编译反例门禁。",
                mutant_hits[:5],
            )
        )
    else:
        checks.append(
            make_check(
                "CHECK-05:MUTATION_OR_PLANTED_GATE",
                "WARN",
                "未检测到植错夹具（planted-error）、变异门禁或负向编译锁，存在永绿空壳断言风险。",
                [],
                "为关键不变量或判分器补齐至少 1 组必败变异体或植错自检用例。",
            )
        )

    # CHECK-06: Swallowed Error Returning Exit Code 0 in Eval/Verify Scripts
    swallow_hits: List[str] = []
    py_swallow_rx = re.compile(
        r"except\s+(?:Exception|BaseException)[^\n]*:\s*(?:\n[ \t]+[^\n]+){0,4}\n[ \t]+(?:return\s+0\b|sys\.exit\(\s*0\s*\))"
    )
    js_swallow_rx = re.compile(
        r"catch\s*(?:\([^)]*\))?\s*\{[^}]{0,240}?process\.exit\(\s*0\s*\)",
        re.S,
    )
    for p in files:
        rel = rel_str(p, repo)
        if is_archived_eval_path(rel) or not rel.startswith(("evals/", "eval/", "scripts/")):
            continue
        txt = read_text_safe(p)
        if p.suffix == ".py":
            ln = find_line_number(txt, py_swallow_rx)
            if ln:
                swallow_hits.append(f"{rel}:{ln}")
        elif p.suffix in {".mjs", ".js", ".ts"}:
            ln = find_line_number(txt, js_swallow_rx)
            if ln:
                swallow_hits.append(f"{rel}:{ln}")

    if swallow_hits:
        checks.append(
            make_check(
                "CHECK-06:SWALLOWED_ERROR_EXIT_ZERO",
                "FAIL",
                "评测或校验脚本中存在捕获异常后返回退出码 0 的静默假绿漏洞。",
                swallow_hits,
                "删除异常分支中的 return 0 / exit(0)，环境缺失使用显式跳过标记或直接返回非零失败码。",
            )
        )
    else:
        checks.append(
            make_check(
                "CHECK-06:SWALLOWED_ERROR_EXIT_ZERO",
                "PASS",
                "未在 evals/ 与 scripts/ 中发现捕获异常静默返回 0 的假绿分支。",
            )
        )

    # CHECK-07: Interactive UI Runtime & Viewport Equivalence Gate
    if "C:interactive-ui-workbench" not in archetypes:
        checks.append(
            make_check(
                "CHECK-07:UI_RUNTIME_EQUIVALENCE",
                "SKIP",
                "未检测到重交互前端工作台表面。",
            )
        )
    else:
        browser_hits: List[str] = []
        browser_rx = re.compile(
            r"playwright|puppeteer|chrome-devtools|cdp-runtime|cdp-browser|bombadil|WebSocketDebuggerUrl|webkit\.launch",
            re.I,
        )
        for p in files:
            rel = rel_str(p, repo)
            if is_archived_eval_path(rel) or p.suffix.lower() in {".md", ".json", ".yaml", ".yml"}:
                continue
            if rel.startswith(("evals/", "tests/", "web/test", "scripts/", ".agents/skills/verify", ".claude/skills/verify")):
                txt = read_text_safe(p)
                ln = find_line_number(txt, browser_rx)
                if ln:
                    browser_hits.append(f"{rel}:{ln}")

        ci_text = "\n".join(read_text_safe(p) for p in ci_files)
        has_eval_ui_target = makefile_path.exists() and "eval-ui:" in read_text_safe(makefile_path)
        eval_ui_in_ci = "eval-ui" in ci_text or "playwright" in ci_text or "cdp-runtime" in ci_text

        if browser_hits and (not has_eval_ui_target or eval_ui_in_ci or not ci_files):
            checks.append(
                make_check(
                    "CHECK-07:UI_RUNTIME_EQUIVALENCE",
                    "PASS",
                    "已配备真实浏览器运行时/CDP 验证脚本并纳入自动化流程。",
                    browser_hits[:4],
                )
            )
        elif browser_hits and has_eval_ui_target and ci_files and not eval_ui_in_ci:
            checks.append(
                make_check(
                    "CHECK-07:UI_RUNTIME_EQUIVALENCE",
                    "WARN",
                    "本地存在 eval-ui / 浏览器运行时评测，但 CI 流水线未执行该目标，存在视口溢出与水合竞态逃逸风险。",
                    browser_hits[:3],
                    "将 make eval-ui 或无头浏览器检查接入 PR CI 必跑阶段。",
                )
            )
        else:
            checks.append(
                make_check(
                    "CHECK-07:UI_RUNTIME_EQUIVALENCE",
                    "WARN",
                    "检测到交互前端表面，但缺少无头浏览器 CDP 状态等价与视口零溢出自动化回归脚本。",
                    evidence_map.get("ui_files", [])[:3],
                    "增加真实无头浏览器 CDP 脚本（或通过 /create-verification-skill 生成驱动），核查 DOM 等价、scrollWidth 与 console.error。",
                )
            )

    # CHECK-08: Judge Calibration, Family Isolation & Trace Input
    judge_files = [
        p for p in active_eval_files
        if p.suffix.lower() in PROD_CODE_EXTS and "judge" in p.name.lower()
    ]
    if not judge_files:
        checks.append(
            make_check(
                "CHECK-08:JUDGE_CALIBRATION_AND_TRACE",
                "SKIP",
                "当前活跃 evals/ 未启用模型评委（优先确定性判分）。",
            )
        )
    else:
        jtxt = "\n".join(read_text_safe(p) for p in active_eval_files if p.suffix.lower() in PROD_CODE_EXTS)
        has_family_guard = bool(re.search(r"modelFamily|judge_family|family", jtxt))
        has_trace_input = bool(re.search(r"toolAndComputeCalls|tool_calls|securityAudit|evidenceChecks", jtxt))
        gold_files = [p for p in active_eval_files if p.suffix == ".json" and "gold" in p.name.lower()]
        gold_count = 0
        pos_count = 0
        for gp in gold_files:
            try:
                data = json.loads(read_text_safe(gp))
                if isinstance(data, list):
                    gold_count += len(data)
                    pos_count += sum(
                        1 for item in data
                        if isinstance(item, dict) and bool(item.get("humanPass", item.get("expectedPass", False)))
                    )
            except json.JSONDecodeError:
                pass

        missing_parts: List[str] = []
        if not has_family_guard:
            missing_parts.append("缺少被测模型与评委异构家族隔离校验")
        if not has_trace_input:
            missing_parts.append("评委未消费工具/权限完整轨迹（存在纯聊天文本评估风险）")
        if gold_count < 30:
            missing_parts.append(f"人工黄金校准集不足 30 条（当前 {gold_count} 条）")
        elif not (0.30 <= (pos_count / gold_count) <= 0.70):
            missing_parts.append(f"黄金校准集正负样本失衡（正例占比 {pos_count}/{gold_count}）")

        if missing_parts:
            checks.append(
                make_check(
                    "CHECK-08:JUDGE_CALIBRATION_AND_TRACE",
                    "FAIL",
                    "模型评委缺少防偏置校准要素：" + "；".join(missing_parts) + "。",
                    [rel_str(p, repo) for p in judge_files],
                    "补齐 >=30 条 1:1 平衡黄金集、异构 modelFamily 硬阻断，并向评委传入完整工具与证据轨迹。",
                )
            )
        else:
            checks.append(
                make_check(
                    "CHECK-08:JUDGE_CALIBRATION_AND_TRACE",
                    "PASS",
                    f"模型评委具备异构家族隔离、全轨迹输入与平衡黄金校准集（{gold_count} 条，正例 {pos_count} 条）。",
                    [rel_str(p, repo) for p in [*judge_files, *gold_files][:4]],
                )
            )

    return checks


def format_markdown(report: Dict[str, object]) -> str:
    lines: List[str] = []
    lines.append(f"# Eval Harness Audit: `{report['repo']}`")
    lines.append("")
    arch = report["archetype"]  # type: ignore[index]
    lines.append(f"- **识别原型**：`{', '.join(arch['archetypes'])}`")  # type: ignore[index]
    lines.append(f"- **最高验证层上限**：{arch['ceiling']}")  # type: ignore[index]
    counts = report["counts"]  # type: ignore[index]
    lines.append(
        f"- **检查统计**：`FAIL={counts['FAIL']}` · `WARN={counts['WARN']}` · `PASS={counts['PASS']}` · `SKIP={counts['SKIP']}`"  # type: ignore[index]
    )
    lines.append("")
    lines.append("| 检查项 | 状态 | 诊断结论 | 关键证据与修复建议 |")
    lines.append("| --- | --- | --- | --- |")
    for item in report["checks"]:  # type: ignore[union-attr]
        ev = ", ".join(f"`{e}`" for e in item["evidence"][:3]) if item["evidence"] else "—"
        fix = f" 修复：{item['fix']}" if item["fix"] else ""
        lines.append(f"| `{item['code']}` | **{item['status']}** | {item['summary']} | 证据：{ev}{fix} |")
    return "\n".join(lines)


def audit_repository(repo_path: Path) -> Tuple[int, Dict[str, object]]:
    if not repo_path.exists() or not repo_path.is_dir():
        return 2, {
            "error": "INVALID_REPO_PATH",
            "message": f"目标路径不存在或不是目录: {repo_path}",
        }

    files = walk_repo_files(repo_path)
    if not files:
        return 2, {
            "error": "EMPTY_OR_UNREADABLE_REPO",
            "message": f"目标目录未发现可审计源码或配置文件: {repo_path}",
        }

    arch_info = detect_archetypes(repo_path, files)
    checks = run_checks(repo_path, files, arch_info)
    counts = {"PASS": 0, "WARN": 0, "FAIL": 0, "SKIP": 0}
    for c in checks:
        counts[str(c["status"])] += 1

    exit_code = 1 if counts["FAIL"] > 0 else 0
    return exit_code, {
        "repo": str(repo_path.resolve()),
        "scannedFiles": len(files),
        "archetype": arch_info,
        "counts": counts,
        "checks": checks,
    }


def main(argv: Optional[Sequence[str]] = None) -> int:
    parser = argparse.ArgumentParser(description="Audit repository verification and eval harness.")
    parser.add_argument("--repo", required=True, help="Path to target repository")
    parser.add_argument("--json", action="store_true", help="Print machine-readable JSON output")
    args = parser.parse_args(argv)

    code, report = audit_repository(Path(args.repo))
    if code == 2:
        if args.json:
            print(json.dumps(report, ensure_ascii=False, indent=2))
        else:
            print(f"[INCONCLUSIVE] {report['error']}: {report['message']}", file=sys.stderr)
        return 2

    if args.json:
        print(json.dumps(report, ensure_ascii=False, indent=2))
    else:
        print(format_markdown(report))
    return code


if __name__ == "__main__":
    sys.exit(main())
