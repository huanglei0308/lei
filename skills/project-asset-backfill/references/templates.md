# 项目资产补齐模板

字段名、section 标题、状态值、标签、表头用英文关键字；正文描述、验收标准、断言文字用中文。格式以 `explore/Agent持续理解设计方案v0.5.md` §4 为准。

## 1. `memory/config.yaml`

```yaml
schema: 1
kit: v1
level: 2                        # M0–M3
project: copr_docker
owners: ["@owner"]              # 探测不到写 TODO
modules:
  - name: frontend              # 一个模块一项；未补齐的 active: false
    active: false
    paths: [docker/frontend]
    tests: [tests/test_frontend_image.py]   # 可能有多个路径
    language: python
    test_cmd: python3 -m pytest tests/ -q   # 仓库实际命令，探测不到写 TODO
    junit_glob: reports/junit.xml           # 没有 JUnit 输出写 TODO
    feature: intents/frontend/ai-import.feature
```

## 2. `memory/docs/requirements/<模块>/REQ-<模块>-<nnn>.md`

```markdown
---
uid: REQ-FRONTEND-001
status: Backfill
title: 连续失败引包任务可重试
module: FRONTEND
---

## Statement

当 AI 引包任务处于失败终态时，用户应能在任务历史里对同一任务重新提交，而不必重新填写参数。

## Rationale

来源不明，待人确认。

## Acceptance Criteria

- AC-1 失败任务在历史列表中显示重试入口
- AC-2 重试后新任务沿用原任务的包名和项目
- AC-3 原失败记录保留，不被覆盖

## Out of Scope

不自动重试；不做定时补偿。

## Assumptions

重试次数不受限制，由用户自行决定。
```

- `Statement` 用 EARS 句式；`Rationale`、`Out of Scope` 必填，查不到动机写「来源不明，待人确认」。
- 验收标准每条可度量，不出现框架名 / 接口名 / 库名。

## 3. `memory/intents/<模块>/<功能>.feature`

```gherkin
Feature: AI 引包任务
  Rule: 失败任务可重试

    @INT-001 @backfill @new @source_REQ-FRONTEND-001
    Scenario: 重试失败任务沿用原参数
      Given 存在一个失败终态的 AI 引包任务
      When 用户在历史列表点击重试
      Then 新任务沿用原参数
        | field | expect | strictness |
        | 包名 | 与原任务相同 | exact |
        | 项目 | 与原任务相同 | exact |
        | 原失败记录 | 仍存在 | exists |
```

- 关键字英文、描述中文；Feature → Rule → Scenario。
- 标签单独一行：`@INT-xxx`、`@backfill`、`@new`、`@source_REQ-xxx`；缺陷回归另加 `@regression @source_BUG-<issue>`。
- 严格程度：`exact` / `value` / `format` / `range` / `exists`，列表加 `unordered`。只写测试实际断言到的字段。
- 跨字段约束单独写一条断言，不伪装成严格程度。

## 4. `memory/docs/defects/<模块>/BUG-<issue>.md`

```markdown
---
uid: BUG-1234
status: Confirmed
issue: opensourceways/backlog#1234
guard: INT-002
relations:
  - violates: REQ-FRONTEND-001
---

## Description

重试失败任务时，原任务被直接改写为新任务，导致历史记录丢失。

## Assertion

重试失败任务不得改写原任务记录。

## Root Cause

待查。
```

- `uid` 用 `BUG-<issue号>`，没有 issue 先开 `[缺陷]` issue，不自造编号。
- `Description` 不复制复现步骤；`guard` 指向回归 INT、规则或人工验收记录；`Root Cause` 查不清写「待查」。
- 状态：`Confirmed`（从 issue 建）；后续由任务流程流转，补录不改。

## 5. `AGENTS.md` 阅读指引托管块

```markdown
## 项目资产（memory/）

- 需求：`memory/docs/requirements/<模块>/REQ-*.md`
- 缺陷：`memory/docs/defects/<模块>/BUG-*.md`
- 测试意图：`memory/intents/<模块>/*.feature`
- 规则：`memory/rules/BUG-*-*.yaml`
- 配置：`memory/config.yaml`

动手前先查相关需求、缺陷和已有场景；测试用 `INT-xxx` 标签对应 `.feature` 场景。
状态为 `Backfill` 的文件只描述现状，动机不明处标「来源不明，待人确认」。
```

只写去哪读、怎么用，不写具体任务做法。

## 6. 补录报告（PR 描述）

```markdown
## 补录范围

- 模块：frontend（docker/frontend）
- 测试命令：python3 -m pytest tests/ -q
- 行为条目：12

## 覆盖情况

| 类别 | 数量 | 说明 |
| --- | --- | --- |
| 已落 REQ | 4 | REQ-FRONTEND-001..004 |
| 已落 INT 场景 | 8 | 对应现有测试 11 条 |
| 已落 BUG | 1 | BUG-1234（已有 issue） |
| 未覆盖 | 4 | 纯配置 2；测试不稳定 2 |

## 待确认

- REQ-FRONTEND-002 动机来源不明，待人确认。
- 历史缺陷「xxx」未找到 issue，需建 `[缺陷]` issue 后补 BUG 文件。
- `tests/test_xxx.py` 基线偶发失败，未打标签。

## 校验

- 基线测试：通过（失败 0 / 跳过 2）
- 分类检查：已有场景 0 / 新增 @new 8 / 未定义 0 / 失败 0
- diff 范围：`memory/**`、测试标签注释、`AGENTS.md` 指引

## 明确没做

- 未改业务代码和测试断言。
- 未把 `Backfill` 转 `Active`，未去掉 `@new`。
- 未补其他模块。
```
