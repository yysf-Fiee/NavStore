# NavStore Console 分阶段源代码与验收

项目中的 `web/` 已更新到 M5。双击 `start.cmd`，使用启动窗口显示的本地地址。当前版本使用固定深色主题。下方记录保留历次前端版本的验收过程。

`console-stages.zip` 内的 `M1/web/` 至 `M5/web/` 各包含一个完整前端版本，可配合同一套 NavStore 本地服务运行。阶段包包含原生前端文件和图标许可。

HTTP 静态白名单保持原样。运行副本位于 `maintenance.css` 末尾和 `app.js` 开头，分别与独立 `console.css`、`console.js` 同步。`app.js` 同时载入共享 `map25d.js`。下方补丁省略运行副本中的重复代码，阶段包内包含已同步的运行副本。

## M1 外壳与主题

改动文件为 `web/console.css`、`web/console.js`、`web/index.html`、`web/app.js`、`web/maintenance.css`。

### console.css 全文

```css
/* Console：M1 暗色设计令牌。浅色由原始样式提供。 */
:root[data-theme="dark"] {
  color-scheme: dark;
  --bg-scene: #070B0E;
  --bg-workspace: #0D1116;
  --bg-panel: rgba(18, 24, 31, .82);
  --bg-panel-solid: #12181F;
  --hairline: rgba(255, 255, 255, .07);
  --hairline-strong: rgba(255, 255, 255, .12);
  --text-primary: rgba(235, 240, 245, .94);
  --text-secondary: rgba(213, 224, 233, .60);
  --text-tertiary: rgba(213, 224, 233, .36);
  --primary: #4F46E5;
  --primary-bright: #818CF8;
  --primary-subtle: rgba(79, 70, 229, .16);
  --success: #34D399;
  --warning: #FBBF24;
  --error: #F87171;
  --radius-panel: 10px;
  --radius-control: 6px;
  --blur-hud: blur(14px) saturate(130%);
  --shadow-hud: 0 12px 32px rgba(0, 0, 0, .32);

  --bg-page: var(--bg-workspace);
  --surface: var(--bg-panel-solid);
  --surface-muted: #10161D;
  --surface-toolbar: #171F28;
  --border: var(--hairline-strong);
  --border-light: var(--hairline);
  --hover-bg: rgba(255, 255, 255, .04);
  --badge-bg: #212B37;
  --badge-text: #BAC8D5;
  --sidebar-bg: #0A0F13;
  --sidebar-item-active: #1C2530;
  --sidebar-line: var(--hairline-strong);
  --sidebar-text: var(--text-secondary);
  --sidebar-text-active: var(--text-primary);
  --sidebar-marker: var(--primary-bright);
  --success-bg: #122B29;
  --warning-bg: #332917;
  --error-bg: #352226;
  --info: #8EB7FF;
  --shadow-focus: 0 0 0 3px rgba(79, 70, 229, .25);
  --backdrop: rgba(4, 7, 10, .72);
  --shadow-popover: var(--shadow-hud);
  --radius-card: var(--radius-panel);
  --size-control: 32px;
  --size-topline: 44px;
  --layout-sidebar: 64px;
  --rail-expanded: 208px;
  --console-top: rgba(13, 17, 22, .94);
  --console-input: #10161D;
  --console-hud-highlight: inset 0 1px 0 var(--hairline-strong);
  --map-ground: var(--bg-scene);
  --map-field: #0D1417;
  --map-grid: rgba(255, 255, 255, .05);
  --map-edge: #4D606D;
  --map-road: #485764;
  --map-building: #293541;
  --map-water: #173542;
  --map-water-label: #83B5C3;
  --map-polygon: #24313C;
  --map-hit: var(--primary-bright);
  --map-overlay: var(--bg-panel);
  --chart-grid: rgba(255, 255, 255, .05);
}

.topline .console-top-actions { min-width: 0; flex-wrap: nowrap; gap: var(--space-3); }
#topline-database { overflow: hidden; text-overflow: ellipsis; white-space: nowrap; }
.theme-toggle { gap: var(--space-1); white-space: nowrap; }
.theme-toggle::before { content: "◐"; font-size: var(--text-section); line-height: 1; }

[data-theme="dark"] .topline {
  min-height: var(--size-topline);
  background: var(--console-top);
  border-color: var(--hairline);
}
[data-theme="dark"] a:not(.button, .brand) { color: var(--primary-bright); }
[data-theme="dark"] .panel { background: var(--bg-panel-solid); border-color: var(--hairline); box-shadow: none; }
[data-theme="dark"] :is(input, select, textarea):not(.sql-editor) { background: var(--console-input); }
[data-theme="dark"] :is(.button, input:not([type="checkbox"]), select, textarea) { border-radius: var(--radius-control); }
[data-theme="dark"] :is(input:not([type="checkbox"]), select) { min-height: var(--size-control); }
[data-theme="dark"] .button { transition: none; }
[data-theme="dark"] .button.primary { color: var(--primary-text-on); }
[data-theme="dark"] .danger { color: var(--error); }
[data-theme="dark"] :is(dialog, .toast) { background: var(--bg-panel-solid); border-color: var(--hairline-strong); }
[data-theme="dark"] .http-status.ok { color: var(--success); }
[data-theme="dark"] .text-button:not(:disabled):hover { color: var(--primary-bright); }

/* Console：M1 展开侧栏覆盖工作区边缘，图标与主视图的位置保持固定。 */
@media (min-width: 761px) {
  [data-theme="dark"] .rail {
    z-index: 40;
    width: var(--layout-sidebar);
    overflow-x: hidden;
    overflow-y: auto;
    scrollbar-width: none;
    border-right: var(--border-size) solid var(--hairline);
  }
  [data-theme="dark"] .rail:is(:hover, :focus-within) { width: var(--rail-expanded); box-shadow: var(--shadow-hud); }
  [data-theme="dark"] .rail :is(.brand, .nav-group, .rail-footer) {
    width: calc(var(--rail-expanded) - 2 * var(--space-3) - var(--border-size));
  }
  [data-theme="dark"] .rail nav { width: calc(var(--layout-sidebar) - 2 * var(--space-3) - var(--border-size)); }
  [data-theme="dark"] .rail:is(:hover, :focus-within) nav { width: auto; }
  [data-theme="dark"] .rail:not(:hover, :focus-within) .nav { width: calc(var(--layout-sidebar) - 2 * var(--space-3) - var(--border-size)); }
  [data-theme="dark"] .rail .brand { padding-inline: var(--space-1); }
  [data-theme="dark"] .rail .brand-label, [data-theme="dark"] .rail .nav-label,
  [data-theme="dark"] .rail .nav-group > p { opacity: 0; white-space: nowrap; transition: opacity 160ms ease; }
  [data-theme="dark"] .rail:is(:hover, :focus-within) :is(.brand-label, .nav-label, .nav-group > p) { opacity: 1; }
  [data-theme="dark"] .rail .rail-footer > span:last-child { position: absolute; width: 1px; height: 1px; overflow: hidden; clip-path: inset(50%); }
}

@media (max-width: 760px) {
  [data-theme="dark"] .rail { border-bottom: var(--border-size) solid var(--hairline); }
  [data-theme="dark"] .rail nav { grid-template-columns: repeat(7, minmax(0, 1fr)); gap: var(--space-1); }
  [data-theme="dark"] .rail .nav { justify-content: center; padding-inline: 0; }
  [data-theme="dark"] .rail .nav-label { position: absolute; width: 1px; height: 1px; overflow: hidden; clip-path: inset(50%); }
  .topline .console-top-actions { gap: var(--space-1); }
  #topline-database { max-width: 13ch; }
}
@media (max-width: 460px) {
  .console-top-actions .status { display: none; }
  .theme-label { display: none; }
}
@media (prefers-reduced-motion: reduce) {
  [data-theme="dark"] *, [data-theme="dark"] *::before, [data-theme="dark"] *::after {
    animation: none !important;
    transition: none !important;
  }
}
```

### console.js 全文

```javascript
/* Console：M1 主题持久化与工作区身份。 */
window.NavConsole = (() => {
  "use strict";

  const root = document.documentElement;
  const themeKey = "navstore-theme";
  const node = (id) => document.getElementById(id);
  const dark = () => root.dataset.theme === "dark";

  try {
    root.dataset.theme = localStorage.getItem(themeKey) === "light" ? "light" : "dark";
  } catch {
    root.dataset.theme = "dark";
  }

  function syncDatabase() {
    const name = node("rail-database").textContent;
    const badge = node("topline-database");
    badge.textContent = name;
    badge.title = name;
    document.querySelector(".rail-footer").title = "本机 SQLite · " + name;
  }

  function init(redraw) {
    const button = node("theme-toggle");
    const sync = () => {
      button.setAttribute("aria-pressed", String(dark()));
      button.querySelector(".theme-label").textContent = dark() ? "深色" : "浅色";
    };
    syncDatabase();
    sync();
    button.addEventListener("click", () => {
      root.dataset.theme = dark() ? "light" : "dark";
      try { localStorage.setItem(themeKey, root.dataset.theme); } catch {}
      sync();
      redraw();
    });
  }

  return {dark, init, syncDatabase};
})();
```

### index.html 变更

```diff
--- M0/web/index.html
+++ M1/web/index.html
@@ -1,13 +1,13 @@
 <!doctype html>
-<html lang="zh-CN">
+<html lang="zh-CN" data-theme="dark">
 <head>
   <meta charset="utf-8">
   <meta name="viewport" content="width=device-width, initial-scale=1">
-  <title>NavStore · 地图数据工作台</title>
+  <title>NavStore Console · 空间数据工作台</title>
   <link rel="stylesheet" href="/style.css">
   <link rel="stylesheet" href="/offline.css">
   <link rel="stylesheet" href="/updates.css">
+  <!-- Console：保留本地静态白名单。末尾 CSS 与入口脚本包含独立 Console 源码。 -->
   <link rel="stylesheet" href="/maintenance.css">
-  <!-- 2.5D：静态资源白名单通过 app.js 加载其开头的共享地图模块。 -->
   <script src="/app.js" defer></script>
   <script src="/offline.js" defer></script>
@@ -20,19 +20,19 @@
       <a class="brand" href="/" aria-label="NavStore 首页">
         <span class="brand-icon" data-icon="mapPin" aria-hidden="true"></span>
-        <span><strong>NavStore</strong><small>地图数据工作台</small></span>
+        <span class="brand-label"><strong>NavStore Console</strong><small>空间数据工作台</small></span>
       </a>
       <nav id="navigation" aria-label="工作台页面">
         <div class="nav-group" role="group" aria-labelledby="nav-data-label">
           <p id="nav-data-label">数据与查询</p>
-          <button class="nav active" data-view="data" aria-current="page"><span data-icon="table" aria-hidden="true"></span>数据浏览</button>
-          <button class="nav" data-view="sql"><span data-icon="terminal" aria-hidden="true"></span>SQL 工作台</button>
-          <button class="nav" data-view="geo"><span data-icon="mapPin" aria-hidden="true"></span>空间检索</button>
+          <button class="nav active" data-view="data" aria-current="page" title="数据浏览" aria-label="数据浏览"><span data-icon="table" aria-hidden="true"></span><span class="nav-label">数据浏览</span></button>
+          <button class="nav" data-view="sql" title="SQL 工作台" aria-label="SQL 工作台"><span data-icon="terminal" aria-hidden="true"></span><span class="nav-label">SQL 工作台</span></button>
+          <button class="nav" data-view="geo" title="空间检索" aria-label="空间检索"><span data-icon="mapPin" aria-hidden="true"></span><span class="nav-label">空间检索</span></button>
         </div>
         <div class="nav-group" role="group" aria-labelledby="nav-storage-label">
           <p id="nav-storage-label">存储与运维</p>
-          <button class="nav" id="offline-nav" data-view="offline" hidden><span data-icon="download" aria-hidden="true"></span>离线地图包</button>
-          <button class="nav" id="updates-nav" data-view="updates" hidden><span data-icon="refresh" aria-hidden="true"></span>更新与同步</button>
-          <button class="nav" data-view="perf"><span data-icon="activity" aria-hidden="true"></span>性能监控</button>
-          <button class="nav" data-view="maintenance"><span data-icon="settings" aria-hidden="true"></span>数据库维护</button>
+          <button class="nav" id="offline-nav" data-view="offline" title="离线地图包" aria-label="离线地图包" hidden><span data-icon="download" aria-hidden="true"></span><span class="nav-label">离线地图包</span></button>
+          <button class="nav" id="updates-nav" data-view="updates" title="更新与同步" aria-label="更新与同步" hidden><span data-icon="refresh" aria-hidden="true"></span><span class="nav-label">更新与同步</span></button>
+          <button class="nav" data-view="perf" title="性能监控" aria-label="性能监控"><span data-icon="activity" aria-hidden="true"></span><span class="nav-label">性能监控</span></button>
+          <button class="nav" data-view="maintenance" title="数据库维护" aria-label="数据库维护"><span data-icon="settings" aria-hidden="true"></span><span class="nav-label">数据库维护</span></button>
         </div>
       </nav>
@@ -43,5 +43,9 @@
       <div class="topline">
         <span class="breadcrumb"><span data-icon="database" aria-hidden="true"></span>本地工作区 <span data-icon="chevronRight" aria-hidden="true"></span> <strong id="current-view">数据浏览</strong></span>
-        <span class="status"><span class="indicator"></span><span id="connection">正在连接</span></span>
+        <div class="actions console-top-actions">
+          <span class="mono muted" id="topline-database"></span>
+          <span class="status"><span class="indicator"></span><span id="connection">正在连接</span></span>
+          <button type="button" class="button secondary theme-toggle" id="theme-toggle" aria-label="深色主题" aria-pressed="true"><span class="theme-label" aria-hidden="true">深色</span></button>
+        </div>
       </div>
       <div class="workspace">
```

### app.js 变更

```diff
--- M0/web/app.js
+++ M1/web/app.js
@@ -284,4 +284,5 @@
   const records = Object.keys(data.tables).reduce((total, name) => total + counts[name], 0);
   $("rail-database").textContent = data.database;
+  NavConsole.syncDatabase();
   $("connection").textContent = `SQLite ${data.sqlite}`;
   $("offline-nav").hidden = !data.offline;
@@ -1264,4 +1265,9 @@
 
 async function start() {
+  /* Console：主题切换重画正在显示的 Canvas，复用现有数据。 */
+  NavConsole.init(() => {
+    if (state.view === "geo") drawGeo(geoPreview.box, geoPreview.rows);
+    if (state.view === "perf") drawTrend();
+  });
   for (const node of document.querySelectorAll("[data-icon]")) node.append(icon(node.dataset.icon));
   $("batch-open").prepend(icon("upload"));
```

### 自查结果

- 每阶段快照保留全部原有 HTML id 和七个视图。独立与运行副本的源码一致，JS 语法检查通过。
- 阶段浏览器验收覆盖七视图切换、主题回退和本阶段入口。外部网络请求被阻断，无控制台异常。
- 首次打开为深色，顶栏 44px，显示当前 SQLite 文件名。侧栏收起为 64px，获得键盘焦点时展开至 208px。切换浅色后重新加载保留选择。

## M2 城市查询驾驶舱

改动文件为 `web/console.css`、`web/console.js`、`web/index.html`、`web/app.js`、`web/map25d.js`、`web/maintenance.css`。

### console.css 全文

