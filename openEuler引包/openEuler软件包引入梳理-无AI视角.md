# openEuler 软件包引入梳理

- 日期：2026-12-22
- 范围：C/C++、Python、Java、Go、Rust、Node.js 六类语言包，ROS 包，单仓多子包，以及"构建要准备什么、产出什么"
- 视角：只讲今天社区里已经存在的、由人来走的流程；文末才对照到 EUR 上能怎样提交
- 事实来源：openEuler 社区仓库 `community`（AtomGit）的引入规则与打包规范、`src-openeuler` 真实 spec、`repo.openeuler.org` 24.03-LTS 的包索引、ROS SIG 门户仓 `openeuler/ros`（AtomGit）的文档、本机 `ros-porting-tools/legacy`。数字都标了取数日期，可按附录命令复现
- 托管平台：openEuler 社区代码仓现已迁到 **AtomGit**（`https://atomgit.com/openeuler`、`https://atomgit.com/src-openeuler`），本文所有仓库地址以 AtomGit 为准。Gitee 上的同名仓库是迁移前的旧副本，部分已不再更新（例如 ROS SIG 的包登记目录就只在 AtomGit 上有新结构）；ROS SIG 的个别文档里还残留 gitee.com 链接，按历史资料看待

---

## 0. 先建立全局图

所有语言、所有类型的软件，进入 openEuler 的路径只有一条主干，分为**先自验证、再进制品仓、最后官方构建发布**三段：

```
【A 开发与自验证】不碰官方制品仓
上游社区源码（tarball / git tag）
   │
   ▼
人写一份 RPM spec（+ 补丁 + 源码包）              ←─ 唯一的"翻译"工作，各语言只差在用什么宏/工具链
   │                                                  （这三样是源码形态，放个人仓库；构建时先打成 SRPM）
   ▼
个人 git 仓库（一仓一包）→ 本地 rpmbuild / mock 或 EUR 项目（SCM 指向个人仓库）反复构建
   │                        ↑ 失败就改 spec/补丁，直到全 chroot 构建通过、装包冒烟通过
   ▼ 验证通过
【B 进入制品仓】提交给社区
选型自检 → 建仓申请（community 建仓 PR / Issue，新包才需要）→ 向 src-openeuler/<包名>（或 src-openeuler-sig/<包名>）提 spec/补丁 PR
   │                         ↑ 门禁 CI + EulerMaker 自动编译检测，SIG/TC review；已有包升级直接走 fork + PR ←┘
   ▼ 合入
【C 官方构建与发布】EulerMaker 负责
master/版本分支上的 daily build（openEuler:Factory）→ 随版本发布到 repo.openeuler.org（OS / everything）
或 Multi-Version 分支 → 发布到 EPOL/multi_version（如 ROS）
```

三个贯穿全文的结论，先说在前面：

1. **构建系统是"语言盲"的**。EulerMaker 和 EUR 都是 rpm-build + mock。它们读 spec，执行 `%prep/%build/%install/%check/%files`，用 `dnf` 按 `BuildRequires` 装依赖。`pom.xml`、`go.mod`、`Cargo.toml`、`package.json`、`pyproject.toml`、`package.xml` 里的依赖**不会**被构建系统自动解析——必须由打包者翻译成 spec 里的 `BuildRequires:`/`Requires:`，而且每一项都得是 openEuler 仓库里已经有的 RPM 名。
2. **所以"引入一个包"的真实成本 = 把它依赖闭包里所有还没进 openEuler 的东西也引进来**。社区规则写得很直白："要保证软件包的编译依赖和安装依赖已经存在于 openEuler 仓库中。如果没有，需要一并打包引入。"各语言生态在 openEuler 上的厚薄，直接决定了这件事是 10 分钟还是 10 天。
3. **仓库结构的要求对所有语言一致**：一仓一包、一个主 spec、源码用 tarball（大文件走社区 LFS）、补丁 `.patch` 连续编号、`License` 必须 SPDX、`changelog` 固定格式、依赖必须写全且指向 RPM 名、不允许跳过自测用例、不允许带预编译二进制。

---

## 1. 通用底座：仓库结构、依赖写在哪、引入流程

### 1.1 一个 src-openeuler 仓库长什么样

以 `src-openeuler/python-flask` 为例，master 分支只有这几样：

| 文件 | 作用 | 硬要求 |
|---|---|---|
| `python-flask.spec` | 唯一的构建描述 | 必须有；文件名 = 主包名；英文；`%files` 顺序与 `%package` 定义顺序一致 |
| `flask-3.1.1.tar.gz` | 上游源码 | 必须与 spec 里 `URL` 指向的上游一致；**不要带预编译二进制**（固件类豁免）；>5MB 走社区 LFS：官方仓库根目录已带 `.lfsconfig`（指向 `artlfs.openeuler.openatom.cn`，**贡献时不要改它**），fork 后本地用 `git config --local lfs.url https://artlfs.openeuler.openatom.cn/<AtomGit 用户名>/<仓库名>` 推送，认证用 AtomGit 用户名 + 访问令牌（PAT） |
| `*.patch` | 下游补丁 | `.patch` 结尾、文件头注释 `PATCH-(BUGFIX\|CVE\|FEATURE)-内容`、spec 里 `Patch0,1,2…` 连续编号 |
| `python-flask.yaml` | 上游元数据（可选） | 形如 `version_control: pypi / src_repo: flask / tag_prefix: "^v" / separator: "."`，供社区自动升级脚本识别"去哪拿新版本、版本号怎么切" |
| `README.md` | 说明 | 可选 |

注意：仓库里存的是 spec、patch、tarball 这些**散文件**，不是 SRPM。SRPM 是构建时用 `rpmbuild -bs` 从这些文件打出来的（便于 diff、review、LFS 和替换单个补丁）。

仓库本身的"户口"不在仓库里，而在 `atomgit.com/openeuler/community` 仓库：

```
community/sig/<SIG 名>/src-openeuler/<首字母>/<包名>.yaml        ← 建仓申请（name/description/upstream/branches），引入的第三方包
community/sig/<SIG 名>/src-openeuler-sig/<首字母>/<包名>.yaml    ← 由 SIG 自己维护的包（ROS 包登记在这里，见第 3 节）
community/sig/<SIG 名>/sig-info.yaml（或 OWNERS）               ← 把 src-openeuler/<包名> 挂到某个 SIG 的 repositories 列表
```

建仓 yaml 里的 `branches` 列表就是仓库初始会创建并保护的分支，分支模型见下一节。

### 1.2 分支模型

- 普通包：`master` + 每个版本一条 `openEuler-<版本>`（如 `openEuler-24.03-LTS`），开发期用 `-Next`（如 `openEuler-24.03-LTS-Next`）。`python-flask` 这一个包就有 27 条分支，从 20.03 到 25.09。
- **多版本包**（同一软件要并存多个大版本，如 ROS、OpenStack、Python 多版本）：分支名固定为 `Multi-Version_<名字>_<openEuler 版本>`，发布目录在 `EPOL/multi_version/` 下。这是理解 ROS 包的第一把钥匙，见第 3 节。

### 1.3 依赖到底写在哪

| 依赖类型 | 写在 spec 哪里 | 构建系统怎么用 |
|---|---|---|
| 编译依赖 | `BuildRequires:` | mock 在 chroot 里 `dnf install` 这些 RPM，然后才跑 `%build` |
| 运行依赖 | `Requires:` | 写进 RPM 元数据；安装时 dnf 解析；缺依赖会在安装阶段报错，构建阶段不报 |
| 子包对主包 | `Requires: %{name} = %{version}-%{release}` | 社区规范强制 devel/子包写完整版本，否则单包升级会出兼容问题 |
| 可选功能 | `Recommends:/Suggests:/Supplements:/Enhances:` | 插件、addon 类 |
| 虚拟能力 | `pkgconfig(foo)`、`mvn(g:a)`、`npm(name)`、`perl(strict)`、`dist(foo)` | 由依赖生成器自动产出或手工声明，是跨语言"按能力依赖"的标准写法 |

#### 子包对主包的依赖

一个 spec 可以切出多个 RPM，以 `src-openeuler/zlib` 的 spec 为例：

```spec
Name:             zlib
Version:          1.4
Release:          1
...
%package          devel
Summary:          Header files and libraries for Zlib development
Requires:         %{name} = %{version}-%{release}

%package          -n minizip
...
Requires:         %{name} = %{version}-%{release}

%package          -n minizip-devel
...
Requires:         minizip = %{version}-%{release}
Requires:         %{name}-devel = %{version}-%{release}
```

`Name:` 对应的 `zlib` 是主包，`%package devel` 定义的 `zlib-devel`、`%package -n minizip` 定义的 `minizip` 都是子包（不写 `-n` 时，子包全名是 `<主包名>-<子包名>`）。它们来自同一个源码包、同一次 `%build`，但打包成彼此独立的 RPM，安装和升级由 dnf 分别处理。

