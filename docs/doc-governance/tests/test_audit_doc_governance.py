import importlib.util
from pathlib import Path
import subprocess
import tempfile
import unittest

SCRIPT_PATH = Path(__file__).resolve().parents[1] / "scripts" / "audit-doc-governance.py"
spec = importlib.util.spec_from_file_location("audit_doc_governance", SCRIPT_PATH)
assert spec and spec.loader
mod = importlib.util.module_from_spec(spec)
spec.loader.exec_module(mod)


def write(root: Path, rel: str, content: str) -> None:
    target = root / rel
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(content, encoding="utf-8")


def seed_prod_code(root: Path, size_bytes: int = 25000) -> None:
    body = "package core\n" + ("// deterministic kernel logic line\n" * (size_bytes // 34))
    write(root, "internal/core/engine.go", body)


class AuditDocGovernanceTests(unittest.TestCase):
    def test_refuses_missing_or_empty_directory(self) -> None:
        code, report = mod.audit_repository(Path("/tmp/non-existent-doc-gov-repo-99999"))
        self.assertEqual(code, 2)
        self.assertEqual(report["error"], "INVALID_REPO_PATH")

        with tempfile.TemporaryDirectory() as tmp:
            code2, report2 = mod.audit_repository(Path(tmp))
            self.assertEqual(code2, 2)
            self.assertEqual(report2["error"], "EMPTY_OR_UNREADABLE_REPO")

    def test_clean_multi_audience_repo_passes_strict_mode(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            seed_prod_code(root)
            write(root, "Makefile", "guard:\n\tpython3 scripts/doc-guard.py\n")
            write(root, "scripts/doc-guard.py", "# guard\n")
            write(root, "README.md", "# Demo CLI\n\n详见 [总索引](docs/README.md) 与 `make guard`。\n")
            write(root, "AGENTS.md", "# AGENTS.md\n\n核心安全红线与单向依赖契约。\n")
            write(
                root,
                "architecture.md",
                "---\nid: demo-arch\ntype: architecture-design\n---\n\n# 架构\n\n## Unverified\n\n1. 待内网联调核验网关超时表现。\n",
            )
            write(root, "internal/assets/guides/workflow.md", "# 标准作业流\n\n执行 `make guard` 校验工程。\n")
            write(
                root,
                "docs/README.md",
                "# 文档索引\n\n- [业务范围](business/scope.md)\n- [协议参考](engineering/protocol.md)\n",
            )
            write(
                root,
                "docs/business/scope.md",
                "# 业务范围与治理边界\n\n系统坚持人工审批发布原则。\n\n```mermaid\nflowchart LR\n  A[\"起草\"] --> B[\"审批\"]\n```\n",
            )
            write(
                root,
                "docs/engineering/protocol.md",
                "# 通信协议参考\n\n核心实现见 `internal/core/engine.go`。\n",
            )

            code, report = mod.audit_repository(root, strict=True)
            self.assertEqual(code, 0, msg=report)
            self.assertEqual(report["profile"], "E")
            self.assertEqual(report["counts"]["FAIL"], 0)
            self.assertEqual(report["counts"]["WARN"], 0)

    def test_clean_native_oink_single_source_repo_passes(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            seed_prod_code(root)
            write(root, "Makefile", "docs-check:\n\tproto space check docs --build\n")
            write(root, "README.md", "# Service\n\n运行 `make docs-check`。\n")
            write(root, "docs/hugo.yaml", 'title: "Service Docs"\ntheme: "oink"\n')
            write(root, "docs/.proto.json", '{"slug": "svc-docs", "kind": "space", "ignore": ["public/"]}\n')
            write(root, "docs/.protoignore", "public/\nresources/\n")
            write(root, "docs/content/_index.md", "---\ntitle: 首页\n---\n\n服务首页说明。\n")
            write(root, "docs/content/runtime.md", "---\ntitle: 运行逻辑\n---\n\n核心引擎位于 `internal/core/engine.go`。\n")

            code, report = mod.audit_repository(root, strict=True)
            self.assertEqual(code, 0, msg=report)

    def test_catches_tracked_pollution_host_paths_and_pii(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            seed_prod_code(root)
            write(root, "docs/test/archive.rar", "binary")
            write(root, "docs/sub/AGENTS.md", "# nested\n")
            write(root, "README.md", "# Demo\n\n路径 ~/.thinkrail/delegation/x.json 负责人 171461-陈某。\n")

            code, report = mod.audit_repository(root)
            self.assertEqual(code, 1)
            by_code = {c["code"]: c for c in report["checks"]}
            c1 = by_code["CHECK-01:TRACKED_POLLUTION_AND_PII"]
            self.assertEqual(c1["status"], "FAIL")
            joined = "\n".join(c1["failures"])
            self.assertIn("docs/test/archive.rar", joined)
            self.assertIn("docs/sub/AGENTS.md", joined)
            self.assertIn("~/.thinkrail/", joined)
            self.assertIn("171461-陈某", joined)

    def test_catches_oink_protoignore_content_and_tracked_derived_duplicates(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            subprocess.run(["git", "init", "-q"], cwd=root, check=True)
            seed_prod_code(root)
            shared_body = "# 架构说明\n\n" + ("这是一段超过两百五十字节的完整技术架构规范正文内容，用于检测重复入库的镜像副本。" * 4) + "\n"
            write(root, "architecture.md", shared_body)
            write(root, "scripts/sync-oink-docs.py", "# generator\n")
            write(root, "docs/space/hugo.yaml", 'theme: "oink"\n')
            write(root, "docs/space/.protoignore", "public/\ncontent/\n")
            write(root, "docs/space/content/specs/architecture.md", "---\ntitle: 架构说明\n---\n\n" + shared_body)
            subprocess.run(["git", "add", "-A"], cwd=root, check=True)

            code, report = mod.audit_repository(root)
            self.assertEqual(code, 1)
            by_code = {c["code"]: c for c in report["checks"]}
            c2 = by_code["CHECK-02:SINGLE_SOURCE_DERIVED_ISOLATION"]
            self.assertEqual(c2["status"], "FAIL")
            joined = "\n".join(c2["failures"])
            self.assertIn(".protoignore 误忽略了 content/", joined)
            self.assertIn("重复追踪了", joined)
            self.assertIn("同内容 Markdown 副本", joined)

    def test_catches_orphan_doc_and_duplicate_enum_tables(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            seed_prod_code(root)
            enum_table = "| 码 | 说明 |\n| --- | --- |\n| `ERR_AUTH_01` | a |\n| `ERR_AUTH_02` | b |\n| `ERR_AUTH_03` | c |\n"
            write(root, "docs/README.md", "# 索引\n\n- [存在](engineering/a.md)\n- [悬空](engineering/missing.md)\n")
            write(root, "docs/engineering/a.md", "# A\n\n" + enum_table)
            write(root, "docs/engineering/orphan.md", "# Orphan\n\n" + enum_table)

            code, report = mod.audit_repository(root)
            self.assertEqual(code, 1)
            by_code = {c["code"]: c for c in report["checks"]}
            c4 = by_code["CHECK-04:INDEX_BIJECTION_AND_ENUM_OWNERSHIP"]
            self.assertEqual(c4["status"], "FAIL")
            joined = "\n".join(c4["failures"])
            self.assertIn("docs/engineering/orphan.md", joined)
            self.assertIn("docs/engineering/missing.md", joined)
            self.assertIn("枚举主键表在多处重复定义", joined)

    def test_catches_business_lexical_violations(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            seed_prod_code(root)
            write(
                root,
                "docs/business/plan.md",
                "# 业务方案\n\n本期 P0 支持 `--json` 参数并读取 `model.json`。\n\n```python\nprint(1)\n```\n",
            )

            code, report = mod.audit_repository(root)
            self.assertEqual(code, 1)
            by_code = {c["code"]: c for c in report["checks"]}
            c5 = by_code["CHECK-05:AUDIENCE_LEXICAL_FENCE"]
            self.assertEqual(c5["status"], "FAIL")
            joined = "\n".join(c5["failures"])
            self.assertIn("--json", joined)
            self.assertIn("model.json", joined)
            self.assertIn("P0", joined)
            self.assertIn("python", joined)

    def test_catches_embedded_guide_frontmatter_and_verified_zombie_in_unverified(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            seed_prod_code(root)
            write(root, "internal/assets/guides/workflow.md", "---\ntitle: bad\n---\n\n# 指南\n")
            write(root, "architecture.md", "# 架构\n\n## Unverified\n\n- 某接口字段（2026-12-29 已证实通过）。\n")

            code, report = mod.audit_repository(root)
            self.assertEqual(code, 1)
            by_code = {c["code"]: c for c in report["checks"]}
            c6 = by_code["CHECK-06:TEMPORAL_HYGIENE_AND_FRONTMATTER"]
            self.assertEqual(c6["status"], "FAIL")
            joined = "\n".join(c6["failures"])
            self.assertIn("YAML frontmatter", joined)
            self.assertIn("僵尸条目", joined)

    def test_catches_broken_latex_unclosed_table_and_strict_long_line(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            seed_prod_code(root)
            long_line = "超长墙式段落" * 40  # > 600 UTF-8 bytes
            write(root, "README.md", f"# 标题\n\nightarrow$ 断裂箭头\n| 未闭合表格行\n\n{long_line}\n")

            code, report = mod.audit_repository(root, strict=True)
            self.assertEqual(code, 1)
            by_code = {c["code"]: c for c in report["checks"]}
            c7 = by_code["CHECK-07:STRUCTURAL_READABILITY"]
            self.assertEqual(c7["status"], "FAIL")
            joined = "\n".join(c7["failures"])
            self.assertIn("ightarrow", joined)
            self.assertIn("未闭合", joined)
            self.assertIn("正文单段", joined)

    def test_catches_dead_links_missing_make_targets_and_ghost_code_paths(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            seed_prod_code(root)
            write(root, "Makefile", "build:\n\t@echo ok\n")
            write(
                root,
                "README.md",
                "# 说明\n\n见 [缺失文档](docs/nope.md)，运行 `make ghost-target`，修改 `internal/core/ghost.go`。\n"
                "反引号内语法示例 `[不触发](should-ignore.md)` 应忽略。\n",
            )

            code, report = mod.audit_repository(root)
            self.assertEqual(code, 1)
            by_code = {c["code"]: c for c in report["checks"]}
            c8 = by_code["CHECK-08:DEAD_LINKS_PATHS_AND_GUARD_WIRING"]
            self.assertEqual(c8["status"], "FAIL")
            joined = "\n".join(c8["failures"])
            self.assertIn("docs/nope.md", joined)
            self.assertNotIn("should-ignore.md", joined)
            self.assertIn("make ghost-target", joined)
            self.assertIn("internal/core/ghost.go", joined)

    def test_multi_backtick_inline_code_and_yaml_frontmatter_do_not_false_trigger(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            long_desc = "技能说明" * 80  # > 600 B inside YAML frontmatter description
            write(
                root,
                "docs/demo-skill/SKILL.md",
                f'---\nname: demo-skill\ndescription: "{long_desc}"\n---\n\n'
                "# Demo\n\n| 围栏 | 语法 |\n| --- | --- |\n"
                "| ```` ```gallery ```` | 每行 `![alt](src)` 示例 |\n",
            )
            write(root, "docs/demo-skill/scripts/helper.py", "# ~/.thinkrail/ pattern inside python code\n")
            write(root, "README.md", "# Skills\n\n- [demo](docs/demo-skill/SKILL.md)\n")
            write(root, "AGENTS.md", "# AGENTS\n")

            code, report = mod.audit_repository(root, strict=True)
            self.assertEqual(code, 0, msg=report)
            self.assertEqual(report["profile"], "K")


if __name__ == "__main__":
    unittest.main()
