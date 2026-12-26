# AI 引包功能评估：质量、可用性与社区合规

- 日期：2026-12-23
- 评估对象：`copr_docker` 仓库 `main` 分支（提交 `57e5381`）中的 AI 引包功能，包括 `docker/ai-importer-worker/`（worker、skills、agents）和 `docker/frontend/files/` 里注入前端的 AI 引包相关 patch
- 对照基线：《openEuler 软件包引入梳理》里描述的人工引入流程和社区对仓库、spec 的要求
- 方法：通读 worker 的编排代码、6 个 skill 的规范文件和 7 个 agent 提示词，运行 worker 的测试套件，并参考近期的线上问题记录。没有实际提交线上任务，运行时行为以代码和已有记录为准

## 1. 结论

先说整体判断。

作为一个"帮用户在 EUR 里把一个上游项目构建出 RPM"的工具，它已经能工作：单包链路从评估、依赖递归、spec 生成、提交构建、失败修复到报告是完整的，ROS 批量链路有依赖闭包、分层构建和预览确认。代码在"防止 AI 把流程带偏"这件事上下了很大功夫，状态机由 Python 掌控、大模型只做单步动作、提交前有多道脚本门禁，这些方向都是对的。

作为一个"帮用户产出能提交到 src-openeuler 的包"的工具，它还没有到位。差距不在 spec 写得对不对，而在 spec 之外的东西：源码包是 worker 自己从 git 克隆打出来的，不是上游发布的 tarball；产出没有按社区仓库的布局整理；一个上游仓库含多个包的情况没有生成 `_multibuild`；构建只在 EUR 的 chroot 里验证过，没有在 EulerMaker 的门禁下跑过。这些都不是修一个 bug 能解决的，需要在流程里补一段"面向社区提交的整理和验证"。

流程设计上最值得改的有两点。第一，单包任务从头到尾要 2 到 4 个小时，中间用户没有任何介入点，spec 一生成就直接提交构建，发现方向不对最早也要等一轮构建结束；ROS 批量有预览确认，单包没有。第二，失败修复的提示词已经变成一本事故手册（`pkg-fixer` 397 行、`build-rpm` 规范 500 行），几乎每一条规则都对应一次线上事故。用提示词记教训短期有效，长期会让模型越来越难遵守，正确做法是把这些规则继续下沉到脚本门禁里，代码里其实已经在这么做了，只是还没有做完。

## 2. 现在的实现是什么样

### 2.1 规模与组成

| 部分 | 内容 | 规模 |
|---|---|---|
| worker 核心 | `src/ai_importer/`，分 worker / jobs / orchestration / evaluation / catalog / dependencies / building / ros / archive / review / session / infra 等层 | 约 4.4 万行 Python |
| skills | `build-rpm`（spec 生成与 SRPM）、`import-package-step`（单步执行器）、`ros-batch-import`、`review-rpm`、`archive-rpm-sources`、`pkg-introduce`（检查脚本） | 约 0.9 万行脚本，加 8 份语言规范 |
| agents | `pkg-evaluator`、`pkg-builder`、`pkg-fixer`、`pkg-evaluate-analyzer`、`pkg-reviewer`、`pkg-feedback`、`resolve-upstream` | 7 份提示词，共约 1200 行 |
| 前端 | 以 patch 形式注入上游 COPR 前端 | 21 个 patch |
| 测试 | 单元测试加契约快照 | 约 5.5 万行，5399 通过，25 失败 |

大模型用的是 `deepseek-v4.1-flash`，所有 agent 共用。

### 2.2 单包链路

用户在项目的 AI-Import 页填包名、上游地址、版本、构建目标，前端把任务推进 Redis，worker 按项目串行执行。一个任务的生命周期是：

