---
name: proto
description: 使用 `proto` CLI 发布、检索与管理原型（`drop`）、单篇文档（`doc`）、OINK 多页知识空间（`space`）、虚拟合集、受控分享袋（`bundle`）、版本生命周期及多仓代码漂移（`garden`）。涉及发布 HTML/Markdown 到 Prototype Manager、初始化/检查 `space` 工程、检索或导出合集知识、配置 `.proto.json` / `.oink-repos.yaml` / `sanitize.toml`、或排查鉴权与脱敏门禁错误时使用。
---

# `proto` CLI 操作与契约指南

`proto` 是 Prototype Manager & HTML Knowledge Hub 的命令行客户端：本地执行多态编译（`doc`/`space` 使用 Hugo + `pgsty/oink@v1.9.0`）与 L0–L2 分级脱敏门禁，通过内容寻址（R2 CAS）原子发布至三信任域边缘网关（管理域 / 零凭据公开域 / 受控金库域）。

**凭据与密码红线**：严禁在对话回复、日志文件或持久记忆中输出 `ADMIN_API_KEY` 原文，以及 `publish --auto-password`、`share info`、`collection info`、`bundle info` 返回的明文分享密码。

## 1. 形态与工具路由

动手前先按目标形态选择正确工具，不混淆在线托管与纯离线交付：

| 场景 | 工具 / 形态 | 说明 |
| --- | --- | --- |
| 交互式 HTML 原型 / 看板 / 单文件 HTML | `proto publish ... --kind drop` | 无损直传；不可信外部抓取 HTML 务必加 `--sandbox-mode opaque` |
| 单篇 Markdown 技术文档 | `proto publish <file>.md` | 自动识别为 `doc`，临时目录用缓存 OINK 编译并自动注入 `type: "docs"` |
| 多页工程知识库 / 多仓逻辑文档空间 | `proto space init` → `proto publish` | 识别为 `space`（含 `content/` 与 `hugo.*`），配合 `.proto.json` 维护 |
| 双击 `file://` 打开的离线静态文档站 | `single-file-docs-site` Skill | 纯本地单文件交付，不走 `proto` 在线网关 |
| AI Agent 只读检索 / 读取已发布知识 | `proto mcp`（`knowledge_*` 工具） | 若当前宿主已接入 `proto` MCP，只读查知识优先用 MCP |

## 2. 环境与鉴权检查

1. **检查工具链**（仅 `doc`/`space` 需要）：`proto toolchain doctor --format json`；未缓存 OINK 时运行 `proto toolchain install`。
2. **检查登录状态**：`proto auth status --check --format json`（查看 `auth_source: "keychain" | "env" | "none"`）。
   - 交互桌面环境首次登录：`proto auth login --api-base <管理域URL>`（秘钥进系统钥匙串，配置仅存 `api_base`）。
   - 无头环境 / SSH / 遇 `KEYCHAIN_LOCKED`：通过只读环境变量 `PROTO_ADMIN_API_KEY` 传入，**不写入磁盘或 Shell 配置文件**。
   - 本地临时覆盖地址可在任意参数位置传 `--api-base <url>`。

完成标准：`auth status --check` 通过；需要编译 `doc`/`space` 时 `toolchain doctor` 返回 `ready: true`。

## 3. 高频基础操作

Agent / 脚本调用一律在任意参数位置附带 `--format json`（统一输出 `{call_id, subcommand, status, data|error, flags, meta}`，进度与告警写 `stderr`）。具体参数细节可用 `proto <子命令> --help` 现查。

### 3.1 `space` 脚手架、体检与预览

```bash
proto space init ./my-space --slug my-space --title "空间标题" [--preset paper] [--with-repos-example]
proto space check ./my-space --build          # 校验离线门禁、hugo.yaml 必填项并实编译
proto space preview ./my-space                # 启动本地 hugo server；--format json 时须加 --print-command
```

### 3.2 发布与预检（`publish`）

```bash
# 1) 本地预检（编译 + L0–L2 脱敏扫描 + 边车切块统计，不上传云端）
proto publish ./target --slug my-slug --dry-run --format json

# 2) 发布不同可见性资产（upsert 为默认模式：存在则更新，不存在则创建）
proto publish ./report.md --slug my-doc --public --collection knowledge --domain engineering --doc-type guide
proto publish ./dist --slug demo-ui --auto-password --note "首版交互原型"
proto publish ./scraped.html --slug ext-page --sandbox-mode opaque
proto publish                                 # 在含 .proto.json 的目录直接发布/更新
```

