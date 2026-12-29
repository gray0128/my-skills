# 跨语言防漂移契约单测与 OINK 单源蓝图

本文提供在治理目标仓库 Wave 4 阶段落地的四类代码↔文档双向对账单测模板、OINK 双拓扑接入配置、`.doc-governance.json` 仓库级覆盖契约及必败植错自恢复核验脚本骨架。

## 1. `.doc-governance.json` 仓库级可选配置契约

`scripts/audit-doc-governance.py` 默认零配置开箱即用。当大型工程或特殊形态仓库需要调整字节预算、声明未入库的合法构建期路径或追加废弃词黑名单时，可在目标仓库根目录放置 `.doc-governance.json`：

```json
{
  "profile": "auto",
  "budgets": {
    "always_on_bytes": 4096,
    "prose_line_bytes": 600,
    "table_row_bytes": 500,
    "heading_section_bytes": 7000,
    "total_doc_bytes": 400000
  },
  "banned_active_phrases": [
    "spec_validate",
    "data search-tags"
  ],
  "virtual_paths": [
    "docs/space/content",
    "docs/space/static"
  ],
  "business_dirs": [
    "docs/business",
    "docs/product"
  ],
  "embedded_guide_globs": [
    "internal/assets/guides/*.md"
  ]
}
```

## 2. 代码↔文档双向对账单测蓝图（按技术栈选配）

只靠 Markdown 静态扫描抓不住「代码改了旗标/依赖边/错误码但文档没改」。应在仓库自身测试套件（`go test` / `vitest` / `pytest` / `cargo test`）中按技术栈选配以下零外部依赖单测：

### 2.1 Go：包依赖 DAG 与 `architecture.md` 双向相等 + CLI 取值旗标零幻影双射

- **包依赖 DAG 对账**：在单测中执行 `go list -json ./cmd/... ./internal/...`，提取所有非测试内部依赖边 `internal/<a> -> internal/<b>`，与 `architecture.md` 声明列表做**对称差集断言**（`undeclared` 与 `stale` 均须为空），同时用三色 DFS 断言无环且无反向导入入口包。
- **取值旗标与帮助表双射**：用标准库 `go/parser` + `go/ast` 解析全局旗标分类函数（如 `isCLIValueFlag` / 脱敏白名单）中的 `case` 字符串字面量集合，断言其与子命令帮助表声明的取值型旗标集合严格相等，根除已删命令遗留的幻影旗标。
- **注意正则字符集**：匹配 CLI 旗标名时必须使用 `` `--[a-z][a-z0-9-]*` ``（不可漏写 `0-9`，否则 `--dir3`、`--http2`、`--v2` 等含数字旗标会被静默截断为前缀，形成永久漏测盲区）。

### 2.2 Python：AST 规则码 / 公开函数签名 / 环境变量与参考指南 1:1 双射

当仓库包含 Python 模块、沙箱桩或静态检查器时，用 `ast.parse`（若目标运行环境有最低版本水位线如 Python 3.8，显式传入 `feature_version=(3, 8)`）做三项双向集合断言：

```python
import ast, pathlib, re

# 1) 提取检查器抛出的全部诊断码 == 指南速查表第一列主键集合
doc_codes = set(re.findall(r"(?m)^\|\s*\x60(C[1-5]_[A-Z0-9_]+)\x60\s*\|", guide_md))
assert emitted_codes == doc_codes, f"code-only={emitted_codes - doc_codes}, doc-only={doc_codes - emitted_codes}"

# 2) 提取模块全部公开函数签名 (形参名顺序、个数、默认值) == 指南与静态检查器签名表
tree = ast.parse(module_src)
pub_funcs = {
    n.name: [a.arg for a in n.args.args]
    for n in tree.body
    if isinstance(n, ast.FunctionDef) and not n.name.startswith("_")
}

# 3) 扫描非测试源码读取的全部 <PREFIX>_* 环境变量 == 指南环境变量表主键集合
assert code_envs == doc_envs, f"code-only={code_envs - doc_envs}, doc-only={doc_envs - code_envs}"
```

### 2.3 TypeScript / Node.js：路由表、工具清单与文档登记覆盖锁

