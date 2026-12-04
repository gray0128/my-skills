# 跨文件契约与配置 Schema 参考

本参考汇总 `--help` 无法直接看到的 `.proto.json`、`.protoignore`、`.oink-repos.yaml`、`sanitize.toml`、词表 YAML 与 `drop` 检索边车规范。

## 1. `.proto.json`（项目级发布声明）

置于项目根目录（或单文件同目录），执行 `proto publish`（省略路径或字段）与 `proto update` 时自动加载：

```json
{
  "slug": "edge-gateway",
  "kind": "space",
  "path": ".",
  "title": "边缘网关逻辑空间",
  "summary": "跨仓库路由与权限校验设计说明",
  "attribution_source": "internal-architecture",
  "visibility": "password",
  "sandbox_mode": "standard",
  "published_date": "2026-12-03",
  "pinned": false,
  "history_visible": true,
  "collections": ["knowledge"],
  "domains": ["engineering"],
  "doc_types": ["reference"],
  "tags": ["gateway", "auth"],
  "keywords": ["resolveHostSurface", "cas"],
  "verified_commits": {
    "service-a": "77260fa1"
  },
  "code_anchors": [
    {
      "repo": "service-a",
      "path": "src/gateway/router.js",
      "doc_path": "architecture/router.md",
      "verified_commit": "77260fa1"
    }
  ],
  "ignore": ["drafts/", "public/", "resources/", ".hugo_build.lock"]
}
```

- **字段优先级**：命令行标志 > `.proto.json` > Markdown Frontmatter（列表型字段如 `domains`/`doc_types`/`tags`/`keywords` 与 `verified_commits`/`code_anchors` 会合并去重）。
- **更新保留规则**：在更新已有项目时，`.proto.json` 中省略的可选字段（`None`）**不会**发往服务端，从而保留 D1 中的已有摘要（如 `summary_source = "human"`）、分类与置顶标志。

## 2. `.protoignore` 与默认忽略清单

CLI 收集文件时先应用内置忽略规则，再叠加 `.protoignore` 与 `.proto.json` 的 `ignore[]`：

- **默认跳过目录**：`.git/`、`node_modules/`、`target/`、`__pycache__/`、`.cloudflare/`、顶层保留路径 `__proto/`。
- **默认跳过文件**：`.DS_Store`、`.protoignore`、`.proto.json`、`.oink-repos.yaml` / `.yml`、`.gitignore`、`.env`、`.env.*`（仅保留 `.env.example`）、`*.pem`、`*.key`、`*.p12`、`*.sqlite*`。
- **注意**：`hugo` 输出目录 `public/`、`resources/`、`.hugo_build.lock` 建议显式写入 `.protoignore` 与 `.gitignore`，避免源码目录污染或重复扫描。

## 3. 多仓代码锚点协议（`.oink-repos.yaml` & Frontmatter）

面向分析多个只读源码仓的 `doc` 或 `space`：

1. 在文档仓库或外层工作区放置 `.oink-repos.yaml`（或 `.yml`，`proto garden drift-check` 从目标目录逐级向上查找，或用 `--repos-file` 指定；务必加入 `.gitignore` 与 `.protoignore`）：

```yaml
repos:
  service-a: ../service-a
  service-b: /abs/path/to/service-b
```

2. 在 Markdown Frontmatter 声明锚定的提交与只读文件路径：

```yaml
---
title: "权限校验链路"
verified_commits:
  service-a: "77260fa1"
code_anchors:
  - repo: "service-a"
    path: "src/auth/policy.rs"
---
```

3. **Space 聚合规则**：
   - `title`、`summary`/`description`、`attribution_source`、`published_date`、`domains`、`doc_types`、`tags`、`keywords` **仅从根 `content/_index.md` 读取**，子页面不会覆盖空间级元数据。
   - 全部子页面的 `verified_commits` 与 `code_anchors` 会自动汇总（子锚点缺失 `doc_path`/`verified_commit` 时由编译器按相对路径与本页/根页 `verified_commits` 自动补齐）。

## 4. 本地脱敏词表（`~/.config/prototype-manager/sanitize.toml`）

支持 TOML 六项配置（优先读取 `$XDG_CONFIG_HOME/prototype-manager/sanitize.toml`）：

```toml
usernames = ["alice"]
hostnames = ["dev-mac.local"]
internal_domains = ["corp.internal"]
private_ips = ["10.20.30.40"]
forbidden_literals = ["SECRET_PROJECT_CODENAME"]
allowed_tile_hosts = ["tile.example.org"]
```

- **L0（全可见性硬阻断）**：私钥头、`ghp_`、`github_pat_`、`sk-`、`AKIA...`、`xox[baprs]-`、`.git/config`。
- **L1（仅 `public` 硬阻断）**：命中 `sanitize.toml` 精确私有指纹（自动豁免 RFC 保留示例域名 `example.com`/`.org`/`.net` 与保留网段 `192.0.2.0/24`、`198.51.100.0/24`、`203.0.113.0/24`）或未加白外部 CDN（`fonts.googleapis.com`、`fonts.gstatic.com`、`cdn.jsdelivr.net`、`unpkg.com`、`cdnjs.cloudflare.com`）。
- **L2（`password` / `private` 告警）**：命中上述私有指纹或泛化私网 IP（`10.*` / `172.16-31.*` / `192.168.*` / `100.64-127.*`）/ `/Users/...` / `/home/...`（自动豁免 Emscripten `/home/web_user`），输出警告但放行。

## 5. `drop` 交互式 HTML 检索边车规范

面向非 Markdown 的前端原型 / `archify` / 可视化 HTML（`kind = "drop"`），按以下优先级提取检索切片（单块 `<= 1200` 字符）：

1. **同目录 Markdown 边车（最高优）**：
   - 单文件 `board.html` -> 同目录 `board.index.md`；
   - 目录产物 -> 目录根 `.index.md` 或 `index.md`。
2. **HTML 内联显式槽位**：
   ```html
   <script type="text/plain" data-proto-index>
   # 页面标题
   核心功能与符号 `renderTopology` 说明...
   </script>
   ```
3. **静态可见文本受控兜底**：剥离 `<script>`/`<style>`/`<svg>`/`<nav>`/`<footer>` 后，若可见非空白字符 `< 300`（如纯画布或数据全在 JS 对象中），强制设为 `index_mode = "metadata_only"`，仅索引 `title`、`summary`、分类词条与 `note`。

## 6. 受控分类词表目录（`proto collection taxonomy sync`）

目录内放置 `domains.yml`、`types.yml`、`tags.yml`（结构一致，供 `/c/{collection}` 二维筛选使用）：

```yaml
- id: engineering
  label: 工程架构
  sort_order: 10
- id: ai-agents
  label: AI Agent
  sort_order: 20
```

同步命令：`proto collection taxonomy sync ./taxonomy [--replace]`（`--replace` 会清理远端未出现在当前 YAML 中且属于本次同步维度的旧词条）。
