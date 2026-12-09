# `proto` CLI 命令矩阵、JSON 信封与错误恢复

本参考补充 `SKILL.md` 未展开的命令细节与故障处置动作。任意参数可通过 `proto <subcommand> --help` 查询最新帮助。

## 1. 全局参数与 JSON 契约

- `--format <text|json>`、`--api-base <url>`、`--version`（`-V`）可在命令前后任意位置传入。
- `proto mcp` 例外：stdout 严格走纯 stdio JSON-RPC 2.0（支持换行符与 `Content-Length` 双分帧），不包装 `ResponseEnvelope`；`initialize` 与 `tools/list` 不触碰系统钥匙串，仅在首次 `tools/call` 时懒加载鉴权并递归剥离 `password` / `password_plaintext`。

标准成功 / 失败 JSON 信封：

```json
{
  "call_id": "call_...",
  "subcommand": "publish",
  "status": "success",
  "data": {},
  "error": null,
  "flags": {
    "severity": "normal | warning | critical",
    "suggested_attention": "..."
  },
  "meta": {
    "called_at": "2026-12-04T00:00:00Z",
    "duration_ms": 120,
    "detail_available": false,
    "detail_command": null
  }
}
```

- 默认摘要指令（`find`、`garden drift-check`、`garden propose`、`bundle list`）：当 `meta.detail_available == true` 时，按 `meta.detail_command` 按需拉取 `--output full` 或单条 `info`。

## 2. 按任务分组的常用参数

### 2.1 `proto space` 与 `proto toolchain`

| 命令 | 核心参数 | 说明 |
| --- | --- | --- |
| `proto toolchain doctor` | `--format json` | 检查本机 `hugo >= 0.171.0`（支持 `PROTO_HUGO_BIN` 覆盖）及 `pgsty/oink@v1.9.0` 缓存 |
| `proto toolchain install` | `[--force]` | 按固定 SHA-256 校验安装 `oink@v1.9.0` 到缓存目录（支持 `PROTO_CACHE_DIR`） |
| `proto space init [dir]` | `--slug`, `--title`, `--visibility`, `--preset`, `--collection`, `--domain`, `--doc-type`, `--history-visible`, `--with-repos-example`, `--force` | 生成符合离线与检索契约的完整 OINK `space` 骨架（保留已有 `.gitignore`） |
| `proto space check [dir]` | `--allow-external-cdn`, `--build` | 静态离线检查 + `hugo.yaml` 配置告警；加 `--build` 实编译并校验 `navigation.json` 与 `index.md` |
| `proto space preview [dir]` | `--bind`, `--port`, `-D/--build-drafts`, `--print-command` | 启动本地带缓存主题的 `hugo server`；`--format json` 模式下必须配 `--print-command` |

### 2.2 `proto publish`

| 参数 | 作用与默认值 |
| --- | --- |
| `[path]` | 文件（`.md`/`.html`）或目录；省略时读取当前目录 `.proto.json` |
| `-s, --slug <slug>` | 新建需符合 `^[a-z0-9][a-z0-9-]{0,62}$` 且非网关保留字；省略取 `.proto.json` 或文件名 |
| `--kind <space\|doc\|drop>` | 省略时自动识别（`.md` -> `doc`；含 `content/` + `hugo.*` -> `space`；其余 -> `drop`） |
| `--mode <upsert\|create\|update>` | 默认 `upsert` |
| `--visibility <private\|password\|public>` / `--public` | 新建默认 `private`；更新默认继承云端现值 |
| `--password <pw>` / `--auto-password` | `--password` 会自动把缺省可见性推为 `password`；`--auto-password` 生成 20 位 URL-safe 密码 |
| `--sandbox-mode <standard\|opaque>` | 不可信外源抓取单文件 HTML 选 `opaque`（`null` Origin 沙箱） |
| `--title`, `--summary`, `--attribution-source` | 显式传 `--summary` 记为 `summary_source=human`（受 AI Gardener 硬锁保护） |
| `--note`, `--pin`, `--pinned`, `--history-visible`, `--published-date` | `--pin` 置顶当前版本免受 20 版自动淘汰；`--pinned` 控制门户资产置顶 |
| `--collection`, `--domain`, `--doc-type`, `--tag`, `--keyword` | 均支持逗号分隔或重复传参 |
| `--allow-external-cdn`, `--dry-run` | `--dry-run` 仅本地预检与切块统计；`space` 配置告警在 `public` 下同样保留输出 |

### 2.3 检索、版本、合集、分享袋、园丁与维护

- **检索与内容**：
  - `proto find <query> [--collection c] [--domain d] [--doc-type dt] [--tag t] [--kind k] [--visibility v] [--limit 10] [--include-archived] [--output summary|full]`
- **版本生命周期**：
  - `proto release list <slug>`
  - `proto release pin <slug> <version> [--unpin]`
  - `proto release rollback <slug> <version>`
  - `proto release purge <slug> <version> --force`（不能直接抹除当前激活版）
