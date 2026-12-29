#!/usr/bin/env python3
"""Audit a repository's documentation architecture, hygiene, and anti-drift guards (SOVD).

Zero external dependencies (Python 3.8+ standard library only).
"""

from __future__ import annotations

import argparse
import fnmatch
import hashlib
import json
import os
import posixpath
import re
import subprocess
import sys
from pathlib import Path
from typing import Any, Dict, List, Optional, Sequence, Set, Tuple

SKIP_DIRS = {
    ".git",
    "node_modules",
    "target",
    "dist",
    "build",
    "public",
    "resources",
    ".next",
    ".venv",
    "venv",
    ".cache",
    ".pnpm-store",
    "vendor",
    "__pycache__",
    ".thinkrail",
    ".workbuddy",
    ".worktrees",
}

PROD_CODE_EXTS = {
    ".go",
    ".py",
    ".ts",
    ".tsx",
    ".js",
    ".mjs",
    ".cjs",
    ".rs",
    ".java",
    ".kt",
    ".c",
    ".cc",
    ".cpp",
}

NON_PROD_PREFIXES = (
    "test/",
    "tests/",
    "eval/",
    "evals/",
    "docs/",
    "doc/",
    "spikes/",
    "examples/",
    "benchmarks/",
    "scripts/",
)

TEMPLATE_PATH_SEGMENTS = {"assets", "templates", "fixtures", "testdata"}

BANNED_TRACKED_PREFIXES = ("docs/test/", "docs/py/", "chk/")
BANNED_TRACKED_SUFFIXES = (".rar", ".zip", ".tar.gz", ".7z", ".exe", ".log")
BANNED_HOST_PATTERNS = ("~/.thinkrail/", ".thinkrail/", ".workbuddy/")

SYNTHETIC_PII_NAMES = {"张三", "李四", "王五", "示例", "测试", "旧用户", "管理员", "某员工"}
DOC_PII_RE = re.compile(r"\b(?:\d{6}|[A-Z]{2}\d{4})-([\u4e00-\u9fa5]{2,4})\b")

HUGO_CONFIG_NAMES = ("hugo.yaml", "hugo.toml", "hugo.json")
CATEGORIZED_DOC_SUBDIRS = {
    "business",
    "product",
    "engineering",
    "architecture",
    "runbooks",
    "spikes",
    "research",
    "adr",
    "guides",
}

DOC_ASSET_EXTS = {".md", ".markdown", ".html", ".htm", ".yaml", ".yml", ".json", ".toml", ".svg"}
CODE_OR_TEST_SEGMENTS = {"scripts", "tests", "test", "evals", "eval"}

INLINE_CODE_RE = re.compile(r"(`+).*?\1")
MD_LINK_RE = re.compile(r"(!?)\[[^\]]*\]\(([^)\s]+)\)")
ENUM_PK_RE = re.compile(r"(?m)^\|\s*`([A-Z][A-Z0-9_]{3,})`\s*\|")
BIZ_FLAG_RE = re.compile(r"(?:^|[\s`(])(--[a-z][a-z0-9-]*)")
BIZ_FILE_RE = re.compile(
    r"\b[\w-]+\.(?:go|py|ts|tsx|js|mjs|rs|json|ipynb|sh|yml|yaml|toml|sql|xlsx)\b"
)
BIZ_PRIO_RE = re.compile(r"\bP[0-2]\b")
MAKE_CALL_RE = re.compile(r"`make\s+([a-zA-Z0-9_-]+)`")
NPM_RUN_RE = re.compile(r"`(?:npm|pnpm)\s+run\s+([a-zA-Z0-9_:-]+)`")
REPO_FILE_PATH_RE = re.compile(
    r"(?<![A-Za-z0-9_./:-])((?:cmd|internal|pkg|src|packages|crates|scripts|skills)"
    r"/[A-Za-z0-9_.-]+(?:/[A-Za-z0-9_.-]+)*\.[A-Za-z0-9]+)"
)

DEFAULT_BUDGETS = {
    "always_on_bytes": 4096,
    "always_on_hard_bytes": 8192,
    "prose_line_bytes": 600,
    "prose_line_hard_bytes": 1500,
    "table_row_bytes": 500,
    "table_row_hard_bytes": 1200,
    "heading_section_bytes": 7000,
    "heading_section_hard_bytes": 14000,
    "total_doc_bytes": 400000,
}