1. 检查（`pkg-introduce`）：识别语言、提取版本、检查许可证、下载源码、判断仓库是否活跃。
2. 评估（`pkg-evaluator` 调 `run_gate.py`）：按固定顺序查这个包是否已经有人做过，依次是用户自己的项目、项目的外挂源、EUR 上其他人的项目、openEuler 官方源、`src-openeuler` 和 `src-openeuler-sig` 的参考仓库。命中就决定"直接复用""拿别人 SRPM 重建"或"拿社区 spec 当参考改版本"，都没命中才从头生成。
3. 依赖：先用脚本从上游的 manifest（`pyproject.toml`、`package.xml`、`pom.xml` 等）预检依赖，再对 spec 里的 `BuildRequires` 和 `Requires` 逐条查有没有提供者，没有的登记到 `dep_registry.json`，每个依赖再走一遍评估和构建，直到闭包。
4. 构建（`pkg-builder` 调 `build-rpm`）：读对应语言的规范生成 spec，过 rpmlint、依赖提供者检查、上游形态比对，打 SRPM，在 worker 本地跑一遍 `%prep` 和 `%build` 的前几分钟做冒烟，然后提交 COPR。
5. 等待与验证：worker 轮询 COPR，成功后在本地用官方源加项目源跑 `repoclosure`、`dnf install`、`dnf builddep` 三项检查。
6. 修复（`pkg-fixer`）：构建或检查失败时读日志、改 spec、重新提交。每个包每个架构最多 8 轮修复，连续 2 轮没有产出就停。
7. 收尾（`pkg-feedback`）：生成报告、提炼经验写进 `lessons/<语言>.json`，供下次生成 spec 时注入。

任务总时长上限 4 小时，决策轮数上限 200。

### 2.3 ROS 批量链路

ROS 任务不走上面的状态机。输入是一行一个包名，最多 256 个。流程是：逐包定位源码、展开同仓库的其他包、递归算依赖闭包、把官方源和 SIG 源里已有的包剪掉；按依赖关系做拓扑分层；生成预览等用户确认，确认时可以逐包指定 tag、分支或 commit；然后按层并行准备、按拓扑序提交、层与层之间等全部结束再进下一层。失败的包进修复闭环，最多 5 轮，仍失败就把依赖它的上层包标为跳过。

spec 优先用模板确定性生成（`gen_ros_spec.py` 按 `spec-rules-ros.md` 渲染），模板处理不了的才交给大模型。模板的形态和 ROS SIG 用 `ros-porting-tools` 批量生成的 spec 一致：`Name: ros-humble-<包名>`、安装到 `/opt/ros/humble`、单包整树拥有加 `-devel`/`-doc`/`-runtime` 虚拟别名、关闭 debuginfo，并自带 76 个包的修正资产（补丁、依赖增删、整份 spec）。

### 2.4 大模型在哪里介入

| 环节 | 谁做 |
|---|---|
| 语言识别、版本提取、许可证检查、源码下载 | 脚本 |
| 是否已有包、参考仓库定位 | 脚本 |
| 依赖预检、依赖提供者校验、ROS 依赖名反幻觉校验 | 脚本 |
| spec 生成 | 大模型（ROS 多数包用模板） |
| 构建失败诊断与修 spec | 大模型 |
| 构建日志结构化提取、修复轮数、熔断 | 脚本 |
| 质量评审、报告、经验提炼 | 大模型 |
| 状态推进、轮询、取消、归档 | 脚本 |

这个分工是整个设计里最合理的一部分。

## 3. 做对了什么

决策权在 Python 手里。每一步"接下来做什么"由 `step_supervisor` 的规则链决定，大模型每次只执行一个动作就退出，崩溃或跑偏不会把整个任务带走。状态全部落在 session 目录的文件里，任务可以从任意一步续跑。

先查有没有、再决定做不做。四级级联查找对应人工流程里"先看社区有没有人做过"这一步，而且能把社区已有 spec 当作起点改版本，保留了子包结构和历史 changelog，这是产出能合回原仓库的前提。

提交前的门禁是实打实的。离线检查拦住 `%prep` 里联网下载的 spec，形态比对拦住与社区仓库子包、架构不一致的产物，本地冒烟把"解压目录名写错"这类错误从 90 分钟的 COPR 往返压缩到几分钟。zfs 事故之后，依赖检查也改成先展开 spec 再读，不生效的 `%if` 分支和 `or` 依赖不再被误登记。