只装 `zlib-devel` 编译程序时，dnf 不会自动知道还需要运行库 `zlib`，除非子包自己声明。`Requires: %{name} = %{version}-%{release}` 展开后就是 `Requires: zlib = 1.4-1`，把子包锁在同一次构建的主包版本上。如果只写 `Requires: zlib`，RPM 会认为任意版本都满足；当 zlib 已经升到 1.4-2、zlib-devel 还停在 1.4-1 时，devel 里的头文件、pkgconfig、静态库就可能和主包里的动态库对不上，编译或运行会直接出错。把版本和发行号写全，dnf 升级时就必须成对升级。

依赖方向通常是子包依赖主包，主包不反过来依赖子包，否则会形成循环。子包之间也可以互相依赖，比如 `minizip-devel` 同时依赖 `minizip` 和 `zlib-devel`。架构相关的子包常写成 `Requires: %{name}%{?_isa} = %{version}-%{release}`，额外锁定同一 CPU 架构；`BuildArch: noarch` 的包不能加 `%{?_isa}`。社区规范把“子包依赖主包必须写完整版本”列为检查项，就是为了避免单包升级造成版本错配。

规范里还有几条与语言包强相关的硬规定：

- `-devel` 包放头文件、`pkgconfig`、示例；`-libs` 放动态库；`-help` 放大文档；`lang` 放翻译（必须用 `%find_lang`）。
- 简单包可以合并，但**不要把几个上游项目捆进一个包**（"一个软件包来源一个社区"）。
- 不允许直接禁用 debuginfo；不允许跳过 `make test`/`%check`。
- 不能依赖"命令"或"文件"，要转成提供它的 RPM 名。

### 1.4 一个人把包引入 openEuler 的完整流程

**A. 开发与自验证（在个人仓库，不碰制品仓）**

1. **选型自检**：软件是否开源、许可证是否在开源许可名录、是否在黑名单、是否已有同功能包、依赖闭包是否都能进 openEuler。原则见 `community/zh/contributors/rule-introduce-package.md`："一次只能引入一个软件""应该是源码包""应该在 openEuler 上可以被正确构建"。
2. **取上游源码，写 spec 和补丁**：参考同语言已有包（第 2 节），tarball/补丁/spec 放进**个人仓库**（一仓一包，目录布局照 src-openeuler 的样子摆），用 `rpmlint` 检查、本地 `rpmbuild -ba` 或 `mock` 跑通。
3. **构建验证**：在个人仓库上反复迭代，直到目标 openEuler 版本×架构全构建通过、装包冒烟通过。验证手段可以是本地 mock、本地 `rpmbuild`，或者 EUR——建一个 EUR 项目，SCM 指向自己的仓库，按目标 chroot 构建并装包。缺依赖就按同样流程先把依赖包做出来。
4. **（可选但推荐）依赖/升级验证以 EUR 产物为准**：EUR 产物只落在项目仓库里，不自动进官方源，正好用来做"合入前"的验证。

**B. 提交到制品仓（贡献给社区）**

5. **建仓**（新包才需要；已有包的升级/新增版本跳过此步，直接 fork 制品仓提 PR）。两种方式（`community/zh/contributors/create-package.md`）：
   - **方式一（推荐）：提 Issue**。在 `atomgit.com/openeuler/community/issues` 选"创建仓库申请"模板，填仓库名、所属组织（`src-openeuler`，SIG 自维护的包走 `src-openeuler` 对应 SIG 的 `src-openeuler-sig`）、上游地址、描述、默认分支、分支保护列表、所属 SIG。社区机器人自动解析并生成建仓 PR，校验失败会在 issue 下评论，评论 `/retrigger` 可重跑。
   - **方式二：Fork + PR**。fork `community`，在所属 SIG 的 `sig-info.yaml` 加一行 `src-openeuler/<包名>`，在 `sig/<SIG>/src-openeuler/<首字母>/<包名>.yaml` 写建仓 yaml，提 PR。
   
   PR 由 SIG maintainer 和技术委员会审视后合入，随后自动在 AtomGit 建同名仓库，并在 EulerMaker 的 `openEuler:Factory` 下创建对应包。
6. **向制品仓提 spec/补丁 PR**（`src-openeuler/<包名>`；EUR 的"一键 PR"就是把个人仓库验证过的 spec/补丁提交到这一步）：触发社区门禁（CI）和**自动编译检测**（向已建的仓库提交代码时，EulerMaker 会自动编译检测），SIG maintainer review。`pull-request.md` 明确要求"提交 PR 之前请先完成本地验证"，所以验证发生在 A 段，PR 阶段是复核。

**C. 合入后的官方构建与维护**

7. **合入 → EulerMaker 构建 → 进 `openEuler:Factory`（master 的 daily build）→ 随版本发布到 repo.openeuler.org**；多版本包（如 ROS）合入 `Multi-Version_*` 分支后发布到 `EPOL/multi_version/`。
8. **后续维护**：跟版本、修 CVE（changelog 要写 `- Type: CVE Fixes` + `- ID: CVE-xxxx`）、处理 EOL。

> 官方 `create-package.md` 把"建仓"写在最前面，是因为新包必须先有仓库才能提 spec PR；它描述的是"制品仓里的操作步骤"，不代表要先建仓再写 spec。开发顺序是 A → B → C。
>
> 对比 EUR：EUR 处在 A 段，省掉的是 B 段建仓和合入门禁，直接给你一个 chroot 按目标版本×架构构建；产物只落在你的项目仓库里。EUR 的"一键 PR"是把 A 段验证好的东西送进 B 段，是否合入仍走 B 段第 6 步。

---

## 2. 各语言包是怎么引入的

每一节按同一模板讲：上游形态 → 仓库/构建要求 → 依赖怎么写 → 工具链与宏 → openEuler 生态现状（24.03-LTS 实测）→ 常见坑。

生态数字取自 `repo.openeuler.org/openEuler-24.03-LTS/{OS,everything}/x86_64/Packages/`（2026-12-22），按二进制 RPM 计数：

| 语言 | 相关二进制 RPM 数（24.03 everything+OS） | 说明 |
|---|---|---|
| Python | `python3-*` 983 个 | 最厚的语言生态，几乎所有主流库都有 |
| Node.js | `nodejs-*` 600 个 | 多为 npm 模块的 RPM 化 |
| Ruby | `rubygem-*` 453 个 | gem 生态，EUR 对它有自动 spec 工具 |
| Java | `java-*`/`maven-*` 258 个，另有大量按项目名打包的 jar（如 `apache-commons-*`） | Maven 生态，xmvn 体系完整 |
| Go | `golang-*` 仅 3 个（全是工具链） | **Go 依赖库基本不单独打包**，应用把 vendor 一起打进 tarball |
| Rust | `rust-*` 全是工具链，**没有一个 crate 包** | 有 rust-packaging 宏，但 crate 生态未铺开 |

### 2.1 C/C++

**上游形态**：tarball，构建系统是 autotools / CMake / meson，依赖靠 `pkg-config` 或 `configure --with-xxx` 发现。

**仓库/构建要求**：没有语言相关的额外要求，是最"标准"的 RPM。openEuler 特有：

- 拆分规则固定：主包 / `-libs` / `-devel` / `-static`（可选）/ `-help`（可选）；简单包可合并。
- 编译期默认追加安全编译选项，不要去掉。
- 不允许直接禁用 debuginfo；`%disable_rpath`、`%delete_la_and_a` 等社区宏可直接用。
- 后台服务必须提供 systemd unit。

**依赖怎么写**：

```
BuildRequires:  gcc gcc-c++ make cmake
BuildRequires:  pkgconfig(openssl) pkgconfig(libxml-2.0)    # 开发库统一用 pkgconfig() 虚拟能力
Requires:       %{name}-libs = %{version}-%{release}          # 子包写完整版本
```

**工具链**：`gcc`、`gcc-c++`、`make`、`cmake`、`autoconf/automake/libtool`、`pkgconf`。常用宏：`%autosetup -p1`、`%configure`、`%make_build`、`%make_install`、`%cmake`/`%cmake_build`/`%cmake_install`、`%ldconfig_scriptlets`、`%find_lang`。

**EUR 上怎么提交**：没有"C/C++ 自动生成 spec"的来源类型，只能自己写好 spec 后以 **SCM**（git 仓库，`tito` 或 `mock_scm` 方式，指定 spec 路径）或 **SRPM 上传/URL** 提交。

**常见坑**：tarball 里带了预编译 `.so`；`%files` 漏文件导致 "unpackaged files"；头文件进了主包而非 `-devel`；`Requires` 写成库文件名而不是包名。

### 2.2 Python

**上游形态**：PyPI 上的 sdist/wheel，`pyproject.toml`（或旧的 `setup.py`）声明 `dependencies`、`build-system`。

**仓库/构建要求**：