def load_repo_config(repo: Path) -> Dict[str, Any]:
    cfg_path = repo / ".doc-governance.json"
    if not cfg_path.is_file():
        return {}
    try:
        data = json.loads(cfg_path.read_text(encoding="utf-8"))
        return data if isinstance(data, dict) else {}
    except Exception:
        return {}


def enumerate_repo_files(repo: Path) -> Tuple[List[str], List[str], bool]:
    if (repo / ".git").exists():
        probe = subprocess.run(
            ["git", "rev-parse", "--is-inside-work-tree"],
            cwd=repo,
            capture_output=True,
            text=True,
        )
        if probe.returncode == 0:
            cached = subprocess.check_output(
                ["git", "ls-files", "--cached"], cwd=repo, text=True
            ).splitlines()
            others = subprocess.check_output(
                ["git", "ls-files", "--others", "--exclude-standard"], cwd=repo, text=True
            ).splitlines()
            tracked = sorted(p for p in cached if p and (repo / p).is_file())
            effective = sorted(p for p in (set(cached) | set(others)) if p and (repo / p).is_file())
            return tracked, effective, True

    walked: List[str] = []
    for root, dirs, files in os.walk(repo):
        dirs[:] = [d for d in dirs if d not in SKIP_DIRS]
        rel_root = Path(root).relative_to(repo)
        for fname in files:
            rel = (rel_root / fname).as_posix() if rel_root != Path(".") else fname
            walked.append(rel)
    walked.sort()
    return walked, walked, False


def is_test_code_file(rel: str) -> bool:
    name = posixpath.basename(rel)
    if rel.startswith(NON_PROD_PREFIXES):
        return True
    if name.endswith(("_test.go", "_test.py", "_test.rs")):
        return True
    if name.startswith("test_") and name.endswith(".py"):
        return True
    if ".test." in name or ".spec." in name:
        return True
    return False


def match_any_glob(rel: str, patterns: Sequence[str]) -> bool:
    return any(fnmatch.fnmatch(rel, pat) for pat in patterns)


def parse_frontmatter(text: str) -> Tuple[Dict[str, str], bool, str]:
    normalized = text.replace("\r\n", "\n")
    if not normalized.startswith("---\n"):
        return {}, False, normalized
    lines = normalized.split("\n")
    for idx in range(1, len(lines)):
        if lines[idx].strip() in ("---", "..."):
            meta: Dict[str, str] = {}
            for raw in lines[1:idx]:
                m = re.match(r"^([A-Za-z0-9_-]+)\s*:\s*(.+?)\s*$", raw)
                if m:
                    meta[m.group(1)] = m.group(2).strip().strip('"').strip("'")
            body = "\n".join(lines[idx + 1 :]).lstrip("\n")
            return meta, True, body
    return {}, False, normalized


def normalize_body_for_dup_check(text: str) -> str:
    _, _, body = parse_frontmatter(text)
    lines = body.splitlines()
    for idx, line in enumerate(lines):
        if not line.strip():
            continue
        if line.lstrip().startswith("# "):
            lines = lines[:idx] + lines[idx + 1 :]
        break
    collapsed = "\n".join(line.strip() for line in lines if line.strip())
    return collapsed


def classify_profile(
    effective: Sequence[str],
    md_files: Sequence[str],
    prod_code_bytes: int,
    embedded_guides: Sequence[str],
    business_dirs: Sequence[str],
    configured_profile: str,
) -> str:
    if configured_profile in ("S", "M", "E", "K"):
        return configured_profile
    has_app_code_tree = any(
        p.startswith(("cmd/", "internal/", "pkg/", "src/", "crates/", "packages/"))
        for p in effective
    )
    has_topic_skills = any(fnmatch.fnmatch(p, "*/*/SKILL.md") for p in md_files)
    if (prod_code_bytes < 20_480 and len(md_files) >= 3) or (
        has_topic_skills and not has_app_code_tree
    ):
        return "K"
    if embedded_guides:
        return "E"
    has_biz = any(
        any(p.startswith(bd.rstrip("/") + "/") for bd in business_dirs) for p in md_files
    )
    if len(md_files) <= 5 and not has_biz:
        return "S"
    return "M"