ROS 链路基本复刻了 SIG 的批量做法。模板优先、修正资产复用、SIG 源作为项目外挂源，这几件事让 ROS 包的 spec 质量明显高于其他语言。

## 4. 流程设计上的问题

### 4.1 输入是"包名"，但包名本该是结果

表单第一项是 Package Name，它同时是 COPR 里的包名和 spec 里 `Name:` 的依据。用户得先知道这个包在 openEuler 里叫什么：Python 包多数叫 `python-xxx`，但 `numpy`、`pyyaml` 叫裸名；ROS 包叫 `ros-humble-xxx`。填错了，要么评估阶段找不到社区参考仓，要么生成后被名字不一致检查拦下，两次不一致任务直接失败。

gate 阶段已经会反查社区仓库名并把它写进 `expected_shape.srpm_name`，但前提是用户填的名字能命中候选列表。更顺的做法是让用户只给上游地址和版本，包名由系统按社区命名习惯推导出来，再让用户确认。

### 4.2 源码包是 worker 自己造的

`build-rpm` 拿源码的方式是 `git clone --depth=1 --branch <tag>` 到 `sources/<包名>/`，然后 `tar --hard-dereference -czf` 打成 `<包名>-<版本>.tar.gz`，目录名用 `--transform` 改成 `<包名>-<版本>`。这样做的后果：

- spec 里的 `Source0` 写的是 GitHub 的归档地址，但 SRPM 里装的并不是从那个地址下载的文件，而是本地克隆后重新压缩的快照。社区要求源码包与 `URL` 指向的上游一致，评审时对照不上。
- tar 命令没有排除 `.git`，浅克隆的 `.git` 目录会一起进 tarball。
- 文件名是 `python-requests-2.32.3.tar.gz` 这种 RPM 风格，社区仓库里放的是上游原文件名 `requests-2.32.3.tar.gz`。
- Python 规范明确写着"统一用 GitHub 源码，不用 PyPI sdist"，理由是 sdist 可能缺 submodule。这个理由对少数包成立，但社区绝大多数 Python 包用的就是 PyPI 的 sdist，两者对不上。

对少数确实需要 git 仓库的包，社区接受的做法是 `Source0` 指向 commit 归档 URL，文件名用 `#/<名字>.tar.gz` 重定向，这样至少 URL 和文件是真实对应的。

### 4.3 依赖信息经过了三次转手

依赖的源头是上游 manifest（`pyproject.toml`、`package.xml`、`pom.xml`），这是最可靠的一份。现在的流程是：脚本先从 manifest 预检一份依赖，大模型参考这份结果写 spec，然后另一个脚本再从 spec 文本里把 `BuildRequires` 读出来逐条查提供者、登记缺口。spec 成了依赖信息的中转站，而 spec 是大模型写的，它漏写、改名、写进不生效的分支，后面的登记就跟着错。zfs 事故里 14 个依赖全部来自不生效的 `%if` 块，就是这样产生的。

另一个例子是评估阶段：大模型在依赖记录里写了"这是幽灵依赖"，但流程不消费这个结论，照样把它构建了一遍。两个问题都已修了一部分（先展开 spec 再读），但"从 spec 反推依赖"这个结构还在。更稳的做法是以 manifest 分析结果为依赖清单的主来源，spec 只用来交叉验证，两者的差异要么补进 spec，要么记进豁免文件。

### 4.4 单包任务没有用户介入点

从提交到出结果要 2 到 4 小时（11 月的统计：依赖 50 个以下的中位数 1.8 小时，70 到 120 个的 4.1 小时；依赖复用率 67% 到 82%）。期间用户能做的只有取消。spec 在任务开始后十几分钟就生成了，但要等构建、检查、修复全部结束才能在报告里看到；发现 License 填错、包名不合意、子包拆法不接受，只能用 Rework 再跑一轮。