- 源码包命名 `python-<pypi 名>`，二进制子包命名 `python3-<pypi 名>`；纯 Python 包 `BuildArch: noarch`。
- **spec 开头常有 `%global _empty_manifest_terminate_build 0`**（openEuler 的 pip 在空 manifest 时会终止构建，用这个关掉）。
- 文件落到 `%{python3_sitelib}`，入口命令装到 `%{_bindir}`，多版本时按 `flask-3`/`flask-3.11` 加版本后缀再软链。

**依赖怎么写**：`pyproject.toml` 里的 `dependencies` 必须逐条翻译成 `Requires: python3-<名>`，`build-system.requires` 翻译成 `BuildRequires: python3-<名>`，测试依赖写成 BuildRequires 并注明 `# for test`。

**工具链与宏**：`python3-devel` 必备，再加构建后端：`python3-setuptools`、`python3-wheel`、`python3-hatchling`、`python3-flit-core`、`python3-poetry-core`（openEuler 24.03 里都有）。两代写法并存：

| 写法 | 宏 | 适用 |
|---|---|---|
| 传统 setuptools | `%py3_build`、`%py3_install` | `python-pysocks` 等 |
| openEuler 的 pyproject 宏 | `%pyproject_build`、`%pyproject_install`、`%pytest` | `python-flask` 等；注意与 Fedora 的 `%pyproject_buildrequires/%pyproject_wheel` 不是同一套名字 |

`%{?python_provide:%python_provide python3-xxx}` 用来生成 `python3dist()` 虚拟能力。

**自动生成 spec 的工具**：`pyp2rpm`（Fedora 系）、`pyp2spec`、`pyporter`（openEuler 自研，EUR 的 PyPI 来源默认用它，可指定版本与镜像）。

**EUR 上怎么提交**：这是 EUR 唯一有"自动 spec"体验的语言之一——来源类型选 **PyPI**，填包名/版本/spec 生成器，EUR 在 builder 上生成 spec 再打 SRPM；也可以 SCM/SRPM。

**常见坑**：`_empty_manifest_terminate_build` 没关；依赖名大小写/下划线归一化错（PyPI 名与 RPM 名不一致，如 `PySocks` → `python3-pysocks`）；`%check` 需要的测试依赖没写进 BuildRequires；`noarch` 包里混进了 `.so`。

### 2.3 Java

**上游形态**：Maven `pom.xml`（ groupId:artifactId:version 坐标）、Gradle 构建；依赖在 `pom.xml` 的 `<dependencies>` 里。

**仓库/构建要求**：openEuler 沿用 Fedora 的 **javapackages** 体系（`javapackages-tools` 5.3.0、`xmvn` 3.0.0、`maven-local`、`gradle-local`，24.03 均已收录）：

- spec `BuildArch: noarch`，`BuildRequires: maven-local`（它会拉进 JDK、Maven、xmvn 以及一组常用插件）。
- 构建用 `%mvn_build`，安装用 `%mvn_install`；`%install` 后用 `%files -f .mfiles` 收集 jar、pom 和 `maven-metadata`，javadoc 用 `%files help -f .mfiles-javadoc`。
- 需要改 pom 时用 `%pom_add_plugin`、`%pom_remove_plugin`、`%pom_disable_module`、`%pom_set_version` 等，而不是打补丁改 xml。
- 坐标映射：`%mvn_file : <artifactId> <文件名>`、`%mvn_alias <g>:<a>:<别名a>` 让下游能按 Debian/旧坐标找到你。

**依赖怎么写**：不写 jar 文件名，写 Maven 坐标的虚拟能力：

```
BuildRequires:  mvn(org.apache.commons:commons-lang3)
BuildRequires:  mvn(org.junit.jupiter:junit-jupiter-api)
Requires:       java-headless >= 1:11
```

xmvn 的依赖生成器会自动从 pom 推出 `mvn(...)` 形式的 `Requires`，但 **BuildRequires 必须手工写**，而且这些 `mvn()` 提供者必须已经以 RPM 形式存在于 openEuler——这是 Java 引包最大的体力活：Maven 世界一个库动辄传递依赖几十个。

**打包成应用**：非库类程序用 `%jpackage_script` 生成启动脚本（给 classpath 和主类），JDK 用 `java-17-openjdk-devel` / `java-21-openjdk-devel`；24.03 还提供 `java-latest-openjdk`。

**EUR 上怎么提交**：没有 Maven 来源类型；写好 spec 后走 SCM 或 SRPM。

这里要分清 Maven 自己的依赖解析和 RPM 的构建依赖。上游项目里，tarball 通常只有源码和 `pom.xml`，pom 只写坐标、不带 jar，直接运行 `mvn` 就会按坐标去 Maven Central 或 pom 里配置的仓库下载到 `~/.m2/repository`。

RPM 构建不走这条路。spec 里的 `BuildRequires: mvn(org.apache.commons:commons-lang3)` 是 RPM 的虚拟能力名，不是让 Maven 去查坐标。openEuler 仓库里的 Java 依赖 RPM（例如 `apache-commons-lang3`）打包时会生成 `Provides: mvn(org.apache.commons:commons-lang3) = ...`，安装后把 jar、pom 按 Maven 仓库布局放到 `/usr/share/maven-repo`（`/usr/share/java` 下是符号链接等入口）。mock 或 EulerMaker 准备 chroot 时，dnf 根据 `BuildRequires` 找到并装上这些 RPM。它们都是社区从 `src-openeuler` 对应源码包构建出来的普通二进制 RPM，放在构建环境启用的仓库里：本地 mock 看 `/etc/mock/openeuler-24.03_LTS-x86_64.cfg` 引用的模板里 `[OS]`、`[everything]`、`[EPOL]`、`[update]` 等段的 `baseurl`（社区镜像或 `repo.openeuler.org`）；EUR 用数据库里的 mock 模板再加项目的 `additional_repos`；EulerMaker 用工程选择的版本仓和工程自己构建出来的仓库。用 `dnf repoquery --whatprovides 'mvn(org.apache.commons:commons-lang3)'` 可以查某个坐标有没有对应的 RPM，查不到就说明这个 Java 库还没被 openEuler 打包，得先把依赖做成 RPM（递归处理它自己的依赖），在 EUR 的 `additional_repos` 或 EulerMaker 同一工程里构建出可用源，或者等它合入官方仓库后再做上层包。Java 引包的大部分工作量都在这里。

依赖装好之后，`%mvn_build` 实际执行的是 `xmvn --batch-mode --offline`（除非显式 `%mvn_build -b` 或 `%global xmvn_bootstrap 1`）。XMvn 接管了 Maven 的依赖解析，从 RPM 装进 `/usr/share/maven-repo` 的文件里按坐标找 jar 和 pom，`--offline` 禁止访问远端，所以构建不需要联网。前提是构建期间需要的坐标都齐了：直接依赖、传递依赖、用到的 Maven 插件、parent POM，开启测试时还有测试依赖。少一个，xmvn 会报 `Could not resolve dependencies ... in offline mode`；`BuildRequires` 写了坐标但仓库里没有对应 RPM，则在 dnf 准备构建根时就报 `nothing provides mvn(...)`。

本地 mock 和 EUR builder 有网络，可以用 bootstrap 模式（`%mvn_build -b`）临时从 Maven Central 下载缺失依赖，所以本地可能能过；EulerMaker 离线，这些缺口会全部暴露。javapackages 还带了 `xmvn-builddep`，可以从一次成功构建留下的 `.xmvn-builddep` 列出大部分依赖坐标，插件、parent POM 和测试依赖还要人工补。

**Gradle 的情况**：openEuler 仓库里有 `gradle` 包，24.03 到 25.09 的版本都是 `gradle-4.4.1`，另外有 `gradle-local-5.3.0` 和 `xmvn-connector-gradle`，仓库里也有配套的 `java-1.8.0-openjdk-devel`。Gradle 和 Maven 一样是 Java/JVM 项目的构建工具，项目用 `build.gradle`（Groovy 或 Kotlin DSL）描述构建任务和依赖，用插件扩展功能。javapackages 提供了 `%gradle_build` 宏，实际执行 `gradle-local --no-daemon`（没有开启 bootstrap 时加 `--offline`），也是通过 XMvn 从 RPM 装进 `/usr/share/maven-repo` 的 jar 里解析依赖，所以 BuildRequires 同样要人工列全。问题是 `gradle-4.4.1` 太老，基本只能跑 Java 8 时代的项目，现在常见的 Gradle 7/8 + Java 17/21 工程直接用不了，在 openEuler 上打这类包往往要先改构建脚本或升级 Gradle 本身。

**常见坑**：`%mvn_install` 后 `.mfiles` 为空（pom 模块没被 xmvn 识别）；一个 tarball 含多个子模块，需要用 `%pom_disable_module` 砍掉或分别打包；javadoc 子包漏 `%doc LICENSE`；漏写依赖坐标在 EulerMaker 上报离线解析失败，写错坐标名报 `nothing provides mvn(...)`。

