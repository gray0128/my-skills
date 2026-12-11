---
type: Type
_icon: bookmark-simple
_color: orange
_order: 8
_list_properties_display:
  - source_url
  - published
  - status
source_url:
platform:
author:
published:
captured:
status: inbox
topics:
belongs_to:
---

# Clip

外部文章原文存档：X 推文与长文、微信公众号文章、网页。抓取后正文与图片全部落在 vault 内，远程链接只作为出处记录。

`status` 是生命周期开关：`inbox` 待整理 → `organized` 已归类 → `archived` 已归档。整理时补 `topics`、`belongs_to`，删掉无用的图，再改 `status`。

用 `scripts/clip-import <url>` 抓取，脚本会写好下列字段与图片目录。

## 结构约定

笔记正文分两段，顺序固定：

1. **原文**（标题下的正文）：抓取得到的外文原样内容，插图用 vault 根相对路径引用 `attachments/clips/<日期>-<平台>-<hash>/NN.<ext>`。
2. **`## 中文译文`**：同一篇文章的中文通顺版，标题层级从 `###`/`####` 起，作为该段子节；插图沿用第 1 段那批本地图片，位置按原文对应段落落位。无对应本地图的截图（如封面、广告位）直接删行，不留远程链接。

原文与译文同处一篇，避免同一篇文章在两个系统里内容不一致。
