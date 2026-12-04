# OINK v1.8.0 组件与原生 Markdown 语法参考

以下语法均已对照 `pgsty/oink@v1.8.0` 模板与测试站点核验。

## 1. 提示块、折叠块与社交引用（Callouts）

支持 11 种标准类型（不区分大小写）：`NOTE`、`TIP`、`IMPORTANT`、`WARNING`、`CAUTION`、`SUCCESS`、`DANGER`、`QUESTION`、`EXAMPLE`、`QUOTE`、`DETAILS`，以及 `SOCIAL`。

```markdown
> [!WARNING] 构建前检查
> 可选自定义标题支持行内 `code` 与链接；也可加 `{icon="fa-solid fa-rocket"}` 覆盖图标。

> [!DETAILS] 点击展开详细架构图
> 折叠块内放多行内容或代码块时，**每一行都必须以 `>` 开头**：
> ```mermaid
> flowchart LR
>   A --> B
> ```

> [!SOCIAL] Ada Lovelace `@ada`
> 引用社交贴文正文，可嵌套图片或 `gallery`。
{avatar="avatars/ada.jpg" date="2026-02-15" url="https://x.com/..." platform="x"}
```

- `SOCIAL` 的 `platform` 支持：`x`、`bluesky`、`mastodon`、`threads`、`weibo`、`zhihu`、`telegram`、`linkedin`、`none`。

## 2. 步骤（`{.steps}` / `steps`）

```markdown
1. 第一步说明

   ```bash
   proto space check . --build
   ```

1. 第二步说明
{.steps}
```

- **紧贴规则**：`{.steps}` 必须紧贴列表最后一行，中间不能有空行。
- 需要步骤自带标题且进入右侧目录（TOC）时，用短代码 `{{% steps variant="compact" %}}` 包裹标题（`variant` 仅支持 `compact`）。

## 3. 卡片（`{.cards}` / `cards` + `card`）

```markdown
- [快速开始](guide/getting-started/) — 了解目录结构与校验步骤
- [发布指南](guide/publish/) — 查看可见性与脱敏门禁
{.cards}
```

- 仅认无序列表（`-`/`*`/`+`），紧贴末尾加 `{.cards}`；多段描述用松散列表（列表项间空行，末尾 `{.cards}` 仍紧贴最后一段）。
- 需要图标、徽章、图片时用短代码（`title` 必填，`icon` 必须是一对 `fa-* fa-*` class）：

```markdown
{{< cards >}}
{{< card title="离线检索" link="/docs/search/" icon="fa-solid fa-magnifying-glass" badge="内置" >}}
支持 BM25 词法匹配与 `Cmd+K` 命令面板。
{{< /card >}}
{{< /cards >}}
```

- `cards` 可选 `variant="list"`；`card` 支持属性：`title`、`link`、`icon`、`badge`、`image`、`image_alt`、`decorative`。

## 4. 标签页（`{tab=}` / `tabs` + `tab`）

相邻代码块、表格、`filetree`、`gallery` 直接加属性即可组成标签页（`group` 只需写在第一块，`value` 须匹配 `^[a-z0-9][a-z0-9_-]*$`，支持同组联动与 URL hash 直达）：

````markdown
```bash {tab="macOS" group="os" value="macos"}
brew install hugo
```
```bash {tab="Linux" value="linux"}
curl -fsSL ... | tar -xz -C "$HOME/.local/bin" hugo
```
````

需要在一个面板里放多段正文、列表或提示块时，使用容器短代码：

```markdown
{{< tabs group="pkg" default="pnpm" label="选择包管理器" >}}
{{< tab label="npm" value="npm" >}}
`npm install` 后运行测试。
{{< /tab >}}
{{< tab label="pnpm" value="pnpm" >}}
`pnpm install` 后运行测试。
{{< /tab >}}
{{< /tabs >}}
```

## 5. 代码块与文件树（`filetree`）