### 2.4 Go

**上游形态**：Go modules（`go.mod`/`go.sum`），依赖从 proxy.golang.org 拉取。

**仓库/构建要求（openEuler 现状）**：**Go 的依赖库在 openEuler 几乎没有 RPM 化**（24.03 的 `golang-*` 只有工具链 3 个）。社区的通行做法是**把 `vendor/` 目录连同源码一起打进 tarball**，构建时 `GO111MODULE=off`、GOPATH 方式离线编译。`containerd` 的 spec 就是范例：

```
%global goipath github.com/containerd/containerd
BuildRequires:  golang glibc-static make ...
%build
GO_BUILD_PATH=$PWD/_build
install -m 0755 -vd $(dirname $GO_BUILD_PATH/src/%{goipath})
ln -fs $PWD $GO_BUILD_PATH/src/%{goipath}
cd $GO_BUILD_PATH/src/%{goipath}
export GO111MODULE=off
export GOPATH=$GO_BUILD_PATH:%{gopath}
make
%install
install -p -m 755 bin/* $RPM_BUILD_ROOT/%{_bindir}/
```

**vendor 和 Go 依赖的关系**：正常 Go modules 模式下，`go.mod` 记模块路径和依赖版本，`go.sum` 记校验和；`go build` 在本机模块缓存（`$GOPATH/pkg/mod`）里找不到依赖时，会通过 `GOPROXY`（默认 `proxy.golang.org`）下载。`go mod vendor` 则把构建需要的依赖源码按模块路径复制到模块根目录的 `vendor/` 下，并生成 `vendor/modules.txt` 记录选中的模块、版本和包。Go 1.14 起，存在 `vendor/` 且 `modules.txt` 与 `go.mod` 一致时，默认就走 vendor 模式（等价于 `-mod=vendor`），不访问网络，也不经过 GOPROXY；也可以在命令里显式加 `-mod=vendor` 或 `GOFLAGS=-mod=vendor`。

openEuler 用 vendor 是因为 Go 模块依赖没有 RPM 化，`BuildRequires` 没法表达模块坐标，24.03 也没有 `go-rpm-macros`（`go2rpm`、`%gobuild`）体系，官方 EulerMaker 构建环境又离线。把依赖 vendor 进源码 tarball 后，spec 只需要声明 `BuildRequires: golang`（以及 CGO 需要的头文件、静态库包），Go 侧依赖全随源码走。代价是 tarball 变大，第三方代码进了仓库，要核对各依赖的许可证并写进 `License:`，升级时还得人工关注依赖库的 CVE。

`GO111MODULE=off` 是 containerd 这类按 GOPATH 布局构建的既有 spec 的写法：把源码链接到 `$GOPATH/src/<import path>`，GOPATH 模式下源码目录里的 `vendor/` 照样生效。新包如果构建系统支持 Go modules，用 `GO111MODULE=on` 加 `-mod=vendor` 更直接，但 openEuler 现有 spec 常沿用 GOPATH 写法。要确认 vendor 完整，可以在无网环境跑 `GOPROXY=off go build -mod=vendor ./...`，缺模块会直接报找不到模块或包。

**依赖怎么写**：spec 里只有 `BuildRequires: golang`（加上 CGO 需要的 `glibc-static`、`btrfs-progs-devel` 之类），Go 模块级别的依赖**不在 spec 里体现**，全部藏在 tarball 的 `vendor/` 里。升级一个 Go 应用 = 重新 `go mod vendor` 后重打 tarball，并在 changelog 里说明。

**工具链**：`golang` 1.21.4（24.03）。Fedora 的 `go2rpm`/`%gobuild`/`%goinstall`/`gofmt` 宏体系在 openEuler 里没有 `go-rpm-macros` 包，spec 样例也都走 GOPATH 写法。

**EUR 上怎么提交**：SCM/SRPM。一个要点：tarball 必须**自带 vendor**，否则 mock 里 `go build` 会尝试联网拉模块；EUR builder 能联网时能过，但 EulerMaker 门禁会失败。

**常见坑**：tarball 没 vendor，或 `vendor/modules.txt` 与 `go.mod` 不一致导致 Go 退回模块模式去联网；`GOFLAGS=-mod=vendor` / `GOPROXY=off` 没设，mock/EUR 有网时能过、EulerMaker 离线失败；CGO 依赖缺 `glibc-static`；架构相关用 `%ifarch`/`ExclusiveArch` 没写； `%global debug_package %{nil}` 滥用（社区规范不允许随意关 debuginfo）。

### 2.5 Rust

**上游形态**：`Cargo.toml` + `Cargo.lock`，依赖来自 crates.io。

**仓库/构建要求**：openEuler 24.03 已收录 `rust` 1.77、`cargo`、`rust-packaging` 26.4（提供 `cargo-rpm-macros`、`rust-srpm-macros`、依赖 `cargo2rpm`），spec 可用 Fedora 系的宏：

```
BuildRequires:  rust-packaging >= 23        # 或 cargo-rpm-macros
%prep
%cargo_prep                                     # 解包 vendor tarball（Source1 通常是 vendor.tar.gz）
%build
%cargo_build
%install
%cargo_install
%check
%cargo_test
```

依赖库（crate）的 spec 由 `rust2rpm`/`cargo2rpm` 生成，命名 `rust-<crate>`，二进制包 `rust-<crate>-devel`，`Requires: cargo`。

**但生态现状是：openEuler 24.03 里一个 `rust-<crate>` 包都没有**，Rust 应用也几乎没有。这意味着今天在 openEuler 打一个 Rust 程序，实际做法与 Go 相同——**`cargo vendor` 后把 vendor 目录作为 `Source1` 打进包里离线构建**，不依赖任何 crate 包。

**依赖怎么写**：`BuildRequires: cargo`、`rust`（或 `rust-packaging`），以及 CGO/链接需要的 `gcc`、`glibc-static`；crate 级依赖靠 vendor tarball 的 `Cargo.lock` + `%cargo_prep` 处理，不写进 spec。`%cargo_license`/`%cargo_license_summary` 可生成依赖许可证清单，供 `License` 审核用。

**EUR 上怎么提交**：SCM/SRPM，带 vendor tarball。

**常见坑**：vendor tarball 与 `Cargo.lock` 不一致；`%cargo_prep` 在 openEuler 的宏（`macros.cargo` 有本地补丁）与 Fedora 文档略有差异，以 `rpm --showrc | grep cargo` 实际输出为准；不要在 Cargo profile 或上游脚本里提前 `strip`（如 `strip = true`、`-C strip=symbols`），否则 rpmbuild 提取不到 debuginfo，应由 rpmbuild 的 debuginfo 提取与 `brp-strip` 统一处理，spec 里也不要随意 `%global debug_package %{nil}`。

### 2.6 Node.js

**上游形态**：npm 包，`package.json` 的 `dependencies`/`devDependencies`，依赖树通常很深。

**仓库/构建要求**：沿用 Fedora 的 `nodejs-packaging`（openEuler 24.03 收录版本 20）：

- 源码包与二进制包都叫 `nodejs-<npm 名>`，`BuildArch: noarch`，`ExclusiveArch: %{nodejs_arches} noarch`。
- 文件装到 `%{nodejs_sitelib}/<包名>`（即 `/usr/lib/node_modules/`），bin 入口用软链到 `%{_bindir}`。
- spec 第一行 `%{?nodejs_find_provides_and_requires}` 启用 npm 依赖生成器：它会从 `package.json` 产出 `npm(<名>)` 形式的 `Requires`，所以 `BuildRequires: npm(tap)` 这种写法可以直接用。

**依赖怎么写**：`npm(name)` 虚拟能力由 `nodejs-<name>` 包通过 `nodejs.prov` 提供。每个运行依赖都必须已有对应 `nodejs-*` RPM（24.03 有 600 个），否则先补依赖。`%nodejs_symlink_deps` 把依赖包的模块软链进构建目录以便 `%check` 时 `require()` 能找到；`%nodejs_fixdep` 用来把 `package.json` 里的版本范围改成已打包的版本。

`nodejs-semver` 的 spec 就是标准样式：

```
%{?nodejs_find_provides_and_requires}
Name:           nodejs-semver
BuildArch:      noarch
ExclusiveArch:  %{nodejs_arches} noarch
BuildRequires:  nodejs-packaging npm(tap)
%install
mkdir -p %{buildroot}%{nodejs_sitelib}/semver
cp -pr bin package.json semver.js %{buildroot}%{nodejs_sitelib}/semver
%nodejs_symlink_deps
%check
%nodejs_symlink_deps --check
%tap test/*.js
```

**EUR 上怎么提交**：SCM/SRPM。没有 npm 来源类型。

**常见坑**：用 `npm install` 联网构建——官方源不允许，必须把依赖作为 `npm()` BuildRequires 并用 `%nodejs_symlink_deps`；`nodejs_arches` 之外的平台（riscv64）需要单独处理；一个 npm 包拆成多个 RPM 时不允许共用目录。

