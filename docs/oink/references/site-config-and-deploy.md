# OINK v1.9.0 站点配置与双模式部署参考

## 1. 模式 A：`proto` 托管的离线 `space` 配置蓝图

日常新建请直接运行 `proto space init <dir>` 自动生成；手工对齐现有站点时核对以下四块核心配置：

```yaml
baseURL: "https://prototype.bobocai.win/my-space/"   # public 资产用 https://pub.prototype.bobocai.win/<slug>/
title: "工程知识空间"
theme: "oink"                                        # 关键：不建 go.mod，由 proto 注入 --themesDir 缓存
defaultContentLanguage: "zh"
disableKinds: ["sitemap"]

markup:
  goldmark:
    renderer:
      unsafe: true
    parser:
      wrapStandAloneImageWithinParagraph: false
      attribute:
        block: true
    extensions:
      passthrough:
        enable: true
        delimiters:
          block: [['\[', '\]'], ['$$', '$$']]
          inline: [['\(', '\)']]

outputs:
  home: [HTML, markdown, print, LLMS, LLMSFULL, NAVJSON]
  section: [HTML, markdown, print, LLMSFULL]
  page: [HTML, markdown]

params:
  offline_search: true
  markmap: true
  plantuml:
    enable: true                                     # 严禁配 svg_image_url
  ui:
    preset: "paper"                                  # paper | slate | github | ink | news | terminal
    preset_menu: [paper, slate, github, ink, news, terminal]
    dark_mode:
      enable: true
      show_menu: true
    backlinks: true
    image_zoom: true
    docs_sidebar_root: home
    sidebar_root_enabled: true
    sidebar_expand_levels: 2
```

- 无 `data/home.yaml` 时，务必保留 `layouts/docs/home.html`（直接复用 `layouts/docs/list.html` 逻辑），否则根路径 `/` 会落入主题默认的空白 Landing 布局。

## 2. 模式 B：独立站（Hugo Module + GitHub Pages / CF Pages）

面向脱离 `proto` 独立发布的公开站点（如文档站、个人书籍、项目主页）：

### 2.1 初始化与 `hugo.yaml`

```bash
hugo mod init github.com/<owner>/<repo>
hugo mod get github.com/pgsty/oink@v1.9.0
```

`hugo.yaml` 在模式 A 的 `markup` 与 `outputs` 基础上，改用 Hugo Module 导入并按需启用多语言、Landing 首页与外网功能：

```yaml
baseURL: "https://<owner>.github.io/<repo>/"
title: "My Docs"
defaultContentLanguage: "zh"

module:
  imports:
    - path: github.com/pgsty/oink

languages:
  zh:
    languageName: "中文"
    weight: 1
    contentDir: content/zh
  en:
    languageName: "English"
    weight: 2
    contentDir: content/en

params:
  github_repo: "https://github.com/<owner>/<repo>"
  github_branch: "main"
  offline_search: true
  markmap: true
  plantuml:
    enable: true
  drawio:
    enable: true                                     # 仅独立站可用
  video_embeds: [bilibili, youtube]
  ui:
    preset: paper
    preset_menu: [paper, slate, github, ink, news, terminal]
    dark_mode: { enable: true, show_menu: true }
    compare: true                                    # 同源双语并排对照视图（Duo View）
```

- 生产构建提交 `go.mod` 与 `go.sum`（切勿提交 `go.work`）。
- 首页如需 22 种数据驱动 Landing 区块，填写 `data/home.yaml`（`sections: [...]`），不要放 `layouts/docs/home.html`。
- 需要扩展其他阅读壳时，在对应栏目 `_index.md` 设置 `type: "book"` / `"blog"` / `"expo"` / `"swagger"`。
- 定制样式新增 `assets/css/project.css`（纯 CSS，无需打包器）。

### 2.2 GitHub Pages 部署流水线要点

1. 安装 Go（解析 `go.mod`）与 Hugo Extended `>= 0.171.0`（推荐 `0.172.0+`）。
2. 构建命令保留警告可见（不设 `--panicOnWarning`）：
   ```bash
   hugo --cleanDestinationDir --gc --minify --environment production \
     --printPathWarnings --baseURL "${PAGES_URL}"
   ```
3. 将 `public/` 上传并部署至 GitHub Pages（或直接对接 Cloudflare Pages）。

## 3. 完整配置与 Schema 溯源

当需要查询未在本文中列举的小众参数（如 `blog_gallery`、`expo`、`map`、`feedback`、`giscus`、`keyboard_nav`、`page_context_menu`、`book_number`、`upstream_*` 等）时，直接读取本机已缓存的权威 JSON Schema：

- `~/.cache/prototype-manager/oink/v1.9.0/themes/oink/schema/site-params.schema.json`
- `~/.cache/prototype-manager/oink/v1.9.0/themes/oink/schema/front-matter.schema.json`
- `~/.cache/prototype-manager/oink/v1.9.0/themes/oink/schema/nav.v1.schema.json`
