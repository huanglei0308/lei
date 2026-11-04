---
name: single-file-html-report
description: Build self-contained single-file HTML reports with Xmind-style CSS call-chain trees and inline Mermaid. Use when asked for 生成 HTML 报告, 接口调用链图, 可离线打开的单文件报告, or architecture reports. Do not use for slides or PRDs.
---

# 单文件 HTML 技术报告

生成「一个 HTML 文件、双击即开、零外部依赖」的技术报告：目录式排版、Xmind 风格 CSS 树、Mermaid 流程图、内联字体，并用无头 Chrome 实测验收。

## 适用与不适用

适用：接口调用链、系统架构、数据流、代码走读类报告；需要发给别人、对方机器没有本地依赖的场景。

不适用：演示幻灯片（用 html-deck）、PRD（用 prd-authoring）、docx/pptx/xlsx 交付物。

## 流程

### 1. 先把事实链查清，再画图

- 用 Grep 找入口 handler 和 `^func ` 定义，逐层确认「谁直接调用谁」，每层记录 `文件:行号`。
- 区分三种关系，不要混画：
  - **调用关系**：父节点调用子节点，用于调用链树。
  - **执行顺序**：同级步骤 ① ② ③，用于编号。
  - **包含/归属**：模块由哪些结构体组成，只适合做附注，不应伪装成调用。
- 明确回答「是不是递归」：循环内重复调用同一函数不是递归；只有函数直接/间接调用自身才是。栈深度 = 调用层数，不随数据量增长。
- 追到最底层再停：外部库调用要落到 `Collection.Find / ReplaceOne / UpdateOne`、`SetCellValue / SetSheetDimension / SaveAs` 这一级。

### 2. 设计报告结构

固定三段式，避免一张巨图：

1. **Part 1 主图**：Xmind 风格 CSS 树，根在左、向右展开；一级分支用 ①–⑧ 标执行顺序，节点右侧带 `文件:行号`。
2. **Part 2 局部图**：Mermaid `flowchart`，每张只画一条子链（读库、分类落盘、收尾三件套等），3–8 个节点。
3. **Part 3 表格**：调用关系总表、字段/集合落点、修复点对照。

排版约定：正文最大宽度约 1000px；主图容器 `overflow-x:auto`，图按原始尺寸渲染，允许左右滚动；不要为了塞进一屏压缩字号。

### 3. 画 Xmind 风格树（纯 HTML/CSS，不用 mermaid mindmap）

mermaid mindmap 是放射状布局，做不到「根在左、逐级向右」；用 flex 嵌套 + 伪元素画折线：

- 结构：`.xmind > .xn-row > .xn-node.root + .xn-children > .xn-item > .xn-node + .xn-children`
- 容器：`.xmind { display:inline-flex; min-width:max-content; }`，外层 `.xmind-scroll { overflow-x:auto; }`
- 连接线：`.xn-item::before` 画横线，`::after` 画竖脊；`first-child` 的竖脊从 50% 起，`last-child` 到 50% 止，保证首尾不越界。
- 分组配色：`.xn-item.b1 { --bc; --bs }` 向下继承，父节点与所有后代同色系。
- 行号标签：节点内 `<span class="ln">app.go:126</span>`，等宽小字、低对比度。
- 节点文字必须转义 `&` 为 `&amp;`，否则 `BindJSON(&req)` 会被解析坏。

完整 CSS 与 HTML 骨架见 [references/xmind-tree.md](references/xmind-tree.md)。

### 4. 画 Mermaid 局部图

```js
mermaid.initialize({
  startOnLoad: true,
  flowchart: { useMaxWidth: false, htmlLabels: true, curve: 'basis' },
  theme: 'base',
});
```

再补一刀 `svg { max-width: none !important; }`，否则 Mermaid 会把图压到容器宽度。节点文字用 `<br/>` 换行，不要依赖自动折行。

### 5. 内联成单文件

先做目录版（`<script src="_shared/js/mermaid.min.js">`、`@font-face url("./_shared/fonts/x.ttf")`），确认能跑，再执行：

```bash
python3 scripts/inline_assets.py report.html report-standalone.html
```

脚本会：把本地 `<script src>` 内容内联（转义 `</script`）、把 `<link rel="stylesheet">` 内联、把 `url()` 引用的字体转 base64，并断言不再残留本地相对引用。

**必须做目录版再内联**：直接在 3 MB 文件里改内容，diff 和定位都会失控。

### 6. 无头浏览器验收

用 puppeteer-core + 本机 Chrome 实测，不要只看源码：

1. 加载 `file://` 页面，收集 console error / pageerror，必须为 0。
2. 量 `.xmind` 的 `width/height`、节点数、`scrollWidth > clientWidth` 的溢出节点（应为 0）。
3. 对整棵树截图，按原生像素裁成多块查看：根节点、每个一级分支、最右叶子。
4. 注意：元素截图会被祖先的 `overflow` 裁掉。验收时临时注入
   `html,body,main,section,figure,.xmind-scroll{max-width:none;width:max-content;overflow:visible}`，
   截完不影响交付文件。
5. 至少验证首/末叶子与最深叶子，确认连接线连续、文字与行号完整。

### 7. 交付与清理

- 默认只交付 standalone 文件；`computer://` 链接 + 一句话说明「零外部依赖」。
- 交付后删除目录版和 `_shared/`（字体、mermaid.min.js）。`DeleteFile` 对内联过的大文件可能报 4012，改用 `rm -f` + `rmdir`。
- 保留生成脚本在 `/tmp`，不要塞进交付目录。

## 检查清单

- [ ] 调用链每一层都有 `文件:行号`，最底层落到库调用
- [ ] 明确说明是否有递归；循环重复调用未被画成递归
- [ ] 主图根在左、向右展开、可横向滚动，字号 ≥ 12px
- [ ] 兄弟节点顺序 = 执行顺序，编号 ①–⑧ 与正文一致
- [ ] Mermaid 已关闭 `useMaxWidth`，svg 未被压缩
- [ ] 单文件内无 `_shared`、无 `<script src>`、无外部 `<link>`
- [ ] 无头 Chrome 实测：0 console error、0 文字溢出、连接线无错位
- [ ] 只保留 standalone 一个交付文件

## 常见坑

| 现象 | 原因 | 处理 |
| --- | --- | --- |
| 拷到别的机器图不显示 | 引用了 `_shared` 下的 mermaid/字体 | 内联 JS + base64 字体 |
| 图被压成一屏、字看不清 | Mermaid `useMaxWidth` 默认 true | 关掉并加 `svg{max-width:none}` |
| 树画成放射状 | 用了 mermaid mindmap | 改纯 HTML/CSS flex 树 |
| 截图右侧空白 | 祖先容器 overflow 裁剪 | 验收时注入 width/overflow 覆盖 |
| 样式全失效 | CSS 花括号不平衡 | 统计 `<style>` 内 `{` 与 `}` 数量 |
| 节点文字截断/解析异常 | `&` 未转义 | 写成 `&amp;` |
| 内联 JS 后页面白屏 | 脚本内容含 `</script>` | 替换为 `<\/script` |