```css
/* Console：M1 暗色设计令牌。浅色由原始样式提供。 */
:root[data-theme="dark"] {
  color-scheme: dark;
  --bg-scene: #070B0E;
  --bg-workspace: #0D1116;
  --bg-panel: rgba(18, 24, 31, .82);
  --bg-panel-solid: #12181F;
  --hairline: rgba(255, 255, 255, .07);
  --hairline-strong: rgba(255, 255, 255, .12);
  --text-primary: rgba(235, 240, 245, .94);
  --text-secondary: rgba(213, 224, 233, .60);
  --text-tertiary: rgba(213, 224, 233, .36);
  --primary: #4F46E5;
  --primary-bright: #818CF8;
  --primary-subtle: rgba(79, 70, 229, .16);
  --success: #34D399;
  --warning: #FBBF24;
  --error: #F87171;
  --radius-panel: 10px;
  --radius-control: 6px;
  --blur-hud: blur(14px) saturate(130%);
  --shadow-hud: 0 12px 32px rgba(0, 0, 0, .32);

  --bg-page: var(--bg-workspace);
  --surface: var(--bg-panel-solid);
  --surface-muted: #10161D;
  --surface-toolbar: #171F28;
  --border: var(--hairline-strong);
  --border-light: var(--hairline);
  --hover-bg: rgba(255, 255, 255, .04);
  --badge-bg: #212B37;
  --badge-text: #BAC8D5;
  --sidebar-bg: #0A0F13;
  --sidebar-item-active: #1C2530;
  --sidebar-line: var(--hairline-strong);
  --sidebar-text: var(--text-secondary);
  --sidebar-text-active: var(--text-primary);
  --sidebar-marker: var(--primary-bright);
  --success-bg: #122B29;
  --warning-bg: #332917;
  --error-bg: #352226;
  --info: #8EB7FF;
  --shadow-focus: 0 0 0 3px rgba(79, 70, 229, .25);
  --backdrop: rgba(4, 7, 10, .72);
  --shadow-popover: var(--shadow-hud);
  --radius-card: var(--radius-panel);
  --size-control: 32px;
  --size-topline: 44px;
  --layout-sidebar: 64px;
  --rail-expanded: 208px;
  --console-top: rgba(13, 17, 22, .94);
  --console-input: #10161D;
  --console-hud-highlight: inset 0 1px 0 var(--hairline-strong);
  --map-ground: var(--bg-scene);
  --map-field: #0D1417;
  --map-grid: rgba(255, 255, 255, .05);
  --map-edge: #4D606D;
  --map-road: #485764;
  --map-building: #293541;
  --map-water: #173542;
  --map-water-label: #83B5C3;
  --map-polygon: #24313C;
  --map-hit: var(--primary-bright);
  --map-overlay: var(--bg-panel);
  --chart-grid: rgba(255, 255, 255, .05);
}

.topline .console-top-actions { min-width: 0; flex-wrap: nowrap; gap: var(--space-3); }
#topline-database { overflow: hidden; text-overflow: ellipsis; white-space: nowrap; }
.theme-toggle { gap: var(--space-1); white-space: nowrap; }
.theme-toggle::before { content: "◐"; font-size: var(--text-section); line-height: 1; }

[data-theme="dark"] .topline {
  min-height: var(--size-topline);
  background: var(--console-top);
  border-color: var(--hairline);
}
[data-theme="dark"] a:not(.button, .brand) { color: var(--primary-bright); }
[data-theme="dark"] .panel { background: var(--bg-panel-solid); border-color: var(--hairline); box-shadow: none; }
[data-theme="dark"] :is(input, select, textarea):not(.sql-editor) { background: var(--console-input); }
[data-theme="dark"] :is(.button, input:not([type="checkbox"]), select, textarea) { border-radius: var(--radius-control); }
[data-theme="dark"] :is(input:not([type="checkbox"]), select) { min-height: var(--size-control); }
[data-theme="dark"] .button { transition: none; }
[data-theme="dark"] .button.primary { color: var(--primary-text-on); }
[data-theme="dark"] .danger { color: var(--error); }
[data-theme="dark"] :is(dialog, .toast) { background: var(--bg-panel-solid); border-color: var(--hairline-strong); }
[data-theme="dark"] .http-status.ok { color: var(--success); }
[data-theme="dark"] .text-button:not(:disabled):hover { color: var(--primary-bright); }

/* Console：M1 展开侧栏覆盖工作区边缘，图标与主视图的位置保持固定。 */
@media (min-width: 761px) {
  [data-theme="dark"] .rail {
    z-index: 40;
    width: var(--layout-sidebar);
    overflow-x: hidden;
    overflow-y: auto;
    scrollbar-width: none;
    border-right: var(--border-size) solid var(--hairline);
  }
  [data-theme="dark"] .rail:is(:hover, :focus-within) { width: var(--rail-expanded); box-shadow: var(--shadow-hud); }
  [data-theme="dark"] .rail :is(.brand, .nav-group, .rail-footer) {
    width: calc(var(--rail-expanded) - 2 * var(--space-3) - var(--border-size));
  }
  [data-theme="dark"] .rail nav { width: calc(var(--layout-sidebar) - 2 * var(--space-3) - var(--border-size)); }
  [data-theme="dark"] .rail:is(:hover, :focus-within) nav { width: auto; }
  [data-theme="dark"] .rail:not(:hover, :focus-within) .nav { width: calc(var(--layout-sidebar) - 2 * var(--space-3) - var(--border-size)); }
  [data-theme="dark"] .rail .brand { padding-inline: var(--space-1); }
  [data-theme="dark"] .rail .brand-label, [data-theme="dark"] .rail .nav-label,
  [data-theme="dark"] .rail .nav-group > p { opacity: 0; white-space: nowrap; transition: opacity 160ms ease; }
  [data-theme="dark"] .rail:is(:hover, :focus-within) :is(.brand-label, .nav-label, .nav-group > p) { opacity: 1; }
  [data-theme="dark"] .rail .rail-footer > span:last-child { position: absolute; width: 1px; height: 1px; overflow: hidden; clip-path: inset(50%); }
}

@media (max-width: 760px) {
  [data-theme="dark"] .rail { border-bottom: var(--border-size) solid var(--hairline); }
  [data-theme="dark"] .rail nav { grid-template-columns: repeat(7, minmax(0, 1fr)); gap: var(--space-1); }
  [data-theme="dark"] .rail .nav { justify-content: center; padding-inline: 0; }
  [data-theme="dark"] .rail .nav-label { position: absolute; width: 1px; height: 1px; overflow: hidden; clip-path: inset(50%); }
  .topline .console-top-actions { gap: var(--space-1); }
  #topline-database { max-width: 13ch; }
}
@media (max-width: 460px) {
  .console-top-actions .status { display: none; }
  .theme-label { display: none; }
}
@media (prefers-reduced-motion: reduce) {
  [data-theme="dark"] *, [data-theme="dark"] *::before, [data-theme="dark"] *::after {
    animation: none !important;
    transition: none !important;
  }
}

/* Console：M2 场景、透明操作区与有边界的底部命中面板。 */
.console-dock-toggle, .console-map-status { display: none; }
[data-theme="dark"] .cockpit {
  --cockpit-gap: 16px;
  --cockpit-side: 288px;
  --cockpit-dock: 200px;
  --cockpit-dock-folded: 40px;
  --cockpit-current-dock: var(--cockpit-dock);
  position: relative;
  isolation: isolate;
  min-width: 0;
  background: var(--bg-scene);
  border-radius: var(--radius-panel);
}
[data-theme="dark"] .cockpit:has(.console-dock[data-collapsed="true"]) {
  --cockpit-current-dock: var(--cockpit-dock-folded);
}
[data-theme="dark"] .cockpit .console-hud {
  z-index: 10;
  background: var(--bg-panel);
  border: var(--border-size) solid var(--hairline-strong);
  border-radius: var(--radius-panel);
  box-shadow: var(--console-hud-highlight), var(--shadow-hud);
  backdrop-filter: var(--blur-hud);
  pointer-events: auto;
}
[data-theme="dark"] .cockpit .console-dock-toggle { display: inline-flex; }
[data-theme="dark"] .cockpit .console-dock {
  display: flex;
  flex-direction: column;
  height: var(--cockpit-current-dock);
  min-width: 0;
}
[data-theme="dark"] .console-dock .panel-header {
  min-height: var(--cockpit-dock-folded);
  flex: 0 0 auto;
  padding: var(--space-1) var(--space-3);
}
[data-theme="dark"] .console-dock .panel-header .button { min-height: 28px; height: 28px; }
[data-theme="dark"] .console-dock :is(#geo-result, .console-dock-body) {
  flex: 1 1 auto;
  min-height: 0;
  max-height: none;
  overflow: auto;
  background: var(--bg-panel-solid);
}
[data-theme="dark"] .console-dock[data-collapsed="true"] :is(#geo-result, .console-dock-body, #geo-dock-legend) { display: none; }
[data-theme="dark"] .cockpit #geo-result > .table-empty { display: none; }
[data-theme="dark"] .cockpit :is(#geo-result thead, #geo-result table) { background: var(--bg-panel-solid); }
[data-theme="dark"] .cockpit #geo-result tbody tr[aria-current="true"] { background: var(--primary-subtle); }
[data-theme="dark"] .cockpit #geo-result tbody tr:focus-visible { outline: 1px solid var(--primary-bright); outline-offset: -1px; }
#geo-result tbody tr[data-geo-hit] { cursor: pointer; }
[data-theme="light"] #geo-result tbody tr[aria-current="true"] { background: var(--primary-subtle); }

[data-theme="dark"] .cockpit :is(.map-panel, .offline-map-panel, .map-panel.map-dark, .offline-map-panel.map-dark) {
  background: var(--bg-scene);
  border: 0;
}
[data-theme="dark"] .cockpit .map-panel > .panel-header { display: none; }
[data-theme="dark"] .cockpit :is(.map-frame, .offline-map-wrap) { background: var(--bg-scene); }
[data-theme="dark"] .cockpit .map-tools { z-index: 20; }
[data-theme="dark"] .cockpit .map-tools .button { background: var(--bg-panel-solid); border-color: var(--hairline-strong); }
[data-theme="dark"] .cockpit .map-tools .button[aria-pressed="true"] { border-color: var(--primary-bright); color: var(--primary-bright); }
[data-theme="dark"] .cockpit .map-tools .button:hover { background: var(--surface-toolbar); }
[data-theme="dark"] .cockpit .map-empty,
[data-theme="dark"] .cockpit #geo-map.map-movable ~ .map-empty {
  top: 50%;
  bottom: auto;
  transform: translate(-50%, -50%);
  background: var(--bg-panel);
  color: var(--text-secondary);
  border-color: var(--hairline);
  pointer-events: none;
}
[data-theme="dark"] .cockpit #geo-dock-legend { margin-right: auto; min-width: 0; }
[data-theme="dark"] .cockpit #geo-dock-legend .map-legend {
  padding: 0;
  border: 0;
  gap: var(--space-3);
  background: transparent;
}
[data-theme="dark"] .console-map-status {
  display: grid;
  min-width: 0;
  gap: var(--space-1);
  padding: var(--space-2) var(--space-3);
  font-size: var(--text-meta);
}
[data-theme="dark"] .console-map-status > div {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: var(--space-2);
}
[data-theme="dark"] #geo-viewport { color: var(--text-primary); overflow-wrap: anywhere; }
[data-theme="dark"] #geo-city { font-size: var(--text-meta); }

@media (min-width: 1000px) {
  [data-theme="dark"] .cockpit {
    display: block;
    overflow: hidden;
    min-height: 552px;
    height: calc(100dvh - var(--size-topline) - 104px);
  }
  [data-theme="dark"] .cockpit :is(.map-panel, .offline-map-panel) { position: absolute; inset: 0; z-index: 0; }
  [data-theme="dark"] .cockpit :is(.map-frame, .offline-map-wrap) { position: absolute; inset: 0; }
  [data-theme="dark"] .cockpit :is(#geo-map, #offline-map) { width: 100%; height: 100%; aspect-ratio: auto; }
  [data-theme="dark"] .cockpit .map-tools { top: var(--cockpit-gap); right: calc(var(--cockpit-side) + 2 * var(--cockpit-gap)); }
  [data-theme="dark"] .cockpit .console-map-status { position: absolute; top: var(--cockpit-gap); left: var(--cockpit-gap); pointer-events: none; }
  [data-theme="dark"] .cockpit .geo-inspector {
    position: absolute;
    top: var(--cockpit-gap);
    right: var(--cockpit-gap);
    width: var(--cockpit-side);
    max-height: calc(100% - var(--cockpit-current-dock) - 3 * var(--cockpit-gap));
    overflow: auto;
  }
  [data-theme="dark"] .cockpit .console-dock { position: absolute; inset: auto var(--cockpit-gap) var(--cockpit-gap); }
  [data-theme="dark"] .cockpit #geo-map.map-movable ~ .map-empty {
    left: calc((100% - var(--cockpit-side)) / 2);
    top: calc((100% - var(--cockpit-current-dock)) / 2);
  }
  [data-theme="dark"] .cockpit .map-poi-detail {
    right: calc(var(--cockpit-side) + 2 * var(--cockpit-gap));
    bottom: calc(var(--cockpit-current-dock) + 2 * var(--cockpit-gap));
  }
}
@media (max-width: 999px) {
  [data-theme="dark"] .cockpit { display: grid; grid-template-columns: minmax(0, 1fr); gap: var(--space-2); }
  [data-theme="dark"] .cockpit :is(.console-hud, .offline-hud) { margin-inline: var(--space-2); }
  [data-theme="dark"] .cockpit .console-dock { margin-bottom: var(--space-2); }
}
@media (max-width: 600px) {
  [data-theme="dark"] .cockpit #geo-dock-legend { display: none; }
}
```

### console.js 全文

```javascript
/* Console：M1 主题持久化与工作区身份。 */
window.NavConsole = (() => {
  "use strict";

  const root = document.documentElement;
  const themeKey = "navstore-theme";
  const node = (id) => document.getElementById(id);
  const dark = () => root.dataset.theme === "dark";
  let repaint = () => {};

  try {
    root.dataset.theme = localStorage.getItem(themeKey) === "light" ? "light" : "dark";
  } catch {
    root.dataset.theme = "dark";
  }

  function syncDatabase() {
    const name = node("rail-database").textContent;
    const badge = node("topline-database");
    badge.textContent = name;
    badge.title = name;
    document.querySelector(".rail-footer").title = "本机 SQLite · " + name;
  }

  function init(redraw) {
    repaint = redraw;
    const button = node("theme-toggle");
    const sync = () => {
      button.setAttribute("aria-pressed", String(dark()));
      button.querySelector(".theme-label").textContent = dark() ? "深色" : "浅色";
    };
    syncDatabase();
    sync();
    arrangeGeo();
    bindDock("geo");
    button.addEventListener("click", () => {
      root.dataset.theme = dark() ? "light" : "dark";
      try { localStorage.setItem(themeKey, root.dataset.theme); } catch {}
      sync();
      arrangeGeo();
      redraw();
    });
  }

  /* Console：M2 HUD 的内容在两种布局间复用，保留原有图例和归属。 */
  function arrangeGeo() {
    const mapPanel = document.querySelector(".map-panel");
    const legend = document.querySelector(".map-legend");
    const attribution = node("geo-city");
    if (dark()) {
      node("geo-dock-legend").append(legend);
      node("geo-status").append(attribution);
    } else {
      mapPanel.append(legend);
      const actions = mapPanel.querySelector(".panel-header .actions");
      actions.prepend(attribution);
    }
  }

  function toggleDock(name, expanded) {
    const button = node(name + "-dock-toggle");
    if (button.getAttribute("aria-expanded") === String(expanded)) return;
    button.setAttribute("aria-expanded", String(expanded));
    button.setAttribute("aria-label", expanded ? "折叠底部面板" : "展开底部面板");
    button.closest(".console-dock").dataset.collapsed = String(!expanded);
    button.textContent = expanded ? "折叠" : "展开";
    if (dark()) repaint();
  }

  function bindDock(name) {
    const button = node(name + "-dock-toggle");
    button.addEventListener("click", () => toggleDock(name, button.getAttribute("aria-expanded") === "false"));
  }

  function geoStatus(bounds, text) {
    const format = (value) => value.toFixed(5);
    node("geo-viewport").textContent = bounds.slice(0, 2).map(format).join(", ") + " → " +
      bounds.slice(2).map(format).join(", ");
    node("geo-status-hits").textContent = text || "等待空间查询";
  }

  function sceneInsets(canvas) {
    if (!dark()) return {};
    const scene = canvas.closest(".cockpit");
    if (!scene) return {};
    const dock = scene.querySelector(".console-dock");
    if (getComputedStyle(dock).position !== "absolute") return {};
    const hud = scene.querySelector(".geo-inspector, .offline-hud");
    return {right: hud.offsetWidth + 24, bottom: dock.offsetHeight + 24, top: 20};
  }

  return {dark, init, syncDatabase, geoStatus, sceneInsets, toggleDock};
})();
```

### index.html 变更

```diff
--- M1/web/index.html
+++ M2/web/index.html
@@ -146,5 +146,6 @@
         <section class="screen" id="view-geo" aria-labelledby="geo-title" hidden>
           <header class="page-heading"><h1 id="geo-title">空间检索</h1><p>使用 <code>R*Tree</code> 过滤候选，并用原始点坐标或折线判断真实相交。</p></header>
-          <div class="geo-grid workbench">
+          <!-- Console：M2 共享画布、查询 HUD 与命中 Dock。 -->
+          <div class="geo-grid workbench cockpit">
             <section class="panel map-panel">
               <div class="panel-header"><h2><span data-icon="mapPin" aria-hidden="true"></span>地图预览</h2><div class="actions"><span class="muted" id="geo-city" hidden></span><span class="pill mono">WGS 84</span></div></div>
@@ -162,5 +163,10 @@
               <div class="map-legend" aria-label="地图图例"><span class="legend-road">本地路网</span><span class="legend-water" id="geo-water-legend" hidden>水系</span><span class="legend-hit">命中要素</span><span class="legend-range">查询边界</span></div>
             </section>
-            <section class="panel inspector geo-inspector">
+            <aside id="geo-status" class="console-hud console-map-status" aria-label="地图视野与查询状态">
+              <div><strong>查询视野</strong><span class="pill mono">WGS 84</span></div>
+              <p id="geo-viewport" class="mono"></p>
+              <p id="geo-status-hits" class="muted"></p>
+            </aside>
+            <section class="panel inspector geo-inspector console-hud">
               <div class="panel-header"><h2>查询范围</h2><span class="pane-icon" data-icon="settings" aria-hidden="true"></span></div>
               <form id="geo-form" class="panel-pad">
@@ -176,6 +182,10 @@
               </form>
             </section>
-            <section class="panel result-panel geo-results">
-              <div class="panel-header"><h2>命中记录</h2><span class="muted" id="geo-info" aria-live="polite"></span></div>
+            <section class="panel result-panel geo-results console-dock console-hud">
+              <div class="panel-header"><h2>命中记录</h2><div id="geo-dock-legend"></div>
+                <div class="actions"><span class="muted" id="geo-info" aria-live="polite"></span>
+                  <button type="button" class="button secondary console-dock-toggle" id="geo-dock-toggle" aria-controls="geo-result" aria-expanded="true" aria-label="折叠底部面板">折叠</button>
+                </div>
+              </div>
               <div id="geo-result" class="table-scroll" tabindex="0" aria-label="空间检索结果"><p class="empty">查询后在此显示记录。</p></div>
             </section>
```

### app.js 变更