def make_check(code: str, title: str, fails: List[str], warns: List[str], strict: bool) -> Dict[str, Any]:
    effective_fails = list(fails)
    effective_warns = list(warns)
    if strict and effective_warns:
        effective_fails.extend(effective_warns)
        effective_warns = []
    if effective_fails:
        status = "FAIL"
    elif effective_warns:
        status = "WARN"
    else:
        status = "PASS"
    return {
        "code": code,
        "title": title,
        "status": status,
        "failures": effective_fails,
        "warnings": effective_warns,
    }


def audit_repository(repo: Path, strict: bool = False) -> Tuple[int, Dict[str, Any]]:
    repo = repo.expanduser().resolve()
    if not repo.exists() or not repo.is_dir():
        return 2, {"error": "INVALID_REPO_PATH", "repo": str(repo)}

    tracked, effective, is_git = enumerate_repo_files(repo)
    if not effective:
        return 2, {"error": "EMPTY_OR_UNREADABLE_REPO", "repo": str(repo)}

    cfg = load_repo_config(repo)
    budgets = dict(DEFAULT_BUDGETS)
    if isinstance(cfg.get("budgets"), dict):
        for k, v in cfg["budgets"].items():
            if isinstance(v, int) and v > 0:
                budgets[k] = v

    business_dirs: List[str] = list(cfg.get("business_dirs") or ["docs/business", "docs/product"])
    embedded_globs: List[str] = list(
        cfg.get("embedded_guide_globs")
        or [
            "internal/*/guides/*.md",
            "internal/*/*/guides/*.md",
            "src/*/guides/*.md",
            "pkg/*/guides/*.md",
            "assets/guides/*.md",
        ]
    )
    virtual_paths: Set[str] = set(
        cfg.get("virtual_paths")
        or [
            "docs/space/content",
            "docs/space/static",
            "docs/py",
            "docs/development-backlog.md",
        ]
    )
    banned_phrases: List[str] = list(cfg.get("banned_active_phrases") or [])

    md_files = [p for p in effective if p.endswith(".md")]
    doc_files = [
        p
        for p in effective
        if p.endswith(".md")
        or (
            p.startswith(("docs/", "doc/", "skills/"))
            and not any(seg in CODE_OR_TEST_SEGMENTS for seg in Path(p).parts[:-1])
            and (
                Path(p).suffix.lower() in DOC_ASSET_EXTS
                or posixpath.basename(p).startswith(".proto")
                or posixpath.basename(p) == ".gitignore"
            )
        )
    ]
    embedded_guides = [p for p in md_files if match_any_glob(p, embedded_globs)]

    prod_code_bytes = 0
    for p in effective:
        if Path(p).suffix.lower() in PROD_CODE_EXTS and not is_test_code_file(p):
            try:
                prod_code_bytes += (repo / p).stat().st_size
            except OSError:
                pass

    total_doc_bytes = sum((repo / p).stat().st_size for p in doc_files)
    profile = classify_profile(
        effective,
        md_files,
        prod_code_bytes,
        embedded_guides,
        business_dirs,
        str(cfg.get("profile") or "auto"),
    )

    checks: List[Dict[str, Any]] = []

    # -------------------------------------------------------------------------
    # CHECK-01: Tracked pollution, nested AGENTS.md, host paths, PII
    # -------------------------------------------------------------------------
    c1_fails: List[str] = []
    c1_warns: List[str] = []
    for p in tracked:
        if any(p.startswith(pref) for pref in BANNED_TRACKED_PREFIXES):
            c1_fails.append(f"Git 追踪了测试/遗留隔离目录文件: {p}")
        if any(p.lower().endswith(suf) for suf in BANNED_TRACKED_SUFFIXES):
            c1_fails.append(f"Git 追踪了压缩包/二进制/运行日志产物: {p}")

    for p in effective:
        parts = Path(p).parts
        if any(seg in TEMPLATE_PATH_SEGMENTS for seg in parts[:-1]):
            continue
        if parts[-1] in ("AGENTS.md", "CLAUDE.md") and len(parts) > 1:
            if parts[0] in ("docs", "doc", "test", "tests"):
                c1_fails.append(f"文档或测试子目录内禁止入库嵌套 {parts[-1]}: {p}")
            else:
                c1_warns.append(f"子目录存在嵌套 {parts[-1]}（确认是否为独立子包预期配置）: {p}")

    for p in doc_files:
        txt = (repo / p).read_text(encoding="utf-8", errors="ignore")
        for pat in BANNED_HOST_PATTERNS:
            if pat in txt:
                c1_fails.append(f"文档硬编码了特定宿主私有路径 {pat!r}: {p}")
        for idx, line in enumerate(txt.splitlines(), 1):
            for m in DOC_PII_RE.finditer(line):
                if m.group(1) not in SYNTHETIC_PII_NAMES:
                    c1_fails.append(f"文档包含实名员工工号-姓名 PII ({m.group(0)}): {p}:{idx}")

    checks.append(make_check("CHECK-01:TRACKED_POLLUTION_AND_PII", "零跟踪污染、宿主解耦与隐私脱敏", c1_fails, c1_warns, strict))

    # -------------------------------------------------------------------------
    # CHECK-02: Single-source & OINK derived isolation
    # -------------------------------------------------------------------------
    c2_fails: List[str] = []
    c2_warns: List[str] = []

    hugo_dirs: List[str] = []
    for p in effective:
        if posixpath.basename(p) in HUGO_CONFIG_NAMES:
            d = posixpath.dirname(p)
            if d not in hugo_dirs:
                hugo_dirs.append(d)

    has_sync_script = any(
        p.startswith("scripts/") and ("sync-oink" in p or "sync_oink" in p or "sync-docs" in p)
        for p in effective
    )

    for hdir in hugo_dirs:
        prefix = (hdir + "/") if hdir else ""
        protoignore_path = repo / (prefix + ".protoignore")
        if protoignore_path.is_file():
            ig_lines = [
                ln.strip().strip("/")
                for ln in protoignore_path.read_text(encoding="utf-8", errors="ignore").splitlines()
                if ln.strip() and not ln.strip().startswith("#")
            ]
            for forbidden in ("content", "static"):
                if forbidden in ig_lines:
                    c2_fails.append(
                        f"{prefix}.protoignore 误忽略了 {forbidden}/（会导致 proto publish 与 omarchy-doc 读不到构建期文件）"
                    )
        proto_json_path = repo / (prefix + ".proto.json")
        if proto_json_path.is_file():
            try:
                pj = json.loads(proto_json_path.read_text(encoding="utf-8"))
                pj_ignores = [str(x).strip().strip("/") for x in (pj.get("ignore") or [])]
                for forbidden in ("content", "static"):
                    if forbidden in pj_ignores:
                        c2_fails.append(f"{prefix}.proto.json ignore 误排除了 {forbidden}/")
            except Exception:
                c2_fails.append(f"{prefix}.proto.json JSON 格式无法解析")

        if has_sync_script:
            tracked_derived = [
                p
                for p in tracked
                if p.startswith((prefix + "content/", prefix + "static/"))
            ]
            if tracked_derived:
                c2_fails.append(
                    f"存在站点同步脚本但 Git 仍重复追踪了 {len(tracked_derived)} 个派生文件（示例: {tracked_derived[0]}）"
                )

    # Duplicate body check across tracked Markdown files
    body_hashes: Dict[str, str] = {}
    for p in tracked:
        if not p.endswith(".md"):
            continue
        if any(seg in TEMPLATE_PATH_SEGMENTS for seg in Path(p).parts[:-1]):
            continue
        raw = (repo / p).read_text(encoding="utf-8", errors="ignore")
        norm = normalize_body_for_dup_check(raw)
        if len(norm.encode("utf-8")) < 250:
            continue
        digest = hashlib.sha256(norm.encode("utf-8")).hexdigest()
        if digest in body_hashes:
            c2_fails.append(f"检测到重复追踪的同内容 Markdown 副本: {body_hashes[digest]} 与 {p}")
        else:
            body_hashes[digest] = p

    checks.append(make_check("CHECK-02:SINGLE_SOURCE_DERIVED_ISOLATION", "真源与构建派生严格隔离", c2_fails, c2_warns, strict))

    # -------------------------------------------------------------------------
    # CHECK-03: Always-on context & total doc budgets
    # -------------------------------------------------------------------------
    c3_fails: List[str] = []
    c3_warns: List[str] = []
    for root_agent_doc in ("AGENTS.md", "CLAUDE.md"):
        ap = repo / root_agent_doc
        if ap.is_file():
            sz = ap.stat().st_size
            if sz > budgets["always_on_hard_bytes"]:
                c3_fails.append(
                    f"{root_agent_doc} 体积 {sz} B 超出硬上限 {budgets['always_on_hard_bytes']} B（建议压缩至 <= {budgets['always_on_bytes']} B）"
                )
            elif sz > budgets["always_on_bytes"]:
                c3_warns.append(
                    f"{root_agent_doc} 体积 {sz} B 超出常驻预算 {budgets['always_on_bytes']} B"
                )

    if profile != "K" and total_doc_bytes > budgets["total_doc_bytes"]:
        c3_warns.append(
            f"全仓文档总体积 {total_doc_bytes} B 超出预算 {budgets['total_doc_bytes']} B"
        )

    checks.append(make_check("CHECK-03:ALWAYS_ON_CONTEXT_BUDGET", "常驻指令与全仓文档体积预算", c3_fails, c3_warns, strict))

    # -------------------------------------------------------------------------
    # CHECK-04: Index bijection & single-owner enum tables
    # -------------------------------------------------------------------------
    c4_fails: List[str] = []
    c4_warns: List[str] = []

    docs_readme = repo / "docs" / "README.md"
    categorized_docs = {
        p
        for p in md_files
        if p.startswith("docs/")
        and len(Path(p).parts) == 3
        and Path(p).parts[1] in CATEGORIZED_DOC_SUBDIRS
    }
    if docs_readme.is_file() and categorized_docs:
        readme_raw = docs_readme.read_text(encoding="utf-8", errors="ignore")
        indexed: Set[str] = set()
        for bang, target in MD_LINK_RE.findall(readme_raw):
            if bang == "!":
                continue
            clean = target.split("#", 1)[0].strip().lstrip("./")
            if "/" in clean and clean.endswith(".md"):
                first_seg = clean.split("/", 1)[0]
                if first_seg in CATEGORIZED_DOC_SUBDIRS:
                    indexed.add("docs/" + clean)
        unindexed = sorted(categorized_docs - indexed)
        dangling = sorted(indexed - categorized_docs)
        if unindexed:
            c4_fails.append(f"docs/README.md 漏登记 {len(unindexed)} 篇分类文档: {unindexed}")
        if dangling:
            c4_fails.append(f"docs/README.md 存在悬空分类文档链接: {dangling}")
    elif len(categorized_docs) >= 4 and not docs_readme.is_file():
        c4_warns.append("docs/ 下存在多个分类子目录但缺少总索引 docs/README.md")

    enum_tables_by_file: List[Tuple[str, Set[str]]] = []
    for p in md_files:
        if p.startswith("docs/spikes/"):
            continue
        txt = (repo / p).read_text(encoding="utf-8", errors="ignore")
        keys = set(ENUM_PK_RE.findall(txt))
        if len(keys) >= 3:
            enum_tables_by_file.append((p, keys))

    for i in range(len(enum_tables_by_file)):
        p1, k1 = enum_tables_by_file[i]
        for j in range(i + 1, len(enum_tables_by_file)):
            p2, k2 = enum_tables_by_file[j]
            overlap = sorted(k1 & k2)
            if len(overlap) >= 3:
                c4_fails.append(
                    f"枚举主键表在多处重复定义 ({p1} 与 {p2} 共享 {len(overlap)} 个主键，示例: {overlap[:3]})"
                )

    checks.append(make_check("CHECK-04:INDEX_BIJECTION_AND_ENUM_OWNERSHIP", "索引 1:1 双射与枚举表唯一宿主", c4_fails, c4_warns, strict))

    # -------------------------------------------------------------------------
    # CHECK-05: Audience lexical fence on business/product docs
    # -------------------------------------------------------------------------
    c5_fails: List[str] = []
    c5_warns: List[str] = []
    for p in md_files:
        if not any(p.startswith(bd.rstrip("/") + "/") for bd in business_dirs):
            continue
        txt = (repo / p).read_text(encoding="utf-8", errors="ignore")
        in_fence = False
        for idx, line in enumerate(txt.splitlines(), 1):
            stripped = line.strip()
            if stripped.startswith(("```", "~~~")):
                if not in_fence:
                    lang = stripped[3:].strip().lower()
                    if lang and lang != "mermaid":
                        c5_fails.append(f"业务文档禁止非 mermaid 代码块 ({lang}): {p}:{idx}")
                in_fence = not in_fence
                continue
            if m := BIZ_FLAG_RE.search(line):
                c5_fails.append(f"业务文档出现 CLI 旗标 {m.group(1)!r}: {p}:{idx}")
            if m := BIZ_FILE_RE.search(line):
                c5_fails.append(f"业务文档出现源码或配置文件名 {m.group(0)!r}: {p}:{idx}")
            if m := BIZ_PRIO_RE.search(line):
                c5_fails.append(f"业务文档出现内部排期标签 {m.group(0)!r}: {p}:{idx}")

    checks.append(make_check("CHECK-05:AUDIENCE_LEXICAL_FENCE", "业务决策视图零代码词法防线", c5_fails, c5_warns, strict))

    # -------------------------------------------------------------------------
    # CHECK-06: Temporal hygiene & frontmatter boundaries
    # -------------------------------------------------------------------------
    c6_fails: List[str] = []
    c6_warns: List[str] = []
    for p in embedded_guides:
        txt = (repo / p).read_text(encoding="utf-8", errors="ignore")
        _, has_fm, _ = parse_frontmatter(txt)
        if has_fm:
            c6_fails.append(f"运行时内嵌指南严禁包含 YAML frontmatter（会污染 CLI stdout）: {p}")

    for p in md_files:
        txt = (repo / p).read_text(encoding="utf-8", errors="ignore")
        if not p.startswith("docs/spikes/"):
            for phrase in banned_phrases:
                if phrase and phrase in txt:
                    c6_fails.append(f"现态文档残留已废弃词元 {phrase!r}: {p}")

        if posixpath.basename(p) == "architecture.md":
            for marker in ("## Unverified", "## 未验证"):
                if marker in txt:
                    tail = txt.split(marker, 1)[1]
                    next_h2 = re.search(r"(?m)^##\s+", tail)
                    sec = tail[: next_h2.start()] if next_h2 else tail
                    if re.search(r"已核验|已证实", sec):
                        c6_fails.append(f"{p} 的 {marker} 章节残留了『已核验/已证实』僵尸条目")

        if p.startswith(("docs/engineering/", "docs/research/")):
            in_fence = False
            fence_lang = ""
            fence_lines = 0
            fence_start = 1
            for idx, line in enumerate(txt.splitlines(), 1):
                s = line.strip()
                if s.startswith(("```", "~~~")):
                    if not in_fence:
                        in_fence = True
                        fence_lang = s[3:].strip().lower()
                        fence_lines = 0
                        fence_start = idx
                    else:
                        if fence_lang not in ("mermaid", "text", "txt", "") and fence_lines >= 80:
                            c6_warns.append(
                                f"工程文档内嵌了 {fence_lines} 行大段源码（易形成过期原型副本，建议改为源码链接）: {p}:{fence_start}"
                            )
                        in_fence = False
                elif in_fence:
                    fence_lines += 1

    checks.append(make_check("CHECK-06:TEMPORAL_HYGIENE_AND_FRONTMATTER", "稳态时态提纯与 Frontmatter 边界", c6_fails, c6_warns, strict))

    # -------------------------------------------------------------------------
    # CHECK-07: Structural readability & unbroken syntax
    # -------------------------------------------------------------------------
    c7_fails: List[str] = []
    c7_warns: List[str] = []
    for p in md_files:
        txt = (repo / p).read_text(encoding="utf-8", errors="ignore")
        lines = txt.splitlines()
        fm_end_idx = 0
        if lines and lines[0].strip() == "---":
            for i in range(1, len(lines)):
                if lines[i].strip() in ("---", "..."):
                    fm_end_idx = i + 1
                    break
        in_fence = False
        sec_bytes = 0
        sec_start = max(1, fm_end_idx + 1)
        for idx, line in enumerate(lines, 1):
            if idx <= fm_end_idx:
                continue
            stripped = line.strip()
            if stripped.startswith(("```", "~~~")):
                in_fence = not in_fence
                continue

            if not in_fence and re.match(r"^#{1,3}\s+", line):
                if sec_bytes > budgets["heading_section_hard_bytes"]:
                    c7_fails.append(
                        f"单标题章节体积 {sec_bytes} B 超出硬上限 {budgets['heading_section_hard_bytes']} B（需拆分子标题）: {p}:{sec_start}"
                    )
                elif sec_bytes > budgets["heading_section_bytes"]:
                    c7_warns.append(
                        f"单标题章节体积 {sec_bytes} B 超出预算 {budgets['heading_section_bytes']} B（建议补 ### 子标题）: {p}:{sec_start}"
                    )
                sec_bytes = 0
                sec_start = idx
            else:
                sec_bytes += len(line.encode("utf-8")) + 1

            if in_fence:
                continue

            if line.startswith("ightarrow"):
                c7_fails.append(f"检测到被回车切断的 LaTeX 箭头碎片 ightarrow: {p}:{idx}")
            if re.match(r"^\|[^|]*$", line):
                c7_fails.append(f"检测到未闭合的损坏 Markdown 表格行: {p}:{idx}")

            b = len(line.encode("utf-8"))
            if stripped.startswith("|"):
                if b > budgets["table_row_hard_bytes"]:
                    c7_fails.append(f"表格单行 {b} B 超出硬上限 {budgets['table_row_hard_bytes']} B: {p}:{idx}")
                elif b > budgets["table_row_bytes"]:
                    c7_warns.append(f"表格单行 {b} B 超出预算 {budgets['table_row_bytes']} B: {p}:{idx}")
            else:
                if b > budgets["prose_line_hard_bytes"]:
                    c7_fails.append(f"正文单段 {b} B 超出硬上限 {budgets['prose_line_hard_bytes']} B: {p}:{idx}")
                elif b > budgets["prose_line_bytes"]:
                    c7_warns.append(f"正文单段 {b} B 超出预算 {budgets['prose_line_bytes']} B: {p}:{idx}")

        if sec_bytes > budgets["heading_section_hard_bytes"]:
            c7_fails.append(
                f"末尾标题章节体积 {sec_bytes} B 超出硬上限 {budgets['heading_section_hard_bytes']} B: {p}:{sec_start}"
            )
        elif sec_bytes > budgets["heading_section_bytes"]:
            c7_warns.append(
                f"末尾标题章节体积 {sec_bytes} B 超出预算 {budgets['heading_section_bytes']} B: {p}:{sec_start}"
            )

    checks.append(make_check("CHECK-07:STRUCTURAL_READABILITY", "可扫读性行宽章节预算与语法完整度", c7_fails, c7_warns, strict))

    # -------------------------------------------------------------------------
    # CHECK-08: Dead links, script targets, repo paths & CI guard wiring
    # -------------------------------------------------------------------------
    c8_fails: List[str] = []
    c8_warns: List[str] = []

    make_targets: Optional[Set[str]] = None
    makefile_path = repo / "Makefile"
    if makefile_path.is_file():
        mk_txt = makefile_path.read_text(encoding="utf-8", errors="ignore")
        make_targets = set(re.findall(r"(?m)^([a-zA-Z0-9_-]+)\s*:", mk_txt))

    npm_scripts: Optional[Set[str]] = None
    pkg_json_path = repo / "package.json"
    if pkg_json_path.is_file():
        try:
            pj_data = json.loads(pkg_json_path.read_text(encoding="utf-8"))
            if isinstance(pj_data.get("scripts"), dict):
                npm_scripts = set(pj_data["scripts"].keys())
        except Exception:
            pass

    for p in md_files:
        txt = (repo / p).read_text(encoding="utf-8", errors="ignore")
        in_fence = False
        parent_dir = (repo / p).parent
        is_spike = p.startswith("docs/spikes/")

        for idx, line in enumerate(txt.splitlines(), 1):
            if line.strip().startswith(("```", "~~~")):
                in_fence = not in_fence
                continue
            if in_fence:
                continue

            line_without_code = INLINE_CODE_RE.sub("", line)
            for _, raw_target in MD_LINK_RE.findall(line_without_code):
                if raw_target.startswith(("http://", "https://", "mailto:", "#", "file://")):
                    continue
                rel_part = raw_target.split("#", 1)[0].strip()
                if not rel_part:
                    continue
                resolved = (parent_dir / rel_part).resolve()
                if not resolved.exists():
                    c8_fails.append(f"Markdown 相对链接指向不存在的路径 {raw_target!r}: {p}:{idx}")

            if is_spike:
                continue

            if make_targets is not None:
                for m in MAKE_CALL_RE.finditer(line):
                    if m.group(1) not in make_targets:
                        c8_fails.append(f"引用了不存在的 Makefile 目标 `make {m.group(1)}`: {p}:{idx}")

            if npm_scripts is not None:
                for m in NPM_RUN_RE.finditer(line):
                    if m.group(1) not in npm_scripts:
                        c8_fails.append(f"引用了不存在的 package.json 脚本 `{m.group(1)}`: {p}:{idx}")

            if profile != "K":
                for m in REPO_FILE_PATH_RE.finditer(line):
                    cand = m.group(1).rstrip(".,;:)")
                    if cand in virtual_paths or any(cand.startswith(vp.rstrip("/") + "/") for vp in virtual_paths):
                        continue
                    if not (repo / cand).exists() and not (parent_dir / cand).exists():
                        c8_fails.append(f"引用了仓库内不存在的源码/脚本路径 {cand!r}: {p}:{idx}")

    # Detect automated doc/contract guard wiring
    guard_signals = (
        "doc-guard",
        "audit-doc-governance",
        "docs-check",
        "sync-oink-docs.py --check",
        "proto space check",
        "help_contract_test",
        "repository-contracts",
    )
    ci_candidates = [
        p
        for p in effective
        if p in ("Makefile", ".cnb.yml", "package.json")
        or p.startswith((".github/workflows/", "scripts/"))
    ]
    has_doc_guard = False
    for cp in ci_candidates:
        ctxt = (repo / cp).read_text(encoding="utf-8", errors="ignore")
        if any(sig in ctxt for sig in guard_signals):
            has_doc_guard = True
            break
    if profile != "K" and len(md_files) >= 4 and not has_doc_guard:
        c8_warns.append("仓库包含 >= 4 篇文档但尚未在 Makefile / CI 中挂载自动化文档或契约对账门禁")

    checks.append(make_check("CHECK-08:DEAD_LINKS_PATHS_AND_GUARD_WIRING", "死链/脚本目标/源码路径实解与门禁接线", c8_fails, c8_warns, strict))

    counts = {"PASS": 0, "WARN": 0, "FAIL": 0}
    for chk in checks:
        counts[chk["status"]] += 1

    ratio = round(total_doc_bytes / prod_code_bytes, 3) if prod_code_bytes > 0 else None
    report: Dict[str, Any] = {
        "repo": str(repo),
        "is_git": is_git,
        "strict": strict,
        "profile": profile,
        "metrics": {
            "tracked_files": len(tracked),
            "effective_files": len(effective),
            "markdown_files": len(md_files),
            "doc_asset_files": len(doc_files),
            "embedded_guides": len(embedded_guides),
            "prod_code_bytes": prod_code_bytes,
            "total_doc_bytes": total_doc_bytes,
            "doc_to_code_ratio": ratio,
        },
        "counts": counts,
        "checks": checks,
    }
    exit_code = 1 if counts["FAIL"] > 0 else 0
    return exit_code, report