ROS 批量有"预览确认"这一步，单包完全可以有同样的设计：spec 和依赖清单生成后暂停，用户看过再继续。这一步能把大量"方向性错误"挡在构建之前。

### 4.5 修复闭环的成本和提示词膨胀

每次修复是一轮"COPR 构建（排队加构建，几十分钟到 90 分钟）→ 拉日志 → 大模型诊断 → 改 spec → 重交"。单包最多 8 轮，任务 4 小时上限到了就停，这时报告只有一行超时。

`pkg-fixer.md` 里的规则几乎每条都带一个事故编号或"实踩"注释：Maven parent POM 不能用裸名、`%autosetup -n` 不能跟着包名改、不能把 `Requires` 降级成 `Recommends`、GitHub commit 归档根目录是纯 SHA。这些知识是对的，但放在提示词里意味着模型每次都要在几百行规则里找对那一条。代码里已经有把规则下沉的例子（`verify_ros_spec_deps.py`、`precheck_failure.py`、`verify_spec_requires.py`），继续做下去比继续往提示词里加更可靠。

### 4.6 ROS 批量的边界没有闭合

`ros-batch-import/SKILL.md` 的"已知边界"写明：批量任务里登记的非 ROS 依赖（比如 ROS 包依赖的 Python 库）只进 `dep_registry`，不在批量构建集里，"其构建由普通引入链/后续任务承担"。这意味着一个 ROS 包依赖 `python3-transforms3d` 这类包时，批量任务可能报成功，但这个依赖并没有进用户项目，装上后 import 会失败。CI 的可安装性检查能发现一部分，但 Python 模块级的缺失查不出来（规范里自己记录了 transforms3d 事故）。

### 4.7 前端以 patch 形式维护

21 个 patch 在镜像构建时打到上游 COPR 前端上，AI 引包相关的大约 10 个。好处是能跟上游同步，代价是每次上游改动都可能让 patch 冲突，而且业务逻辑（权限、额度、任务接口）散在 patch 文件里，不能像普通模块一样测试。

## 5. 产出和社区要求的差距

把 AI 引包的产物和《引入梳理》第 1.1 节列的仓库要求逐项对照。产物指 SRPM 里的内容，以及"一键 PR"提交到 `src-openeuler` 的内容（PR 流程是把 SRPM 解开，把里面的文件逐个提交到目标仓库）。

