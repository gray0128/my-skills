# 抓取细节、已知边界与验证记录

本文补充 `scripts/clip-import.mjs` 的页面提取规则、图片处理细则、已知边界与验证基线。

## 1. HTML → Markdown 转换细节

- **覆盖标签**：`p`、`h1`–`h6`、`strong`/`b`、`em`/`i`、`code`、`a`、`img`、`br`、`hr`、`blockquote`、`ul`/`ol`（`li`）、`pre`、`.x-article-code`、`table`（自动生成表头分隔行）。
- **跳过噪声节点**：`SCRIPT`、`STYLE`、`NOSCRIPT`、`IFRAME`、`VIDEO`、`AUDIO`、`SVG`、`CANVAS`、`BUTTON`、`FORM`、`INPUT`、`SELECT`、`TEXTAREA`、`NAV`、`FOOTER`、`USE`、`PATH`。
- **首尾空白保留**：X 常把词间空格包裹在 `<b><strong> </strong></b>` 内。`wrap()` 提取正则 `/^(\s*)([\s\S]*?)(\s*)$/` 并把前后空白放回 `**...**`、`*...*` 或 `[...](url)` 外侧，防止相邻单词粘连，同时折叠嵌套同族标签（如 `<b><strong>...</strong></b>`）。
- **NBSP 清理**：文本节点与代码块（`<pre>` / `.x-article-code`）统一把 `\u00a0` 替换为普通半角空格，解决微信公众号用 `&nbsp;` 缩进导致复制代码失败的问题。

## 2. 平台提取与图片细则

### X（`x.com` / `twitter.com`）

- **结构定位**：新版 X 移除 `data-testid`，以页面第一个 `article` 为作用域，标题取 `h1`。
- **X Article 完整性**：正文必须整取 `.x-article-body`。实测 X Article 常被拆分为多个顶层子块（段落段 + `.x-article-code` 代码块 + 段落段），若仅取「首个 `<p>` 的最近 `div`」，会在第一块结尾静默截断（实测曾将 11136 字符截成 7572 字符、14 张图漏剩 10 张）。
- **代码块**：`.x-article-code` 外层包含语言标签和复制按钮，提取时只取内部 `<pre>` 生成 Markdown 围栏。
- **普通推文回退**：不存在 `.x-article-body` 与 `<p>` 时，取作用域内 `[class*="whitespace-pre-wrap"]` 文本块，图片仅过滤 `twimg.com/media/`。
- **日期兜底**：X 页面常不渲染 `<time datetime>`，此时从 URL `/status/<id>` 的 snowflake ID 右移 22 位加上 Twitter Epoch（`1288834974657`）推算 UTC 日期。
- **图片候选降级**：`pbs.twimg.com` 按 `name=orig` → `large` → `medium` → 原始 URL 依次尝试；若 `pathname` 已含扩展名（如 `.jpg`/`.png`），不再追加 `format=` 参数，否则上游返回 404。

### 微信公众号（`mp.weixin.qq.com`）

- **DOM 选择器**：正文 `#js_content`（缺失则报错退出，提示文章被删、需登录或风控拦截），标题 `#activity-name`，作者 `#js_name`（回退 `#meta_content .rich_media_meta_text` 与 `meta[name="author"]`），发布时间 `#publish_time`（回退 `article:published_time`，支持中文日期 `YYYY 年 M 月 D 日` 解析）。
- **图片防盗链与类型校正**：图片优先读取 `data-src` / `data-original` / `data-actualsrc`；`page.fetch` 在同页上下文发起请求自动携带 Cookie 与 Referer，绕开 `mmbiz` 防盗链 403；同时根据响应 `content-type` 重命名真实扩展名（解决 `/sz_mmbiz_png/<hash>/640` 无后缀被猜成 `.jpg` 的问题）。

### 普通网页

- **DOM 与元信息**：正文依次回落 `article` → `main` → `body`；标题取 `og:title` 或 `document.title`；作者取 `meta[name="author"]`；发布时间取 `article:published_time` 或 `time[datetime]`。

### 图片容错与体积控制

- 落盘后若文件大小为 `0` 字节或所有候选 URL 均失败：立即删除空文件，正文保留原始远程链接并输出 `[warn]`，不中断整篇笔记生成。
- 文件大小超过 `2 * 1024 * 1024` 字节时，调用 `/usr/bin/sips -Z 1600 <file>` 就地等比缩放；`sips` 失败（如非 macOS 环境或损坏图片）时保留原图并打印 `[warn]`。

## 3. 已知边界与取舍

- **已知边界**：普通推文正文本体 `[data-testid="tweetText"]` 在新版 UI 已不可取；X Article 模式下仅采集文章 body，标题下方不包含外层引文推文的两行短文。
- **占位 alt 清空**：公众号每张图默认附带 `alt="图片"`（以及 `图像`/`image`/`img`），提取时统一清空，避免正文充斥 `![图片]` 噪声。
- **公众号合集 banner 与尾部推广**：正文顶部外链至 `appmsgalbum` 的合集 banner 仍会作为 `01` 号图片保留，尾部作者推广段落按原文保留，均留在人工整理阶段按需删除。
- **无图不建目录**：图片列表为空时不创建 `attachments/clips/<dir>`，避免在 Vault 中留下空壳目录。

## 4. 长文完整性校验方法

验证复杂长文抓取是否发生静默截断时，对照已知完整译稿或参考文本执行：

1. 将目标笔记正文与参考全文按段落切分。
2. 每段统一做 `Unicode NFKC` 归一化、去除中英文标点，并将连续空白折叠为单个空格。
3. 以每段规范化后的文本在抓取正文规范化全文中做子串匹配，统计缺失段落数；缺失数为 `0` 视为正文完整。

## 5. 验证基线（2026-12-11）

- **已实测**：
  - X Article（`x.com/<handle>/status/<id>`）：正文、标题、作者、snowflake 日期、图片下载落盘、Vault 根相对路径引用、`source_url` 幂等去重、`--dry-run`；三篇长文（含 14 图 1.4MB 样例）经上述 NFKC 逐段比对缺失数均为 `0`。
  - 微信公众号（`mp.weixin.qq.com/s/<id>`）：`#js_content` 长文（19k 字符 / 940 行）、标题、作者、`#publish_time` 日期、11 张图通过 `page.fetch` 全部落盘（无 403）、代码块缩进与强调保留、无 NBSP 残留。
- **未实测分支**：纯普通推文（无 `<p>`）分支、非 `inbox` 的 `--status` 参数实写、`>2MB` 单图触发 `sips` 缩放分支。