```diff
--- M1/web/app.js
+++ M2/web/app.js
@@ -724,8 +724,78 @@
 const defaultGeoBounds = ["west", "south", "east", "north"].map((id) => Number($(id).defaultValue));
 /* 2.5D：保留查询范围和视野，真实底图交由共享渲染器。 */
-const geoMap25D = NavMap25D.create($("geo-map"), {token, font: canvasFont, canvasText, readout: $("geo-map-poi")});
+const geoMap25D = NavMap25D.create($("geo-map"), {token, font: canvasFont, canvasText, readout: $("geo-map-poi"),
+  onPick: (index) => selectGeoHit(index, false)});
 let geoBase = {key: "", edges: []};
 let geoPreview = {box: null, rows: []};
 let geoViewport = null;
+let geoSelected = -1;
+let geoFlatHits = [];
+
+/* Console：M2 查询返回的下标贯通地图拾取与结果表，支持鼠标和键盘。 */
+function selectGeoHit(index, locate) {
+  const row = geoPreview.rows[index];
+  const cells = $("geo-result").querySelectorAll("tbody tr[data-geo-hit]");
+  if (!row || !cells[index]) return;
+  geoSelected = index;
+  for (const [i, cell] of cells.entries()) {
+    cell.tabIndex = i === index ? 0 : -1;
+    if (i === index) cell.setAttribute("aria-current", "true");
+    else cell.removeAttribute("aria-current");
+  }
+  if (locate) {
+    const point = row.geometry ? row.geometry[Math.floor(row.geometry.length / 2)] : [row.lon, row.lat];
+    const [w, s, e, n] = geoViewport ?? geoPreview.box ?? defaultGeoBounds;
+    const coverage = defaultGeoBounds;
+    const inCoverage = point[0] >= coverage[0] && point[0] <= coverage[2] && point[1] >= coverage[1] && point[1] <= coverage[3];
+    const limit = inCoverage ? coverage : [-180, -90, 180, 90];
+    const sizes = [e - w, n - s].map((span, i) => Math.min(limit[i + 2] - limit[i], Math.max(.0008, Math.min(.007, span))));
+    const start = point.map((value, i) => Math.max(limit[i], Math.min(limit[i + 2] - sizes[i], value - sizes[i] / 2)));
+    geoViewport = [...start, start[0] + sizes[0], start[1] + sizes[1]];
+    loadGeoBase(geoViewport);
+  } else {
+    NavConsole.toggleDock("geo", true);
+    cells[index].scrollIntoView({block: "nearest", inline: "nearest"});
+  }
+  drawGeo(geoPreview.box, geoPreview.rows);
+}
+
+function bindGeoHits() {
+  const target = $("geo-result");
+  target.addEventListener("click", (event) => {
+    const row = event.target.closest("tr[data-geo-hit]");
+    if (row) selectGeoHit(Number(row.dataset.geoHit), true);
+  });
+  target.addEventListener("keydown", (event) => {
+    const row = event.target.closest("tr[data-geo-hit]");
+    if (!row) return;
+    const index = Number(row.dataset.geoHit);
+    if (event.key === "Enter" || event.key === " ") {
+      event.preventDefault();
+      selectGeoHit(index, true);
+    } else if (event.key === "ArrowUp" || event.key === "ArrowDown") {
+      event.preventDefault();
+      (event.key === "ArrowUp" ? row.previousElementSibling : row.nextElementSibling)?.focus();
+    }
+  });
+  const canvas = $("geo-map");
+  let down = null;
+  canvas.addEventListener("pointerdown", (event) => {
+    if (event.button === 0) down = [event.pointerId, event.clientX, event.clientY];
+  });
+  canvas.addEventListener("pointercancel", () => { down = null; });
+  canvas.addEventListener("pointerup", (event) => {
+    const start = down;
+    down = null;
+    if (geoMap25D.active() || start?.[0] !== event.pointerId ||
+        Math.hypot(event.clientX - start[1], event.clientY - start[2]) > 4) return;
+    const rect = canvas.getBoundingClientRect();
+    let nearest, distance = 10;
+    for (const {x, y, index} of geoFlatHits) {
+      const gap = Math.hypot(event.clientX - rect.left - x, event.clientY - rect.top - y);
+      if (gap <= distance) [nearest, distance] = [index, gap];
+    }
+    if (nearest !== undefined) selectGeoHit(nearest, false);
+  });
+}
 
 // 六.C · 通过现有只读空间查询绘制本地路网底图。
@@ -906,7 +976,10 @@
   empty.textContent = box ? "范围内没有匹配要素" : "输入经纬度并查询范围";
   const bounds = geoViewport ?? box ?? defaultGeoBounds;
+  const insets = NavConsole.sceneInsets(canvas);
+  const selected = rows[geoSelected];
+  NavConsole.geoStatus(bounds, $("geo-info").textContent);
   if (geoMap25D.active()) {
     const displayBounds = bounds[0] < bounds[2] && bounds[1] < bounds[3] ? bounds : defaultGeoBounds;
-    if (geoMap25D.render(displayBounds, {features: geoBase.features, rows, box})) return;
+    if (geoMap25D.render(displayBounds, {features: geoBase.features, rows, box, selected, insets})) return;
   }
   const ratio = Math.min(2, window.devicePixelRatio || 1);
@@ -919,9 +992,10 @@
   ctx.clearRect(0, 0, width, height);
   const [west, south, east, north] = bounds;
-  const top = 26, right = 24;
+  const top = 26 + (insets.top || 0), right = 24 + (insets.right || 0);
+  const bottom = 26 + (insets.bottom || 0);
   ctx.font = coordinateFont;
   const latitudeWidth = Math.max(...[south, north].map((lat) => ctx.measureText(`${Number(lat.toFixed(5))}°`).width));
   const left = Math.ceil(latitudeWidth) + 20;
-  const w = width - left - right, h = height - 2 * top;
+  const w = width - left - right, h = height - top - bottom;
   if (w <= 0 || h <= 0) return;
   ctx.fillStyle = token("map-field");
@@ -965,9 +1039,10 @@
   }
   const namedPoints = [];
-  for (const row of rows) {
+  geoFlatHits = [];
+  for (const [index, row] of rows.entries()) {
     if (row.geometry) {
       ctx.beginPath();
-      ctx.strokeStyle = token("map-hit");
-      ctx.lineWidth = Number(token("map-road-width"));
+      ctx.strokeStyle = token(selected === row && !NavConsole.dark() ? "primary" : "map-hit");
+      ctx.lineWidth = Number(token("map-road-width")) + (selected === row ? 2 : 0);
       for (const [lon, lat] of row.geometry) ctx.lineTo(x(lon), y(lat));
       ctx.stroke();
@@ -976,7 +1051,15 @@
       ctx.beginPath();
       const px = x(row.lon), py = y(row.lat);
+      if (px >= left && px <= left + w && py >= top && py <= top + h) geoFlatHits.push({x: px, y: py, index});
+      if (NavConsole.dark()) {
+        ctx.fillStyle = token("map25d-halo-middle");
+        ctx.arc(px, py, selected === row ? 11 : 8, 0, Math.PI * 2);
+        ctx.fill();
+        ctx.beginPath();
+        ctx.fillStyle = token("map-hit");
+      }
       ctx.arc(px, py, Number(token("map-point-radius")), 0, Math.PI * 2);
       ctx.fill();
-      ctx.strokeStyle = token("surface");
+      ctx.strokeStyle = token(selected === row ? "primary" : "surface");
       ctx.lineWidth = Number(token("map-point-outline"));
       ctx.stroke();
@@ -987,8 +1070,8 @@
     (label, x, y) => canvasText(ctx, label, x, y));
   ctx.restore();
-  canvasText(ctx, `${Number(west.toFixed(5))}°`, left, height - 9, "left", coordinateFont);
-  canvasText(ctx, `${Number(east.toFixed(5))}°`, width - right, height - 9, "right", coordinateFont);
+  canvasText(ctx, `${Number(west.toFixed(5))}°`, left, top + h + 17, "left", coordinateFont);
+  canvasText(ctx, `${Number(east.toFixed(5))}°`, width - right, top + h + 17, "right", coordinateFont);
   canvasText(ctx, `${Number(north.toFixed(5))}°`, left - 8, top + 3, "right", coordinateFont);
-  canvasText(ctx, `${Number(south.toFixed(5))}°`, left - 8, height - top + 3, "right", coordinateFont);
+  canvasText(ctx, `${Number(south.toFixed(5))}°`, left - 8, top + h + 3, "right", coordinateFont);
 }
 
@@ -1018,8 +1101,14 @@
     const rows = result.rows.map((row) => result.columns.map((name) => row[name]));
     showTable($("geo-result"), result.columns, rows);
+    geoSelected = -1;
+    for (const [index, row] of $("geo-result").querySelectorAll("tbody tr").entries()) {
+      row.dataset.geoHit = index;
+      row.tabIndex = index ? -1 : 0;
+    }
     if (state.catalog.city?.real && box[0] < box[2] && box[1] < box[3]) geoViewport = box;
     loadGeoBase(geoViewport ?? box, table === "edges" ? result.rows : undefined);
     drawGeo(box, result.rows);
   } catch (error) {
+    geoSelected = -1;
     errorText("geo-error", error.message);
     $("geo-info").textContent = "查询失败";
@@ -1238,4 +1327,5 @@
   $("sql-plan").addEventListener("click", () => runSQL(true));
   $("geo-form").addEventListener("submit", (event) => { event.preventDefault(); spatialSearch(); });
+  bindGeoHits();
   geoMap25D.bind($("geo-map-dimension"), () => drawGeo(geoPreview.box, geoPreview.rows));
   if (state.catalog.city?.real) {
```

### map25d.js 变更

```diff
--- M1/web/map25d.js
+++ M2/web/map25d.js
@@ -36,5 +36,9 @@
   }
 
-  function fit(bounds, width, height, mode = "25d") {
+  function fit(bounds, width, height, mode = "25d", insets = {}) {
+    /* Console：保留全尺寸场景，在 HUD 留出的区域内适配视野。 */
+    const areaWidth = width - (insets.right || 0);
+    const areaHeight = height - (insets.top || 0) - (insets.bottom || 0);
+    const cx = areaWidth / 2, cy = (insets.top || 0) + areaHeight / 2;
     const [nw, , se] = corners(bounds).map(([lon, lat]) => mercator(lon, lat));
     const mid = [(nw[0] + se[0]) / 2, (nw[1] + se[1]) / 2];
@@ -52,14 +56,14 @@
       return [x, y * tilt];
     }));
-    const scale = Math.min(Math.max(width - 96, width / 4) / Math.max(1, right - left),
-      Math.max(height - 80, height / 4) / Math.max(1, bottom - top));
+    const scale = Math.min(Math.max(areaWidth - 96, areaWidth / 4, 1) / Math.max(1, right - left),
+      Math.max(areaHeight - 80, areaHeight / 4, 1) / Math.max(1, bottom - top));
     const view = {centerLon, centerLat, scale, bearing, pitch, mode};
     const project = (lon, lat, heightMeters = 0) => {
       const [x, y] = rotate(...mercator(lon, lat));
-      return [width / 2 + x * scale, height / 2 + (y * tilt - heightMeters * lift) * scale];
+      return [cx + x * scale, cy + (y * tilt - heightMeters * lift) * scale];
     };
     const ground = (px, py) => {
-      const rx = (px - width / 2) / (scale * circumference);
-      const ry = (py - height / 2) / (tilt * scale * circumference);
+      const rx = (px - cx) / (scale * circumference);
+      const ry = (py - cy) / (tilt * scale * circumference);
       return [mid[0] + rx * cos + ry * sin, mid[1] - rx * sin + ry * cos];
     };
@@ -275,5 +279,5 @@
 
   /* 2.5D：每个画布独立持有视图、静态缓存与屏幕拾取结果。 */
-  function create(canvas, {token, font, canvasText, readout}) {
+  function create(canvas, {token, font, canvasText, readout, onPick}) {
     const panel = canvas.closest(".panel");
     const layer = document.createElement("canvas");
@@ -322,9 +326,10 @@
         readout.hidden = !closest;
         if (closest) readout.textContent = closest.name;
+        if (closest?.index !== undefined) onPick?.(closest.index);
       });
     }
 
     let style;
-    function render(bounds, {features = empty, rows = empty, box} = {}) {
+    function render(bounds, {features = empty, rows = empty, box, selected, insets = {}} = {}) {
       const {width, height} = canvas.getBoundingClientRect();
       if (!width || !height || !validBox(bounds)) return null;
@@ -343,8 +348,8 @@
       if (canvas.width !== pixelWidth) canvas.width = pixelWidth;
       if (canvas.height !== pixelHeight) canvas.height = pixelHeight;
-      const key = [mode, width, height, ratio, ...bounds].join(",");
+      const key = [mode, width, height, ratio, ...bounds, insets.right, insets.bottom, insets.top].join(",");
       if (cache?.key !== key || cache.features !== features) {
         if (cache?.key !== key) readout.hidden = true;
-        projection = fit(bounds, width, height, mode);
+        projection = fit(bounds, width, height, mode, insets);
         const items = index(features).filter((item) => intersects(item.bounds, projection.visible));
         layer.width = pixelWidth;
@@ -355,5 +360,5 @@
         cache = {key, features, items};
       } else if (!projection) {
-        projection = fit(bounds, width, height, mode);
+        projection = fit(bounds, width, height, mode, insets);
       }
       const {project, visible} = projection;
@@ -374,5 +379,5 @@
       }
       const lines = new Path2D();
-      for (const row of rows) {
+      for (const [index, row] of rows.entries()) {
         if (row.geometry) {
           trace(lines, row.geometry.map(([lon, lat]) => project(lon, lat)));
@@ -385,4 +390,6 @@
         dot(ctx, px, py, 8, style.haloMiddle);
         dot(ctx, px, py, 3, style.haloCore, style.ground, style.pointOutline);
+        if (selected === row) dot(ctx, px, py, 7, style.haloMiddle, style.hit, 1.5);
+        picks.push({name: name || "#" + row.id, px, py, index});
         if (name) namedHits.push({name, px, py});
       }
@@ -390,5 +397,11 @@
       ctx.lineWidth = style.hitWidth;
       ctx.stroke(lines);
-      picks.push(...namedHits);
+      if (selected?.geometry) {
+        const path = new Path2D();
+        trace(path, selected.geometry.map(([lon, lat]) => project(lon, lat)));
+        ctx.lineWidth = style.hitWidth + 2;
+        ctx.strokeStyle = style.haloCore;
+        ctx.stroke(path);
+      }
       const paint = (label, x, y, align = "left", fill = style.label) =>
         canvasText(ctx, label, x, y, align, font, fill, style.ground);
```

### 自查结果

- 每阶段快照保留全部原有 HTML id 和七个视图。独立与运行副本的源码一致，JS 语法检查通过。
- 阶段浏览器验收覆盖七视图切换、主题回退和本阶段入口。外部网络请求被阻断，无控制台异常。
- 场景使用武汉 OSM 矢量数据。结果 Dock 可在 200px 与 40px 之间切换。点击结果行定位，点击地图 POI 同步高亮结果行。命中数和耗时复用原接口返回值。

## M3 离线任务控制舱

改动文件为 `web/console.css`、`web/console.js`、`web/index.html`、`web/app.js`、`web/offline.js`、`web/maintenance.css`。

### console.css 全文

