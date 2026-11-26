# 四类仓库原型的验证底座蓝图与配置模板

本文提供 `eval-harness` 在不同仓库原型下的推荐目录布局、统一命令分层、CI 不可变评测守卫模板、无头浏览器 CDP 等价检查骨架与去暗示 Agent-CLI 盲测垫片范式。所有模板按目标仓库实际技术栈裁剪，严禁原样堆砌空目录。

---

## 1. 按原型裁剪的目录布局

### 原型 A：纯确定性内核 / 存储 / CLI（如 Rust / Go / Python 工具库）

```text
repo/
├── crates/core/src/sim/             # 单 u64 种子虚拟时钟与故障注入器（含状态同步时建）
├── tests/
│   ├── scenarios/                   # 模型与真实实现共用的声明式测试场景
│   └── fixtures/                    # 脏输入语料、安全金丝雀向量、脱敏实源响应录制包
└── evals/
    ├── README.md                    # 门禁清单与 [eval-only] 提交规则说明
    ├── seeds/
    │   └── regression_seeds.txt     # 夜间浸泡缩减后的必跑失败种子库
    └── golden/                      # 约 10 个隔离环境 CLI 黄金脚本（断言 --json、退出码、DB 终态）
```

### 原型 B + C：分布式控制面 + 重交互 Web 工作台

```text
evals/
├── substrate/
│   ├── validate-schemas.mjs         # 共享 JSON Schema / 类型契约正反例校验
│   ├── fakeagent/                   # 零 Token 受控故障注入替身（sleep/corrupt_stdout/spawn_grandchild/dump_env）
│   └── invariants_test.go           # 本地真实运行时（如 workerd + 守护进程）混沌不变量套件
├── formal/
│   ├── Lifecycle.tla                # 小规模有限状态机并发/超时/重试穷举规约
│   └── Lifecycle.cfg
├── web/
│   ├── lint-hygiene.mjs             # L1 依赖白名单、禁止裸 fetch/轮询、tabular-nums 静态扫描
│   └── cdp-runtime-eval.mjs         # L2 真实 Chromium CDP 状态等价、视口溢出与流式缓冲压测
└── agent-cli/                       # 若对外暴露供 Agent 调用的 CLI + SKILL.md 时建立
    ├── harness.py                   # 去暗示临时沙箱、PATH 透明录制垫片与真实轻量 Agent 盲测运行器
    └── scenarios/                   # 纯自然业务请求场景（严禁含参数提示）
```

### 原型 D：内含真实大模型推理的业务 Agent 系统

```text
evals/
├── types-and-schema.mjs             # EvalCanonicalTrace 闭合契约校验（绑定工具、鉴权、证据与终态）
├── process-guard.mjs                # 异构家族隔离、黄金校准门槛与一页四数硬守卫
├── suites/
│   ├── regression-cases.json        # 回归守门集（连接真实模型时要求 pass^3 = 1.000 且零退化）
│   └── capability-cases.json        # 高难跨工具爬坡集（追踪 pass@3 / pass^3，稳定达标后单向晋升）
├── calibration/
│   └── gold-traces.json             # >= 30 条 1:1 平衡人工标注黄金轨迹（含领域否定句反例）
├── fixtures/
│   ├── planted-error-traces.json    # 覆盖全部结果/红线/评委故障码的必败植错夹具（selftest 100% 检出）
│   └── cassettes/                   # 脱敏实源脏响应录制包（驱动真实编排内核做离线契约门禁）
├── runners/
│   ├── replay-runner.mjs            # 毫秒级回放植错夹具验证判分器灵敏度
│   ├── orchestrator-cassette-runner.mjs # 直接挂载真实生产编排器 + 录制夹具（替代手写平行替身）
│   └── live-http-sse-runner.mjs     # 直连真实 HTTP/SSE 网关与真实模型测量生产级 pass^k
└── graders/
    ├── outcome-graders.mjs          # Layer 1A：终态、必需事实、证据绑定、禁用声明确定性核查
    ├── redline-graders.mjs          # Layer 1B：越权、混淆代理、幂等重算、死循环、黑话泄漏一票否决
    └── binary-judge-graders.mjs     # Layer 2：仅兜底语义捏造与漏约束，输出引证 + 二元布尔位
```