| 社区要求 | 当前产出 | 差距 |
|---|---|---|
| `<包名>.spec`，文件名等于主包名 | 有；社区已有包时 `Name:` 沿用社区名 | 满足 |
| 源码包与 spec 里 `URL` 指向的上游一致，不带预编译二进制 | 自制 git 快照，含 `.git`，文件名是 RPM 风格；Node.js 规范要求把 Node、Bun 二进制作为 `SourceN` 打进 SRPM，npm 包优先用带预编译 `dist/` 的 registry 包 | 不满足。Node.js 这条是为了在 EUR 离线构建通过而写的，与社区规定相反 |
| 补丁以 `.patch` 文件提供，命名 `PATCH-(BUGFIX\|CVE\|FEATURE)-内容`，spec 里连续编号 | 规范没有补丁命名要求；大模型倾向在 `%prep` 里写 `sed`，评审阶段把"直接改源码"记为违规，但不阻止归档 | 部分满足。提交前没有机械检查补丁文件和命名 |
| `%files` 顺序与 `%package` 定义顺序一致，`-help` 子包放文档 | `-help` 子包有（Python 规范有模板）；`%files` 顺序没有检查 | 未验证 |
| 子包依赖主包写完整版本 | C/C++ 规范有 `Requires: %{name} = %{version}-%{release}` | 满足 |
| `%check` 跑上游测试 | C/C++ 模板有 `%ctest`；Python 规范不写测试依赖、没有 `%check`；Java 默认 `%mvn_build -f`；ROS 关闭测试 | 部分满足。Python 包进社区会被要求补 `%check` |
| 不允许直接禁用 debuginfo | C/C++ 只对纯头文件库关闭；ROS 全部关闭，与 SIG 模板一致 | 满足 |
| 离线可构建 | 提交前离线检查，联网即拦 | 满足，这是做得最扎实的一项 |
| 与社区既有仓库的子包、架构、Source 资产一致 | 形态比对，不一致拦下，等价变更可带理由覆盖 | 满足 |
| 可选的 `<包名>.yaml`，供社区自动升级脚本识别 | 不生成 | 缺失。Python 包的 `version_control: pypi` 和 `src_repo` 可以自动推导 |
| 新包先在 `community` 仓提建仓 yaml，再向制品仓提 PR | 一键 PR 直接对 `src-openeuler/<包名>` 操作，仓库不存在时 fork 失败；另有"Add to openEuler"按钮把 SRPM 地址交给外部服务 | 建仓这一步靠外部服务或用户手工，报告里不提示 |
| 一个上游仓库多个包：仓库里多份 spec 加 `_multibuild` | 批量链路把同仓库的包展开成独立的 COPR 包，一键 PR 按包名逐个提，代码里没有 `_multibuild` 的处理 | 不满足。`demos`、`common_interfaces` 这类仓库会被拆成多个 PR，且都缺 `_multibuild`，合入前要人工整理 |
| 合入后在 EulerMaker 离线构建通过 | 只在 EUR 验证；EUR 的 chroot 和 EulerMaker 的构建环境、门禁检查项不是同一套 | 缺失。至少应跑一遍社区使用的 rpmlint 配置 |

概括起来：spec 本身的质量靠规范、参考仓和门禁撑着，大体能用；源码包、补丁文件、仓库布局这些"spec 之外的产物"还没有按社区的样子整理，这是产出进社区前最大的缺口。

## 6. 可用性

从用户角度看，现在的主要问题：

- 等待时间长且不透明。2 到 4 小时的任务，页面上只有进度文字，没有"预计还要多久"和"现在卡在谁身上"（是排队、构建还是修复）。
- 失败后的信息不够。历史任务看不到提交参数、失败后没有重试按钮这两项已经解决。超时任务的报告仍然为空：超时出口直接写终态，不回写已经完成的包清单、处置决策和报告字段，用户无法判断任务做到了哪一步。
- 额度按账号每天 5 次，参数校验失败也扣，重试也扣。对需要反复调参的用户偏紧。
- 报告回答了"做了什么"，没回答"下一步做什么"。一个成功任务结束后，用户要自己去 Packages 页面找包，再去点一键 PR 或 Add to openEuler；新包需要先建仓、多包仓库需要 `_multibuild`、含预编译产物需要说明，这些都不会出现在报告里。
- 任务日志和 session 只保留 7 天，超时的 4 小时任务加上排查时间，很容易过期。

## 7. 代码与可维护性

分层和门禁是认真的：`pyproject.toml` 里配了 ruff、mypy、import-linter 和覆盖率门槛，有 Redis、session、时间线、词表的契约快照测试。这些在一个 AI 辅助开发的项目里不多见。

需要关注的地方：

- 测试有 25 个长期失败（`tests/build_rpm/test_pre_check_deps.py` 21 个，`tests/quirks/` 4 个）。门禁存在但已经不拦人，时间长了会失去意义。
- 实现已经迁到 `src/ai_importer/`，但 `SKILL.md` 和 agent 提示词仍然按 `skills/*/scripts/*.py` 的路径调用，靠 shim 转发。两套路径并存，新人容易改错地方。
- `AGENTS.md` 有两份，worker 那份仍写着 `docker/importer-worker/worker.py`，实际入口已经是 `src/ai_importer/worker/`。
- 安全方面，此前的一次安全评审指出任务接口不校验归属、job 里明文存 `copr_token`、`upstream_url` 不限主机等问题。现在 `ai_import_ownership.patch` 已经加了任务归属和提交人校验，token 和 URL 白名单这两项这次没有重新核对。