```css
/* Console：M1 暗色设计令牌。浅色由原始样式提供。 */
:root[data-theme="dark"] {
  color-scheme: dark;
  --bg-scene: #070B0E;
  --bg-workspace: #0D1116;
  --bg-panel: rgba(18, 24, 31, .82);
  --bg-panel-solid: #12181F;
  --hairline: rgba(255, 255, 255, .07);
  --hairline-strong: rgba(255, 255, 255, .12);
  --text-primary: rgba(235, 240, 245, .94);
  --text-secondary: rgba(213, 224, 233, .60);
  --text-tertiary: rgba(213, 224, 233, .36);
  --primary: #4F46E5;
  --primary-bright: #818CF8;
  --primary-subtle: rgba(79, 70, 229, .16);
  --success: #34D399;
  --warning: #FBBF24;
  --error: #F87171;
  --radius-panel: 10px;
  --radius-control: 6px;
  --blur-hud: blur(14px) saturate(130%);
  --shadow-hud: 0 12px 32px rgba(0, 0, 0, .32);

  --bg-page: var(--bg-workspace);
  --surface: var(--bg-panel-solid);
  --surface-muted: #10161D;
  --surface-toolbar: #171F28;
  --border: var(--hairline-strong);
  --border-light: var(--hairline);
  --hover-bg: rgba(255, 255, 255, .04);
  --badge-bg: #212B37;
  --badge-text: #BAC8D5;
  --sidebar-bg: #0A0F13;
  --sidebar-item-active: #1C2530;
  --sidebar-line: var(--hairline-strong);
  --sidebar-text: var(--text-secondary);
  --sidebar-text-active: var(--text-primary);
  --sidebar-marker: var(--primary-bright);
  --success-bg: #122B29;
  --warning-bg: #332917;
  --error-bg: #352226;
  --info: #8EB7FF;
  --shadow-focus: 0 0 0 3px rgba(79, 70, 229, .25);
  --backdrop: rgba(4, 7, 10, .72);
  --shadow-popover: var(--shadow-hud);
  --radius-card: var(--radius-panel);
  --size-control: 32px;
  --size-topline: 44px;
  --layout-sidebar: 64px;
  --rail-expanded: 208px;
  --console-top: rgba(13, 17, 22, .94);
  --console-input: #10161D;
  --console-hud-highlight: inset 0 1px 0 var(--hairline-strong);
  --map-ground: var(--bg-scene);
  --map-field: #0D1417;
  --map-grid: rgba(255, 255, 255, .05);
  --map-edge: #4D606D;
  --map-road: #485764;
  --map-building: #293541;
  --map-water: #173542;
  --map-water-label: #83B5C3;
  --map-polygon: #24313C;
  --map-hit: var(--primary-bright);
  --map-overlay: var(--bg-panel);
  --chart-grid: rgba(255, 255, 255, .05);
}

.topline .console-top-actions { min-width: 0; flex-wrap: nowrap; gap: var(--space-3); }
#topline-database { overflow: hidden; text-overflow: ellipsis; white-space: nowrap; }
.theme-toggle { gap: var(--space-1); white-space: nowrap; }
.theme-toggle::before { content: "◐"; font-size: var(--text-section); line-height: 1; }

[data-theme="dark"] .topline {
  min-height: var(--size-topline);
  background: var(--console-top);
  border-color: var(--hairline);
}
[data-theme="dark"] a:not(.button, .brand) { color: var(--primary-bright); }
[data-theme="dark"] .panel { background: var(--bg-panel-solid); border-color: var(--hairline); box-shadow: none; }
[data-theme="dark"] :is(input, select, textarea):not(.sql-editor) { background: var(--console-input); }
[data-theme="dark"] :is(.button, input:not([type="checkbox"]), select, textarea) { border-radius: var(--radius-control); }
[data-theme="dark"] :is(input:not([type="checkbox"]), select) { min-height: var(--size-control); }
[data-theme="dark"] .button { transition: none; }
[data-theme="dark"] .button.primary { color: var(--primary-text-on); }
[data-theme="dark"] .danger { color: var(--error); }
[data-theme="dark"] :is(dialog, .toast) { background: var(--bg-panel-solid); border-color: var(--hairline-strong); }
[data-theme="dark"] .http-status.ok { color: var(--success); }
[data-theme="dark"] .text-button:not(:disabled):hover { color: var(--primary-bright); }

/* Console：M1 展开侧栏覆盖工作区边缘，图标与主视图的位置保持固定。 */
@media (min-width: 761px) {
  [data-theme="dark"] .rail {
    z-index: 40;
    width: var(--layout-sidebar);
    overflow-x: hidden;
    overflow-y: auto;
    scrollbar-width: none;
    border-right: var(--border-size) solid var(--hairline);
  }
  [data-theme="dark"] .rail:is(:hover, :focus-within) { width: var(--rail-expanded); box-shadow: var(--shadow-hud); }
  [data-theme="dark"] .rail :is(.brand, .nav-group, .rail-footer) {
    width: calc(var(--rail-expanded) - 2 * var(--space-3) - var(--border-size));
  }
  [data-theme="dark"] .rail nav { width: calc(var(--layout-sidebar) - 2 * var(--space-3) - var(--border-size)); }
  [data-theme="dark"] .rail:is(:hover, :focus-within) nav { width: auto; }
  [data-theme="dark"] .rail:not(:hover, :focus-within) .nav { width: calc(var(--layout-sidebar) - 2 * var(--space-3) - var(--border-size)); }
  [data-theme="dark"] .rail .brand { padding-inline: var(--space-1); }
  [data-theme="dark"] .rail .brand-label, [data-theme="dark"] .rail .nav-label,
  [data-theme="dark"] .rail .nav-group > p { opacity: 0; white-space: nowrap; transition: opacity 160ms ease; }
  [data-theme="dark"] .rail:is(:hover, :focus-within) :is(.brand-label, .nav-label, .nav-group > p) { opacity: 1; }
  [data-theme="dark"] .rail .rail-footer > span:last-child { position: absolute; width: 1px; height: 1px; overflow: hidden; clip-path: inset(50%); }
}

@media (max-width: 760px) {
  [data-theme="dark"] .rail { border-bottom: var(--border-size) solid var(--hairline); }
  [data-theme="dark"] .rail nav { grid-template-columns: repeat(7, minmax(0, 1fr)); gap: var(--space-1); }
  [data-theme="dark"] .rail .nav { justify-content: center; padding-inline: 0; }
  [data-theme="dark"] .rail .nav-label { position: absolute; width: 1px; height: 1px; overflow: hidden; clip-path: inset(50%); }
  .topline .console-top-actions { gap: var(--space-1); }
  #topline-database { max-width: 13ch; }
}
@media (max-width: 460px) {
  .console-top-actions .status { display: none; }
  .theme-label { display: none; }
}
@media (prefers-reduced-motion: reduce) {
  [data-theme="dark"] *, [data-theme="dark"] *::before, [data-theme="dark"] *::after {
    animation: none !important;
    transition: none !important;
  }
}

/* Console：M2 场景、透明操作区与有边界的底部命中面板。 */
.console-dock-toggle, .console-map-status { display: none; }
[data-theme="dark"] .cockpit {
  --cockpit-gap: 16px;
  --cockpit-side: 288px;
  --cockpit-dock: 200px;
  --cockpit-dock-folded: 40px;
  --cockpit-current-dock: var(--cockpit-dock);
  position: relative;
  isolation: isolate;
  min-width: 0;
  background: var(--bg-scene);
  border-radius: var(--radius-panel);
}
[data-theme="dark"] .cockpit:has(.console-dock[data-collapsed="true"]) {
  --cockpit-current-dock: var(--cockpit-dock-folded);
}
[data-theme="dark"] .cockpit .console-hud {
  z-index: 10;
  background: var(--bg-panel);
  border: var(--border-size) solid var(--hairline-strong);
  border-radius: var(--radius-panel);
  box-shadow: var(--console-hud-highlight), var(--shadow-hud);
  backdrop-filter: var(--blur-hud);
  pointer-events: auto;
}
[data-theme="dark"] .cockpit .console-dock-toggle { display: inline-flex; }
[data-theme="dark"] .cockpit .console-dock {
  display: flex;
  flex-direction: column;
  height: var(--cockpit-current-dock);
  min-width: 0;
}
[data-theme="dark"] .console-dock .panel-header {
  min-height: var(--cockpit-dock-folded);
  flex: 0 0 auto;
  padding: var(--space-1) var(--space-3);
}
[data-theme="dark"] .console-dock .panel-header .button { min-height: 28px; height: 28px; }
[data-theme="dark"] .console-dock :is(#geo-result, .console-dock-body) {
  flex: 1 1 auto;
  min-height: 0;
  max-height: none;
  overflow: auto;
  background: var(--bg-panel-solid);
}
[data-theme="dark"] .console-dock[data-collapsed="true"] :is(#geo-result, .console-dock-body, #geo-dock-legend) { display: none; }
[data-theme="dark"] .cockpit #geo-result > .table-empty { display: none; }
[data-theme="dark"] .cockpit :is(#geo-result thead, #geo-result table) { background: var(--bg-panel-solid); }
[data-theme="dark"] .cockpit #geo-result tbody tr[aria-current="true"] { background: var(--primary-subtle); }
[data-theme="dark"] .cockpit #geo-result tbody tr:focus-visible { outline: 1px solid var(--primary-bright); outline-offset: -1px; }
#geo-result tbody tr[data-geo-hit] { cursor: pointer; }
[data-theme="light"] #geo-result tbody tr[aria-current="true"] { background: var(--primary-subtle); }

[data-theme="dark"] .cockpit :is(.map-panel, .offline-map-panel, .map-panel.map-dark, .offline-map-panel.map-dark) {
  background: var(--bg-scene);
  border: 0;
}
[data-theme="dark"] .cockpit .map-panel > .panel-header { display: none; }
[data-theme="dark"] .cockpit :is(.map-frame, .offline-map-wrap) { background: var(--bg-scene); }
[data-theme="dark"] .cockpit .map-tools { z-index: 20; }
[data-theme="dark"] .cockpit .map-tools .button { background: var(--bg-panel-solid); border-color: var(--hairline-strong); }
[data-theme="dark"] .cockpit .map-tools .button[aria-pressed="true"] { border-color: var(--primary-bright); color: var(--primary-bright); }
[data-theme="dark"] .cockpit .map-tools .button:hover { background: var(--surface-toolbar); }
[data-theme="dark"] .cockpit .map-empty,
[data-theme="dark"] .cockpit #geo-map.map-movable ~ .map-empty {
  top: 50%;
  bottom: auto;
  transform: translate(-50%, -50%);
  background: var(--bg-panel);
  color: var(--text-secondary);
  border-color: var(--hairline);
  pointer-events: none;
}
[data-theme="dark"] .cockpit #geo-dock-legend { margin-right: auto; min-width: 0; }
[data-theme="dark"] .cockpit #geo-dock-legend .map-legend {
  padding: 0;
  border: 0;
  gap: var(--space-3);
  background: transparent;
}
[data-theme="dark"] .console-map-status {
  display: grid;
  min-width: 0;
  gap: var(--space-1);
  padding: var(--space-2) var(--space-3);
  font-size: var(--text-meta);
}
[data-theme="dark"] .console-map-status > div {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: var(--space-2);
}
[data-theme="dark"] #geo-viewport { color: var(--text-primary); overflow-wrap: anywhere; }
[data-theme="dark"] #geo-city { font-size: var(--text-meta); }

@media (min-width: 1000px) {
  [data-theme="dark"] .cockpit {
    display: block;
    overflow: hidden;
    min-height: 552px;
    height: calc(100dvh - var(--size-topline) - 104px);
  }
  [data-theme="dark"] .cockpit :is(.map-panel, .offline-map-panel) { position: absolute; inset: 0; z-index: 0; }
  [data-theme="dark"] .cockpit :is(.map-frame, .offline-map-wrap) { position: absolute; inset: 0; }
  [data-theme="dark"] .cockpit :is(#geo-map, #offline-map) { width: 100%; height: 100%; aspect-ratio: auto; }
  [data-theme="dark"] .cockpit .map-tools { top: var(--cockpit-gap); right: calc(var(--cockpit-side) + 2 * var(--cockpit-gap)); }
  [data-theme="dark"] .cockpit .console-map-status { position: absolute; top: var(--cockpit-gap); left: var(--cockpit-gap); pointer-events: none; }
  [data-theme="dark"] .cockpit .geo-inspector {
    position: absolute;
    top: var(--cockpit-gap);
    right: var(--cockpit-gap);
    width: var(--cockpit-side);
    max-height: calc(100% - var(--cockpit-current-dock) - 3 * var(--cockpit-gap));
    overflow: auto;
  }
  [data-theme="dark"] .cockpit .console-dock { position: absolute; inset: auto var(--cockpit-gap) var(--cockpit-gap); }
  [data-theme="dark"] .cockpit #geo-map.map-movable ~ .map-empty {
    left: calc((100% - var(--cockpit-side)) / 2);
    top: calc((100% - var(--cockpit-current-dock)) / 2);
  }
  [data-theme="dark"] .cockpit .map-poi-detail {
    right: calc(var(--cockpit-side) + 2 * var(--cockpit-gap));
    bottom: calc(var(--cockpit-current-dock) + 2 * var(--cockpit-gap));
  }
}
@media (max-width: 999px) {
  [data-theme="dark"] .cockpit { display: grid; grid-template-columns: minmax(0, 1fr); gap: var(--space-2); }
  [data-theme="dark"] .cockpit :is(.console-hud, .offline-hud) { margin-inline: var(--space-2); }
  [data-theme="dark"] .cockpit .console-dock { margin-bottom: var(--space-2); }
}
@media (max-width: 600px) {
  [data-theme="dark"] .cockpit #geo-dock-legend { display: none; }
}

/* Console：M3 下载控制舱复用地图 HUD，预览与任务共用 Dock。 */
.offline-hud { display: contents; }
.console-job-action > .icon { display: none; }
[data-theme="dark"] .offline-lower { display: none; }
[data-theme="dark"] .offline-hud {
  display: grid;
  align-content: start;
  grid-auto-rows: max-content;
  gap: var(--space-2);
  min-width: 0;
}
[data-theme="dark"] #offline-cache-facts > div { min-height: 32px; gap: var(--space-2); }
[data-theme="dark"] #offline-cache-facts > div > dd { font-size: var(--text-meta); }
[data-theme="dark"] #offline-task-dock:not([data-preview="true"]) #offline-preview,
[data-theme="dark"] #offline-task-dock[data-preview="true"] #offline-packs { display: none; }
[data-theme="dark"] #offline-preview { background: transparent; border: 0; }
[data-theme="dark"] #offline-preview .offline-tile-layout { grid-template-columns: minmax(0, 144px) minmax(0, 1fr); }
[data-theme="dark"] .offline-summary .metric, [data-theme="dark"] #offline-summary .metric { min-height: 58px; }
[data-theme="dark"] #offline-summary .metric { padding-block: var(--space-2); }
[data-theme="dark"] #offline-summary .metric-caption { display: none; }
[data-theme="dark"] .offline-queue .pack-row {
  grid-template-columns: minmax(0, 1fr) minmax(0, .9fr) minmax(0, 1fr);
  padding-block: var(--space-2);
}
[data-theme="dark"] .offline-queue .pack-row .actions { gap: var(--space-1); }
[data-theme="dark"] .offline-queue .pack-progress progress {
  height: 8px;
  border: 0;
  border-radius: 4px;
  overflow: hidden;
  accent-color: var(--primary);
  background: var(--surface-toolbar);
}
[data-theme="dark"] .offline-queue progress::-webkit-progress-bar { background: var(--surface-toolbar); border-radius: 4px; }
[data-theme="dark"] .offline-queue progress::-webkit-progress-value { background: var(--primary); border-radius: 4px; }
[data-theme="dark"] .offline-queue progress::-moz-progress-bar { background: var(--primary); border-radius: 4px; }
[data-theme="dark"] .console-job-action { width: var(--size-control); padding-inline: 0; }
[data-theme="dark"] .console-job-action > .icon { display: inline-block; }
[data-theme="dark"] .console-job-action > span { position: absolute; width: 1px; height: 1px; overflow: hidden; clip-path: inset(50%); }
[data-theme="dark"] #offline-create.console-downloading {
  background: linear-gradient(to right, var(--primary-hover) var(--job-progress), var(--primary) var(--job-progress));
}
[data-theme="dark"] .offline-workbench .offline-map-footer { background: var(--bg-panel-solid); color: var(--text-secondary); border-color: var(--hairline); }

@media (min-width: 1000px) {
  [data-theme="dark"] .offline-workbench.cockpit { height: calc(100dvh - var(--size-topline) - 183px); }
  [data-theme="dark"] .offline-workbench .offline-hud {
    position: absolute;
    z-index: 10;
    inset: var(--cockpit-gap) var(--cockpit-gap) calc(var(--cockpit-current-dock) + 2 * var(--cockpit-gap)) auto;
    width: var(--cockpit-side);
    overflow: auto;
    scrollbar-width: thin;
    pointer-events: none;
  }
  [data-theme="dark"] .offline-workbench .offline-map-panel > .panel-header {
    position: absolute;
    z-index: 1;
    top: var(--cockpit-gap);
    left: var(--cockpit-gap);
    min-height: 0;
    background: var(--bg-panel-solid);
    border: var(--border-size) solid var(--hairline);
    border-radius: var(--radius-control);
    padding: 0 var(--space-2);
  }
  [data-theme="dark"] .offline-workbench .offline-map-panel > .panel-header .pill { display: none; }
  [data-theme="dark"] .offline-workbench .offline-map-footer {
    position: absolute;
    inset: auto calc(var(--cockpit-side) + 2 * var(--cockpit-gap)) calc(var(--cockpit-current-dock) + 2 * var(--cockpit-gap)) var(--cockpit-gap);
    pointer-events: none;
  }
  [data-theme="dark"] .offline-workbench .offline-map-footer a { pointer-events: auto; }
}
@media (max-width: 999px) {
  [data-theme="dark"] .offline-workbench #offline-map { height: auto; aspect-ratio: var(--map25d-offline-aspect); }
  [data-theme="dark"] .offline-workbench :is(.offline-hud .console-hud, .offline-map-panel) { margin-inline: 0; }
}
@media (max-width: 520px) {
  [data-theme="dark"] .offline-queue .pack-row { grid-template-columns: minmax(0, 1fr); }
  [data-theme="dark"] .offline-queue .pack-row .actions { grid-column: 1; }
}
```

### console.js 全文

```javascript
/* Console：M1 主题持久化与工作区身份。 */
window.NavConsole = (() => {
  "use strict";

  const root = document.documentElement;
  const themeKey = "navstore-theme";
  const node = (id) => document.getElementById(id);
  const dark = () => root.dataset.theme === "dark";
  let repaint = () => {};

  try {
    root.dataset.theme = localStorage.getItem(themeKey) === "light" ? "light" : "dark";
  } catch {
    root.dataset.theme = "dark";
  }

  function syncDatabase() {
    const name = node("rail-database").textContent;
    const badge = node("topline-database");
    badge.textContent = name;
    badge.title = name;
    document.querySelector(".rail-footer").title = "本机 SQLite · " + name;
  }

  function init(redraw) {
    repaint = redraw;
    const button = node("theme-toggle");
    const sync = () => {
      button.setAttribute("aria-pressed", String(dark()));
      button.querySelector(".theme-label").textContent = dark() ? "深色" : "浅色";
    };
    syncDatabase();
    sync();
    arrangeGeo();
    arrangeOffline();
    bindDock("geo");
    bindDock("offline");
    node("offline-dock-list").addEventListener("click", () => {
      offlinePreview(false);
      node("offline-packs").focus();
    });
    button.addEventListener("click", () => {
      root.dataset.theme = dark() ? "light" : "dark";
      try { localStorage.setItem(themeKey, root.dataset.theme); } catch {}
      sync();
      arrangeGeo();
      arrangeOffline();
      redraw();
    });
  }

  /* Console：M2 HUD 的内容在两种布局间复用，保留原有图例和归属。 */
  function arrangeGeo() {
    const mapPanel = document.querySelector(".map-panel");
    const legend = document.querySelector(".map-legend");
    const attribution = node("geo-city");
    if (dark()) {
      node("geo-dock-legend").append(legend);
      node("geo-status").append(attribution);
    } else {
      mapPanel.append(legend);
      const actions = mapPanel.querySelector(".panel-header .actions");
      actions.prepend(attribution);
    }
  }

  /* Console：M3 同一个瓦片预览和缓存面板在两种主题间移动。 */
  function arrangeOffline() {
    const lower = document.querySelector(".offline-lower");
    const cache = node("offline-cache-panel");
    const preview = node("offline-preview");
    if (dark()) {
      document.querySelector(".offline-hud").append(cache);
      node("offline-dock-body").append(preview);
    } else {
      lower.append(preview, cache);
    }
    node("offline-dock-list").hidden = !dark() || node("offline-task-dock").dataset.preview !== "true";
  }

  function offlinePreview(show) {
    const dock = node("offline-task-dock");
    dock.dataset.preview = String(show);
    node("offline-dock-list").hidden = !dark() || !show;
    if (dark() && show) {
      toggleDock("offline", true);
      node("offline-dock-body").scrollTop = 0;
      node("offline-dock-list").focus({preventScroll: true});
    }
  }

  function toggleDock(name, expanded) {
    const button = node(name + "-dock-toggle");
    if (button.getAttribute("aria-expanded") === String(expanded)) return;
    button.setAttribute("aria-expanded", String(expanded));
    button.setAttribute("aria-label", expanded ? "折叠底部面板" : "展开底部面板");
    button.closest(".console-dock").dataset.collapsed = String(!expanded);
    button.textContent = expanded ? "折叠" : "展开";
    if (dark()) repaint();
  }

  function bindDock(name) {
    const button = node(name + "-dock-toggle");
    button.addEventListener("click", () => toggleDock(name, button.getAttribute("aria-expanded") === "false"));
  }

  function geoStatus(bounds, text) {
    const format = (value) => value.toFixed(5);
    node("geo-viewport").textContent = bounds.slice(0, 2).map(format).join(", ") + " → " +
      bounds.slice(2).map(format).join(", ");
    node("geo-status-hits").textContent = text || "等待空间查询";
  }

  function sceneInsets(canvas) {
    if (!dark()) return {};
    const scene = canvas.closest(".cockpit");
    if (!scene) return {};
    const dock = scene.querySelector(".console-dock");
    if (getComputedStyle(dock).position !== "absolute") return {};
    const hud = scene.querySelector(".geo-inspector, .offline-hud");
    return {right: hud.offsetWidth + 24, bottom: dock.offsetHeight + 24, top: 20};
  }

  return {dark, init, syncDatabase, geoStatus, sceneInsets, toggleDock, offlinePreview};
})();
```