---

## 3. ROS 包是怎么引入 openEuler 的

### 3.1 先理解 ROS 自己的生态

- **ROS 不是一组独立库，而是一个"发行版"**。每个 ROS 发行版（ROS1 的 noetic；ROS2 的 humble、iron、jazzy、kilted…）用一份 `rosdistro` 仓库锁定几千个包的 git 地址和版本，并用 `package.xml`（每个包一份）声明依赖。`package.xml` 的依赖分 `buildtool_depend / build_depend / exec_depend / test_depend / depend`，**这是 ROS 包的"依赖清单"所在**，对应 RPM 的 `BuildRequires`/`Requires`。
- **一个 git 仓库常常含多个包**（如 `ros2/demos` 含 action-tutorials-cpp、action-tutorials-py…；`ros-controls/ros2_controllers` 含十几个控制器），这是 ROS 引包的天然难点。
- **规模与生命周期**：humble 上游状态页约 2 400 个 `ros-humble-*` 包（本机 2026-10-19 快照 2 393）。noetic（ROS1）2025-05 已 EOL，humble 2027-05 EOL，jazzy 2029-05 EOL，所以 openEuler 面临"刚铺完 humble 就要升级"的问题。
- **基座与长尾**：约 20 个基座包（`ros-workspace`、`ament_cmake`、`rclcpp`、`rclpy`、`rosidl`、`builtin_interfaces`…）必须先存在，其余包才能构建；另有大量非 ROS 系统依赖（OpenCV、PCL、Boost、Gazebo/ignition、Qt5、python3-colcon）。

### 3.2 openEuler 对 ROS 的支持现状（2026-12-22 实测）

| 维度 | 现状 |
|---|---|
| 组织 | ROS SIG（2020-06 成立，maintainers 来自 ISCAS 等），成熟度标注 `startup`；门户仓 `atomgit.com/openeuler/ros`（2026-11 仍在更新文档） |
| 已登记仓库 | `community/sig/sig-ROS/src-openeuler-sig/` 下 **710 个** yaml，其中 239 个同时登记了 noetic 分支；另有 `src-openeuler/` 下 25 个非 ROS 依赖包（Catch2、cppzmq、range-v3、rubygem-* 等）。上游地址 423 个指向 `packages.ros.org` 的 Ubuntu 源码池、282 个指向 GitHub |
| 官方发布位置 | 仅 `openEuler-24.03-LTS/EPOL/multi_version/ROS/{humble,noetic}/{x86_64,aarch64}/`；22.03 系列和 24.03-SP1/SP2、25.x 的目录下没有 ROS |
| 官方源包数 | humble：x86_64 **1 608** 个 RPM（1 590 个源包名）、aarch64 1 442；noetic：x86_64 439、aarch64 436 |
| 子包形态 | **没有任何 `-devel` 子包**，每个包一个 RPM，spec 里用 `Provides: %{name}-devel/-doc/-runtime` 兼容 Debian 命名 |
| 安装前缀 | `/opt/ros/humble`、`/opt/ros/noetic`，靠 `source /opt/ros/<distro>/setup.bash` 进入环境 |
| 22.03 的用法 | 安装 `openeuler-ros` 元包会自动配置 ROS 软件源；24.03 需手动加 repo |
| SIG 推荐源 | 24.03 官方源更新慢，ROS SIG 文档推荐使用 EulerMaker 上的测试工程 `ROS-SIG-Multi-Version_ros-humble_openEuler-24.03-LTS-TEST4`，以及 `openEuler_24.03_LTS_Epol_Multi-Version_ROS_humble` |
| 覆盖率 | 官方源 1 608 / 上游 2 393 ≈ 67%；加上 EulerMaker SIG 源约 1 700，仍有约 700 缺口（本机 2026-10-19 统计） |
| 文档 | `openeuler-ros-docs.readthedocs.io`：以 24.03 + humble 为主，含安装、教程、SLAM/导航、贡献指南 |

一句话：**openEuler 对 ROS 的支持是"SIG 维护、EPOL 多版本发布、双架构、覆盖核心与常用包、长尾靠社区增量补"的状态；不是完整发行版级的 ROS 支持。**

### 3.3 一个人把 ROS 包引入 openEuler 的流程

ROS SIG 官方是用 `ros-porting-tools` 脚本批量做引入的。官方文档 `openeuler/ros` 的 `docs/source/how-to-contribute/ros_porting_tools.md` 把这个工具称为 ROS SIG 负责维护的批量打包工具，给出了从解析包列表到生成 spec 的脚本顺序；`src-openeuler` 里 ROS 包的 spec 中，changelog 多数写着 `- Autogenerated by ros-porting-tools`，`community/sig/sig-ROS/src-openeuler-sig/` 下的仓库 yaml 也是用 `create-ros-yaml-for-gitee.sh` 批量生成的。

#### 3.3.1 官方批量流程（ros-porting-tools）

先 clone `https://atomgit.com/openeuler/ros-porting-tools`，脚本都在 `legacy/` 下。需要准备 `ros/<distro>/ros-projects.list`（包名、仓库、版本，可人工订正；固定版本写 `ros-version-fix`）、`bb_fix/pkg.remap`（Debian 包名到 openEuler 包名的映射）。某个包需要改源码或增删依赖时，分别放到 `package_fix/`、`spec_fix/`。`config` 里的 `ROS_DISTRO`、`OPENEULER_BASE_VERSION` 和托管平台地址按目标改好。

1. **拉清单**：`get-repo-list.sh` 解析 `ros-projects.list` / rosdistro 状态页，生成 `ros.repos`，里面是每个包的 git 地址、分支和 Debian 风格版本（如 `1.2.1-1`）。
2. **下载源码**：`vcs import src < ros.repos`。
3. **定位包目录**：`get-pkg-src.sh` 在每个仓库里按 `package.xml` 找到包所在子目录，输出 `ros-pkg-src.list`。
4. **抽依赖**：`get-pkg-deps.sh` 解析 `package.xml`，按 `buildtool/build/exec/test_depend` 分类，生成 `BuildRequires`、`Requires`、`test-BuildRequires`；不在 ROS 列表里的依赖进 `ExtDeps`（如 `libusb`、`opencv`），再通过 `pkg.remap` 换成 openEuler 包名。
5. **生成 spec 和源码包**：`gen-pkg-spec.sh` 用 `legacy/template/{cmake.spec,py.spec}` 生成 `ros-<distro>-<包名>.spec`、tarball 和 src-openeuler 风格的目录（默认在 `output/ros-repo/`）。同一仓库有多个包时会生成 `_multibuild`，这是 OBS/EulerMaker 的多 flavor 机制。前面 `package_fix` 和 `spec_fix` 的内容会在这里合进 spec。
6. **建仓并推送**：`create-ros-projects-in-gitee.sh` 根据 `create-ros-yaml-for-gitee.sh` 生成的 yaml 在 community 登记（现在放在 `sig/sig-ROS/src-openeuler-sig/`），在 `src-openeuler` 建仓，`push-projects-to-gitee.sh` 推送到对应分支。脚本名里的 gitee 是迁移前留下的名字，现在实际操作的是 AtomGit。
7. **构建**：在 EulerMaker 上从公有工程 `openEuler_24.03_LTS_Epol_Multi-Version_ROS_humble` 派生一个子工程，按分支添加包做增量构建。失败就看日志改 spec 或补丁，依赖都齐了再发布到 EPOL 的 ROS 目录。
8. **升级维护**：`openeuler-ros-upgrader` 负责升级、构建、开发板验证和提 PR。

官方文档都在 `atomgit.com/openeuler/ros` 的 `docs/source/how-to-contribute/`：`ros_porting_tools.md` 讲上面这些脚本，`ROS-SIG-EUR-package-process.md` 讲 EUR 手工操作和批量提交示例，`eulermaker.md` 讲 EulerMaker 手工操作，`become_contributor.md` 讲 CLA 和贡献流程。

每个包的 `community` yaml 固定含一组分支：`master` → `humble` → `Multi-Version_ros-humble_openEuler-22.03-LTS-Next` → `…-22.03-LTS-SP2/SP4` → `…-24.03-LTS-Next` → `…-24.03-LTS`；同时支持 ROS1 的包还有 `noetic` → `Multi-Version_ros-noetic_openEuler-24.03-LTS-Next` → `…-24.03-LTS`。yaml 里没有任何 jazzy/iron/kilted 分支，说明 ROS SIG 目前只维护 humble 和 noetic 两个发行版。`upstream` 字段多指向 Ubuntu pool 地址。

#### 3.3.2 只做一个包时的手工做法

只引一个包时，不跑脚本也可以，按脚本对应的顺序手工做（以 humble + 24.03-LTS 为例）：

