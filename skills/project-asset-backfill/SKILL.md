---
name: project-asset-backfill
description: 为从未积累过项目资产的已有项目按模块补齐 memory/ 资产（需求 REQ、缺陷 BUG、测试意图 .feature、测试 INT 标签、ADR），只起草不改行为、人评审合入。触发词：补项目资产、补齐项目资产、项目资产补齐、backfill、给老代码补文档、补需求/缺陷/测试意图、/ai-memory-backfill。
---

# 项目资产补齐（backfill）

给已有项目补 `memory/` 资产。对齐 `explore/Agent持续理解设计方案v0.5.md` §4（文件格式）和 §5.3（`/ai-memory-backfill <module>`）：**只补「现在是什么、现在由什么保护」，当时为什么只能由人补。**

## 适用与不适用

适用：

- 项目已存在很久，从未建过 `memory/`，需要从零接入并补第一批资产。
- 已有 `memory/`，但某个模块的 `context` 和已有场景清单是空的。
- 按模块、一轮一轮补，不一次性全量。

不适用：

- 新需求 / 新缺陷（走 S1–S10 任务流程）。
- 只读核对资产与代码是否漂移（走 `/ai-memory-converge`）。
- 改业务代码或测试逻辑。

## 硬规则（动手前先读）

1. **只写当前事实。** 动机查不到就写「来源不明，待人确认」，不编造；查不到的不写进事实文件。
2. **一条事实一条证据。** 代码位置 `file:line`、测试用例名、commit 或 issue 链接，写进工作清单和 PR 描述，不往 REQ 里加未定义字段。
3. **一轮一个模块。** 范围控制在 5–10 条行为；超了拆轮，不搞全量。
4. **只增不改行为。** 允许的改动只有：新增 `memory/**` 文件、给现有测试加 `INT-xxx` 标签（原生 tag/marker，或紧贴用例上方的注释）、补 `AGENTS.md` 的阅读指引。业务代码和测试断言一律不改。
5. **Agent 只起草，人评审。** 批准记录留在 PR review / 合入；Agent 不自行把 `Backfill` 改成 `Active`、不自行去掉 `@new`、不自行删减 owner 的结论。
6. **不造编号。** 缺陷没有 issue 就先开 `[缺陷]` issue 或列为待办，`BUG-<issue>` 用 issue 号；REQ / INT 取下一个空闲号，不复用已删号。
7. **基线先跑绿。** `test_cmd` 跑不过或不稳定的测试不打标签、不写进意图，单独列入报告。
8. **不混入过程记录。** 工作清单、覆盖率、待确认项写进 PR 描述；`memory/` 里只放事实。

## 输入与调用

- 目标仓库路径（如 `copr_docker`）。
- 模块名；没有就按 B1 给出推荐和理由。
- 可选：范围、模块 owner。
- 资产格式以 `explore/Agent持续理解设计方案v0.5.md` §4.2–4.6 为准，模板见 `references/templates.md`。
- 有 `memoryctl` 就用它的 `validate` / `--intents`；没有就按 B7 的清单手工校验。
- 对应设计文档里的 `/ai-memory-backfill <module>`：本轮就是该命令的一次执行，产出是一个补录 PR。

## 流程

### B0 接入检查

- 看 `memory/` 是否存在；没有就按模板建骨架（`config.yaml` + 目录），作为本轮第一个交付。
- 从仓库现状填 `config.yaml`：模块名、`paths`、`tests`、`language`、`test_cmd`、`junit_glob`、`feature`、`owners`。探测不到的字段写 `TODO`，不猜。
- 看 `AGENTS.md` 有没有「去哪读资产」的指引；没有就补最小托管块（只说去哪读、怎么用，不写具体做法）。
- 未补齐的模块先 `active: false`，补齐并评审后再置 `true`。
- 单仓多组件仓库（如 `copr_docker`）：模块 = `docker/<component>`，测试分散在 `tests/` 和 `docker/<component>/tests/`，按 `paths` / `tests` 明确归属，不跨模块混。

### B1 选模块、定边界

- 候选评分：近期改动频率（`git log --since`）、历史缺陷 / 回退次数、对外行为重要性、现有测试密度、已有 memory 覆盖。
- 产出本轮范围：模块代码路径、测试路径、`test_cmd`、计划补录的行为条目数上限、明确不补的内容。
- 纯配置、纯部署、纯文档模块先不补；只补还能影响现在的行为，死代码 / 废弃路径标注或不补。

### B2 盘点行为与证据（只读）

- 读模块入口（路由 / 命令 / 接口 / worker 主循环）、`AGENTS.md`、`docs/`、`README.md`。
- 以现有测试为锚：列出模块测试用例名和断言，反推每条测试保护的行为。
- 从 `git log` 找 `fix:`、issue 引用（`#N`）、回退 commit，作为历史缺陷候选。
- 产出工作清单（草稿，不入库）：行为 → 证据 → 拟落 REQ / INT / BUG → 状态（确定 / 待确认）。

### B3 起草 REQ（`status: Backfill`）

- 只写外部可观察行为；`Statement` 用 EARS 句式；`Acceptance Criteria` 可度量、不写框架名 / 接口名 / 库名；`Rationale`、`Out of Scope` 必填。
- 有证据的动机写清来源（issue / commit / 文档）；没有写「来源不明，待人确认」。
- 一个需求一个文件：`memory/docs/requirements/<模块>/REQ-<模块代码>-<nnn>.md`（如 `REQ-FRONTEND-001`），编号沿用仓库已有约定，没有就取下一个空闲号，不复用已删号。

### B4 起草测试意图并给测试打标