### index.html 变更

```diff
--- M2/web/index.html
+++ M3/web/index.html
@@ -196,5 +196,6 @@
           <header class="page-heading"><h1 id="offline-title">离线地图包</h1><p>选择覆盖区域和缩放级别，下载瓦片并在本机查看。</p></header>
           <div class="summary" id="offline-summary"></div>
-          <div class="offline-grid workbench offline-workbench">
+          <!-- Console：M3 下载区域、任务 Dock 与离线设置 HUD。 -->
+          <div class="offline-grid workbench offline-workbench cockpit">
             <section class="panel offline-map-panel">
               <div class="panel-header"><h2><span data-icon="mapPin" aria-hidden="true"></span>下载区域</h2><div class="actions">
@@ -214,5 +215,6 @@
               <div class="offline-map-footer"><span id="offline-map-hint">在地图上拖动选择矩形</span><span id="offline-attribution"></span></div>
             </section>
-            <section class="panel inspector">
+            <div class="offline-hud">
+            <section class="panel inspector offline-inspector console-hud">
               <div class="panel-header"><h2>下载设置</h2><span class="pane-icon" data-icon="settings" aria-hidden="true"></span></div>
               <form id="offline-form" class="offline-form panel-pad">
@@ -234,8 +236,16 @@
               </form>
             </section>
-            <section class="panel offline-queue">
-              <div class="panel-header"><h2><span data-icon="download" aria-hidden="true"></span>离线包与下载任务</h2><span class="muted" id="offline-list-info"></span></div>
-              <p class="notice error inline offline-list-error" id="offline-error" role="alert" hidden></p>
-              <div id="offline-packs"><p class="empty">加载离线包列表中。</p></div>
+            </div>
+            <section class="panel offline-queue console-dock console-hud" id="offline-task-dock">
+              <div class="panel-header"><h2><span data-icon="download" aria-hidden="true"></span>离线包与下载任务</h2>
+                <div class="actions"><span class="muted" id="offline-list-info"></span>
+                  <button type="button" class="button secondary" id="offline-dock-list" aria-label="返回离线任务列表" hidden>返回任务</button>
+                  <button type="button" class="button secondary console-dock-toggle" id="offline-dock-toggle" aria-controls="offline-dock-body" aria-expanded="true" aria-label="折叠底部面板">折叠</button>
+                </div>
+              </div>
+              <div class="console-dock-body" id="offline-dock-body">
+                <p class="notice error inline offline-list-error" id="offline-error" role="alert" hidden></p>
+                <div id="offline-packs" tabindex="-1"><p class="empty">加载离线包列表中。</p></div>
+              </div>
             </section>
           </div>
@@ -261,5 +271,5 @@
               </div>
             </section>
-            <section class="panel" id="offline-cache-panel">
+            <section class="panel console-hud" id="offline-cache-panel">
               <div class="panel-header"><h2>缓存与磁盘</h2><button class="button danger" id="offline-clear" type="button">清空缓存</button></div>
               <dl class="facts" id="offline-cache-facts"></dl>
```

### app.js 变更

```diff
--- M2/web/app.js
+++ M3/web/app.js
@@ -93,4 +93,8 @@
   arrowRight: ["M5 12h14", "m12 5 7 7-7 7"],
   close: ["m18 6-12 12", "m6 6 12 12"],
+  /* Console：任务操作沿用本地线型图标。 */
+  pause: ["M9 5H6v14h3z", "M18 5h-3v14h3z"],
+  play: ["M7 4v16l13-8Z"],
+  trash: ["M3 6h18", "M8 6V4h8v2", "M5 6l1 14h12l1-14", "M10 10v6", "M14 10v6"],
   settings: ["M20 7h-9", "M14 17H4", "M17 17h3", "M4 7h4", "M11 7a1.5 1.5 0 1 1-3 0 1.5 1.5 0 0 1 3 0Z", "M17 17a1.5 1.5 0 1 1-3 0 1.5 1.5 0 0 1 3 0Z"],
   refresh: ["M20 11a8 8 0 1 0-2.2 5.5", "M20 4v7h-7", "M4 13a8 8 0 0 0 13.8 5.5", "M4 20v-7h7"],
@@ -919,6 +923,7 @@
   const canvas = ctx.canvas;
   const bounds = canvas.getBoundingClientRect();
-  const width = canvas.id === "geo-map" ? bounds.width : canvas.width;
-  const height = canvas.id === "geo-map" ? bounds.height : canvas.height;
+  const scale = ctx.getTransform().a;
+  const width = canvas.id === "geo-map" ? bounds.width : canvas.width / scale;
+  const height = canvas.id === "geo-map" ? bounds.height : canvas.height / scale;
   for (const {kind, name, geometry} of features) {
     const {coordinates, type} = geometry;
@@ -1358,4 +1363,5 @@
   NavConsole.init(() => {
     if (state.view === "geo") drawGeo(geoPreview.box, geoPreview.rows);
+    if (state.view === "offline") window.NavOffline.redraw();
     if (state.view === "perf") drawTrend();
   });
```

### offline.js 变更

```diff
--- M2/web/offline.js
+++ M3/web/offline.js
@@ -160,15 +160,22 @@
   function drawMap() {
     const canvas = mapCanvas;
+    const insets = NavConsole.sceneInsets(canvas);
     /* 2.5D：选区和拖拽草稿走共享投影；2D 保持原画布尺寸与绘制。 */
     if (source && offlineMap25D.active()) {
       const projection = offlineMap25D.render(mapBounds || source.bounds,
-        {features: source.features, box: draft || chosenBounds()});
+        {features: source.features, box: draft || chosenBounds(), insets});
       frame = projection ? {projection} : null;
       return;
     }
-    if (canvas.width !== planarSize.width) canvas.width = planarSize.width;
-    if (canvas.height !== planarSize.height) canvas.height = planarSize.height;
+    /* Console：M3 平面模式也使用全尺寸场景；框选仍反算同一个绘制坐标系。 */
+    const dark = NavConsole.dark();
+    const {width, height} = dark ? canvas.getBoundingClientRect() : planarSize;
+    if (!width || !height) return;
+    const ratio = dark ? Math.min(2, window.devicePixelRatio || 1) : 1;
+    const pixelWidth = Math.round(width * ratio), pixelHeight = Math.round(height * ratio);
+    if (canvas.width !== pixelWidth) canvas.width = pixelWidth;
+    if (canvas.height !== pixelHeight) canvas.height = pixelHeight;
     const ctx = canvas.getContext("2d");
-    const {width, height} = canvas;
+    ctx.setTransform(ratio, 0, 0, ratio, 0, 0);
     ctx.fillStyle = token("map-ground");
     ctx.fillRect(0, 0, width, height);
@@ -180,12 +187,13 @@
     const [w, s, e, n] = mapBounds || source.bounds;
     const [x0, y0] = mercator(w, n), [x1, y1] = mercator(e, s);
-    const scale = Math.min((width - 116) / (x1-x0), (height - 75) / (y1-y0));
+    const availableWidth = width - (insets.right || 0), availableHeight = height - (insets.bottom || 0) - (insets.top || 0);
+    const scale = Math.min(Math.max(1, availableWidth - 116) / (x1-x0), Math.max(1, availableHeight - 75) / (y1-y0));
     const dw = (x1-x0)*scale, dh = (y1-y0)*scale;
-    const left = (width-dw)/2, top = (height-dh)/2;
+    const left = (availableWidth-dw)/2, top = (insets.top || 0) + (availableHeight-dh)/2;
     const xy = (lon, lat) => {
       const [x,y] = mercator(lon, lat);
       return [left+(x-x0)*scale, top+(y-y0)*scale];
     };
-    frame = {left, top, dw, dh, x0, y0, scale};
+    frame = {left, top, dw, dh, x0, y0, scale, width, height};
     ctx.fillStyle = token("map-field");
     ctx.fillRect(left, top, dw, dh);
@@ -270,6 +278,6 @@
       return {xy, geo: frame.projection.inverseProject(...xy, source.bounds)};
     }
-    const px = (event.clientX-rect.left) * canvas.width/rect.width;
-    const py = (event.clientY-rect.top) * canvas.height/rect.height;
+    const px = (event.clientX-rect.left) * frame.width/rect.width;
+    const py = (event.clientY-rect.top) * frame.height/rect.height;
     const {left, top, dw, dh, x0, y0, scale} = frame;
     const x = Math.min(left+dw, Math.max(left, px)), y = Math.min(top+dh, Math.max(top, py));
@@ -342,5 +350,5 @@
         if (commit) refreshMapFeatures();
       }, () => source?.real && viewMode === "pan", () => offlineMap25D.projection);
-    new ResizeObserver(() => { if (offlineMap25D.active()) drawMap(); }).observe(canvas);
+    new ResizeObserver(() => { if (offlineMap25D.active() || NavConsole.dark()) drawMap(); }).observe(canvas);
   }
 
@@ -352,5 +360,8 @@
                   minzoom: $("offline-minzoom").valueAsNumber, maxzoom: $("offline-maxzoom").valueAsNumber,
                   name: $("offline-name").value};
-    $("offline-create").disabled = true;
+    const button = $("offline-create");
+    button.disabled = true;
+    button.setAttribute("aria-busy", "true");
+    syncDownloadButton();
     try {
       await api(root + "/packs", {method: "POST", body});
@@ -360,4 +371,6 @@
       errorText("offline-form-error", error.message);
     } finally {
+      button.removeAttribute("aria-busy");
+      syncDownloadButton();
       showEstimate();
     }
@@ -369,4 +382,11 @@
     button.dataset.action = action;
     button.dataset.pack = pack.id;
+    const type = {pause: "pause", resume: "play", remove: "trash"}[action];
+    if (type) {
+      button.classList.add("console-job-action");
+      button.title = label;
+      button.setAttribute("aria-label", label);
+      button.replaceChildren(icon(type), element("span", label));
+    }
     button.addEventListener("click", async () => {
       if (action === "remove" && !await confirmAction(`删除「${pack.name}」及其瓦片缓存？`, "删除离线包")) return;
@@ -380,5 +400,6 @@
         } else if (action === "preview") {
           setPreview(pack);
-          $("offline-preview").scrollIntoView({block: "nearest"});
+          NavConsole.offlinePreview(true);
+          if (!NavConsole.dark()) $("offline-preview").scrollIntoView({block: "nearest"});
         } else {
           const result = await api(`${base}/${action}`, {method: "POST"});
@@ -399,4 +420,17 @@
     });
     return button;
+  }
+
+  /* Console：M3 创建按钮反映队列进度，沿用现有的校验与提交入口。 */
+  function syncDownloadButton() {
+    const button = $("offline-create");
+    const active = packs.find((pack) => pack.state === "queued" || pack.state === "downloading");
+    const busy = button.getAttribute("aria-busy") === "true";
+    const progress = !busy && NavConsole.dark() && active?.total ? Math.round(active.done / active.total * 100) : null;
+    button.textContent = busy ? "正在创建…" : progress === null ? "开始下载" : `下载中 · ${progress}%`;
+    button.classList.toggle("console-downloading", progress !== null);
+    button.style.setProperty("--job-progress", (progress ?? 0) + "%");
+    if (progress === null) button.removeAttribute("aria-label");
+    else button.setAttribute("aria-label", `当前下载进度 ${progress}%，开始新下载`);
   }
 
@@ -460,4 +494,5 @@
       const data = await api(root + "/status");
       packs = data.packs;
+      syncDownloadButton();
       const cache = data.cache;
       renderPackages(packs);
@@ -486,4 +521,5 @@
           preview = null;
           $("offline-preview").hidden = true;
+          NavConsole.offlinePreview(false);
         } else if (selected.installed_version !== preview.pack.installed_version) {
           setPreview(selected);
@@ -677,4 +713,5 @@
   async function open() {
     refreshStatus();
+    if (initialized) drawMap();
     if (!initialized) {
       try {
@@ -688,4 +725,4 @@
   }
 
-  return {open};
+  return {open, redraw() { drawMap(); syncDownloadButton(); }};
 })();
```

### 自查结果

- 每阶段快照保留全部原有 HTML id 和七个视图。独立与运行副本的源码一致，JS 语法检查通过。
- 阶段浏览器验收覆盖七视图切换、主题回退和本阶段入口。外部网络请求被阻断，无控制台异常。
- 拖动框选所得的四个边界与表单一致，提交后的瓦片数与估算一致。已下载 PBF MBTiles 可在 Dock 预览，返回任务列表和缓存清理的确认弹窗均可用。右侧 HUD 可滚动至下载按钮。

## M4 性能监控舱

改动文件为 `web/console.css`、`web/index.html`、`web/app.js`、`web/maintenance.js`、`web/maintenance.css`。

### console.css 全文

