# my-skills

[English](./README.md) | [简体中文](./README-zh.md)

个人 Agent Skills 集合，按主题目录分组。

## 目录结构

| 目录 | 覆盖范围 |
|------|----------|
| [engineering/](./engineering/) | 判断方案、方向与决策，不改被审视的实现 |
| [design/](./design/) | 设计不像机器生成的界面 |
| [data/](./data/) | 按 HTTP 接口拉取业务数据 |
| [docs/](./docs/) | 编写、构建、校验与发布技术文档、OINK 知识空间及离线文档成品 |
| [verification/](./verification/) | 诊断、瘦身或搭建项目的可运行验证与评测底座 |
| [knowledge/](./knowledge/) | 采集、落盘与整理个人 Markdown 知识库内容 |
| [exploration/](./exploration/) | 多路径技术攻坚、定量爬山寻优与洁净室异构差分收敛 |

分组只影响仓库组织方式：每个 skill 保留自己的目录名，因此安装 `engineering/brutal-advisor` 得到的技能名仍是 `brutal-advisor`。主题是开放集合——新技能找不到合适归属时，新建一个主题，而不是塞进一个不对的主题。

## Skills

### engineering/

本主题只做判断：对方案、方向或决策加压审视，不改被审视对象的实现。

| Skill | 产物 | 说明 |
|-------|------|------|
| [brutal-advisor](./engineering/brutal-advisor/) | 聊天回复 | 直言不讳的战略顾问与认知镜子：追根因与假设审计、盲区与机会成本、重定义问题、按优先级排序的行动方案 |

### design/

本主题的技能产出视觉成品，而不是对已有工作的判断。核心是工艺：跳出最大概率的下一个 token，做出有明确主张的东西。

| Skill | 说明 |
|-------|------|
| [world-class-designer](./design/world-class-designer/) | 世界级工作室水准的界面设计与打磨，避免通用 AI 味：随机种子发散、盲审截图评审闭环、减法打磨、人工重写文案 |

### data/

| Skill | 说明 |
|-------|------|
| [fetch-device-data](./data/fetch-device-data/) | 按 HTTP 接口拉取设备非信号时序和信号波形：确认 base URL、设备与时间范围；数据项可用户指定或由 Agent 查目录获得（默认免 token）；信号为采集时刻 → 元数据 → 分页原始点 |

### docs/

| Skill | 说明 |
|-------|------|
| [doc-governance](./docs/doc-governance/) | 按 SOVD 四公理审计、精简与重构仓库文档体系：消除代码与文档双向漂移、清退跟踪污染与重复派生站点副本、强制业务词法防线，并内置零依赖审计探针与必败植错门禁蓝图 |
| [oink](./docs/oink/) | 使用 OINK（`pgsty/oink@v1.9.0`）Hugo 文档主题建站、配置 `hugo.yaml`、设计阅读壳与视觉预设，并编写原生 Markdown 扩展组件与图表（覆盖 `proto` 离线模式与独立站） |
| [proto](./docs/proto/) | 使用 `proto` CLI 发布、检索与管理原型（`drop`）、单篇文档（`doc`）、OINK 多页空间（`space`）、合集、受控分享袋（`bundle`）、版本生命周期及多仓代码漂移（`garden`） |
| [single-file-docs-site](./docs/single-file-docs-site/) | 将多篇 Markdown 与本地图片打包为零依赖、可离线打开的三栏单页 HTML 文档站（含 `⌘K` 全文搜索、移动端抽屉、`--init` 初始化与 `--check` 一致性门禁） |

### verification/

| Skill | 说明 |
|-------|------|
| [eval-harness](./verification/eval-harness/) | 按仓库原型诊断、瘦身或从零搭建项目验证与评测底座：强制落实真机接线与同场景差分校验、不可变 `evals/` 门禁、必败变异先行、脱敏实源录制夹具，并内置零依赖防自欺审计探针 |

### knowledge/

| Skill | 说明 |
|-------|------|
| [memctl-curation](./knowledge/memctl-curation/) | 按五大内容领域与生命周期整理 `memctl` 记忆库：联动代码仓 `git log` 抓取高信噪比迭代变更与锚点漂移、区分软件项目硬淘汰与个人生活习惯多观测软消解、无损拆分 `notes/archive-*` 冷归档分卷，并内置四层沙箱门禁 |
| [tolaria-clip](./knowledge/tolaria-clip/) | 用 `ego-browser` 抓取 X Article/推文、微信公众号与网页正文及图片，直写 Tolaria Vault 生成 `type: Clip` 笔记（不经 `mynote` 中转），附带 `Clip`/`Topic` 模板、视图与完整性校验 |

### exploration/

| Skill | 说明 |
|-------|------|
| [multi-path-engineering](./exploration/multi-path-engineering/) | 面向无既定单一路径的激进架构重构、跨运行时引擎迁移或数量级性能突破：在隔离分支锁定二元硬门禁、百分制评分卡与五类停机准则，驱动多保真度并行原型、跨分支嫁接、单瓶颈爬山台账、生产产物与洁净室异构差分核验、无歧义算法规约披露及旧架构爆炸半径清零 |

## 安装

用 [`skills`](https://skills.sh) CLI 安装。它读取本仓库，让你选择装哪些技能、装到哪些宿主，再写进各宿主的 skills 目录。

```bash
npx skills add gray0128/my-skills
```

加 `-g -y` 可跳过交互、直接全局安装。其他用法：

```bash
npx skills add gray0128/my-skills --list                                  # 先看仓库里有什么
npx skills add gray0128/my-skills --skill brutal-advisor --agent claude-code # 单个技能装到单个宿主
npx skills add gray0128/my-skills --skill '*' --agent '*' -g -y           # 全部技能装到全部已识别宿主
npx skills add ./ --skill fetch-device-data -g -y                          # 在本地克隆里安装
```

技能以自身目录名安装；上一层的主题目录只属于本仓库，不参与安装。

如果目标宿主不在 CLI 支持的范围内，直接把技能目录复制进该宿主的 skills 目录。

安装 `brutal-advisor` 与 `world-class-designer`（单文件技能）：

```bash
mkdir -p ~/.agents/skills
git clone https://github.com/gray0128/my-skills.git /tmp/my-skills
for skill in brutal-advisor world-class-designer; do
  cp -R "/tmp/my-skills/$skill" ~/.agents/skills/
done
```

## 使用

按宿主的既有方式调用技能：斜杠命令，或与技能 description 匹配的自然语言。
