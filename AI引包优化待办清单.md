# AI 引包优化待办清单

依据《AI 引包功能评估：质量与可用性》整理。每项是一次可以独立提交、独立验证的改动，按建议的实施顺序排列；有前置依赖的在条目里注明。完成一项勾一项。

## 第一阶段：先把现有问题收口

这几项改动小，不依赖其他项，先做完可以让后面的改动有可靠的验证基础。

- [ ] 1. 超时出口回写进度。`orchestration/single/loop.py` 的超时、轮数超限、inode 不足三个退出点在写终态前先调用 `publish_workflow_fields`，与 `fail` 路径一致。完成标准：模拟超时的单测断言 Redis 里有 `built_pkgs`、`pkg_decisions`、`report`、`spec_current`。
- [ ] 2. 修复 25 个失败的测试。`tests/build_rpm/test_pre_check_deps.py` 21 个、`tests/quirks/test_supervisor_read_semantics.py` 4 个，逐个判断是测试过期还是实现回归，修到全绿。完成标准：`pytest` 零失败，CI 把测试结果设为必过。
- [ ] 3. 打 tarball 时排除 `.git`。`build-rpm/SKILL.md` 第 4 节和 `submit_fix.py` 的 `tar` 命令加 `--exclude=.git`。完成标准：用浅克隆目录打出的 tarball 里没有 `.git`。
- [ ] 4. 补丁文件规范检查。新增脚本：`.patch` 文件名符合 `PATCH-(BUGFIX|CVE|FEATURE)-内容`，spec 里 `PatchN` 编号连续，每个补丁文件都被 spec 引用；接入提交前门禁，与离线检查同级。`build-rpm` 规范同步改为"源码修改落成 `.patch` 文件，不在 `%prep` 里用 `sed` 改源码"。完成标准：命名不合规的补丁在提交 COPR 前被拦下。
- [ ] 5. 任务记录保留期从 7 天延长到 14 天。前端 `_JOB_TTL`、worker `LOGS_TTL_SECONDS` 和 `SESSION_RETENTION_SECONDS` 的默认值一起改。完成标准：新建任务的 TTL 为 14 天。

## 第二阶段之前可以穿插做：删减

这几项不新增功能，只减少代码。第 2 项做完后随时可以开始，越早做，后面各项改动的范围越小。

- [ ] 31. 删除没有调用方的代码。`archive/publish.py`、`sync_rpms_to_repo.py`、`init_archive_repo.py` 及其测试；`review-rpm` 的 critique 阶段、`spec-review-rules.md`、`review/spec_review.py`；`building/inputs.py` 的 `prepare_container`、`run_in_container` 和各依赖分析器里的容器参数；评审规则里的"硬编码容器名"检查。完成标准：全仓搜索不到对以上符号的引用，测试全绿。
- [ ] 32. 去掉 `import-package-step` 的 bash 调度层。supervisor 决定动作后，由 Python 直接按动作启动对应代理（`pkg-evaluator`、`pkg-builder`、`pkg-fixer` 等），不再经过 `opencode run --command import-package-step`。删除该 skill 的 bash 分支和只做 JSON 到 bash 变量转换的 `read_*`、`print-summary` 脚本。完成标准：单包任务的每一步在时间线里仍然是"决策、动作、回写"三段，结果与改造前一致。
- [ ] 33. 合并收尾的两次大模型调用。feedback 和 summary 合成一次报告生成，报告里保留原来的质量反馈和修复过程摘要两部分；经验提炼改为可选。完成标准：报告内容不减少，收尾只调用一次代理。
- [ ] 34. 多架构修复改为统一全量重交。删除按（包，架构）计数的修复状态、`skip_chroot`、影响面判定和增量重交逻辑；某个架构连续失败达到上限时，整体按失败处理并在报告里注明是哪个架构。完成标准：单架构任务行为不变，多架构任务的修复状态文件只剩按包计数的一种。
- [ ] 35. 合并两套源码定位逻辑。ROS 批量链的 `ros/fetch.py`、`ros/prep.py` 复用单包链的源码下载和参考仓查找，只保留 ROS 特有的清单解析、分支选择和修正资产应用。完成标准：下载源码的代码只有一份，ROS 批量的 `project.list` 内容与改造前一致。
- [ ] 36. 收拢预算常量。把 20 个 `MAX_*` 归并为任务时长、单步失败、修复轮数、轮询四类，其余改为这四类的派生值，集中放在 `domain/policy.py`。完成标准：环境变量文档里列出的预算项不超过十个。