```css
/* Console：M1 暗色设计令牌。浅色由原始样式提供。 */
:root[data-theme="dark"] {
  color-scheme: dark;
  --bg-scene: #070B0E;
  --bg-workspace: #0D1116;
  --bg-panel: rgba(18, 24, 31, .82);
  --bg-panel-solid: #12181F;
  --hairline: rgba(255, 255, 255, .07);
  --hairline-strong: rgba(255, 255, 255, .12);
  --text-primary: rgba(235, 240, 245, .94);
  --text-secondary: rgba(213, 224, 233, .60);
  --text-tertiary: rgba(213, 224, 233, .36);
  --primary: #4F46E5;
  --primary-bright: #818CF8;
  --primary-subtle: rgba(79, 70, 229, .16);
  --success: #34D399;
  --warning: #FBBF24;
  --error: #F87171;
  --radius-panel: 10px;
  --radius-control: 6px;
  --blur-hud: blur(14px) saturate(130%);
  --shadow-hud: 0 12px 32px rgba(0, 0, 0, .32);

  --bg-page: var(--bg-workspace);
  --surface: var(--bg-panel-solid);
  --surface-muted: #10161D;
  --surface-toolbar: #171F28;
  --border: var(--hairline-strong);
  --border-light: var(--hairline);
  --hover-bg: rgba(255, 255, 255, .04);
  --badge-bg: #212B37;
  --badge-text: #BAC8D5;
  --sidebar-bg: #0A0F13;
  --sidebar-item-active: #1C2530;
  --sidebar-line: var(--hairline-strong);
  --sidebar-text: var(--text-secondary);
  --sidebar-text-active: var(--text-primary);
  --sidebar-marker: var(--primary-bright);
  --success-bg: #122B29;
  --warning-bg: #332917;
  --error-bg: #352226;
  --info: #8EB7FF;
  --shadow-focus: 0 0 0 3px rgba(79, 70, 229, .25);
  --backdrop: rgba(4, 7, 10, .72);
  --shadow-popover: var(--shadow-hud);
  --radius-card: var(--radius-panel);
  --size-control: 32px;
  --size-topline: 44px;
  --layout-sidebar: 64px;
  --rail-expanded: 208px;
  --console-top: rgba(13, 17, 22, .94);
  --console-input: #10161D;
  --console-hud-highlight: inset 0 1px 0 var(--hairline-strong);
  --map-ground: var(--bg-scene);
  --map-field: #0D1417;
  --map-grid: rgba(255, 255, 255, .05);
  --map-edge: #4D606D;
  --map-road: #485764;
  --map-building: #293541;
  --map-water: #173542;
  --map-water-label: #83B5C3;
  --map-polygon: #24313C;
  --map-hit: var(--primary-bright);
  --map-overlay: var(--bg-panel);
  --chart-grid: rgba(255, 255, 255, .05);
}

.topline .console-top-actions { min-width: 0; flex-wrap: nowrap; gap: var(--space-3); }
#topline-database { overflow: hidden; text-overflow: ellipsis; white-space: nowrap; }
.theme-toggle { gap: var(--space-1); white-space: nowrap; }
.theme-toggle::before { content: "◐"; font-size: var(--text-section); line-height: 1; }

[data-theme="dark"] .topline {
  min-height: var(--size-topline);
  background: var(--console-top);
  border-color: var(--hairline);
}
[data-theme="dark"] a:not(.button, .brand) { color: var(--primary-bright); }
[data-theme="dark"] .panel { background: var(--bg-panel-solid); border-color: var(--hairline); box-shadow: none; }
[data-theme="dark"] :is(input, select, textarea):not(.sql-editor) { background: var(--console-input); }
[data-theme="dark"] :is(.button, input:not([type="checkbox"]), select, textarea) { border-radius: var(--radius-control); }
[data-theme="dark"] :is(input:not([type="checkbox"]), select) { min-height: var(--size-control); }
[data-theme="dark"] .button { transition: none; }
[data-theme="dark"] .button.primary { color: var(--primary-text-on); }
[data-theme="dark"] .danger { color: var(--error); }
[data-theme="dark"] :is(dialog, .toast) { background: var(--bg-panel-solid); border-color: var(--hairline-strong); }
[data-theme="dark"] .http-status.ok { color: var(--success); }
[data-theme="dark"] .text-button:not(:disabled):hover { color: var(--primary-bright); }

/* Console：M1 展开侧栏覆盖工作区边缘，图标与主视图的位置保持固定。 */
@media (min-width: 761px) {
  [data-theme="dark"] .rail {
    z-index: 40;
    width: var(--layout-sidebar);
    overflow-x: hidden;
    overflow-y: auto;
    scrollbar-width: none;
    border-right: var(--border-size) solid var(--hairline);
  }
  [data-theme="dark"] .rail:is(:hover, :focus-within) { width: var(--rail-expanded); box-shadow: var(--shadow-hud); }
  [data-theme="dark"] .rail :is(.brand, .nav-group, .rail-footer) {
    width: calc(var(--rail-expanded) - 2 * var(--space-3) - var(--border-size));
  }
  [data-theme="dark"] .rail nav { width: calc(var(--layout-sidebar) - 2 * var(--space-3) - var(--border-size)); }
  [data-theme="dark"] .rail:is(:hover, :focus-within) nav { width: auto; }
  [data-theme="dark"] .rail:not(:hover, :focus-within) .nav { width: calc(var(--layout-sidebar) - 2 * var(--space-3) - var(--border-size)); }
  [data-theme="dark"] .rail .brand { padding-inline: var(--space-1); }
  [data-theme="dark"] .rail .brand-label, [data-theme="dark"] .rail .nav-label,
  [data-theme="dark"] .rail .nav-group > p { opacity: 0; white-space: nowrap; transition: opacity 160ms ease; }
  [data-theme="dark"] .rail:is(:hover, :focus-within) :is(.brand-label, .nav-label, .nav-group > p) { opacity: 1; }
  [data-theme="dark"] .rail .rail-footer > span:last-child { position: absolute; width: 1px; height: 1px; overflow: hidden; clip-path: inset(50%); }
}

@media (max-width: 760px) {
  [data-theme="dark"] .rail { border-bottom: var(--border-size) solid var(--hairline); }
  [data-theme="dark"] .rail nav { grid-template-columns: repeat(7, minmax(0, 1fr)); gap: var(--space-1); }
  [data-theme="dark"] .rail .nav { justify-content: center; padding-inline: 0; }
  [data-theme="dark"] .rail .nav-label { position: absolute; width: 1px; height: 1px; overflow: hidden; clip-path: inset(50%); }
  .topline .console-top-actions { gap: var(--space-1); }
  #topline-database { max-width: 13ch; }
}
@media (max-width: 460px) {
  .console-top-actions .status { display: none; }
  .theme-label { display: none; }
}
@media (prefers-reduced-motion: reduce) {
  [data-theme="dark"] *, [data-theme="dark"] *::before, [data-theme="dark"] *::after {
    animation: none !important;
    transition: none !important;
  }
}

/* Console：M2 场景、透明操作区与有边界的底部命中面板。 */
.console-dock-toggle, .console-map-status { display: none; }
[data-theme="dark"] .cockpit {
  --cockpit-gap: 16px;
  --cockpit-side: 288px;
  --cockpit-dock: 200px;
  --cockpit-dock-folded: 40px;
  --cockpit-current-dock: var(--cockpit-dock);
  position: relative;
  isolation: isolate;
  min-width: 0;
  background: var(--bg-scene);
  border-radius: var(--radius-panel);
}
[data-theme="dark"] .cockpit:has(.console-dock[data-collapsed="true"]) {
  --cockpit-current-dock: var(--cockpit-dock-folded);
}
[data-theme="dark"] .cockpit .console-hud {
  z-index: 10;
  background: var(--bg-panel);
  border: var(--border-size) solid var(--hairline-strong);
  border-radius: var(--radius-panel);
  box-shadow: var(--console-hud-highlight), var(--shadow-hud);
  backdrop-filter: var(--blur-hud);
  pointer-events: auto;
}
[data-theme="dark"] .cockpit .console-dock-toggle { display: inline-flex; }
[data-theme="dark"] .cockpit .console-dock {
  display: flex;
  flex-direction: column;
  height: var(--cockpit-current-dock);
  min-width: 0;
}
[data-theme="dark"] .console-dock .panel-header {
  min-height: var(--cockpit-dock-folded);
  flex: 0 0 auto;
  padding: var(--space-1) var(--space-3);
}
[data-theme="dark"] .console-dock .panel-header .button { min-height: 28px; height: 28px; }
[data-theme="dark"] .console-dock :is(#geo-result, .console-dock-body) {
  flex: 1 1 auto;
  min-height: 0;
  max-height: none;
  overflow: auto;
  background: var(--bg-panel-solid);
}
[data-theme="dark"] .console-dock[data-collapsed="true"] :is(#geo-result, .console-dock-body, #geo-dock-legend) { display: none; }
[data-theme="dark"] .cockpit #geo-result > .table-empty { display: none; }
[data-theme="dark"] .cockpit :is(#geo-result thead, #geo-result table) { background: var(--bg-panel-solid); }
[data-theme="dark"] .cockpit #geo-result tbody tr[aria-current="true"] { background: var(--primary-subtle); }
[data-theme="dark"] .cockpit #geo-result tbody tr:focus-visible { outline: 1px solid var(--primary-bright); outline-offset: -1px; }
#geo-result tbody tr[data-geo-hit] { cursor: pointer; }
[data-theme="light"] #geo-result tbody tr[aria-current="true"] { background: var(--primary-subtle); }

[data-theme="dark"] .cockpit :is(.map-panel, .offline-map-panel, .map-panel.map-dark, .offline-map-panel.map-dark) {
  background: var(--bg-scene);
  border: 0;
}
[data-theme="dark"] .cockpit .map-panel > .panel-header { display: none; }
[data-theme="dark"] .cockpit :is(.map-frame, .offline-map-wrap) { background: var(--bg-scene); }
[data-theme="dark"] .cockpit .map-tools { z-index: 20; }
[data-theme="dark"] .cockpit .map-tools .button { background: var(--bg-panel-solid); border-color: var(--hairline-strong); }
[data-theme="dark"] .cockpit .map-tools .button[aria-pressed="true"] { border-color: var(--primary-bright); color: var(--primary-bright); }
[data-theme="dark"] .cockpit .map-tools .button:hover { background: var(--surface-toolbar); }
[data-theme="dark"] .cockpit .map-empty,
[data-theme="dark"] .cockpit #geo-map.map-movable ~ .map-empty {
  top: 50%;
  bottom: auto;
  transform: translate(-50%, -50%);
  background: var(--bg-panel);
  color: var(--text-secondary);
  border-color: var(--hairline);
  pointer-events: none;
}
[data-theme="dark"] .cockpit #geo-dock-legend { margin-right: auto; min-width: 0; }
[data-theme="dark"] .cockpit #geo-dock-legend .map-legend {
  padding: 0;
  border: 0;
  gap: var(--space-3);
  background: transparent;
}
[data-theme="dark"] .console-map-status {
  display: grid;
  min-width: 0;
  gap: var(--space-1);
  padding: var(--space-2) var(--space-3);
  font-size: var(--text-meta);
}
[data-theme="dark"] .console-map-status > div {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: var(--space-2);
}
[data-theme="dark"] #geo-viewport { color: var(--text-primary); overflow-wrap: anywhere; }
[data-theme="dark"] #geo-city { font-size: var(--text-meta); }

@media (min-width: 1000px) {
  [data-theme="dark"] .cockpit {
    display: block;
    overflow: hidden;
    min-height: 552px;
    height: calc(100dvh - var(--size-topline) - 104px);
  }
  [data-theme="dark"] .cockpit :is(.map-panel, .offline-map-panel) { position: absolute; inset: 0; z-index: 0; }
  [data-theme="dark"] .cockpit :is(.map-frame, .offline-map-wrap) { position: absolute; inset: 0; }
  [data-theme="dark"] .cockpit :is(#geo-map, #offline-map) { width: 100%; height: 100%; aspect-ratio: auto; }
  [data-theme="dark"] .cockpit .map-tools { top: var(--cockpit-gap); right: calc(var(--cockpit-side) + 2 * var(--cockpit-gap)); }
  [data-theme="dark"] .cockpit .console-map-status { position: absolute; top: var(--cockpit-gap); left: var(--cockpit-gap); pointer-events: none; }
  [data-theme="dark"] .cockpit .geo-inspector {
    position: absolute;
    top: var(--cockpit-gap);
    right: var(--cockpit-gap);
    width: var(--cockpit-side);
    max-height: calc(100% - var(--cockpit-current-dock) - 3 * var(--cockpit-gap));
    overflow: auto;
  }
  [data-theme="dark"] .cockpit .console-dock { position: absolute; inset: auto var(--cockpit-gap) var(--cockpit-gap); }
  [data-theme="dark"] .cockpit #geo-map.map-movable ~ .map-empty {
    left: calc((100% - var(--cockpit-side)) / 2);
    top: calc((100% - var(--cockpit-current-dock)) / 2);
  }
  [data-theme="dark"] .cockpit .map-poi-detail {
    right: calc(var(--cockpit-side) + 2 * var(--cockpit-gap));
    bottom: calc(var(--cockpit-current-dock) + 2 * var(--cockpit-gap));
  }
}
@media (max-width: 999px) {
  [data-theme="dark"] .cockpit { display: grid; grid-template-columns: minmax(0, 1fr); gap: var(--space-2); }
  [data-theme="dark"] .cockpit :is(.console-hud, .offline-hud) { margin-inline: var(--space-2); }
  [data-theme="dark"] .cockpit .console-dock { margin-bottom: var(--space-2); }
}
@media (max-width: 600px) {
  [data-theme="dark"] .cockpit #geo-dock-legend { display: none; }
}

/* Console：M3 下载控制舱复用地图 HUD，预览与任务共用 Dock。 */
.offline-hud { display: contents; }
.console-job-action > .icon { display: none; }
[data-theme="dark"] .offline-lower { display: none; }
[data-theme="dark"] .offline-hud {
  display: grid;
  align-content: start;
  grid-auto-rows: max-content;
  gap: var(--space-2);
  min-width: 0;
}
[data-theme="dark"] #offline-cache-facts > div { min-height: 32px; gap: var(--space-2); }
[data-theme="dark"] #offline-cache-facts > div > dd { font-size: var(--text-meta); }
[data-theme="dark"] #offline-task-dock:not([data-preview="true"]) #offline-preview,
[data-theme="dark"] #offline-task-dock[data-preview="true"] #offline-packs { display: none; }
[data-theme="dark"] #offline-preview { background: transparent; border: 0; }
[data-theme="dark"] #offline-preview .offline-tile-layout { grid-template-columns: minmax(0, 144px) minmax(0, 1fr); }
[data-theme="dark"] .offline-summary .metric, [data-theme="dark"] #offline-summary .metric { min-height: 58px; }
[data-theme="dark"] #offline-summary .metric { padding-block: var(--space-2); }
[data-theme="dark"] #offline-summary .metric-caption { display: none; }
[data-theme="dark"] .offline-queue .pack-row {
  grid-template-columns: minmax(0, 1fr) minmax(0, .9fr) minmax(0, 1fr);
  padding-block: var(--space-2);
}
[data-theme="dark"] .offline-queue .pack-row .actions { gap: var(--space-1); }
[data-theme="dark"] .offline-queue .pack-progress progress {
  height: 8px;
  border: 0;
  border-radius: 4px;
  overflow: hidden;
  accent-color: var(--primary);
  background: var(--surface-toolbar);
}
[data-theme="dark"] .offline-queue progress::-webkit-progress-bar { background: var(--surface-toolbar); border-radius: 4px; }
[data-theme="dark"] .offline-queue progress::-webkit-progress-value { background: var(--primary); border-radius: 4px; }
[data-theme="dark"] .offline-queue progress::-moz-progress-bar { background: var(--primary); border-radius: 4px; }
[data-theme="dark"] .console-job-action { width: var(--size-control); padding-inline: 0; }
[data-theme="dark"] .console-job-action > .icon { display: inline-block; }
[data-theme="dark"] .console-job-action > span { position: absolute; width: 1px; height: 1px; overflow: hidden; clip-path: inset(50%); }
[data-theme="dark"] #offline-create.console-downloading {
  background: linear-gradient(to right, var(--primary-hover) var(--job-progress), var(--primary) var(--job-progress));
}
[data-theme="dark"] .offline-workbench .offline-map-footer { background: var(--bg-panel-solid); color: var(--text-secondary); border-color: var(--hairline); }

@media (min-width: 1000px) {
  [data-theme="dark"] .offline-workbench.cockpit { height: calc(100dvh - var(--size-topline) - 183px); }
  [data-theme="dark"] .offline-workbench .offline-hud {
    position: absolute;
    z-index: 10;
    inset: var(--cockpit-gap) var(--cockpit-gap) calc(var(--cockpit-current-dock) + 2 * var(--cockpit-gap)) auto;
    width: var(--cockpit-side);
    overflow: auto;
    scrollbar-width: thin;
    pointer-events: none;
  }
  [data-theme="dark"] .offline-workbench .offline-map-panel > .panel-header {
    position: absolute;
    z-index: 1;
    top: var(--cockpit-gap);
    left: var(--cockpit-gap);
    min-height: 0;
    background: var(--bg-panel-solid);
    border: var(--border-size) solid var(--hairline);
    border-radius: var(--radius-control);
    padding: 0 var(--space-2);
  }
  [data-theme="dark"] .offline-workbench .offline-map-panel > .panel-header .pill { display: none; }
  [data-theme="dark"] .offline-workbench .offline-map-footer {
    position: absolute;
    inset: auto calc(var(--cockpit-side) + 2 * var(--cockpit-gap)) calc(var(--cockpit-current-dock) + 2 * var(--cockpit-gap)) var(--cockpit-gap);
    pointer-events: none;
  }
  [data-theme="dark"] .offline-workbench .offline-map-footer a { pointer-events: auto; }
}
@media (max-width: 999px) {
  [data-theme="dark"] .offline-workbench #offline-map { height: auto; aspect-ratio: var(--map25d-offline-aspect); }
  [data-theme="dark"] .offline-workbench :is(.offline-hud .console-hud, .offline-map-panel) { margin-inline: 0; }
}
@media (max-width: 520px) {
  [data-theme="dark"] .offline-queue .pack-row { grid-template-columns: minmax(0, 1fr); }
  [data-theme="dark"] .offline-queue .pack-row .actions { grid-column: 1; }
}

/* Console：M4 指标条、双趋势与紧凑日志。 */
:root[data-theme="dark"] {
  --chart-series: var(--primary-bright);
  --chart-pack: #5EB5BC;
  --chart-cache: #8392A1;
}
[data-theme="dark"] .performance-grid.workbench {
  background: transparent;
  border: 0;
  gap: var(--space-3);
}
[data-theme="dark"] #perf-summary {
  background: transparent;
  border: 0;
  margin-bottom: var(--space-1);
}
[data-theme="dark"] #perf-summary .metric {
  min-width: 0;
  background: transparent;
  border-color: var(--hairline);
  padding-block: var(--space-2);
}
[data-theme="dark"] #perf-summary .metric strong { font-size: 24px; font-weight: 600; font-family: var(--font-mono); }
[data-theme="dark"] #perf-summary .metric .icon { color: var(--text-secondary); }
[data-theme="dark"] .performance-grid > .panel {
  min-width: 0;
  border: var(--border-size) solid var(--hairline) !important;
  border-radius: var(--radius-panel);
}
[data-theme="dark"] .performance-grid :is(#trend-chart, #storage-chart) { background: transparent; }
[data-theme="dark"] .performance-grid .chart-tooltip {
  background: var(--bg-panel);
  border-color: var(--hairline-strong);
  border-radius: var(--radius-control);
  backdrop-filter: var(--blur-hud);
  box-shadow: var(--console-hud-highlight), var(--shadow-hud);
}
[data-theme="dark"] #space-facts > div { min-height: 32px; }
[data-theme="dark"] #space-facts dd { font-family: var(--font-mono); }
[data-theme="dark"] #perf-table td { height: 34px; }
[data-theme="dark"] .storage-legend [data-series="db_bytes"]::before { background: var(--chart-series); }
[data-theme="dark"] .storage-legend [data-series="pack_bytes"]::before { background: var(--chart-pack); }
[data-theme="dark"] .storage-legend [data-series="cache_bytes"]::before { background: var(--chart-cache); }
@media (max-width: 480px) {
  [data-theme="dark"] #perf-summary .metric strong { font-size: 20px; }
}
```

### console.js 全文

```javascript
/* Console：M1 主题持久化与工作区身份。 */
window.NavConsole = (() => {
  "use strict";

  const root = document.documentElement;
  const themeKey = "navstore-theme";
  const node = (id) => document.getElementById(id);
  const dark = () => root.dataset.theme === "dark";
  let repaint = () => {};

  try {
    root.dataset.theme = localStorage.getItem(themeKey) === "light" ? "light" : "dark";
  } catch {
    root.dataset.theme = "dark";
  }

  function syncDatabase() {
    const name = node("rail-database").textContent;
    const badge = node("topline-database");
    badge.textContent = name;
    badge.title = name;
    document.querySelector(".rail-footer").title = "本机 SQLite · " + name;
  }

  function init(redraw) {
    repaint = redraw;
    const button = node("theme-toggle");
    const sync = () => {
      button.setAttribute("aria-pressed", String(dark()));
      button.querySelector(".theme-label").textContent = dark() ? "深色" : "浅色";
    };
    syncDatabase();
    sync();
    arrangeGeo();
    arrangeOffline();
    bindDock("geo");
    bindDock("offline");
    node("offline-dock-list").addEventListener("click", () => {
      offlinePreview(false);
      node("offline-packs").focus();
    });
    button.addEventListener("click", () => {
      root.dataset.theme = dark() ? "light" : "dark";
      try { localStorage.setItem(themeKey, root.dataset.theme); } catch {}
      sync();
      arrangeGeo();
      arrangeOffline();
      redraw();
    });
  }

  /* Console：M2 HUD 的内容在两种布局间复用，保留原有图例和归属。 */
  function arrangeGeo() {
    const mapPanel = document.querySelector(".map-panel");
    const legend = document.querySelector(".map-legend");
    const attribution = node("geo-city");
    if (dark()) {
      node("geo-dock-legend").append(legend);
      node("geo-status").append(attribution);
    } else {
      mapPanel.append(legend);
      const actions = mapPanel.querySelector(".panel-header .actions");
      actions.prepend(attribution);
    }
  }

  /* Console：M3 同一个瓦片预览和缓存面板在两种主题间移动。 */
  function arrangeOffline() {
    const lower = document.querySelector(".offline-lower");
    const cache = node("offline-cache-panel");
    const preview = node("offline-preview");
    if (dark()) {
      document.querySelector(".offline-hud").append(cache);
      node("offline-dock-body").append(preview);
    } else {
      lower.append(preview, cache);
    }
    node("offline-dock-list").hidden = !dark() || node("offline-task-dock").dataset.preview !== "true";
  }

  function offlinePreview(show) {
    const dock = node("offline-task-dock");
    dock.dataset.preview = String(show);
    node("offline-dock-list").hidden = !dark() || !show;
    if (dark() && show) {
      toggleDock("offline", true);
      node("offline-dock-body").scrollTop = 0;
      node("offline-dock-list").focus({preventScroll: true});
    }
  }

  function toggleDock(name, expanded) {
    const button = node(name + "-dock-toggle");
    if (button.getAttribute("aria-expanded") === String(expanded)) return;
    button.setAttribute("aria-expanded", String(expanded));
    button.setAttribute("aria-label", expanded ? "折叠底部面板" : "展开底部面板");
    button.closest(".console-dock").dataset.collapsed = String(!expanded);
    button.textContent = expanded ? "折叠" : "展开";
    if (dark()) repaint();
  }

  function bindDock(name) {
    const button = node(name + "-dock-toggle");
    button.addEventListener("click", () => toggleDock(name, button.getAttribute("aria-expanded") === "false"));
  }

  function geoStatus(bounds, text) {
    const format = (value) => value.toFixed(5);
    node("geo-viewport").textContent = bounds.slice(0, 2).map(format).join(", ") + " → " +
      bounds.slice(2).map(format).join(", ");
    node("geo-status-hits").textContent = text || "等待空间查询";
  }

  function sceneInsets(canvas) {
    if (!dark()) return {};
    const scene = canvas.closest(".cockpit");
    if (!scene) return {};
    const dock = scene.querySelector(".console-dock");
    if (getComputedStyle(dock).position !== "absolute") return {};
    const hud = scene.querySelector(".geo-inspector, .offline-hud");
    return {right: hud.offsetWidth + 24, bottom: dock.offsetHeight + 24, top: 20};
  }

  return {dark, init, syncDatabase, geoStatus, sceneInsets, toggleDock, offlinePreview};
})();
```