### 7.1 哪些代码不是必须的

代码量里有一部分是可以直接去掉或者换个设计就不用存在的。

已经没有调用方的部分：

- `archive/publish.py` 及配套的 `sync_rpms_to_repo.py`、`init_archive_repo.py`，约 1300 行加对应测试。这是早期"把 RPM 推到用户 git 仓库"的逻辑，现在的归档步骤只是复制 session 目录。
- `review-rpm` 的 critique 阶段、`spec-review-rules.md` 和 `review/spec_review.py`。收尾规则里已经写明"跳过 critique，直接 feedback 到 summary"。
- 本地 Docker 构建模式的残留：`building/inputs.py` 里的 `prepare_container`、`run_in_container`，各语言依赖分析器里的容器参数，评审规则里的"硬编码容器名"检查。构建早已全部在 COPR 完成。

为补偿设计选择而存在的部分，换掉选择就能删掉：

- `import-package-step` 这一层。supervisor 已经用 Python 决定了下一步动作，却把动作通过 `SV_*` 环境变量交给大模型，让大模型执行一段 bash 的 `case` 分支，再由 bash 启动子代理。为此配套了 33 个脚本，其中 `cli/` 下的 `read_session`、`read_gate_fields`、`read_build_result` 等只负责把 JSON 转成可以被 bash `eval` 的变量。改成 Python 直接按动作启动对应代理，这一层和"不要重复读 supervisor"之类的注意事项都不需要了。
- 自制 tarball 带来的 `--transform`、`--hard-dereference`、解压目录名实测纪律、`%autosetup -n` 与包名解耦的检查，以及冒烟门禁里大量的"路径写错"案例。改用上游发布的 tarball 后，这些大多不再出现。
- 用户手填包名带来的 `SRPM_NAME`、`expected_shape`、MISMATCH 计数和 `regenerate` 路由。包名改成系统推导、用户确认后，MISMATCH 这一整条路径可以删。
- 多架构按架构分别修复的逻辑：修复计数按（包，架构）记、`skip_chroot`、`chroot-local` 和 `global` 两种影响面、增量重交。这一套是为了省下已经成功的架构的重建时间，如果统一全量重交，整套状态都可以去掉，代价是多架构任务多花构建时间。
- 收尾阶段的 feedback、summary 两次大模型调用，加上提炼经验写进 `lessons` 文件的机制。经验注入对成功率的提升没有数据支撑，feedback 和 summary 可以合并成一次报告生成。
- 两套源码定位逻辑：单包链的 `catalog/cascade.py`、`evaluation/check/source_download.py` 和 ROS 批量链的 `ros/fetch.py`、`ros/prep.py` 都在做"找到源码、找到参考仓、下载"这件事。
- 20 个 `MAX_*` 类的预算和熔断常量，分属任务、步骤、修复、轮询、委托等不同层次，有几组是可以合并的。

不建议动的部分：supervisor 状态机、脚本先行的分工、四级级联查找、依赖提供者校验、离线检查、ROS 模板和修正资产、提交前冒烟、CI 三项检查。这些各自解决一个真实出现过的问题，而且是产出质量的主要来源。

## 8. 优化建议

按"先让产出能进社区，再让流程更好用"排序。

### 第一优先级：产出合规

1. 源码获取改成优先用上游发布物。Python 用 PyPI sdist，C/C++、Go、Rust 用 release 或 tag 的归档 URL 下载，`Source0` 必须是真实可下载的地址，tarball 文件名与 URL 里的文件名一致；确实需要 git 的（submodule、无发布物）用 commit 归档 URL 加 `#/` 重定向。tar 时排除 `.git`。
2. 增加一个"社区提交包"的产物。任务结束时除了 SRPM，按 `src-openeuler` 的布局整理一个目录：`<包名>.spec`、源码包、`.patch` 文件、可选的 `<包名>.yaml`，一键 PR 提交这个目录而不是解开 SRPM。补丁文件和命名在这一步做机械检查。
3. 处理一个仓库多个包。批量链路展开 sibling 包时记住它们所属的上游仓库，一键 PR 时按仓库归组，一次 PR 提交多份 spec 并生成 `_multibuild`。
4. 对含预编译产物的包给出明确处置。Node.js 的 Node、Bun 二进制进 SRPM 只能作为 EUR 侧的过渡做法，报告里要标注"含预编译二进制，进社区需说明或改为源码构建"。
5. 在报告前增加社区门禁预检：至少用社区使用的 rpmlint 配置跑一遍，`%files` 顺序、补丁命名一起检查。条件允许的话，在 EulerMaker 的个人工程自动触发一次构建，把结果带回报告。