## 第二阶段：产出符合社区仓库要求

目标是任务结束时能得到一个可以直接提 PR 的目录。顺序是先修源码来源，再做产物整理，最后改 PR 提交方式。

- [ ] 6. Python 包改用 PyPI sdist 作为源码。`source_download.py` 增加 PyPI 下载路径；`spec-rules-python.md` 的 `Source0` 改为 `%{pypi_source}`，删除"统一使用 GitHub 源码"的规定；sdist 缺少 submodule 或下载失败时回退到 git 克隆，并在报告里注明。完成标准：一个纯 Python 包的 SRPM 里，`Source0` 指向的文件就是上游 sdist。
- [ ] 7. 其他语言优先使用上游发布物。C/C++、Go、Rust、Java、Node.js 的源码获取改为先下载 release 或 tag 的归档（GitHub 归档、`%{pypi_source}`、npm registry 包等），拿不到再用 `git archive` 生成；tarball 文件名与 `Source0` 里的文件名一致，`%autosetup -n` 按实测的解压目录名写。完成标准：各语言各取一个样本包，SRPM 内 tarball 的 sha256 与 `Source0` 下载到的一致。
- [ ] 8. Node.js 包不再把 Node、Bun 二进制打进 SRPM。`spec-rules-nodejs.md` 删除"预编译工具链作为 `SourceN`"的要求，改为使用 chroot 里的 `nodejs` 或对应的 RPM；确实无法避免时，`build_rpm_result.json` 标记 `prebuilt_bundled: true`，报告里提示"进社区需说明"。完成标准：默认生成的 Node.js spec 没有二进制 `SourceN`。
- [ ] 9. 生成 `<包名>.yaml`。Python 包从 PyPI 元数据推导 `version_control: pypi`、`src_repo`、`tag_prefix`，其他语言给出 `version_control` 和 `src_repo` 的最小字段，随 spec 一起落在 `pkgs/<包名>/`。完成标准：Python 任务结束后目录里有可用的 yaml。
- [ ] 10. 任务结束时生成"社区提交目录"。新脚本把 `pkgs/<包名>/` 整理成 `src-openeuler` 的布局：`<包名>.spec`、源码包、`.patch` 文件、`<包名>.yaml`，文件名与社区一致，不含 SRPM 和中间文件。ROS 批量任务按包各生成一份。完成标准：目录内容与 `src-openeuler/python-flask` 的文件构成一致。
- [ ] 11. 一键 PR 改为提交社区提交目录。`gitcode_pr/prflow.py` 增加从目录读取文件的入口，AI 引包产出的包不再解 SRPM；传统构建的包保持解 SRPM 的方式。完成标准：AI 引包的包一键 PR 后，仓库里只多出 spec、tarball、patch、yaml 四类文件。
- [ ] 12. 批量链路记录包所属的上游仓库。`project.list` 增加"上游仓库"一列，sibling 展开的包指向同一个仓库。完成标准：`demos` 仓库展开出的所有包，该列值相同。
- [ ] 13. 多包仓库合并提交。一键 PR 按上游仓库归组，同一仓库的包在一个分支上提交多份 spec，并生成或更新 `_multibuild`（flavor 列表与 spec 文件名一致）。完成标准：对 `demos` 的一批包只产生一个 PR，`_multibuild` 列出全部包。
- [ ] 14. 提交前用社区 rpmlint 配置检查。把 `src-openeuler` 的 rpmlint 配置带进 worker，对最终 spec 跑一遍；再加一条 `%files` 顺序与 `%package` 定义顺序一致的检查。错误级别的问题拦下，警告写进报告。完成标准：`%files` 顺序颠倒的 spec 被拦下。
- [ ] 15. 在 EulerMaker 上做合入前验证。给用户一个可选入口：把社区提交目录推到用户在 EulerMaker 的个人工程并触发构建，结果回写到报告。需要先确认 EulerMaker 是否有可用的 API，没有的话这一项降级为报告里给出手工操作步骤。完成标准：一个样本包在 EulerMaker 个人工程构建成功，报告里能看到结果。

## 第三阶段：流程