- `.feature` 放 `memory/intents/<模块>/<功能>.feature`，Feature → Rule → Scenario，关键字英文、描述中文。
- 场景编号 `INT-<nnn>` 在 memory 根内全局递增，不复用；跨项目 / 共享子仓引用时按设计 §4.2 加 `<project>_` 前缀。
- 每个场景至少对应一条现有测试；标签单独一行：`@INT-xxx @backfill @new @source_REQ-...`，缺陷回归另加 `@regression @source_BUG-...`。
- `Then` 用数据表写字段 / 期望 / 严格程度（`exact` / `value` / `format` / `range` / `exists`，列表加 `unordered`）；只写测试真正断言到的字段，不补测试没验证的期望。
- 给现有测试加 `INT-xxx`：框架有原生 tag / marker 用原生机制，没有就紧贴用例上方写注释（pytest 用 `# INT-xxx`）；不写进函数名。
- 测试断言与场景期望不一致时，以测试为准记为「现状」，不改测试去迎合场景。
- 新补录场景先带 `@new`；本轮不做验证通过后的去标。

### B5 历史缺陷（按需）

- 只补仍然影响当前代码的缺陷；已修且当前仍有防复发测试的，可作为 `@regression` 场景来源。
- 没有 issue 的：先开 `[缺陷]` issue，或在报告里列为「待建 issue」，不自造 `BUG-xxx` 编号。
- `BUG-<issue>.md`：`Description` 写现象、影响、触发条件（不复制复现步骤，以 issue 为准）；`Assertion` 写不得再违反的断言；`Root Cause` 查得清就写、查不清写「待查」；`guard` 指向回归 INT 或规则；`status: Confirmed`。
- 证据不足或无法复现的，不写文件，列入待确认清单。

### B6 ADR（按需）

- 只有代码 / 文档能证明「换一种选法行为或维护成本明显不同」时才写；证据不足不写。格式见设计 §4.6。

### B7 校验与分类检查

- 有 `memoryctl`：跑 `validate` 与 `validate --intents`；没有就按清单手工检查：
  - front matter 必填字段齐全、`uid` 唯一、引用可解析；
  - REQ 至少有一条对应场景，场景至少有一条对应测试；
  - 标签格式正确，`@new` 只出现在本轮新补场景上。
- 再跑一次 `test_cmd` 确认打标签前后行为一致。
- 分类结果写进报告：已有场景（不带 `@new`）/ 本轮新增（带 `@new`）/ 未定义 / 失败。
- 检查 diff：只应包含 `memory/**`、测试标签注释、`AGENTS.md` 指引；出现业务代码或断言改动就回退。

### B8 交付与评审

- 分支 `memory/backfill-<模块>`，开 PR，PR 描述即补录报告：
  - 模块与范围；
  - 覆盖率：行为条目总数 / 已落 REQ / 已落 INT / 未覆盖及原因；
  - 待确认清单（来源不明、动机待补、待建 issue、基线不稳的测试）；
  - 基线测试结果、分类检查结果；
  - 明确没做的事。
- 请 owner 逐条确认、修正或丢弃；owner 在 PR 上 review 合入即批准。
- 合入后由后续任务或 `converge` 转正：`Backfill → Active / Implemented`，验证通过再去 `@new`。

## 检查清单

- [ ] 本轮只有一个模块，行为条目在约定上限内
- [ ] 每条 REQ / 场景 / BUG 都有 `file:line`、测试名、commit 或 issue 证据
- [ ] 查不到的动机写「来源不明，待人确认」，没有编造
- [ ] REQ 状态是 `Backfill`；新补场景带 `@backfill @new`；未自行去 `@new`
- [ ] 验收标准可度量、无实现细节；Then 表有严格程度且只写测试断言到的字段
- [ ] 测试标签没写进函数名；测试断言与业务代码零改动
- [ ] 基线测试已跑绿；失败 / 不稳定测试未打标签，已列入报告
- [ ] 缺陷都用 issue 号，没有自造编号
- [ ] diff 只含 `memory/**`、测试标签、`AGENTS.md` 指引
- [ ] PR 描述含覆盖率、待确认清单、明确没做的事

## 常见坑

| 现象 | 原因 | 处理 |
| --- | --- | --- |
| 补出一堆「设计意图」 | 从命名反推动机 | 动机只认 issue / commit / 文档证据，查不到写「来源不明，待人确认」 |
| 一轮补完整个项目 | 想一次到位 | 一轮一模块，5–10 条行为，超了拆轮 |
| 验收标准写成接口说明 | 抄实现细节 | 改写为外部可观察、可度量的行为 |
| 场景期望比测试断言多 | 按想象补全字段 | 以测试实际断言为准，缺的列为未覆盖 |
| 给红灯 / 偶发失败的测试打标 | 没先跑基线 | 先跑 `test_cmd`，失败或不稳定的不打标 |
| 自造 `BUG-001` | 历史缺陷没有 issue | 先开 `[缺陷]` issue，或用 issue 号 |
| 改测试去迎合场景 | 把现状写成了理想 | 以测试为准记为现状；确需改测试另开任务 |
| 工作清单混进 `memory/` | 过程记录当事实 | 过程记录只进 PR 描述 |
| 未补齐模块被门禁拦住 | 提前 `active: true` | 补齐评审后再置 `true` |
| 测试标签写进函数名 | 图省事 | 用原生 tag / marker 或注释标签 |

## 参考

- 模板（config、REQ、BUG、.feature、AGENTS 指引块、补录报告）：`references/templates.md`
- 格式与状态机：`explore/Agent持续理解设计方案v0.5.md` §4.2–4.6
- 补录约定：同文档 §5.3；历史版本 `explore/流程设计.md`「给老代码补文档（单独走一圈）」
