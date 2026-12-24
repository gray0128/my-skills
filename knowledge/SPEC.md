---
id: knowledge
type: module-design
parent: architecture
status: draft
title: knowledge 主题：个人知识库采集与整理
---

## Responsibility

面向本地 Markdown 知识库（如 Tolaria Vault）采集外部文章与本地附件、维护类型与视图生命周期、执行正文完整性校验与结构化整理。与 `docs` 的区别在于面向个人知识库的长期收录、归类与内化，而非项目技术文档站构建或对外发布；与 `data` 的区别在于将网页/图文原文与附件落盘为知识笔记，而非按业务系统接口拉取结构化时序数据。

## Skills

| 技能 | 何时用 |
|---|---|
| `tolaria-clip` | 用 `ego-browser` 抓取 X Article / 推文 / 微信公众号 / 网页正文与图片，直接写入 Tolaria Vault 生成 `type: Clip` 笔记（不经 `mynote` 中转），并维护 `Clip`/`Topic` 类型、`views/clip-inbox.yml` 与译文/完整性校验 |
| `memctl-curation` | 按五大内容领域与生命周期整理 `memctl` 记忆仓库，覆盖软件项目迭代变更收割、冷归档分卷（`notes/archive-<slug>-p<N>.md`）与四层沙箱门禁验收 |

## Invariants

**直写 Vault，不经中间便签中转.** 剪藏正文、元信息与本地附件直接落入目标 Vault 目录，禁止经由 `mynote` 等第三方暂存区搬运。

**幂等与非破坏.** 同一 `source_url` 已存在于目标 Vault 时直接跳过并退出 0；单图下载失败时清理空文件、保留远程链接并告警，不中断整篇剪藏；无图文章不创建空壳附件目录。

**尊重平台访问边界.** 登录态依赖用户已授权的浏览器会话；遇到登录墙或人机验证码时交由用户处理，不编写或绕过认证/反爬机制。
