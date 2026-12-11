---
name: tolaria-clip
description: "用 ego-browser 抓取 X Article / 推文、微信公众号与网页正文及图片，直接写入 Tolaria Vault 生成 type: Clip 笔记，不经 mynote 中转。在用户要求剪藏文章链接到 Tolaria、初始化 Vault 的 Clip/Topic 类型与 clip-inbox 视图、排查长文截断或公众号防盗链 403、或按原文与中文译文归位并校验完整性时使用。"
---

# Tolaria 剪藏流水线（tolaria-clip）

给 Agent 一个链接，用 `ego-browser` 在同一页面内提取正文并下载图片，直接写入 Tolaria Vault 生成 `type: Clip` 笔记；`mynote` 不参与搬运。

## 依赖与边界

- `ego-browser`（Ego Lite）：需预先安装并登录 X（微信公众号文章通常免登录）。遇登录墙或人机验证码时停下交由用户手动处理，不绕过访问限制。
- `python3`：wrapper 生成 `JOB` JSON 与解析 Vault 配置。
- macOS `/usr/bin/sips`：单图超过 2MB 时就地缩放到长边 1600px。

## 1. Vault 解析与初始化

`scripts/clip-import` 按以下优先级解析目标 Vault（找到首个存在的目录即停）：

1. `--vault <dir>` 参数
2. 环境变量 `TOLARIA_VAULT`
3. 若脚本被拷贝进 `<vault>/scripts/`（上级目录无 `SKILL.md` 且存在 `type.md` / `clip.md` / `views/`），取该上级目录
4. `~/.config/com.tolaria.app/vaults.json` 的 `active_vault`，失效时回落首个 `mounted != false` 的 Vault

首次接入新 Vault 时，按需复制随包模板到目标 Vault（已存在则不覆盖）：

- `assets/clip.md` → `<vault>/clip.md`（定义 `type: Clip` 元数据与正文结构约定）
- `assets/topic.md` → `<vault>/topic.md`（定义 `type: Topic` 主题聚合类型）
- `assets/clip-inbox.yml` → `<vault>/views/clip-inbox.yml`（待整理剪藏视图，过滤 `type == Clip` 且 `status == inbox`）

## 2. 执行剪藏

在技能目录内执行（切勿写入 `mynote` 中转）：

```bash
bash scripts/clip-import <url> [--vault <dir>] [--topic "[[主题]]"]... [--status inbox] [--dry-run]
```

| 参数 | 说明 |
|---|---|
| `--vault <dir>` | 显式指定目标 Tolaria Vault 路径 |
| `--topic "[[主题]]"` | 写入 frontmatter `topics`，可重复传入多个 |
| `--status <status>` | 生命周期状态，默认 `inbox`（`inbox` → `organized` → `archived`） |
| `--dry-run` | 仅打印将生成的笔记内容与摘要 JSON，不写文件、不下载图片 |

**幂等保证**：调用浏览器前先扫描目标 Vault 内 `.md` 文件（排除 `.git` 与 `attachments`），已存在同 `source_url` 的 Clip 时直接跳过并退出码 `0`。

## 3. 产物与格式规范

- **笔记路径**：`<vault>/<标题>.md`。标题去除 `/ \ : * ? " < > | ,`，空白转为 `-`，去掉首尾 `-` 并截断至 80 字符；若同名文件已存在，追加 `-<url hash8>` 消歧。
- **图片路径**：`<vault>/attachments/clips/<captured>-<platform>-<url hash8>/NN.<ext>`，正文采用 Vault 根相对路径引用。**无图文章不创建附件目录**，避免遗留空壳目录。
- **Frontmatter**：固定包含 `type: Clip`、`source_url`、`platform`（`x` | `wechat` | `web`）、`author`、`published`、`captured`、`status`，以及可选的 `topics` 列表。
- **生命周期**：新剪藏默认 `status: inbox`，进入 `views/clip-inbox.yml` 待整理；归类补充 `topics`/`belongs_to` 并清理无用图后改为 `organized` 或 `archived`。

## 4. 抓取与图片关键规则

全部抓取与下载逻辑在 [scripts/clip-import.mjs](scripts/clip-import.mjs) 中同一个 Page 内完成：

- **同页下载防盗链**：图片一律用 `page.fetch` 下载以继承页面 Cookie 与 Referer，避免微信公众号 `mmbiz.qpic.cn` 返回 403；同时依据响应 `Content-Type` 校正扩展名（解决无扩展名地址如 `/sz_mmbiz_png/<hash>/640` 存成 `.jpg` 的问题）。
- **X Article 与推文**：新版 X 无 `data-testid`，从第一个 `article` 提取，标题取 `h1`。**X Article 正文必须整取 `.x-article-body`**（不可取首个 `<p>` 的最近 `div`，否则多段结构会被静默截断）；`.x-article-code` 只取内部 `<pre>` 转围栏，避免把语言标签和复制按钮带入正文。普通推文取 class 含 `whitespace-pre-wrap` 节点与 `twimg.com/media/` 图片；`<time>` 缺失时用 status id（snowflake）推算日期。
- **微信公众号**：以 `#js_content` 为正文根，元信息取 `#activity-name`、`#js_name`、`#publish_time`，图片优先读 `data-src`，将代码与文本中的 `&nbsp;`（`\u00a0`）还原为空格，并清空「图片」等占位 `alt`。
- **普通网页**：依次回落 `article` → `main` → `body`，元信息取 `og:` / `meta` / `time[datetime]`。
- **HTML→Markdown**：页面内直接转换 `p`、`h1–h6`、`strong/em`、`a`、`img`、`blockquote`、`ul/ol`、`pre`、`table`、`hr`，并保留强调与链接首尾空白（防止 X 将词间空格放进 `<b><strong> </strong></b>` 导致词粘连）。
- **图片降级与缩放**：`pbs.twimg.com` 按 `name=orig → large → medium` 依次降级（路径已带扩展名时不追加 `format`）；单图超过 2MB 时调用 `/usr/bin/sips -Z 1600` 就地缩放（失败则保留原图并告警）；全部候选失败或下载到 0 字节文件时删除空文件，正文保留远程链接并打印 `[warn]`，不中断整篇。

平台细节、验证状态、已知边界与取舍见 [references/extraction-notes.md](references/extraction-notes.md)。

## 5. 译文归位与完整性校验

整理外文剪藏并附带中文译文时，**原文与译文同处一篇**：

1. 标题下方保留抓取到的原文及 Vault 根相对路径本地插图。
2. 正文末尾追加 `## 中文译文` 段（子标题从 `###` / `####` 起），插图沿用原文落盘的那批本地图片并按对应段落落位；无对应本地图的封面/广告截图直接删行，不留远程链接。
3. **长文完整性校验**：将笔记正文与已知完整译稿逐段做 `NFKC` 归一化 + 去标点 + 空白归一后子串比对，缺失段落数为 `0` 才算完整。

## 6. 自测

修改本技能脚本或配置后，在技能目录内运行测试与帮助检查：

```bash
node tests/clip-import.test.mjs
bash scripts/clip-import --help
```