- [ ] 16. 单包任务增加确认环节。spec 和依赖预检完成后写 `preview_json`，状态置为 `waiting_confirm`，暂停在提交 COPR 之前；用户确认后继续，取消则终止。依赖第 3、6、7 项，确认页展示的 spec 应当是最终提交的 spec。完成标准：单包任务在 spec 生成后停下，确认后才出现 COPR 构建。
- [ ] 17. 确认页展示 spec 和依赖清单。前端在 `waiting_confirm` 状态下显示 spec 全文、将复用和将新建的依赖列表，提供"确认""取消"两个操作。完成标准：用户不打开日志就能看到 spec。
- [ ] 18. 依赖清单以 manifest 分析为主。`verify_spec_requires.py` 的反向比对改为对照 `pre_check.json` 的依赖列表，而不是只读 spec；spec 漏写的依赖直接补进 spec，确属多余的写进带理由的 `waived_deps.txt`。完成标准：manifest 有而 spec 没有的依赖在提交前被补齐或豁免，不再静默丢失。
- [ ] 19. 评估阶段的"幽灵依赖"结论进入决策。`pkg-evaluator` 输出 `ghost_dependency` 结论时，`gate_result` 记录该结论，supervisor 把对应依赖标为跳过，不再构建。完成标准：不生效的 `%if` 分支里的依赖不再出现在构建记录中。
- [ ] 20. ROS 批量纳入非 ROS 依赖。`gen_project_list.py` 把 `lang` 不是 ros 的登记依赖也加入构建集，走普通单包链的 spec 生成；做不完的话，至少在 `preview.json` 里单列"不在本批构建范围内的依赖"并在确认页显示。完成标准：依赖 `python3-transforms3d` 的 ROS 包，批量任务结束后该包在用户项目里。
- [ ] 21. Maven parent POM 坐标提取下沉到脚本。`precheck_failure.py` 对 `Non-resolvable parent POM` 直接给出 `g:a:pom:` 坐标和 `check_existing_package.py` 的查询命令，`pkg-fixer.md` 删掉对应的整段说明。完成标准：相关单测覆盖 parent POM 缺失的日志样本。
- [ ] 22. `%autosetup -n` 与包名解耦的检查下沉到脚本。`spec_lint.py` 对 ROS spec 校验 `%autosetup -n` 的值来自归档实测记录，不随 `Name:` 变化；`spec-rules-ros.md` 里对应的事故说明缩成一句。完成标准：改名后 `%autosetup -n` 跟着变的 spec 被拦下。
- [ ] 23. 提示词瘦身。第 21、22 项以及其他已经由脚本门禁覆盖的规则，从 `pkg-fixer.md`、`build-rpm/SKILL.md` 里删除，只保留"读门禁输出、按输出修"的指引。完成标准：两份文件的行数明显下降，门禁行为不变。
- [ ] 24. 统一脚本入口路径。`SKILL.md` 和 agent 提示词里的 `skills/*/scripts/*.py` 改为直接调用 `src/ai_importer` 的模块入口，删除转发用的 shim；`AGENTS.md` 里过时的 `docker/importer-worker/worker.py` 路径一并修正。完成标准：`skills/` 下不再有只做转发的脚本。

## 第四阶段：可用性与安全

- [ ] 25. 报告增加"下一步"区块。任务结束后按情况给出：能否直接一键 PR、是否需要先在 `community` 仓建仓、是否属于多包仓库、是否含预编译产物、缺哪些依赖；每条带对应入口。完成标准：成功任务的报告里能看到这几项判断。
- [ ] 26. 报告页直接提供提交入口。AI 引包报告里的"一键 PR"和"Add to openEuler"按钮直接跳到对应操作，用户不用再去 Packages 页面找包。完成标准：从报告页两次点击内进入 PR 流程。
- [ ] 27. 额度在参数校验通过后扣减，Retry 和 Edit & Retry 不重复扣。完成标准：提交一个参数错误的任务后，当日剩余额度不变。
- [ ] 28. 进度显示当前阶段。前端按时间线事件显示任务处在排队、评估、依赖构建、主包构建、修复中的哪一步，以及已用时间。完成标准：任务运行中能看到当前阶段。
- [ ] 29. `copr_token` 不再明文长期保存。job 记录里去掉 `copr_token`，worker 需要时按 job id 从加密存储或短期凭据换取。完成标准：Redis 的 `job:ai:*` 里搜不到 token 明文。
- [ ] 30. `upstream_url` 和 `pkg_sources.url` 限制主机。域名白名单加解析后内网地址拦截，worker 拉取前再校验一次。完成标准：指向内网地址的 URL 在提交时被拒绝。