1. **找包和源码。** 在 `index.ros.org`、rosdistro `humble/distribution.yaml` 或 `openeuler/ros` 的 `ros-projects.list` 里查包名、上游仓库和版本。Version 取发布版本去掉 `-N` 修订号，例如 `16.0.4-1` 对应 `Version: 16.0.4`、`Release: 1`。源码可以从上游 git tag 取，也可以按 ROS SIG 的惯例从 `https://packages.ros.org/ros2/ubuntu/pool/main/<首字母>/` 取 `.orig.tar.gz`。解开后看 `package.xml`、`LICENSE`、`CMakeLists.txt` 或 `setup.py`。如果上游一个仓库含多个 ROS 包（`common_interfaces` 里就有 `std-msgs`、`sensor-msgs` 等十几个），可以在同一仓库放多个 spec 加 `_multibuild`（见 4.2），也可以拆成多个仓库。已有仓库可以对照 `src-openeuler/rclcpp`：`humble` 分支下是 `rclcpp.spec`，打出来的 RPM 名是 `ros-humble-rclcpp`。
2. **从 `package.xml` 列依赖。** `buildtool_depend`（`ament_cmake`、`ament_cmake_ros`、`ament_python` 等）和 `build_depend`、`build_export_depend`、`depend` 进 `BuildRequires`；`exec_depend`、`depend` 进 `Requires`；`test_depend` 只在启用测试时放进 `%if 0%{?with_tests}`。名字统一把下划线换成连字符，再加 `ros-humble-` 前缀，例如 `rcl_yaml_param_parser` 变成 `ros-humble-rcl-yaml-param-parser`。非 ROS 依赖查 `bb_fix/pkg.remap`，也可以到目标 chroot 里用 `dnf provides 'pkgconfig(opencv4)'`、`dnf provides '*/xxx.h'` 这类命令确认。每个包都要写 `ros-%{ros_distro}-ros-workspace`，缺的依赖包按同样流程先引入。
3. **写 spec 和补丁。** 从 `ros-porting-tools/legacy/template/cmake.spec`（C++/ament_cmake）或 `py.spec`（纯 Python）复制一份，noetic 用 catkin 模板，按 3.4 节改 `RosPkgName`、`ros_distro`、Name、Version/Release、License、描述、Source0、依赖、`Provides: -devel/-doc/-runtime`。构建部分先在 `%build` 里 source `/opt/ros/humble/setup.sh`，再用 `%cmake3 -DCMAKE_INSTALL_PREFIX=/opt/ros/humble ...`，`%files` 写 `/opt/ros/humble`。上游构建有问题就打 patch 写进 spec。
4. **在个人仓库验证。** 把 spec、tarball、patch 放到自己的仓库，起一个 EUR 项目，选 24.03-LTS 的 x86_64/aarch64，在外部源（`additional_repos`）里加 ROS 基座源：官方源是 `https://eulermaker.compass-ci.openeuler.openatom.cn/api/ems2/repositories/openEuler_24.03_LTS_Epol_Multi-Version_ROS_humble/$basearch`，SIG 测试源更新更快。然后在 Packages 里用 SCM 加包，填 `clone_url`、`committish`、`spec`、`subdirectory`（一个 Package 只打一个 spec），Rebuild 后看日志，成功后用项目 repo 装一下冒烟。也可以用 EulerMaker：从公有工程 `openEuler_24.03_LTS_Epol_Multi-Version_ROS_humble` 继承私有工程，加包时选 `humble` 分支，增量构建。
5. **提 PR 进社区。** 新包需要在 `openeuler/community` 提 PR（或者用创建仓库申请 Issue），在 `sig/sig-ROS/src-openeuler-sig/<首字母>/<仓库名>.yaml` 登记 `name`、`description`、`upstream`、`branches`，并挂到 `sig/sig-ROS/sig-info.yaml` 的 repositories。合入后建 `src-openeuler/<仓库名>`，再把 spec、tarball、patch 推到对应分支。已有包升级就直接 fork 仓库改分支提 PR。个人单包建议先个人仓库 + EUR 验证，再提 PR，合入后由官方 EulerMaker 构建，发布到 `EPOL/multi_version/ROS/`。

### 3.4 ROS spec 的固定形态

以 `ros-porting-tools/legacy/template/cmake.spec` 为准，关键点：

```
%global __provides_exclude_from ^/opt/ros/%{ros_distro}/.*$     # 关闭对 /opt/ros 下文件的自动依赖扫描
%global __requires_exclude_from ^/opt/ros/%{ros_distro}/.*$
%global __os_install_post %(… 删除 brp-python-bytecompile …)       # 不给 /opt/ros 下的 .py 编字节码
%define RosPkgName <包名>
Name:           ros-%{ros_distro}-%{RosPkgName}      →  ros-humble-rclcpp
Version:        <Debian 版本去掉 -N>       Release: <N>
BuildRequires:  ros-%{ros_distro}-<每个 build_depend>   ros-%{ros_distro}-ros-workspace
Requires:       ros-%{ros_distro}-<每个 exec_depend>    ros-%{ros_distro}-ros-workspace
%if 0%{?with_tests}   BuildRequires: ros-%{ros_distro}-<test_depend>   %endif
Provides:       %{name}-devel = %{version}-%{release}
Provides:       %{name}-doc    = …   Provides: %{name}-runtime = …
%build
if [ -f "/opt/ros/%{ros_distro}/setup.sh" ]; then . "/opt/ros/%{ros_distro}/setup.sh"; fi   # 导入 AMENT_PREFIX_PATH/CMAKE_PREFIX_PATH/PYTHONPATH
%cmake3 -DCMAKE_INSTALL_PREFIX="/opt/ros/%{ros_distro}" -DAMENT_PREFIX_PATH=… -DCMAKE_PREFIX_PATH=… -DBUILD_TESTING=OFF ../
%make_build
%install   %make_install -C .obj-%{_target_platform}
%files     /opt/ros/%{ros_distro}
```

纯 Python 的 ROS 包用 `py.spec`：`%py3_build` / `%py3_install -- --prefix /opt/ros/humble`，并 `%global debug_package %{nil}`（没有 C/C++ 源码时不产 debuginfo）。`noetic`（ROS1）用 catkin 模板，前缀 `/opt/ros/noetic`。

### 3.5 在 EUR 上构建 ROS 包，和常规包有什么区别

| 维度 | 常规包（C/C++/Python/Java/…） | ROS 包 |
|---|---|---|
| 安装前缀 | `/usr` | `/opt/ros/<distro>`，整个目录整体打包 `%files /opt/ros/humble` |
| 命名 | `python3-flask`、`nodejs-semver` | `ros-<distro>-<包名>`，`<包名>` 用连字符（rosdistro 的下划线要转） |
| 依赖 | `pkgconfig()`/`python3-`/`mvn()`/`npm()` | 一律 `ros-<distro>-<包名>`；外加 `ros-<distro>-ros-workspace` 必写；非 ROS 依赖用 openEuler 原名 |
| 依赖来源 | 人读上游文档 | `package.xml` 机械翻译，再经 `pkg.remap` 与 `spec_fix` 修正 |
| 自动依赖 | 开启 | **关闭** `/opt/ros` 下文件的 provides/requires 扫描，避免生成 `libfoo.so` 这类无主依赖 |
| 子包 | libs/devel/help 拆分 | 单包，用 `Provides` 兼容 `-devel/-doc/-runtime` |
| 构建环境 | chroot 内安装 BuildRequires 即可 | 构建前 `source /opt/ros/humble/setup.sh`；需要**项目级外挂 ROS 基座源**（官方 EPOL ROS 源或 EulerMaker SIG 源）才能解析 `ros-humble-*` |
| 构建系统依赖 | 装在 chroot 里 | 同样装在 chroot 里（通过外挂源），并靠 `setup.sh` 导入环境变量 |
| 分支/发布 | `openEuler-<版本>`，进 OS/everything | `Multi-Version_ros-humble_<版本>`，进 `EPOL/multi_version/ROS/` |
| 单仓多包 | 少见 | 常见。官方做法是按上游源码仓库建一个 `src-openeuler` 仓库，里面放多个 `<包>.spec`、各自的 tarball 和一个 `_multibuild` 文件列出 flavor（如 `demos`、`ros2_controllers`），详见 4.2 |
| EUR 提交方式 | 各语言自带来源 | SCM：一个 Package 对应一个 spec；同一仓库多个 spec 时建多个 Package 分别指定 `spec` 路径和 `subdirectory` |
| EUR 项目配置 | 默认 chroot 源 | 必须在项目 `additional_repos` 加 ROS 基座源，否则 `nothing provides ros-humble-*` |