### 第二优先级：流程

6. 单包任务加 spec 预览确认。spec 和依赖清单生成后进入 `waiting_confirm`，用户可以改包名、接受或取消，再提交构建。
7. 依赖清单以 manifest 分析为主、spec 为辅。两者不一致时要么补 spec，要么写进带理由的豁免文件；评估阶段的"幽灵依赖"结论要进决策，不再构建。
8. ROS 批量把非 ROS 依赖纳入构建集，或者至少在预览里明确列出"这些依赖不在本批构建范围内"。
9. 继续把提示词里的硬规则下沉成脚本门禁，然后给提示词瘦身。优先处理 `pkg-fixer.md` 里的 Maven parent POM、ROS 包名归一化、`%autosetup -n` 不随包名改这几条，它们都是可以用脚本判定的。
10. 修复 25 个失败的测试，让门禁重新生效；把 `SKILL.md` 里的脚本路径统一指向新位置。

### 第三优先级：可用性与安全

11. 报告末尾加"下一步"：这个包能否直接一键 PR、是否需要先建仓、是否是多包仓库、是否含预编译产物，各给一个入口。
12. 额度在参数校验通过后再扣；Retry 不重复扣。
13. 核对 token 存储、`upstream_url` 主机限制这两项安全问题的现状。

## 附录 A：主要依据

- 代码：`docker/ai-importer-worker/`（`README.md`、`AGENTS.md`、`skills/build-rpm/SKILL.md`、`skills/build-rpm/spec-rules-*.md`、`skills/ros-batch-import/SKILL.md`、`skills/review-rpm/SKILL.md`、`opencode/agent/*.md`、`src/ai_importer/catalog/cascade.py`、`src/ai_importer/evaluation/gate/run_gate.py`、`src/ai_importer/evaluation/ci/run_ci_check.py`、`src/ai_importer/evaluation/check/source_download.py`、`src/ai_importer/building/submit_fix.py`、`src/ai_importer/evaluation/check/license.py`）
- 前端：`docker/frontend/files/gitcode_pr/prflow.py`、`add_openeuler_pkg.patch`、`ai_import_ownership.patch`
- 测试：在 `docker/ai-importer-worker/` 下执行 `PYTHONPATH=src python3 -m pytest -q`，5399 通过、25 失败
- 耗时与成功率：2026-10-26 至 30 正式环境 19 个任务的统计
- 线上问题：`lustre-release` 引入时 `or` 依赖被重复构建、超时任务报告为空、失败任务没有重试入口三份问题记录
- 安全评审：AI 引包 API 化的现状与目标评审材料

## 附录 B：没有核实的点

- 没有检查线上 SRPM 的实际内容，"tarball 含 `.git`"是根据 `build-rpm/SKILL.md` 第 4 节和 `submit_fix.py` 的 tar 命令没有排除项推断的。
- 没有验证 `%files` 顺序检查和补丁命名检查在社区 PR 的 CI 里具体怎么执行，只确认了 AI 引包这边没有对应检查。
- ROS 批量任务里非 ROS 依赖最终是否会由用户另行提交任务构建，没有看到线上样本，只依据 `SKILL.md` 的"已知边界"。
- `copr_token` 明文存储和 `upstream_url` 主机白名单是否已修复，这次只确认了归属校验的 patch 存在。
