---
id: knowledge
type: module-design
parent: architecture
status: draft
title: knowledge 主题：个人知识库采集与整理
---

## Responsibility

面向个人本地 Markdown 知识库与跨会话记忆仓库（如 Tolaria Vault、`memctl` 记忆仓库）采集外部文章与本地附件、维护类型与视图生命周期、执行按内容领域的记忆浓缩归档，以及运行正文完整性与不变量门禁校验。与 `docs` 的区别在于面向个人长期知识与记忆资产的收录、新陈代谢与内化，而非项目技术文档站构建或对外发布；与 `data` 的区别在于治理本地 Markdown 知识与记忆条目，而非按业务系统接口拉取结构化时序数据。

## Skills

| 技能 | 何时用 |
|---|---|
| `memctl-curation` | 按五大内容领域（软件项目开发迭代、基础设施运维、个人生活习惯与偏好、领域词典、滚动日志与待办）系统化整理 `memctl` 记忆仓库：嗅探项目代码变更与锚点漂移、消解冲突、无损拆分 `notes/archive-*` 冷归档分卷，并执行四层沙箱确定性门禁验收 |
| `tolaria-clip` | 用 `ego-browser` 抓取 X Article / 推文 / 微信公众号 / 网页正文与图片，直接写入 Tolaria Vault 生成 `type: Clip` 笔记（不经 `mynote` 中转），并维护 `Clip`/`Topic` 类型、`views/clip-inbox.yml` 与译文/完整性校验 |

## Invariants

**受管与直写边界，不越权绕行.** Tolaria 剪藏正文、元信息与本地附件直接落入目标 Vault 目录，禁止经由 `mynote` 等第三方暂存区搬运；`memctl` 记忆整理严格经由受管提案（`dream --prepare`/`--propose`）或沙箱预检后的受管接口执行，严禁直接改写记忆仓库工作树文件、手跑裸 `git` 写命令或代用户自动执行 `--apply`。

**幂等与非破坏.** 同一 `source_url` 已存在于目标 Vault 时直接跳过并退出 0；单图下载失败时清理空文件、保留远程链接并告警，不中断整篇剪藏；无图文章不创建空壳附件目录。

**尊重平台访问边界.** 登录态依赖用户已授权的浏览器会话；遇到登录墙或人机验证码时交由用户处理，不编写或绕过认证/反爬机制。