### index.html 变更

```diff
--- M3/web/index.html
+++ M4/web/index.html
@@ -410,4 +410,6 @@
               <div class="canvas-frame">
                 <canvas id="storage-chart" width="760" height="200" role="img" aria-label="数据库、离线地图包和缓存的占用趋势"></canvas>
+                <!-- Console：M4 存储趋势按悬停时间展示各序列的值。 -->
+                <div class="chart-tooltip" id="storage-tooltip" hidden></div>
               </div>
               <ul class="storage-legend" id="storage-legend"></ul>
```

### app.js 变更

```diff
--- M3/web/app.js
+++ M4/web/app.js
@@ -1188,10 +1188,12 @@
   ctx.beginPath();
   for (const {x, y} of trend.points) ctx.lineTo(x, y);
-  ctx.strokeStyle = token("primary");
+  /* Console：M4 主曲线与悬停点使用同一套主题令牌。 */
+  const series = token("chart-series") || token("primary");
+  ctx.strokeStyle = series;
   ctx.lineWidth = Number(token("chart-line-width"));
   ctx.stroke();
   const point = trend.points[trend.hover ?? -1];
   if (!point) return;
-  ctx.fillStyle = token("primary");
+  ctx.fillStyle = series;
   ctx.beginPath();
   ctx.arc(point.x, point.y, Number(token("chart-point-radius")), 0, Math.PI * 2);
@@ -1364,5 +1366,8 @@
     if (state.view === "geo") drawGeo(geoPreview.box, geoPreview.rows);
     if (state.view === "offline") window.NavOffline.redraw();
-    if (state.view === "perf") drawTrend();
+    if (state.view === "perf") {
+      drawTrend();
+      window.NavMaintenance.redrawStorage();
+    }
   });
   for (const node of document.querySelectorAll("[data-icon]")) node.append(icon(node.dataset.icon));
```

### maintenance.js 变更

```diff
--- M3/web/maintenance.js
+++ M4/web/maintenance.js
@@ -4,10 +4,11 @@
   let sources = [];
   let snapshots = [];
+  let storageHover = null;
   let migrating = false;
   let listing = false;
   const series = [
-    ["db_bytes", "数据库", "primary"],
-    ["pack_bytes", "离线包", "map-hit"],
-    ["cache_bytes", "缓存", "text-secondary"],
+    ["db_bytes", "数据库", "primary", "chart-series"],
+    ["pack_bytes", "离线包", "map-hit", "chart-pack"],
+    ["cache_bytes", "缓存", "text-secondary", "chart-cache"],
   ];
 
@@ -128,4 +129,6 @@
   function drawStorage() {
     const canvas = $("storage-chart");
+    const tooltip = $("storage-tooltip");
+    tooltip.hidden = true;
     const {clientWidth: width, clientHeight: height} = canvas;
     if (!width || !height || !snapshots.length) return;
@@ -145,4 +148,7 @@
     const x = (time) => last === first ? (left + right) / 2 : left + (right - left) * (time - first) / (last - first);
     const y = (value) => bottom - (bottom - top) * value / max;
+    const dark = NavConsole.dark();
+    const dash = Number(token("chart-grid-dash"));
+    if (dark) ctx.setLineDash([dash, dash]);
     ctx.strokeStyle = token("chart-grid");
     ctx.lineWidth = Number(token("chart-grid-width"));
@@ -156,8 +162,13 @@
       canvasText(ctx, bytes(value), left - 8, position + 4, "right");
     }
+    ctx.setLineDash([]);
     canvasText(ctx, timeLabel(first), x(first), height - 5, first === last ? "center" : "left");
     if (first !== last) canvasText(ctx, timeLabel(last), right, height - 5, "right");
-    for (const [key, , color] of series) {
-      ctx.strokeStyle = ctx.fillStyle = token(color);
+    /* Console：M4 暗色趋势仅突出实际悬停时间点，沿用采样值与比例尺。 */
+    const sample = !dark ? snapshots.at(-1) : storageHover === null ? null :
+      snapshots.reduce((closest, current) =>
+        Math.abs(x(current.time) - storageHover) < Math.abs(x(closest.time) - storageHover) ? current : closest);
+    for (const [key, , color, consoleColor] of series) {
+      ctx.strokeStyle = ctx.fillStyle = token(consoleColor) || token(color);
       ctx.lineWidth = Number(token("chart-line-width"));
       ctx.beginPath();
@@ -167,8 +178,16 @@
       });
       ctx.stroke();
-      const end = snapshots.at(-1);
-      ctx.beginPath();
-      ctx.arc(x(end.time), y(end[key]), Number(token("chart-point-radius")), 0, Math.PI * 2);
-      ctx.fill();
+      if (sample) {
+        ctx.beginPath();
+        ctx.arc(x(sample.time), y(sample[key]), Number(token("chart-point-radius")), 0, Math.PI * 2);
+        ctx.fill();
+      }
+    }
+    if (dark && sample) {
+      tooltip.replaceChildren(element("strong", timeLabel(sample.time), "mono"),
+        ...series.map(([key, label]) => element("div", label + " · " + bytes(sample[key]), "mono")));
+      tooltip.hidden = false;
+      tooltip.style.left = canvas.offsetLeft + Math.max(0, Math.min(x(sample.time) + 8, width - tooltip.offsetWidth)) + "px";
+      tooltip.style.top = canvas.offsetTop + top + "px";
     }
   }
@@ -198,7 +217,17 @@
       button.addEventListener("click", () => selectView(destination));
     }
-    new ResizeObserver(drawStorage).observe($("storage-chart"));
-  }
-
-  return {bind, open, showStorage};
+    const chart = $("storage-chart");
+    chart.addEventListener("pointermove", (event) => {
+      if (!NavConsole.dark()) return;
+      storageHover = event.clientX - chart.getBoundingClientRect().left;
+      drawStorage();
+    });
+    chart.addEventListener("pointerleave", () => {
+      storageHover = null;
+      drawStorage();
+    });
+    new ResizeObserver(drawStorage).observe(chart);
+  }
+
+  return {bind, open, showStorage, redrawStorage: drawStorage};
 })();
```

### 自查结果

- 每阶段快照保留全部原有 HTML id 和七个视图。独立与运行副本的源码一致，JS 语法检查通过。
- 阶段浏览器验收覆盖七视图切换、主题回退和本阶段入口。外部网络请求被阻断，无控制台异常。
- 统计条使用透明背景。请求与存储趋势读取实际样本。存储图悬停可查看同一时刻的数据库、离线地图包和缓存大小。请求日志保留 HTTP 语义状态。

## M5 其余页面与打磨

改动文件为 `web/console.css`、`web/app.js`、`web/maintenance.css`。

### console.css 全文