EUR 上 ROS SIG 的标准操作（`openeuler/ros` 的《EUR工具的使用》）：建项目 → 选 openEuler 版本/架构 → 添加外部源 `https://eulermaker.compass-ci.openeuler.openatom.cn/api/ems2/repositories/openEuler_24.03_LTS_Epol_Multi-Version_ROS_humble/$basearch` → 以 SCM 方式添加包（`clone_url`、`committish`、`subdirectory`、`spec`）→ Rebuild → 在 Builds 看日志 → 下载 `.repo` 安装。批量时用 `copr` Python 客户端脚本遍历代码托管仓库下的每个 `.spec` 建包（ROS SIG 文档里的脚本用的是 `gitee.com/api/v5`，GitCode/AtomGit 与之同平台、同一套 `/api/v5` 接口，换成 `atomgit.com` 域名即可）。

---

## 4. 单仓多子包是怎么处理的

"单仓多子包"在 RPM 世界里其实是三种不同情况，处理方式不同：

### 4.1 一个 spec 拆多个子包（标准做法）

一个上游项目、一份源码、一个 spec，用 `%package libs / -devel / -help / -lang / python3-xxx` 拆出多个二进制 RPM。构建结果是 **1 个 SRPM + N 个 RPM**。openEuler 的拆分规则（主包/libs/devel/static/help）就是这种。这是"多子包"的默认含义，所有构建系统原生支持。

### 4.2 一个上游 git 仓库含多个独立项目

社区原则是**"一个软件包来源一个社区"**，所以：

- **拆仓拆包**：普通软件通常是一个项目建一个 `src-openeuler/<包名>` 仓库、一个 spec、一个 tarball。ROS 的多包仓库是个例外，仓库本身不拆，仍按上游源码仓库建一个 `src-openeuler/<上游仓库名>` 仓库，例如 `src-openeuler/demos`、`src-openeuler/ros2_controllers`、`src-openeuler/common_interfaces`（分支是 `humble`）。仓库里的内容举例：
  - `ros2_controllers`：`ackermann-steering-controller.spec`、`admittance-controller.spec`、`diff-drive-controller.spec` 等二十来个 spec，以及每个包对应的 `ros-humble-<包名>_<版本>.orig.tar.gz`；一个根目录下的 `_multibuild`，内容是 `<multibuild><flavor>ackermann-steering-controller</flavor>...`。
  - `demos`：`action-tutorials-cpp.spec`、`action-tutorials-py.spec`、`demo-nodes-cpp.spec` 等 spec 和 `<包名>-<版本>.tar.gz`，同样附带 `_multibuild`。
  - `common_interfaces`：`std-msgs.spec`、`sensor-msgs.spec`、`geometry-msgs.spec` 等。
  
  每个 spec 只打一个包，`Name` 是 `ros-humble-<包名>`，`%files` 写 `/opt/ros/humble`；`_multibuild` 里的每个 `<flavor>` 对应同名 `.spec`，OBS/EulerMaker 按 flavor 逐个构建。`ros-porting-tools` 的 `get-pkg-src.sh` 负责在上游仓库里按 `package.xml` 找出各个包目录，`gen-pkg-spec.sh` 为每个包生成 spec 和 tarball，包数大于 1 时生成 `_multibuild`，只有 1 个包时把 `_multibuild` 删掉。
- **聚合包例外**：确实需要合在一起时允许一个 spec 打多个上游（如 `xorg-x11-font-utils`），但 `Version` 由 maintainer 按社区惯例定，并在 PR 里说明理由。
- **OBS/EulerMaker 的 `_multibuild`**：同一仓库、多个 spec 时，用 `_multibuild` 声明多个 `<flavor>`，每个 flavor 对应同名 `<flavor>.spec`，构建系统按 flavor 分别构建，结果当成多个独立包。ROS 的多包仓库就是用它把所有包挂在同一个 `src-openeuler` 仓库下。这是 EulerMaker/OBS 侧的机制，**EUR/COPR 没有多 flavor 概念**，在 EUR 上只能一个 spec 建一个 Package，见 4.3。

### 4.3 在 EUR 上处理一个仓库多个 spec

EUR 没有 `_multibuild`。EUR 里的“Package”是项目下的一个构建单元：一个 Package 对应一个源码来源、一个 spec 文件、一次构建和一份 SRPM（spec 自己再用 `%package` 拆多个二进制 RPM 是另一回事）。`_multibuild` 那套 flavor 列表属于 OBS/EulerMaker，EUR 不解析它。所以 `demos` 这种一个 git 仓库十几个 spec 的情况，要在同一个 EUR 项目里建十几个 Package。

以 `demos` 的 `humble` 分支为例，同一个项目里会有这些 Package（Package 名只是项目内的唯一标识）：

| Package | clone_url | committish | subdirectory | spec |
|---|---|---|---|---|
| `ros-humble-action-tutorials-cpp` | `https://atomgit.com/src-openeuler/demos.git` | `humble` | 空（spec 在仓库根） | `action-tutorials-cpp.spec` |
| `ros-humble-action-tutorials-py` | 同上 | `humble` | 空 | `action-tutorials-py.spec` |
| `ros-humble-demo-nodes-cpp` | 同上 | `humble` | 空 | `demo-nodes-cpp.spec` |
| ... | 同上 | `humble` | 空 | ... |

具体做法是：EUR 项目建好后，在 `Packages` 页反复点 `new package`，每个 Package 选 SCM 来源，`scm_type` 填 git，`clone_url` 和 `committish` 都填同一个仓库和分支，只有 `spec` 不同；如果 `.spec` 在仓库的子目录里，再把 `subdirectory` 填成那个相对路径。也可以不点页面，用 `copr` Python 客户端或 curl 调 API 循环创建：遍历仓库里所有 `*.spec`，每个 spec 调一次 `client.package_proxy.add(...)`（ROS SIG 的《EUR工具的使用》里有批量脚本示例）。创建完之后 `Rebuild all` 或逐个点 Rebuild，每个 Package 独立构建、各自产出自己的 SRPM 和 RPM，结果都放在这个项目的仓库里。

如果不想在一个项目里挂这么多 Package，也可以在提交前把多包仓库拆成“一个仓库一个 spec”的几个仓库，再在 EUR 里一仓一包；但这只是把 N 个 Package 分摊到不同仓库，EUR 里仍然是一个 Package 对应一个 spec。

EUR 选 SCM 来源时还要选“怎么从源码生成 SRPM”，默认方式是 `rpkg`，普通的“spec + 补丁 + 源码/tarball”仓库用默认的就行。界面里还有 `tito` 和 `tito test` 两个选项：tito 是 Fedora/RHEL 圈子里用的 git 打包工具，要求仓库本身按 tito 的约定维护配置（如 `rel-eng/tito.props`）和发布 tag；EUR 会直接执行 `tito build --srpm`，不是 tito 管理的仓库用不了。ROS 包和大多数 openEuler 仓库都不需要它。另外代码里还有 `make_srpm`（旧称 `mock_scm`）方式，要求仓库里有 `.copr/Makefile`，属于特例。

---

## 5. 构建一个包要准备什么，产出什么

### 5.1 准备清单（通用，不分语言）

| 类别 | 内容 |
|---|---|
| 源码 | 上游 tarball（与 `URL` 一致，无预编译二进制），或 SCM 坐标 |
| 构建描述 | `<包名>.spec`，通过 rpmlint；补丁 `.patch`；`<包名>.yaml` 上游元数据（官方仓库） |
| 依赖 | `BuildRequires` 全部可在目标 chroot 的源里找到；`Requires` 全部已有 RPM；语言包还需要对应宏包（`python3-devel`、`maven-local`、`golang`、`cargo`、`nodejs-packaging`） |
| 构建环境 | 一个 openEuler 版本 × 架构的 chroot；EUR 有 52 个 mock 配置（26 版本 × x86_64/aarch64），可加项目级外挂源 |
| 账号与权限 | 官方：AtomGit 账号（openEuler 账号）+ CLA 签署 + SIG maintainer review；EUR：openEuler ID 登录，项目 owner |
| 验证 | 本地 `rpmbuild -ba`/`mock` 跑通；`rpmlint` 零错误；`rpm -qp --requires/--provides` 检查依赖；安装/升级/卸载可用 |

### 5.2 构建过程发生了什么

```
mock 创建 chroot（按 openEuler 版本+架构，挂 OS/everything/EPOL/外挂源）
 → dnf 安装 BuildRequires
 → rpmbuild -bs 把 spec + 源码 + 补丁打成 SRPM
 → rpmbuild -bb 基于 SRPM 构建：执行 %prep（解压+打补丁）→ %build → %install（到 %{buildroot}）→ %check
 → 生成 debuginfo/debugsource（除非合法关闭）
 → 封装二进制 RPM（同一次运行同时保留 SRPM）
 → 退出 chroot，收集产物与日志
```

`%install` 做的是把 `make install` 之类的结果装进 `%{buildroot}`，能验证上游安装步骤跑得通、文件能落进 buildroot 并在 `%files` 里收得到；它不是 RPM 可安装性验证。buildroot 里没有 rpm 数据库，这一步不解析 `Requires`、不跑 `%post`/`%preun` 脚本，也不检查和系统里已有包的文件冲突。打出来的 RPM 能不能装，要到干净 chroot 或目标系统上用 `dnf install <rpm>`（或装 EUR 项目 repo 里的包）真正安装后才算验证。