- 代码围栏常用属性：`{title="文件名"}` / `{filename="..."}`、`{hl_lines="2-4"}`、`{linenos=true}`、`{copy=true|false}`、`{collapse=true}`（注：`title` 与 `filename` 互斥）。
- 文件树支持 `#` 对齐注释列、目录结尾 `/` 及直接粘贴 `tree` 命令输出：

````markdown
```filetree {title="空间目录" wrap=true}
- content/          # Markdown 文档真源
  - _index.md       # 根元数据与 cascade
- hugo.yaml         # 站点配置
```
````

## 6. 图表、数学与画廊

| 围栏 / 语法 | 启用条件 / 属性 | `proto` 离线模式注意事项 |
| --- | --- | --- |
| ```` ```mermaid ```` | 内置随需加载 | 完全离线可用 |
| ```` ```plantuml ```` | `params.plantuml.enable: true` | 本地 WASM 渲染；**严禁**配置 `svg_image_url` 或写远程 `!include` |
| ```` ```markmap ```` | `params.markmap: true` | 完全离线可用；固定 300px 高，大图建议包进 `> [!DETAILS]` |
| ```` ```echarts {height="360px" theme="..." full=true} ```` | 内置随需加载，正文写 YAML 或 JSON | 勿内联 JS 回调（仅允许 `$fn:<name>` 桥接） |
| ```` ```infographic {height="480px" full=true} ```` | 内置随需加载，正文写 Infographic DSL | 完全离线可用 |
| ```` ```gallery ```` | 每行 `![alt](src) # 可选说明` | 图片请放页面包或 `static/`，勿引外部图床 |
| `\(…\)`、`$$…$$`、`\[…\]`、`math`、`chem` | 需启用 `markup.goldmark.extensions.passthrough` | 构建期 KaTeX 直出 HTML+MathML，零运行时 JS |
| ```` ```map {caption="..." route=true zoom=15 height="420px"} ```` | `params.map.enable: true` + `tiles` | `proto` 默认拦截未加白 `tiles` URL |
| ```` ```drawio ```` / `{{< drawio >}}` | `params.drawio.enable: true` | **仅独立站可用**，`proto` 硬阻断 |

## 7. 参数表、行内组件、OpenAPI 与 Book 交叉引用

- **参数表（`{.fields}` 或 `fields`/`field`）**：
  ```markdown
  | 参数 | 类型 | 必填 | 默认值 | 说明 |
  | --- | --- | --- | --- | --- |
  | `slug` | string | 是 | | 唯一短链标识 |
  {.fields meta="type required default"}
  ```
  或短代码：`{{< fields label="请求参数" >}}{{< field name="slug" type="string" required=true default="-" >}}说明{{< /field >}}{{< /fields >}}`。
- **行内徽章与快捷键**：
  - `{{< badge text="Beta" tone="info" link="/changelog/" >}}`（`tone` 可选：`neutral` | `info` | `success` | `warning` | `danger`）
  - `{{< kbd "Ctrl" "K" >}}`（位置参数传键名）
- **文件复用与参数读取**：
  - `{{< include file="snippets/note.md" >}}`（解析顺序：页面资源 → `assets/` → `content/`；禁止 `..`）
  - `{{< include file="config/sample.yaml" code=true lang="yaml" >}}`
  - `{{< param version >}}`（按页 frontmatter → site `params` 回退）
- **OpenAPI**：`{{< swagger src="/openapi.yaml" >}}`（命名参数 `src`）或 `{{< redoc "/openapi.yaml" >}}`（位置参数）。
- **Book 编号引用**（`fig` / `tbl` / `eq` / `eg` / `xref`）：
  - `{{< fig num="1.1" src="arch.png" caption="系统拓扑" >}}`
  - `{{< tbl num="1.1" caption="端口表" >}}...{{< /tbl >}}`
  - `{{< eq num="1.1" >}}$$E=mc^2$${{< /eq >}}`
  - `{{< eg num="1.1" caption="示例" >}}...{{< /eg >}}`（或代码块属性 `{num="1.1" caption="示例"}`）
  - 交叉引用：`{{< xref fig="1.1" [page="/docs/arch"] >}}`