```css
/* Console：M1 暗色设计令牌。浅色由原始样式提供。 */
:root[data-theme="dark"] {
  color-scheme: dark;
  --bg-scene: #070B0E;
  --bg-workspace: #0D1116;
  --bg-panel: rgba(18, 24, 31, .82);
  --bg-panel-solid: #12181F;
  --hairline: rgba(255, 255, 255, .07);
  --hairline-strong: rgba(255, 255, 255, .12);
  --text-primary: rgba(235, 240, 245, .94);
  --text-secondary: rgba(213, 224, 233, .60);
  --text-tertiary: rgba(213, 224, 233, .36);
  --primary: #4F46E5;
  --primary-bright: #818CF8;
  --primary-subtle: rgba(79, 70, 229, .16);
  --success: #34D399;
  --warning: #FBBF24;
  --error: #F87171;
  --radius-panel: 10px;
  --radius-control: 6px;
  --blur-hud: blur(14px) saturate(130%);
  --shadow-hud: 0 12px 32px rgba(0, 0, 0, .32);

  --bg-page: var(--bg-workspace);
  --surface: var(--bg-panel-solid);
  --surface-muted: #10161D;
  --surface-toolbar: #171F28;
  --border: var(--hairline-strong);
  --border-light: var(--hairline);
  --hover-bg: rgba(255, 255, 255, .04);
  --badge-bg: #212B37;
  --badge-text: #BAC8D5;
  --sidebar-bg: #0A0F13;
  --sidebar-item-active: #1C2530;
  --sidebar-line: var(--hairline-strong);
  --sidebar-text: var(--text-secondary);
  --sidebar-text-active: var(--text-primary);
  --sidebar-marker: var(--primary-bright);
  --success-bg: #122B29;
  --warning-bg: #332917;
  --error-bg: #352226;
  --info: #8EB7FF;
  --shadow-focus: 0 0 0 3px rgba(79, 70, 229, .25);
  --backdrop: rgba(4, 7, 10, .72);
  --shadow-popover: var(--shadow-hud);
  --radius-card: var(--radius-panel);
  --size-control: 32px;
  --size-topline: 44px;
  --layout-sidebar: 64px;
  --rail-expanded: 208px;
  --console-top: rgba(13, 17, 22, .94);
  --console-input: #10161D;
  --console-hud-highlight: inset 0 1px 0 var(--hairline-strong);
  --map-ground: var(--bg-scene);
  --map-field: #0D1417;
  --map-grid: rgba(255, 255, 255, .05);
  --map-edge: #4D606D;
  --map-road: #485764;
  --map-building: #293541;
  --map-water: #173542;
  --map-water-label: #83B5C3;
  --map-polygon: #24313C;
  --map-hit: var(--primary-bright);
  --map-overlay: var(--bg-panel);
  --chart-grid: rgba(255, 255, 255, .05);
}

.topline .console-top-actions { min-width: 0; flex-wrap: nowrap; gap: var(--space-3); }
#topline-database { overflow: hidden; text-overflow: ellipsis; white-space: nowrap; }
.theme-toggle { gap: var(--space-1); white-space: nowrap; }
.theme-toggle::before { content: "◐"; font-size: var(--text-section); line-height: 1; }

[data-theme="dark"] .topline {
  min-height: var(--size-topline);
  background: var(--console-top);
  border-color: var(--hairline);
}
[data-theme="dark"] a:not(.button, .brand) { color: var(--primary-bright); }
[data-theme="dark"] .panel { background: var(--bg-panel-solid); border-color: var(--hairline); box-shadow: none; }
[data-theme="dark"] :is(input, select, textarea):not(.sql-editor) { background: var(--console-input); }
[data-theme="dark"] :is(.button, input:not([type="checkbox"]), select, textarea) { border-radius: var(--radius-control); }
[data-theme="dark"] :is(input:not([type="checkbox"]), select) { min-height: var(--size-control); }
[data-theme="dark"] .button { transition: none; }
[data-theme="dark"] .button.primary { color: var(--primary-text-on); }
[data-theme="dark"] .danger { color: var(--error); }
[data-theme="dark"] :is(dialog, .toast) { background: var(--bg-panel-solid); border-color: var(--hairline-strong); }
[data-theme="dark"] .text-button:not(:disabled):hover { color: var(--primary-bright); }

/* Console：M1 展开侧栏覆盖工作区边缘，图标与主视图的位置保持固定。 */
@media (min-width: 761px) {
  [data-theme="dark"] .rail {
    z-index: 40;
    width: var(--layout-sidebar);
    overflow-x: hidden;
    overflow-y: auto;
    scrollbar-width: none;
    border-right: var(--border-size) solid var(--hairline);
  }
  [data-theme="dark"] .rail:is(:hover, :focus-within) { width: var(--rail-expanded); box-shadow: var(--shadow-hud); }
  [data-theme="dark"] .rail :is(.brand, .nav-group, .rail-footer) {
    width: calc(var(--rail-expanded) - 2 * var(--space-3) - var(--border-size));
  }
  [data-theme="dark"] .rail nav { width: calc(var(--layout-sidebar) - 2 * var(--space-3) - var(--border-size)); }
  [data-theme="dark"] .rail:is(:hover, :focus-within) nav { width: auto; }
  [data-theme="dark"] .rail:not(:hover, :focus-within) .nav { width: calc(var(--layout-sidebar) - 2 * var(--space-3) - var(--border-size)); }
  [data-theme="dark"] .rail .brand { padding-inline: var(--space-1); }
  [data-theme="dark"] .rail .brand-label, [data-theme="dark"] .rail .nav-label,
  [data-theme="dark"] .rail .nav-group > p { opacity: 0; white-space: nowrap; transition: opacity 160ms ease; }
  [data-theme="dark"] .rail:is(:hover, :focus-within) :is(.brand-label, .nav-label, .nav-group > p) { opacity: 1; }
  [data-theme="dark"] .rail .rail-footer > span:last-child { position: absolute; width: 1px; height: 1px; overflow: hidden; clip-path: inset(50%); }
}

@media (max-width: 760px) {
  [data-theme="dark"] .rail { border-bottom: var(--border-size) solid var(--hairline); }
  [data-theme="dark"] .rail nav { grid-template-columns: repeat(7, minmax(0, 1fr)); gap: var(--space-1); }
  [data-theme="dark"] .rail .nav { justify-content: center; padding-inline: 0; }
  [data-theme="dark"] .rail .nav-label { position: absolute; width: 1px; height: 1px; overflow: hidden; clip-path: inset(50%); }
  .topline .console-top-actions { gap: var(--space-1); }
  #topline-database { max-width: 13ch; }
}
@media (max-width: 460px) {
  .console-top-actions .status { display: none; }
  .theme-label { display: none; }
}
@media (prefers-reduced-motion: reduce) {
  [data-theme="dark"] *, [data-theme="dark"] *::before, [data-theme="dark"] *::after {
    animation: none !important;
    transition: none !important;
  }
}

/* Console：M2 场景、透明操作区与有边界的底部命中面板。 */
.console-dock-toggle, .console-map-status { display: none; }
[data-theme="dark"] .cockpit {
  --cockpit-gap: 16px;
  --cockpit-side: 288px;
  --cockpit-dock: 200px;
  --cockpit-dock-folded: 40px;
  --cockpit-current-dock: var(--cockpit-dock);
  position: relative;
  isolation: isolate;
  min-width: 0;
  background: var(--bg-scene);
  border-radius: var(--radius-panel);
}
[data-theme="dark"] .cockpit:has(.console-dock[data-collapsed="true"]) {
  --cockpit-current-dock: var(--cockpit-dock-folded);
}
[data-theme="dark"] .cockpit .console-hud {
  z-index: 10;
  background: var(--bg-panel);
  border: var(--border-size) solid var(--hairline-strong);
  border-radius: var(--radius-panel);
  box-shadow: var(--console-hud-highlight), var(--shadow-hud);
  backdrop-filter: var(--blur-hud);
  pointer-events: auto;
}
[data-theme="dark"] .cockpit .console-dock-toggle { display: inline-flex; }
[data-theme="dark"] .cockpit .console-dock {
  display: flex;
  flex-direction: column;
  height: var(--cockpit-current-dock);
  min-width: 0;
}
[data-theme="dark"] .console-dock .panel-header {
  min-height: var(--cockpit-dock-folded);
  flex: 0 0 auto;
  padding: var(--space-1) var(--space-3);
}
[data-theme="dark"] .console-dock .panel-header .button { min-height: 28px; height: 28px; }
[data-theme="dark"] .console-dock :is(#geo-result, .console-dock-body) {
  flex: 1 1 auto;
  min-height: 0;
  max-height: none;
  overflow: auto;
  background: var(--bg-panel-solid);
}
[data-theme="dark"] .console-dock[data-collapsed="true"] :is(#geo-result, .console-dock-body, #geo-dock-legend) { display: none; }
[data-theme="dark"] .cockpit #geo-result > .table-empty { display: none; }
[data-theme="dark"] .cockpit :is(#geo-result thead, #geo-result table) { background: var(--bg-panel-solid); }
[data-theme="dark"] .cockpit #geo-result tbody tr[aria-current="true"] { background: var(--primary-subtle); }
[data-theme="dark"] .cockpit #geo-result tbody tr:focus-visible { outline: 1px solid var(--primary-bright); outline-offset: -1px; }
#geo-result tbody tr[data-geo-hit] { cursor: pointer; }
[data-theme="light"] #geo-result tbody tr[aria-current="true"] { background: var(--primary-subtle); }

[data-theme="dark"] .cockpit :is(.map-panel, .offline-map-panel, .map-panel.map-dark, .offline-map-panel.map-dark) {
  background: var(--bg-scene);
  border: 0;
}
[data-theme="dark"] .cockpit .map-panel > .panel-header { display: none; }
[data-theme="dark"] .cockpit :is(.map-frame, .offline-map-wrap) { background: var(--bg-scene); }
[data-theme="dark"] .cockpit .map-tools { z-index: 20; }
[data-theme="dark"] .cockpit .map-tools .button { background: var(--bg-panel-solid); border-color: var(--hairline-strong); }
[data-theme="dark"] .cockpit .map-tools .button[aria-pressed="true"] { border-color: var(--primary-bright); color: var(--primary-bright); }
[data-theme="dark"] .cockpit .map-tools .button:hover { background: var(--surface-toolbar); }
[data-theme="dark"] .cockpit .map-empty,
[data-theme="dark"] .cockpit #geo-map.map-movable ~ .map-empty {
  top: 50%;
  bottom: auto;
  transform: translate(-50%, -50%);
  background: var(--bg-panel);
  color: var(--text-secondary);
  border-color: var(--hairline);
  pointer-events: none;
}
[data-theme="dark"] .cockpit #geo-dock-legend { margin-right: auto; min-width: 0; }
[data-theme="dark"] .cockpit #geo-dock-legend .map-legend {
  padding: 0;
  border: 0;
  gap: var(--space-3);
  background: transparent;
}
[data-theme="dark"] .console-map-status {
  display: grid;
  min-width: 0;
  gap: var(--space-1);
  padding: var(--space-2) var(--space-3);
  font-size: var(--text-meta);
}
[data-theme="dark"] .console-map-status > div {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: var(--space-2);
}
[data-theme="dark"] #geo-viewport { color: var(--text-primary); overflow-wrap: anywhere; }
[data-theme="dark"] #geo-city { font-size: var(--text-meta); }

@media (min-width: 1000px) {
  [data-theme="dark"] .cockpit {
    display: block;
    overflow: hidden;
    min-height: 552px;
    height: calc(100dvh - var(--size-topline) - 104px);
  }
  [data-theme="dark"] .cockpit :is(.map-panel, .offline-map-panel) { position: absolute; inset: 0; z-index: 0; }
  [data-theme="dark"] .cockpit :is(.map-frame, .offline-map-wrap) { position: absolute; inset: 0; }
  [data-theme="dark"] .cockpit :is(#geo-map, #offline-map) { width: 100%; height: 100%; aspect-ratio: auto; }
  [data-theme="dark"] .cockpit .map-tools { top: var(--cockpit-gap); right: calc(var(--cockpit-side) + 2 * var(--cockpit-gap)); }
  [data-theme="dark"] .cockpit .console-map-status { position: absolute; top: var(--cockpit-gap); left: var(--cockpit-gap); pointer-events: none; }
  [data-theme="dark"] .cockpit .geo-inspector {
    position: absolute;
    top: var(--cockpit-gap);
    right: var(--cockpit-gap);
    width: var(--cockpit-side);
    max-height: calc(100% - var(--cockpit-current-dock) - 3 * var(--cockpit-gap));
    overflow: auto;
  }
  [data-theme="dark"] .cockpit .console-dock { position: absolute; inset: auto var(--cockpit-gap) var(--cockpit-gap); }
  [data-theme="dark"] .cockpit #geo-map.map-movable ~ .map-empty {
    left: calc((100% - var(--cockpit-side)) / 2);
    top: calc((100% - var(--cockpit-current-dock)) / 2);
  }
  [data-theme="dark"] .cockpit .map-poi-detail {
    right: calc(var(--cockpit-side) + 2 * var(--cockpit-gap));
    bottom: calc(var(--cockpit-current-dock) + 2 * var(--cockpit-gap));
  }
}
@media (max-width: 999px) {
  [data-theme="dark"] .cockpit { display: grid; grid-template-columns: minmax(0, 1fr); gap: var(--space-2); }
  [data-theme="dark"] .cockpit :is(.console-hud, .offline-hud) { margin-inline: var(--space-2); }
  [data-theme="dark"] .cockpit .console-dock { margin-bottom: var(--space-2); }
}
@media (max-width: 600px) {
  [data-theme="dark"] .cockpit #geo-dock-legend { display: none; }
}

/* Console：M3 下载控制舱复用地图 HUD，预览与任务共用 Dock。 */
.offline-hud { display: contents; }
.console-job-action > .icon { display: none; }
[data-theme="dark"] .offline-lower { display: none; }
[data-theme="dark"] .offline-hud {
  display: grid;
  align-content: start;
  grid-auto-rows: max-content;
  gap: var(--space-2);
  min-width: 0;
}
[data-theme="dark"] #offline-cache-facts > div { min-height: 32px; gap: var(--space-2); }
[data-theme="dark"] #offline-cache-facts > div > dd { font-size: var(--text-meta); }
[data-theme="dark"] #offline-task-dock:not([data-preview="true"]) #offline-preview,
[data-theme="dark"] #offline-task-dock[data-preview="true"] #offline-packs { display: none; }
[data-theme="dark"] #offline-preview { background: transparent; border: 0; }
[data-theme="dark"] #offline-preview .offline-tile-layout { grid-template-columns: minmax(0, 144px) minmax(0, 1fr); }
[data-theme="dark"] #offline-summary .metric { min-height: 58px; }
[data-theme="dark"] #offline-summary .metric { padding-block: var(--space-2); }
[data-theme="dark"] #offline-summary .metric em { display: none; }
[data-theme="dark"] .offline-queue .pack-row {
  grid-template-columns: minmax(0, 1fr) minmax(0, .9fr) minmax(0, 1fr);
  padding-block: var(--space-2);
}
[data-theme="dark"] .offline-queue .pack-row .actions { gap: var(--space-1); }
[data-theme="dark"] .offline-queue .pack-progress progress {
  height: 8px;
  border: 0;
  border-radius: 4px;
  overflow: hidden;
  accent-color: var(--primary);
  background: var(--surface-toolbar);
}
[data-theme="dark"] .offline-queue progress::-webkit-progress-bar { background: var(--surface-toolbar); border-radius: 4px; }
[data-theme="dark"] .offline-queue progress::-webkit-progress-value { background: var(--primary); border-radius: 4px; }
[data-theme="dark"] .offline-queue progress::-moz-progress-bar { background: var(--primary); border-radius: 4px; }
[data-theme="dark"] .console-job-action { width: var(--size-control); padding-inline: 0; }
[data-theme="dark"] .console-job-action > .icon { display: inline-block; }
[data-theme="dark"] .console-job-action > span { position: absolute; width: 1px; height: 1px; overflow: hidden; clip-path: inset(50%); }
[data-theme="dark"] #offline-create.console-downloading {
  background: linear-gradient(to right, var(--primary-hover) var(--job-progress), var(--primary) var(--job-progress));
}
[data-theme="dark"] .offline-workbench .offline-map-footer { background: var(--bg-panel-solid); color: var(--text-secondary); border-color: var(--hairline); }

@media (min-width: 1000px) {
  [data-theme="dark"] .offline-workbench.cockpit { height: calc(100dvh - var(--size-topline) - 183px); }
  [data-theme="dark"] .offline-workbench .offline-hud {
    position: absolute;
    z-index: 10;
    inset: var(--cockpit-gap) var(--cockpit-gap) calc(var(--cockpit-current-dock) + 2 * var(--cockpit-gap)) auto;
    width: var(--cockpit-side);
    overflow: auto;
    scrollbar-width: thin;
    pointer-events: none;
  }
  [data-theme="dark"] .offline-workbench .offline-map-panel > .panel-header {
    position: absolute;
    z-index: 1;
    top: var(--cockpit-gap);
    left: var(--cockpit-gap);
    min-height: 0;
    background: var(--bg-panel-solid);
    border: var(--border-size) solid var(--hairline);
    border-radius: var(--radius-control);
    padding: 0 var(--space-2);
  }
  [data-theme="dark"] .offline-workbench .offline-map-panel > .panel-header .pill { display: none; }
  [data-theme="dark"] .offline-workbench .offline-map-footer {
    position: absolute;
    inset: auto calc(var(--cockpit-side) + 2 * var(--cockpit-gap)) calc(var(--cockpit-current-dock) + 2 * var(--cockpit-gap)) var(--cockpit-gap);
    pointer-events: none;
  }
  [data-theme="dark"] .offline-workbench .offline-map-footer a { pointer-events: auto; }
}
@media (max-width: 999px) {
  [data-theme="dark"] .offline-workbench #offline-map { height: auto; aspect-ratio: var(--map25d-offline-aspect); }
  [data-theme="dark"] .offline-workbench :is(.offline-hud .console-hud, .offline-map-panel) { margin-inline: 0; }
}
@media (max-width: 520px) {
  [data-theme="dark"] .offline-queue .pack-row { grid-template-columns: minmax(0, 1fr); }
  [data-theme="dark"] .offline-queue .pack-row .actions { grid-column: 1; }
}

/* Console：M4 指标条、双趋势与紧凑日志。 */
:root[data-theme="dark"] {
  --chart-series: var(--primary-bright);
  --chart-pack: #5EB5BC;
  --chart-cache: #8392A1;
}
[data-theme="dark"] .performance-grid.workbench {
  background: transparent;
  border: 0;
  gap: var(--space-3);
}
[data-theme="dark"] #perf-summary {
  background: transparent;
  border: 0;
  margin-bottom: var(--space-1);
}
[data-theme="dark"] #perf-summary .metric {
  min-width: 0;
  background: transparent;
  border-color: var(--hairline);
  padding-block: var(--space-2);
}
[data-theme="dark"] #perf-summary .metric strong { font-size: 24px; font-weight: 600; font-family: var(--font-mono); }
[data-theme="dark"] #perf-summary .metric .icon { color: var(--text-secondary); }
[data-theme="dark"] .performance-grid > .panel {
  min-width: 0;
  border: var(--border-size) solid var(--hairline) !important;
  border-radius: var(--radius-panel);
}
[data-theme="dark"] .performance-grid :is(#trend-chart, #storage-chart) { background: transparent; }
[data-theme="dark"] .performance-grid .chart-tooltip {
  background: var(--bg-panel);
  border-color: var(--hairline-strong);
  border-radius: var(--radius-control);
  backdrop-filter: var(--blur-hud);
  box-shadow: var(--console-hud-highlight), var(--shadow-hud);
}
[data-theme="dark"] #space-facts > div { min-height: 32px; }
[data-theme="dark"] #space-facts dd { font-family: var(--font-mono); }
[data-theme="dark"] #perf-table td { height: 34px; }
[data-theme="dark"] .storage-legend [data-series="db_bytes"]::before { background: var(--chart-series); }
[data-theme="dark"] .storage-legend [data-series="pack_bytes"]::before { background: var(--chart-pack); }
[data-theme="dark"] .storage-legend [data-series="cache_bytes"]::before { background: var(--chart-cache); }
@media (max-width: 480px) {
  [data-theme="dark"] #perf-summary .metric strong { font-size: 20px; }
}

/* Console：M5 复用密集工作台布局，统一材料、编辑器与空态。 */
:root[data-theme="dark"] {
  --editor-bg: #141A20;
  --editor-text: #E7EDF4;
  --editor-gutter-text: #A2ACBA;
  --editor-divider: #303B48;
  --editor-keyword: #A5ADFF;
  --editor-string: #FBBF24;
  --editor-comment: #8E99AA;
  --editor-selection: rgba(129, 140, 248, .22);
  --size-empty-icon: 24px;
}
[data-theme="dark"] .table-scroll { background: var(--bg-panel-solid); }
[data-theme="dark"] .table-scroll th { border-bottom-color: var(--hairline-strong); }
[data-theme="dark"] .table-scroll td { border-bottom-color: var(--hairline); }
[data-theme="dark"] .table-scroll tbody tr:hover,
[data-theme="dark"] .table-scroll tbody tr:focus-within { background: var(--hover-bg); }
[data-theme="dark"] .table-scroll tbody tr[aria-current="true"]:is(:hover, :focus-within) { background: var(--primary-subtle); }
[data-theme="dark"] .workbench :is(.inspector, .table-panel, .sql-pane) { box-shadow: none; }
[data-theme="dark"] .table-empty { font-size: var(--text-body); color: var(--text-secondary); }
[data-theme="dark"] .table-empty > .icon { color: var(--text-secondary); }
[data-theme="dark"] .console-top-actions .status[data-state="error"] .indicator,
[data-theme="dark"] body:has(.status[data-state="error"]) .rail-footer .indicator { background: var(--error); }
[data-theme="dark"] #geo-dock-toggle, [data-theme="dark"] #offline-dock-toggle { flex: none; }
@media (max-width: 460px) {
  [data-theme="dark"] .cockpit .panel-header { flex-wrap: nowrap; }
  [data-theme="dark"] .cockpit .console-dock .panel-header .actions { min-width: 0; flex-wrap: nowrap; }
  [data-theme="dark"] .cockpit .console-dock .panel-header .muted { overflow: hidden; text-overflow: ellipsis; white-space: nowrap; }
  [data-theme="dark"] .offline-map-panel .panel-header h2 { white-space: nowrap; }
}
```

### console.js 全文

```javascript
/* Console：M1 主题持久化与工作区身份。 */
window.NavConsole = (() => {
  "use strict";

  const root = document.documentElement;
  const themeKey = "navstore-theme";
  const node = (id) => document.getElementById(id);
  const dark = () => root.dataset.theme === "dark";
  let repaint = () => {};

  try {
    root.dataset.theme = localStorage.getItem(themeKey) === "light" ? "light" : "dark";
  } catch {
    root.dataset.theme = "dark";
  }

  function syncDatabase() {
    const name = node("rail-database").textContent;
    const badge = node("topline-database");
    badge.textContent = name;
    badge.title = name;
    document.querySelector(".rail-footer").title = "本机 SQLite · " + name;
  }

  function init(redraw) {
    repaint = redraw;
    const button = node("theme-toggle");
    const sync = () => {
      button.setAttribute("aria-pressed", String(dark()));
      button.querySelector(".theme-label").textContent = dark() ? "深色" : "浅色";
    };
    syncDatabase();
    sync();
    arrangeGeo();
    arrangeOffline();
    bindDock("geo");
    bindDock("offline");
    node("offline-dock-list").addEventListener("click", () => {
      offlinePreview(false);
      node("offline-packs").focus();
    });
    button.addEventListener("click", () => {
      root.dataset.theme = dark() ? "light" : "dark";
      try { localStorage.setItem(themeKey, root.dataset.theme); } catch {}
      sync();
      arrangeGeo();
      arrangeOffline();
      redraw();
    });
  }

  /* Console：M2 HUD 的内容在两种布局间复用，保留原有图例和归属。 */
  function arrangeGeo() {
    const mapPanel = document.querySelector(".map-panel");
    const legend = document.querySelector(".map-legend");
    const attribution = node("geo-city");
    if (dark()) {
      node("geo-dock-legend").append(legend);
      node("geo-status").append(attribution);
    } else {
      mapPanel.append(legend);
      const actions = mapPanel.querySelector(".panel-header .actions");
      actions.prepend(attribution);
    }
  }

  /* Console：M3 同一个瓦片预览和缓存面板在两种主题间移动。 */
  function arrangeOffline() {
    const lower = document.querySelector(".offline-lower");
    const cache = node("offline-cache-panel");
    const preview = node("offline-preview");
    if (dark()) {
      document.querySelector(".offline-hud").append(cache);
      node("offline-dock-body").append(preview);
    } else {
      lower.append(preview, cache);
    }
    node("offline-dock-list").hidden = !dark() || node("offline-task-dock").dataset.preview !== "true";
  }

  function offlinePreview(show) {
    const dock = node("offline-task-dock");
    dock.dataset.preview = String(show);
    node("offline-dock-list").hidden = !dark() || !show;
    if (dark() && show) {
      toggleDock("offline", true);
      node("offline-dock-body").scrollTop = 0;
      node("offline-dock-list").focus({preventScroll: true});
    }
  }

  function toggleDock(name, expanded) {
    const button = node(name + "-dock-toggle");
    if (button.getAttribute("aria-expanded") === String(expanded)) return;
    button.setAttribute("aria-expanded", String(expanded));
    button.setAttribute("aria-label", expanded ? "折叠底部面板" : "展开底部面板");
    button.closest(".console-dock").dataset.collapsed = String(!expanded);
    button.textContent = expanded ? "折叠" : "展开";
    if (dark()) repaint();
  }

  function bindDock(name) {
    const button = node(name + "-dock-toggle");
    button.addEventListener("click", () => toggleDock(name, button.getAttribute("aria-expanded") === "false"));
  }

  function geoStatus(bounds, text) {
    const format = (value) => value.toFixed(5);
    node("geo-viewport").textContent = bounds.slice(0, 2).map(format).join(", ") + " → " +
      bounds.slice(2).map(format).join(", ");
    node("geo-status-hits").textContent = text || "等待空间查询";
  }

  function sceneInsets(canvas) {
    if (!dark()) return {};
    const scene = canvas.closest(".cockpit");
    if (!scene) return {};
    const dock = scene.querySelector(".console-dock");
    if (getComputedStyle(dock).position !== "absolute") return {};
    const hud = scene.querySelector(".geo-inspector, .offline-hud");
    return {right: hud.offsetWidth + 24, bottom: dock.offsetHeight + 24, top: 20};
  }

  return {dark, init, syncDatabase, geoStatus, sceneInsets, toggleDock, offlinePreview};
})();
```

### app.js 变更

```diff
--- M4/web/app.js
+++ M5/web/app.js
@@ -1378,4 +1378,6 @@
   $("sql-result").replaceChildren(emptyState("运行 SQL 后在此显示结果。"));
   $("geo-result").replaceChildren(emptyState("查询后在此显示记录。"));
+  /* Console：M5 初始离线状态采用与其他工作区相同的空态组件。 */
+  $("offline-packs").replaceChildren(emptyState("加载离线包列表中。"));
   const trendEmpty = emptyState("暂无请求样本。");
   trendEmpty.classList.add("chart-empty");
```

### 自查结果

- 每阶段快照保留全部原有 HTML id 和七个视图。独立与运行副本的源码一致，JS 语法检查通过。
- 阶段浏览器验收覆盖七视图切换、主题回退和本阶段入口。外部网络请求被阻断，无控制台异常。
- 数据表保持 36px 行高。SQL 编辑器显示深色令牌，并保留行号和高亮。核验 390px 下七个视图的页面宽度，单屏启用模糊的面板数量不超过六个。

## 集成回归

真实武汉数据上的深色浏览器验收覆盖地图与表格双向联动、框选估算、实际下载、瓦片预览、趋势悬停、主题持久化和移动端布局。浅色回归覆盖数据表 CRUD、事务回滚、SQL 与空间查询、原有 2.5D、离线包暂停续传和缓存确认。31 项 Python 自动化测试通过。
