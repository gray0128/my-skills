---
id: docs
type: module-design
parent: architecture
status: draft
title: docs 主题：文档构建与交付
---

## Responsibility

按单源正交原则治理仓库文档架构与代码双向一致性，并将多篇 Markdown 文档、OINK 站点工程与配套本地资源构建、脱敏校验并交付为可离线阅读或受控托管的文档成品与知识资产。与 `design` 的区别在于面向结构化技术文档治理与知识空间交付而非一次性视觉原型；与 `engineering` 的区别在于直接重构、校验并发布文档产物与防漂移门禁而非仅输出评审判断。

## Skills

| 技能 | 何时用 |
|---|---|
| `doc-governance` | 按 SOVD 四公理审计、精简与重构仓库文档体系：消除代码与文档双向漂移、清退跟踪污染与重复派生副本、按仓库规模正交分层脱水，并落地带必败植错验证的 CI 防漂移门禁 |
| `oink` | 使用 OINK (`pgsty/oink@v1.9.0`) Hugo 文档主题建站、配置 `hugo.yaml`、设计阅读壳与视觉预设，并编写原生 Markdown 扩展组件与图表 |
| `proto` | 使用 `proto` CLI 发布、检索与管理 `drop`/`doc`/`space`、合集、受控分享袋（`bundle`）、版本生命周期及多仓代码漂移（`garden`） |
| `single-file-docs-site` | 将多篇 Markdown 与本地图片打包为可离线打开的三栏单页 HTML 文档站，并提供脚手架初始化与一致性校验 |

## Invariants

**真源与生成物分离.** `manifest.json`、`template.html`、`.proto.json`、`hugo.yaml` 与源 Markdown/图片是唯一真源；编译生成产物（如 `index.html`、`public/`、`resources/`）严禁直接手改，必须通过构建/发布命令重建。

**离线与托管边界显式分离.** 纯离线单文件站及 `proto` 托管模式不得引用未加白的外部 CDN 或在线渲染服务（如 `drawio`、`plantuml.svg_image_url`），独立 Hugo 站按需显式声明外网能力。

**确定性与门禁校验.** 构建与发布前必须通过对应确定性门禁（单文件站点 `--check` 一致性门禁、`proto space check` / L0–L2 脱敏门禁）；漏登记文档、缺失资源、密钥泄漏或配置缺失必须按合同告警或阻断。
