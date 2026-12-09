---
name: oink
description: 使用 OINK (`pgsty/oink@v1.9.0`) Hugo 文档主题建站、配置 `hugo.yaml`、设计阅读壳与视觉预设，以及编写原生 Markdown 扩展组件（提示块、步骤、卡片、标签页、目录树、Mermaid/PlantUML/Markmap/ECharts/Infographic/KaTeX、字段表等）。同时覆盖 `proto` 托管离线发布模式与独立站（Hugo Module / GitHub Pages / Cloudflare Pages）模式。
---

# OINK (`v1.9.0`) 建站与写作指南

OINK 是面向工程文档的本地优先（local-first）Hugo 主题，自带 5 种阅读壳（`docs` / `book` / `blog` / `swagger` / `expo`）、6 种视觉预设（`paper` / `slate` / `github` / `ink` / `news` / `terminal`）、离线 BM25 搜索及 29 个短代码与 18 个 Render Hooks。构建仅依赖 Hugo（`>= 0.171.0`，推荐 `0.172.0+`），不需要 Node.js、npm、Sass 或 PostCSS。

## 1. 先选定运行模式

| 维度 | 模式 A：`proto` 托管（离线自包含） | 模式 B：独立站（GitHub Pages / CF Pages） |
| --- | --- | --- |
| 初始化入口 | `proto space init <dir>`（或单篇 `proto publish <file>.md`） | `pgsty/oink-starter` 或 `hugo mod init` + `hugo mod get github.com/pgsty/oink@v1.9.0` |
| 主题引入 | `hugo.yaml` 写 `theme: "oink"`，**不要建 `go.mod`** | `module.imports` 引入 `github.com/pgsty/oink`（或 `themes/oink` 子模块） |
| 首页模板 | `layouts/docs/home.html` + `params.ui.docs_sidebar_root: home` | `data/home.yaml` 驱动 Landing 页（或覆盖 `layouts/`） |
| 检索输出 | `outputs` 必须含 `markdown` 与 `NAVJSON` | 按需开启 `HTML`、`RSS`、`print`、`markdown`、`LLMS`、`LLMSFULL`、`NAVJSON` |
| 在线特性 | **严禁** `drawio`、`plantuml.svg_image_url`、PlantUML 远程 `!include`、未加白 `map.tiles`、外链 CDN | 允许按需开启 `drawio`、`map.tiles`、`video_embeds`、`giscus`、`github_repo` |
| 预览与构建 | `proto space check --build` / `proto space preview` / `proto publish` | `hugo server` / `hugo --cleanDestinationDir --gc --minify --environment production --printPathWarnings` |

## 2. 两种模式通用的底线契约

1. **必须显式写全 `markup.goldmark`**：Hugo 不会把主题模块的 `markup` 合并进站点配置。站点 `hugo.yaml` 漏掉以下三项会静默失效：
   - `renderer.unsafe: true`（`%` 容器短代码正常输出 HTML）
   - `parser.wrapStandAloneImageWithinParagraph: false` + `parser.attribute.block: true`（`{.steps}`、`{.cards}`、`{.fields}` 与块属性生效）
   - `extensions.passthrough.enable: true`（KaTeX `\(…\)`、`$$…$$`、`\[…\]` 不被 Markdown 转义破坏）
2. **绝不启用 `--panicOnWarning` / `HUGO_PANICONWARNING`**：OINK 对异常作者输入采用 `warnf` + 安全降级，开启 panic 会把局部警告升级为整站失败。
3. **纯 CSS、无 Bootstrap JS**：主题样式是纯 CSS 拼接；站点自定义样式只写 `assets/css/project.css`。主题未加载 Bootstrap JS，勿使用 `data-bs-toggle` 等属性。

## 3. 阅读壳、预设与 Frontmatter 核心键

- **整站设为 Docs 空间**：在 `content/_index.md` 写入 `type: "docs"` 与 `cascade: { type: "docs" }`。
- **高频页面 Frontmatter**：
  - `title`、`linkTitle`（侧栏短标题）、`weight`（升序排序）、`description`（页首导语）
  - `icon: "fa-solid fa-xxx"`（必须为 Font Awesome 成对 class，格式不符会触发警告或校验失败）
  - `search_keywords: [...]`、`toc_taxonomies: true|false`、`backlinks: true|false`、`image_zoom: true|false`
  - `theme_color: "#rrggbb" | false`、`annotation: true|false`、`upstream_link`（溯源署名）