### 5.3 产出是什么

**无论 EulerMaker 还是 EUR，一次构建的产物都是同一组东西：**

| 产物 | 说明 |
|---|---|
| `<名>-<ver>-<rel>.src.rpm` | SRPM：把 spec + 源码 + 补丁打成一个源码 RPM。它由上述三样**生成**，也是 mock 构建二进制 RPM 的直接输入（`rpmbuild -bs` → `rpmbuild -bb` 两步） |
| `<名>-<ver>-<rel>.<arch>.rpm`（N 个） | 主包、`-libs`、`-devel`、`-help`、`-lang`、`python3-`… 子包；noarch 包落在 noarch 目录 |
| `*-debuginfo-*.rpm`、`*-debugsource-*.rpm` | 调试符号包 |
| `build.log`、`root.log`、`mock_config.ini`、`builder-live.log`、`rpm-buildstate.txt`、`build.info.gz`、`success` 等 | 构建日志与环境记录（mock/COPR 标准文件） |

产物之后的去向：

- **EulerMaker（官方）**：只构建已进入制品仓的包（PR 门禁的自动编译检测、合入后的 master daily build、随版本发布）；SRPM 进 `source/`，二进制按架构进 `OS/`、`everything/` 或 `EPOL/…/<arch>/Packages/`，由 obs-signd 签名，`createrepo` 生成 repodata，用户 `dnf install`。
- **EUR**：产物落在 backend 的 `results/<owner>/<project>/<chroot>/<build-id>/`（SRPM 在 `srpm-builds/<id>/`），keygen 签名，生成 repodata，用户用项目页的 `.repo` 文件 `dnf install`。EUR 不会自动进入官方源；"一键 PR"只是把 spec/补丁提交回 `src-openeuler`（`copr_docker` 里该模块叫 `gitcode_pr`，对接的是 gitcode.com 的 `/api/v5`；GitCode 与 AtomGit 同平台、同一套接口，目标仓库在 `src-openeuler` 组织下）。

---

## 6. 对照回 EUR：六类语言 + ROS 分别怎么提交

| 类型 | 能否自动生成 spec | EUR 来源类型 | 必须自备 | 关键配置 |
|---|---|---|---|---|
| C/C++ | 否 | SCM / SRPM 上传 / SRPM URL | spec + tarball + 补丁 | `BuildRequires` 指向 chroot 源里已有的 `-devel` |
| Python | **是**（pyp2rpm / pyp2spec / pyporter） | PyPI / SCM / SRPM | 版本号；若自动生成的 spec 不对，仍需手改 | `spec_generator`、`python_versions`、镜像源 |
| Java | 否 | SCM / SRPM | spec（xmvn 宏）+ tarball；全部 `mvn()` BuildRequires | chroot 里需有 `maven-local` 及其依赖 |
| Go | 否 | SCM / SRPM | spec + **含 vendor 的 tarball** | `GO111MODULE=off`、GOPATH 构建脚本 |
| Rust | 否 | SCM / SRPM | spec + 源码 + vendor tarball（Source1） | `%cargo_prep/build/install`，或纯 cargo vendor |
| Node.js | 否 | SCM / SRPM | spec；所有 `npm()` 依赖已打包 | `%nodejs_symlink_deps`，`nodejs_arches` |
| Ruby | **是**（rubyporter，EUR 替换了上游的 gem2rpm） | RubyGems / SCM / SRPM | gem 名 | `gem_name` |
| ROS | 否（社区用 ros-porting-tools 在 EUR 之外生成） | SCM（一包一 spec，多 spec 建多 Package） | `ros-<distro>-*.spec` + tarball | 项目 `additional_repos` 必须加 ROS 基座源 |

从这张表可以看出 EUR 今天真正覆盖的"自动化"只有 Python 和 Ruby 两类；其他语言和 ROS 的 spec 都是人在 EUR 之外写好再提交的。

---

## 7. 对"引入 openEuler 生态"的几点事实性判断

这些不是建议，只是把前面的事实收拢，供后续设计任何工具时对照：

1. **生态厚度差异极大**：Python（983）、Node（600）、Ruby（453）、Java（258+）已有可复用的依赖库；Go 和 Rust 的库依赖**基本没有 RPM 化**，这两个语言在 openEuler 的包都是"自带依赖的整包"。为 Go/Rust 设计"按依赖逐个引入"的方案与社区现状不符。
2. **Java 是依赖翻译工作量最大的语言**：`mvn()` 坐标必须手工写全且全部已有 RPM；Maven 生态传递依赖深，这是 Java 包数量远少于 Python 的直接原因。
3. **ROS 在 openEuler 是"多版本 + EPOL + SIG 维护"模式**，官方源只覆盖 24.03-LTS 的 humble/noetic、双架构，约 67% 的 humble 包；其余靠 EulerMaker 上的 SIG 工程增量发布。ROS 包的 spec 形态高度模板化（`/opt/ros` 前缀、关闭自动依赖、`ros-workspace` 必写），这是它最可自动化的部分。
4. **所有语言的构建结果形态完全一致**：SRPM + N 个 RPM + 日志。差别只在 spec 的 `%build/%install` 怎么写，以及 `BuildRequires` 需要什么宏包。
5. **单仓多包在 openEuler 的标准答案是拆仓拆包**；EUR 侧的对应做法是一个 SCM 建多个 Package。

---

## 附录 A：数据与取数方式

| 数据 | 取数方式 | 日期 |
|---|---|---|
| 24.03-LTS 各语言 RPM 数 | `curl repo.openeuler.org/openEuler-24.03-LTS/{OS,everything}/x86_64/Packages/` 后按前缀计数（everything 18 688 个 RPM） | 2026-12-22 |
| 工具链包版本 | 同上索引：`xmvn-3.0.0`、`javapackages-tools-5.3.0`、`rust-packaging-26.4`、`nodejs-packaging-20`、`golang-1.21.4`、`rust-1.77.0`、`python3-hatchling-1.21.1` | 2026-12-22 |
| ROS 官方源目录与包数 | `repo.openeuler.org/openEuler-24.03-LTS/EPOL/multi_version/ROS/{humble,noetic}/{x86_64,aarch64}/Packages/` 计数 | 2026-12-22 |
| 其他版本是否有 ROS | 遍历 22.03-LTS-SP1/SP3/SP4、24.03-SP1/SP2、25.03、25.09 的 `EPOL/multi_version/` 目录 | 2026-12-22 |
| ROS SIG 登记仓库数 | `git clone https://atomgit.com/openeuler/community.git`（2026-12-21 最新提交），`find sig/sig-ROS/src-openeuler-sig -name '*.yaml' \| wc -l` = 710，`src-openeuler/` 下 25 | 2026-12-22 |
| 引入规则、打包规范、建仓流程 | AtomGit 版 `community/zh/contributors/{rule-introduce-package,packaging,create-package,git-lfs,AtomGit-workflow}.md` | 2026-12-22 |
| 各语言真实 spec | `atomgit.com/src-openeuler/{python-flask,python-pysocks,apache-commons-lang,containerd,rust-packaging,nodejs-packaging,nodejs-semver@openEuler-24.03-LTS}` | 2026-12-22 |
| ROS 流程与模板 | `atomgit.com/openeuler/ros` 的 `docs/source/how-to-contribute/{ROS-SIG-EUR-package-process,ros_porting_tools,eulermaker}.md`；本机 `ros-porting-tools/legacy/{README.md,gen-pkg-spec.sh,template/*.spec}` | 2026-12-22 |
| ROS 覆盖率与缺口 | 本机 `knowledge/ROS缺口统计与剔除方法.md`（上游 2 393、SIG 源 1 701、缺口 713） | 2026-10-19 |
| EUR 来源类型 | `copr_docker/docker/frontend/files/usr/share/copr/coprs_frontend/copr_openapi.yaml`；`docker/builder/files/{pypi,rubygems}.patch` | 2026-12-22 |

## 附录 B：未能在本次核实、按上游惯例写的点

- Rust 的 `%cargo_prep/%cargo_build/%cargo_install` 宏名来自 `rust-packaging` 上游；openEuler 的 `rust-packaging` 对 `macros.cargo` 打了本地补丁（`0003-modify-cargo.macros-support-openeuler.patch`），具体可用宏以 `rpm --showrc | grep -i cargo` 为准。
- openEuler 的 Python 宏 `%pyproject_build/%pyproject_install` 由哪个宏包提供，本次没有定位到对应 RPM 名（24.03 索引里没有 `python-rpm-macros`/`pyproject-rpm-macros` 这两个 Fedora 名字），只确认了 `python-flask.spec` 在用。
- ROS 发行版 EOL 时间（noetic 2025-05、humble 2027-05、jazzy 2029-05）按 ROS 官方 REP-2000 的惯例列出，本次未重新抓取 rosdistro 页面核对。