---

## 2. CI 不可变评测底座守卫模板（Immutable Verifier Guard）

### GitHub Actions（`.github/workflows/ci.yml`）

```yaml
jobs:
  immutable-verifier-guard:
    name: Enforce Immutable Verifier Rule (evals/)
    if: github.event_name == 'pull_request'
    runs-on: ubuntu-latest
    timeout-minutes: 5
    steps:
      - uses: actions/checkout@v4
        with:
          fetch-depth: 0
      - name: Check evals/ modification boundary
        env:
          BASE_SHA: ${{ github.event.pull_request.base.sha }}
          HEAD_SHA: ${{ github.event.pull_request.head.sha }}
          PR_TITLE: ${{ github.event.pull_request.title }}
        run: |
          CHANGED=$(git -c core.quotePath=false diff --name-only "$BASE_SHA...$HEAD_SHA")
          if printf '%s\n' "$PR_TITLE" | grep -q '^\[eval-only\]'; then
            DISALLOWED=$(printf '%s\n' "$CHANGED" | grep -vE '^(evals/|docs/.*eval.*\.md$)' || true)
            if [ -n "$DISALLOWED" ]; then
              echo "ERROR: [eval-only] PR may only modify evals/ and eval docs:"
              echo "$DISALLOWED"
              exit 1
            fi
          else
            if printf '%s\n' "$CHANGED" | grep -q '^evals/'; then
              echo "ERROR: Feature/bugfix PR MUST NOT modify evals/. Open a separate [eval-only] PR."
              exit 1
            fi
          fi

  verify:
    needs: [immutable-verifier-guard]
    if: always() && (github.event_name != 'pull_request' || needs.immutable-verifier-guard.result == 'success')
    runs-on: ubuntu-latest
    steps:
      - uses: actions/checkout@v4
        with:
          fetch-depth: 0
      - name: Pin evals/ to PR base on non-[eval-only] PRs
        if: github.event_name == 'pull_request' && !startsWith(github.event.pull_request.title, '[eval-only]')
        run: rm -rf evals/ && git checkout "${{ github.event.pull_request.base.sha }}" -- evals/
      - name: Run Tier 0 & Tier 1 deterministic gates
        run: make eval-fast && make eval-ui
```

### CNB 流水线（`.cnb.yml` PR 阶段通用 Shell 守卫段）

```yaml
- name: immutable-evals-guard
  script: |
    set -euo pipefail
    BASE_REF="origin/${CNB_PULL_REQUEST_TARGET_BRANCH:-main}"
    git fetch origin "${CNB_PULL_REQUEST_TARGET_BRANCH:-main}" --depth=50
    CHANGED=$(git -c core.quotePath=false diff --name-only "${BASE_REF}...HEAD")
    case "${CNB_PULL_REQUEST_TITLE:-}" in
      "[eval-only]"*)
        DISALLOWED=$(printf '%s\n' "$CHANGED" | grep -vE '^(evals/|docs/.*eval.*\.md$)' || true)
        [ -z "$DISALLOWED" ] || { echo "Disallowed paths in [eval-only] PR: $DISALLOWED"; exit 1; }
        ;;
      *)
        if printf '%s\n' "$CHANGED" | grep -q '^evals/'; then
          echo "Feature/fix PR cannot touch evals/. Split into an [eval-only] PR."
          exit 1
        fi
        rm -rf evals/ && git checkout "$BASE_REF" -- evals/
        ;;
    esac
```

---

## 3. 统一三层命令命名约定（`Makefile` 或 `package.json`）

避免将确定性契约检查与随机模型盲测混用同一名称：