- **视觉预设推荐**：`params.ui.preset: paper`，`params.ui.preset_menu: [paper, slate, github, ink, news, terminal]`，`params.ui.dark_mode: true`。

## 4. 组件选型速查（原生 Markdown 优先）

| 意图 | 推荐写法（优先） | 何时改用短代码 / 围栏 |
| --- | --- | --- |
| 提示 / 折叠 / 社交引用 | `> [!NOTE\|TIP\|IMPORTANT\|WARNING\|CAUTION\|SUCCESS\|DANGER\|QUESTION\|EXAMPLE\|QUOTE\|DETAILS\|SOCIAL]` | — |
| 操作步骤 | 有序列表 `1.` 紧跟 `{.steps}` | 步骤需要标题且进入右侧目录 → `{{% steps %}}` |
| 导航卡片 | 无序列表 `- [标题](url) — 说明` 紧跟 `{.cards}` | 需要 `icon` / `badge` / `image` → `{{< cards >}}{{< card ... >}}` |
| 选项卡切换 | 相邻代码块 / 表格 / `filetree` / `gallery` 加 `{tab="..." group="..." value="..."}` | 选项卡内含多段正文 / 列表 / 提示块 → `{{< tabs >}}{{< tab >}}` |
| 目录结构 | ```` ```filetree {title="..."} ````（`#` 对齐右侧注释列） | 需要逐字复制命令输出用普通代码块 |
| 架构图 / 导图 / 图表 | `mermaid`、`plantuml`（需 `params.plantuml.enable: true`）、`markmap`（需 `params.markmap: true`）、`echarts`、`infographic` | — |
| 公式 / 化学式 | 行内 `\(…\)`、块级 `$$…$$` 或 `\[…\]`；或 `math` / `chem` 围栏 | 需跨页编号引用 → `{{< eq num="1.1" >}}` |
| 参数说明表 | Markdown 表格紧跟 `{.fields meta="type required default"}` | 复杂嵌套/描述用 `{{< fields >}}{{< field >}}` |
| 徽章 / 快捷键 / 片段复用 | 行内 `<kbd>`（单键） | `{{< badge text="..." tone="..." >}}`、`{{< kbd "Ctrl" "K" >}}`、`{{< include file="..." >}}`、`{{< param ... >}}` |

## 5. 高频踩坑清单与渐进披露

- `{.steps}`、`{.cards}`、`{.fields}` **必须紧贴列表或表格最后一行**，中间多空一行会被 Goldmark 静默忽略并原样显示花括号。
- OINK `v1.8.0+` **已移除 `social` 短代码**，引用社交贴文一律改用 `> [!SOCIAL]` 提示块。
- OINK `v1.9.0` 依赖 Hugo `>= 0.171.0`（在 Hugo `0.170.x` 下其 `.txt` 离线搜索索引会被 HTML 转义为 `&#34;` 导致搜索崩溃）；同时避免在叶子页写裸 `../` 链接，优先写明具体同级/目标目录路径（如 `../rpeq95/`）。
- `markmap` 与 `plantuml` 默认关闭；若在文档中写了这两种围栏，务必在 `hugo.yaml` 开启 `params.markmap: true` 与 `params.plantuml.enable: true`（`proto space init` 已默认开启）。
- 大型 `markmap` 固定 300px 高，建议包进 `> [!DETAILS]` 折叠块（内部每行必须以 `>` 开头）。
- **渐进披露参考**：
  - 全量组件参数与可直接复用的代码片段：读 [references/components.md](references/components.md)
  - 两种模式完整 `hugo.yaml` 模板、多语言 Duo View、Landing 页与 GitHub Pages 部署：读 [references/site-config-and-deploy.md](references/site-config-and-deploy.md)
  - 穷举冷门配置键或 Frontmatter 键：直接按需查阅本机缓存 `~/.cache/prototype-manager/oink/v1.9.0/themes/oink/schema/{front-matter,site-params,nav.v1}.schema.json`
