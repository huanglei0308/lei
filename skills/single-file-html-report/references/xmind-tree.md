# Xmind 风格树：CSS 与骨架

根在左，逐级向右展开，折线连接，容器可横向滚动。纯 HTML/CSS，不依赖 mermaid。

## CSS

```css
.xmind-scroll { overflow-x: auto; padding: 18px 4px 24px; }
.xmind {
  display: inline-flex;
  align-items: center;
  min-width: max-content;          /* 关键：不压缩 */
  font-size: 13px;
}
.xn-row { display: flex; align-items: center; }
.xn-children {
  display: flex;
  flex-direction: column;
  justify-content: center;
  gap: 7px;
  padding-left: 34px;              /* 横线长度 */
}
.xn-item { position: relative; display: flex; align-items: center; }

/* 横线：从竖脊指向节点 */
.xn-item::before {
  content: "";
  position: absolute; left: -34px; top: 50%;
  width: 34px; height: 2px;
  background: var(--bc, #94a3b8);
  transform: translateY(-50%);
}
/* 竖脊：连接同组兄弟 */
.xn-item::after {
  content: "";
  position: absolute; left: -34px; top: 0; bottom: 0;
  width: 2px;
  background: var(--bc, #94a3b8);
}
.xn-item:first-child::after { top: 50%; }
.xn-item:last-child::after  { bottom: 50%; }
.xn-item:only-child::after  { display: none; }   /* 单子节点不需要竖脊 */

.xn-node {
  display: inline-flex;
  align-items: baseline;
  gap: 2px;
  padding: 6px 12px;
  border: 1px solid var(--bc, #cbd5e1);
  border-radius: 7px;
  background: #fff;
  white-space: nowrap;
  line-height: 1.35;
}
.xn-node.root {
  background: var(--accent, #1f5eff);
  border-color: var(--accent, #1f5eff);
  color: #fff;
  font-weight: 700;
  font-size: 14px;
  padding: 9px 16px;
}
.xn-node.lvl1 {
  background: var(--bs, #eef2ff);
  font-weight: 600;
}
.xn-node.mono { font-family: "JetBrains Mono", ui-monospace, monospace; font-size: 12px; }

/* 行号/说明标签 */
.xn-node .ln {
  font-family: "JetBrains Mono", ui-monospace, monospace;
  font-size: 10.5px;
  font-weight: 400;
  color: var(--muted, #64748b);
  margin-left: 8px;
}
.xn-node.lvl1 .ln { color: inherit; opacity: .7; }

/* 分支配色：--bc 边框/连线，--bs 一级节点底色 */
.xn-item.b1 { --bc: #1f5eff; --bs: #e8eeff; }
.xn-item.b2 { --bc: #0d9488; --bs: #e6f6f3; }
.xn-item.b3 { --bc: #b45309; --bs: #fdf3e7; }
```

## HTML 骨架

```html
<figure class="diagram">
  <div class="xmind-scroll">
    <div class="xmind">
      <div class="xn-row">
        <div class="xn-node root">POST /internal/v1/topic-review/:community</div>
        <div class="xn-children">

          <div class="xn-item b1">
            <div class="xn-node lvl1">① 接口层 · 入参</div>
            <div class="xn-children">
              <div class="xn-item">
                <div class="xn-node mono">TopicReviewController.Create<span class="ln">controller.go:61</span></div>
                <div class="xn-children">
                  <div class="xn-item"><div class="xn-node mono">ctx.BindJSON(&amp;req)<span class="ln">L64</span></div></div>
                  <div class="xn-item"><div class="xn-node mono">appService.NewReviews<span class="ln">app.go:126</span></div></div>
                </div>
              </div>
            </div>
          </div>

          <div class="xn-item b2">
            <div class="xn-node lvl1">② 应用入口 · 校验与初始化</div>
            <div class="xn-children">
              <div class="xn-item"><div class="xn-node mono">cmd.init<span class="ln">dto.go:13</span></div></div>
            </div>
          </div>

        </div>
      </div>
    </div>
  </div>
  <figcaption>图 1 · 执行顺序调用树（①–⑧ 为运行次序）</figcaption>
</figure>
```

## 规则

- 一级分支必须按运行时顺序编号 ① ② ③，并与正文步骤一致。
- 缩进只表示调用关系；同一父节点下的兄弟按执行顺序排列。
- 节点文字一律 `white-space: nowrap`，靠横向滚动换取可读性，禁止压缩字号。
- `only-child` 要隐藏竖脊，否则单子节点会多出一条竖线。
- 分支颜色只表达分组（入口/分支/落盘），不代表状态。
- 叶子节点必须落到具体库调用（如 `Collection.Find → cursor.All`），不要停在业务函数名。