- **路由与 MCP 工具表对账**：直接导入生产路由注册表或 `toolManifest`，断言每个公开端点 / 工具名均在权威参考文档中登记，且文档未残留已下线端点。
- **OINK 原生内容覆盖锁**：采用原生 `docs/content/` 单源模式时，在 `tests/repository-contracts.test.mjs` 中枚举 `docs/content/**/*.md`（排除 `_index.md`），断言每篇文档路径均已在根 `AGENTS.md` 或 `docs/content/_index.md` 导航中显式登记。

### 2.4 Rust：`cargo metadata --no-deps` 工作区 Crate 依赖边对账

- 在集成测试中调用 `cargo metadata --no-deps --format-version 1`，提取 workspace 成员之间的 `dependencies` 集合，断言与 `architecture.md` 声明的分层依赖方向完全一致（例如 `core` 零依赖上层 `cli` / `server`）。

## 3. OINK × `proto` × `omarchy-doc` 双模式标准边界

| 维度 | 模式 A：原生单源（无根级 `type` Spec / 无 `go:embed` 指南） | 模式 B：构建期单向派生（含根级 `id/type` Spec 或内嵌纯净指南） |
| --- | --- | --- |
| 手写源文档位置 | `<space>/content/**/*.md`（直接含 Hugo frontmatter） | 仓内 `*.md`、`docs/{business,engineering,runbooks,spikes}/*.md`、`internal/**/guides/*.md` |
| 同步生成脚本 | **禁止创建** | `scripts/sync-oink-docs.py`（重写内部相对链接、剥离首行重复 `# H1`、注入 `type: "docs"` 阅读壳，并支持 `--check`） |
| Git 追踪范围 | `<space>/hugo.yaml`、`layouts/`、`.proto.json`、`content/`、`static/` | **仅追踪** `<space>/hugo.yaml`、`layouts/`、`.proto.json`、`.gitignore`、`.protoignore`（5 个骨架文件 `< 5 KiB`） |
| `<space>/.gitignore` | `public/`、`resources/`、`.hugo_build.lock` | **`content/`、`static/`**、`public/`、`resources/`、`.hugo_build.lock` |
| `<space>/.protoignore` | `public/`、`resources/`、`.hugo_build.lock`、`.DS_Store` | `public/`、`resources/`、`.hugo_build.lock`、`.DS_Store`（**严禁把 `content/` 或 `static/` 写进此处**） |
| CI 门禁命令 | `proto space check <space> --build` | `python3 scripts/sync-oink-docs.py --check` + `python3 scripts/audit-doc-governance.py --repo . --strict` |

## 4. 自恢复必败植错反例核验模板（Wave 4 准出必跑）

新增或修改门禁后，严禁仅凭「当前跑过是绿的」宣布有效；必须运行带 `try...finally` 字节级校验的自恢复植错脚本，逐一证明每把锁都能以预期差异报错：

```python
import hashlib, pathlib, subprocess

TARGETS = ["architecture.md", "docs/business/scope.md", "docs/README.md"]
ORIGINALS = {p: pathlib.Path(p).read_bytes() for p in TARGETS}
ORIG_HASHES = {p: hashlib.sha256(b).hexdigest() for p, b in ORIGINALS.items()}

def restore_all() -> None:
    for p, raw in ORIGINALS.items():
        pathlib.Path(p).write_bytes(raw)

def expect_fail(label: str, cmd: list[str], expected_substrings: list[str]) -> None:
    res = subprocess.run(cmd, capture_output=True, text=True)
    out = res.stdout + "\n" + res.stderr
    if res.returncode == 0:
        raise RuntimeError(f"[{label}] 门禁失灵：植入违规后仍返回退出码 0\n{out}")
    for needle in expected_substrings:
        if needle not in out:
            raise RuntimeError(f"[{label}] 报错原因失配：未命中预期差异 {needle!r}\n{out}")

try:
    # 示例：向业务文档植入越界旗标与配置文件名
    p = pathlib.Path("docs/business/scope.md")
    p.write_text(ORIGINALS["docs/business/scope.md"].decode() + "\n违规词元 --json 与 config.json\n")
    expect_fail(
        "CHECK-05 业务词法防线",
        ["python3", "scripts/audit-doc-governance.py", "--repo", ".", "--strict"],
        ["CHECK-05", "--json", "config.json"],
    )
    restore_all()
finally:
    restore_all()

assert ORIG_HASHES == {p: hashlib.sha256(pathlib.Path(p).read_bytes()).hexdigest() for p in TARGETS}
```