| 标准命令 | 所属层级 | 允许的运行内容与硬预算 |
| --- | --- | --- |
| `eval:selftest` / `make eval-selftest` | Tier 0 | 回放 `planted-error-traces` 验证判分器 100% 变红、校验黄金集 Schema 与校准底线（`< 3s`，\$0） |
| `eval:fast` / `make eval-fast` | Tier 0/1 | `selftest` + 架构静态守卫 + 核心不变量 / 回归种子回放（`< 15s`，\$0，零外网） |
| `eval:contract` / `make eval-contract` | Tier 1 | 挂载真实生产编排器/服务 + 脱敏实源录制夹具单次全量核查（不报 `pass^k`，`< 30s`，\$0） |
| `eval:ui` / `make eval-ui` | Tier 1 | 启动本地真实后端与无头 Chromium CDP，核查状态等价、流式压测与多视口几何不变量（`< 60s`，\$0） |
| `eval:live` / `make eval-live` | Tier 2 | 显式传入模型或实源授权后运行：真实轻量 Agent 去暗示 CLI 盲测，或业务 Agent `pass^3` 双轨评测与异构评委校准 |

---

## 4. 无头浏览器 CDP 几何与状态等价必查五项（原型 C）

针对重交互 Web 工作台，纯组件单测漏检率最高的是布局包含块溢出与异步重水合竞态。`cdp-runtime-eval.mjs` 至少包含以下五类确定性断言：

1. **零控制台与未捕获异常**：监听 `Runtime.exceptionThrown` 与 `Runtime.consoleAPICalled`（`type === 'error'`），全流程计数必须严格为 `0`。
2. **整页与容器包含块零意外溢出**：在桌面（如 `1440x900`）与移动视口（如 `390x844`）下同时断言 `document.documentElement.scrollWidth <= window.innerWidth`，并对含 `.sr-only` 或隐藏表单原语的局部滚动面板核查 `el.offsetParent !== document.body`，防止隐藏无障碍节点撑出全局滚动条。
3. **关键操作热区与单行徽标不折行**：对顶栏状态徽标断言 `rect.height <= lineHeight * 1.5`（防竖排溢裁），移动端主交互按钮断言 `rect.width >= 44 && rect.height >= 44`。
4. **UI 投影与后端存储快照等价**：执行创建、拖拽重排、断网重连、取消或切换会话动作后，读取页面稳定状态钩子或 DOM 列表顺序，与后端 SQLite / D1 API 返回快照逐项比对一致。
5. **高频流式事件内存与缓冲有界**：连续注入上千帧 SSE / WebSocket 增量事件后，断言前端状态仓库环形缓冲区长度不超过设计上限，且切换会话后旧增量不会覆写新会话视图。

---

## 5. 去暗示 Agent-CLI 盲测沙箱与录制垫片要点（原型 B / D）

评测 CLI 参数与 `SKILL.md` 是否真正对编码代理友好时，严禁编写脚本按既定参数自调 CLI 充数，必须遵循以下隔离设计：

1. **去暗示目录与干净环境**：工作目录命名为 `/tmp/workspace-task-<hash>`，目录路径、环境变量与任务提示中严禁出现 `eval`、`test`、`benchmark`、`rubric`、`score`、`candidate` 等词元，且不初始化含历史答案的 `.git` 仓库。
2. **透明录制垫片与越界陷阱**：在临时 `bin/` 目录放置同名 CLI 包装脚本（前置注入 `PATH`），原样转发 `stdin/stdout/stderr` 与退出码的同时，向沙箱外路径追加写入 `{ ts, argv, stdin, exit_code, stdout_bytes }`；同目录放置 `curl` 与 `sleep` 陷阱脚本，一旦被调用即向违规日志写入记录并返回非零退出码拦截手拼 HTTP 或忙等轮询。
3. **用轻量模型测下限，不拿旗舰模型掩盖烂设计**：优先调用轻量快速模型档位驱动真实 CLI Agent（如 `agy -p`、`pi -p --no-session`、`claude -p` 或 `codex exec`）执行 `E-01..E-N` 自然语言场景。若出现重复试错（`Wasted Calls > 0.2`），优先改进 CLI 的错误码与 `error.next[]` 自恢复提示，而不是把 `SKILL.md` 写成万字长文（编排上下文税 `skill_bytes + envelope_bytes` 宜控制在 `< 10,000 B`）。