def print_human_report(report: Dict[str, Any]) -> None:
    if "error" in report:
        print(f"[ERROR] {report['error']}: {report.get('repo')}", file=sys.stderr)
        return
    m = report["metrics"]
    ratio_str = f"{m['doc_to_code_ratio']:.2f}:1" if m["doc_to_code_ratio"] is not None else "N/A (pure-doc)"
    print(f"=== Document Governance Audit ({report['repo']}) ===")
    print(
        f"Profile: {report['profile']} | Git: {report['is_git']} | Strict: {report['strict']} | "
        f"Markdown: {m['markdown_files']} | DocBytes: {m['total_doc_bytes']} B | "
        f"ProdCodeBytes: {m['prod_code_bytes']} B | Doc/Code: {ratio_str}"
    )
    print(
        f"Summary: PASS={report['counts']['PASS']} WARN={report['counts']['WARN']} FAIL={report['counts']['FAIL']}\n"
    )
    for chk in report["checks"]:
        print(f"[{chk['status']}] {chk['code']} — {chk['title']}")
        for f in chk["failures"]:
            print(f"    FAIL: {f}")
        for w in chk["warnings"]:
            print(f"    WARN: {w}")


def main(argv: Optional[Sequence[str]] = None) -> int:
    parser = argparse.ArgumentParser(
        description="Audit repository documentation architecture, hygiene, and anti-drift contracts."
    )
    parser.add_argument("--repo", default=".", help="Path to target repository (default: current directory)")
    parser.add_argument("--strict", action="store_true", help="Promote readability & budget warnings to FAIL")
    parser.add_argument("--json", action="store_true", help="Output structured JSON report")
    args = parser.parse_args(argv)

    code, report = audit_repository(Path(args.repo), strict=args.strict)
    if args.json:
        print(json.dumps(report, ensure_ascii=False, indent=2))
    else:
        print_human_report(report)
    return code


if __name__ == "__main__":
    raise SystemExit(main())