- **非破坏性更新原则**：再次 `proto publish` 更新已有资产时，**未显式传参或未写入 `.proto.json` 的可选字段会自动保留云端现值**，绝不误覆盖人工维护的 `summary_source = "human"`、分类词表或置顶状态。
- **传统 v1 兼容工作流**：`proto list`、`proto create`、`proto path set <slug> <dir>`、`proto update --slug <slug>`、`proto share enable|info|password set|password generate <slug>`、`proto delete <slug> --force`。

### 3.3 检索、合集、版本、分享袋与园丁

- **混合检索**：`proto find "<关键词或符号>" [--collection <c>] [--domain <d>] [--output summary|full] --format json`（默认 `summary` 截断片段，按需用 `--output full`）。
- **版本生命周期**：`proto release list <slug>` / `pin <slug> v<N>` / `rollback <slug> v<N>` / `purge <slug> v<N> --force`（不可抹除当前激活版，须先 `rollback`）。
- **合集与词表**：`proto collection list|info|create|update|delete|add|remove`、`proto collection taxonomy list|sync <dir>`、`proto collection export <slug> --out <dir>`（导出含 SHA-256 校验的离线静态门户）。
- **受控分享袋（`/b/{bundle_id}/`）**：`proto bundle create --title "<t>" --item <slug>:v<N> [--expires-in-hours 168]`、`proto bundle list`、`proto bundle info <id>`、`proto bundle revoke|delete <id> --force`。
- **知识园丁与代码漂移**：`proto garden drift-check [. | --slug <s>] [--fail-on-drift]`、`proto garden tag --slug <s> [--apply]`（默认只读预演，硬锁不覆盖 `summary_source=human`）、`proto garden propose [--no-ai]`、`proto garden status`。
- **版本自检与升级**：`proto version check`、`proto upgrade --yes`。

## 4. 安全与 OINK × `proto` 硬红线

1. **破坏性操作门禁**：`--format json` 模式下，执行 `delete`、`release purge`、`collection delete`、`bundle revoke`、`bundle delete`、`space init`（覆盖已存在文件）、非空 `collection export`、`upgrade` 必须显式传入 `--force` 或 `--yes`，否则返回 `CONFIRMATION_REQUIRED`。
2. **OINK × `proto` 五项硬约束**：
   - **离线缓存模式**：`proto` 托管的 `space` **不要建 `go.mod`**，在 `hugo.yaml` 写 `theme: "oink"`；存在 `go.mod` 会跳过本地 OINK 缓存并尝试联网解析。
   - **必填配置**：`hugo.yaml` 必须包含 `outputs`（含 `markdown` 与 `NAVJSON`）和 `markup.goldmark`（`renderer.unsafe: true`、`parser.attribute.block: true`、`extensions.passthrough.enable: true`）；首页放 `layouts/docs/home.html` 或 `data/home.yaml`。缺失会导致静默退化，可用 `proto space check` 提前拦截。
   - **禁止在线渲染器**：严禁在 `doc`/`space` 使用 `drawio` 短代码/开关、PlantUML `svg_image_url` 或远程 `!include`、未加白在线 `map.tiles`（触发 `OINK_EXTERNAL_DEPENDENCY_BLOCKED`）。
   - **根元数据聚合**：`space` 的 `title`/`summary`/`domains`/`doc_types`/`tags` 仅从 `content/_index.md` 提取；子页面只聚合 `verified_commits` 与 `code_anchors`。
   - **L0/L1 脱敏门禁**：私钥与令牌指纹在所有可见性下硬阻断（`SANITIZE_SECRET_BLOCKED`）；`public` 资产命中 `sanitize.toml` 私有指纹或未声明外部 CDN 硬阻断（`SANITIZE_PUBLIC_BLOCKED`，仅确定需要外链时显式加 `--allow-external-cdn`）。

## 5. 渐进披露参考

- 完整子命令参数、JSON 信封格式与语义错误码处置表：读 [references/cli-operations.md](references/cli-operations.md)
- `.proto.json`、`.protoignore`、`.oink-repos.yaml`、`sanitize.toml`、`taxonomy/*.yml` 与 `drop` 检索边车规范：读 [references/contracts-and-schemas.md](references/contracts-and-schemas.md)
- 编写 OINK v1.9.0 Markdown 组件、图表短代码、配置 `hugo.yaml` 或独立部署站点：加载 `oink` Skill