- **合集与词表**：
  - `proto collection list` / `info <slug>` / `create <slug> --title <t> [--subtitle <s>] [--visibility ...]` / `update <slug> ...` / `delete <slug> --force`
  - `proto collection add <collection_slug> <artifact_slug>... [--pinned] [--sort-order n]` / `remove <collection_slug> <artifact_slug>`
  - `proto collection taxonomy list [--facet domain|doc_type|tag]` / `sync <dir> [--replace]`
  - `proto collection import-knowledge <repo_dir> [--collection knowledge] [--strip-external-fonts] [--dry-run] [--verify]`
  - `proto collection export <collection_slug> --out <dir> [--include-controlled] [--force]`
- **受控分享袋**：
  - `proto bundle create --title <t> --item <slug>[:v<N>|@<N>|@rel_<hex>]... [--expires-in-hours 168 | --expires-at <RFC3339>] [--password <pw> | --auto-password]`
  - `proto bundle list [--status all|active|expired|revoked]` / `info <bundle_id>` / `revoke <bundle_id> --force` / `delete <bundle_id> --force`
- **知识园丁**：
  - `proto garden drift-check [path | --slug <s> | --all-remote | --collection <c>] [--repos-file <file>] [--fail-on-drift] [--output summary|full]`
  - `proto garden tag --slug <s>... | --all [--apply] [--allow-new-tags] [--overwrite-frontmatter-summary]`
  - `proto garden propose [--kind drop,doc] [--days 30] [--collection <c>] [--visibility <v>] [--exclude-collected] [--min-similarity 0.72] [--max-clusters 5] [--no-ai] [--output summary|full]`
  - `proto garden status`
- **传统 v1 与工具自身**：
  - `proto create <path> --slug <s>` / `update [path] --slug <s>` / `path set|get|list|remove` / `share enable|info|password set|password generate` / `list` / `delete <slug> --force`
  - `proto version` / `proto version check` / `proto upgrade --yes`

## 3. 确定性错误码处置表

| 错误码 | 原因 | 处置动作 |
| --- | --- | --- |
| `AUTH_NOT_CONFIGURED` | 未登录或未设 `PROTO_ADMIN_API_KEY` | 桌面环境执行 `proto auth login --api-base <url>`；无头会话注入环境变量 `PROTO_ADMIN_API_KEY` |
| `KEYCHAIN_LOCKED` | macOS 钥匙串锁定或无头 SSH 拒绝交互弹窗 | 在当前会话临时设置 `PROTO_ADMIN_API_KEY=<key>` 或解锁钥匙串，**勿重试读钥匙串** |
| `CONFIRMATION_REQUIRED` | `--format json` 下破坏/覆盖命令缺少 `--force`/`--yes` | 与用户确认意图后补传 `--force`（`upgrade` 补 `--yes`） |
| `SANITIZE_SECRET_BLOCKED` | 命中 L0 私钥 / PAT / `sk-` / `AKIA` / `.git/config` | 清理或移出敏感文件（必要时加入 `.protoignore`），重新预检；不可绕过 |
| `SANITIZE_PUBLIC_BLOCKED` | `public` 资产命中 `sanitize.toml` 私有指纹或未放行外链 CDN | 脱敏替换为通用示例，或改用 `--visibility password|private`；确需保留外链才加 `--allow-external-cdn` |
| `OINK_EXTERNAL_DEPENDENCY_BLOCKED` | 命中 `drawio`、`plantuml.svg_image_url`、远程 `!include` 或未加白 `map.tiles` | 移除外部依赖改用内置 WASM 渲染；地图瓦片仅在允许外链时加白或传 `--allow-external-cdn` |
| `HUGO_NOT_FOUND` / `HUGO_VERSION_TOO_OLD` | 未找到 Hugo 或版本 `< 0.171.0` | 按 `error.suggested_action` 安装/升级 Hugo Extended，或用 `PROTO_HUGO_BIN` 指定路径 |
| `OINK_SEARCH_INDEX_INVALID` | 编译产出的 `offline-search-*.json` 含 `&#34;` 转义残留或 JSON 非法 | 升级本机 Hugo 至 `>= 0.171.0`（推荐 `0.172.0+`）后重跑 `proto space check --build` |
| `OINK_CHECKSUM_MISMATCH` | 下载的 OINK v1.9.0 压缩包 SHA-256 校验不匹配 | 检查网络劫持/环境变量 `PROTO_OINK_ARCHIVE_URL` 后跑 `proto toolchain install --force` |
| `SPACE_NOT_VALID` | 目标目录缺 `content/` 或 `hugo.*` 配置文件 | 运行 `proto space init <dir>` 或切换至 `space` 根目录 |
| `DRIFT_DETECTED` | `--fail-on-drift` 模式下检测到代码锚点修改/重命名/删除或映射失效 | 运行 `proto garden drift-check --output full` 核对变更，更新文档与 `verified_commits` |
| `BLOB_BEING_PURGED` | 上传块恰巧撞上服务端两阶段 `purge` 删除锁（`retryable: true`） | CLI 会自动退避重传；若仍失败直接重试 `publish` |
| `INTERACTIVE_COMMAND_NOT_SUPPORTED` | `--format json` 下直接调用 `proto space preview` | 补传 `--print-command` 获取可执行 `hugo server` 命令 |
