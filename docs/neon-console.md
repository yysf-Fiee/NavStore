# NavStore 字体与 Neon Console SQL 高亮

## 修改文件

- `web/fonts/` 包含 Inter 4.1 和 JetBrains Mono 2.304 官方 WOFF2 与许可。
- `web/console.css` 包含字体、颜色和编辑器样式，生效副本在 `web/maintenance.css`。
- `web/app.js` 包含 tokenizer、编辑器接入和离线字体运行字节。
- `web/index.html` 在编辑器内加入当前行覆盖层。
- `work/ui-acceptance.cjs` 增加浏览器验收。

双击 `start.cmd` 启动 NavStore。浏览器需要的字体字节已包含在同源脚本里。以下代码摘录与项目中的实际运行代码一致，完整文件含 WOFF2 字节与现有工作台函数。

## 1. 字体声明与令牌

```css
/* Neon Console：系统安装字体为备用来源。本地 WOFF2 由 app.js 注册。 */
@font-face {
  font-family: "Inter";
  src: local("Inter Regular"), local("Inter-Regular");
  font-style: normal;
  font-weight: 400;
  font-display: swap;
}
@font-face {
  font-family: "Inter";
  src: local("Inter Medium"), local("Inter-Medium");
  font-style: normal;
  font-weight: 500;
  font-display: swap;
}
@font-face {
  font-family: "Inter";
  src: local("Inter SemiBold"), local("Inter-SemiBold");
  font-style: normal;
  font-weight: 600;
  font-display: swap;
}
@font-face {
  font-family: "JetBrains Mono";
  src: local("JetBrains Mono Regular"), local("JetBrainsMono-Regular");
  font-style: normal;
  font-weight: 400;
  font-display: swap;
}
@font-face {
  font-family: "JetBrains Mono";
  src: local("JetBrains Mono Medium"), local("JetBrainsMono-Medium");
  font-style: normal;
  font-weight: 500;
  font-display: swap;
}

/* Neon Console：共享字体与编辑器配色，不调整工作区网格。 */
:root {
  --font-sans: "Inter", "PingFang SC", "HarmonyOS Sans SC", "Microsoft YaHei", sans-serif;
  --font-mono: "JetBrains Mono", Consolas, monospace;
  --text-title: 24px;
  --text-metric: 24px;
  --editor-bg: #0A1017;
  --editor-panel: #0D141C;
  --editor-border: #22303D;
  --editor-text: #D8E2EC;
  --editor-gutter-text: #526577;
  --editor-current-line: #131D2A;
  --editor-selection: rgba(129, 140, 248, 0.14);
  --editor-caret: #818CF8;
  --editor-keyword: #A78BFA;
  --editor-function: #22D3EE;
  --editor-table: #4FD1C5;
  --editor-column: #7DD3FC;
  --editor-string: #A3E635;
  --editor-number: #F6C177;
  --editor-constant: #F472B6;
  --editor-comment: #536577;
  --editor-operator: #93A4B7;
  --editor-punct: #64788B;
  --editor-error: #FF6B6B;
}
```

```javascript
/* Neon Console：从同源应用脚本注册 WOFF2，沿用静态服务与 CSP。 */
function registerLocalFonts(assets) {
  if (!("FontFace" in window) || !document.fonts) return;
  for (const [family, weight, encoded] of assets) {
    try {
      const binary = Uint8Array.from(atob(encoded), (char) => char.charCodeAt(0));
      const face = new FontFace(family, binary, {style: "normal", weight, display: "swap"});
      document.fonts.add(face);
      face.loaded.then(() => {
        if (state.view === "sql") syncEditorViewport();
      }, () => document.fonts.delete(face));
    } catch {
      // The CSS stack still supplies installed fonts.
    }
  }
}
```

## 2. 逐字符 tokenizer 与着色

```javascript
/* Neon Console：词法扫描保留所有原始字符，标注阶段识别表、别名和函数。 */
const sqlKeywords = new Set((
  "SELECT FROM WHERE AS AND OR NOT IS IN BETWEEN LIKE GLOB REGEXP ESCAPE MATCH ISNULL NOTNULL " +
  "JOIN LEFT RIGHT FULL INNER OUTER CROSS NATURAL ON USING GROUP BY HAVING ORDER ASC DESC LIMIT OFFSET NULLS FIRST LAST " +
  "DISTINCT ALL UNION INTERSECT EXCEPT WITH RECURSIVE CASE WHEN THEN ELSE END " +
  "OVER PARTITION ROWS RANGE GROUPS PRECEDING FOLLOWING UNBOUNDED CURRENT ROW FILTER WITHIN WINDOW EXCLUDE TIES " +
  "EXPLAIN QUERY PLAN BEGIN COMMIT ROLLBACK TRANSACTION SAVEPOINT RELEASE " +
  "INSERT UPDATE DELETE CREATE DROP ALTER TABLE INDEX VIEW TRIGGER VALUES SET INTO DEFAULT CAST " +
  "PRIMARY FOREIGN KEY REFERENCES CONSTRAINT UNIQUE CHECK COLLATE AUTOINCREMENT TEMP TEMPORARY IF EXISTS " +
  "ADD RENAME RETURNING REPLACE CONFLICT DO NOTHING INDEXED VACUUM ANALYZE PRAGMA"
).split(" "));
const sqlFunctions = new Set((
  "COUNT SUM AVG MIN MAX TOTAL GROUP_CONCAT ROUND ABS LENGTH LOWER UPPER SUBSTR TRIM LTRIM RTRIM REPLACE " +
  "COALESCE IFNULL NULLIF CAST TYPEOF DATE TIME DATETIME STRFTIME JULIANDAY UNIXEPOCH RANDOM HEX QUOTE INSTR PRINTF " +
  "JSON JSON_EXTRACT ROW_NUMBER RANK DENSE_RANK NTILE LAG LEAD FIRST_VALUE LAST_VALUE NTH_VALUE"
).split(" "));
const sqlConstants = new Set("NULL TRUE FALSE CURRENT_DATE CURRENT_TIME CURRENT_TIMESTAMP".split(" "));
const sqlClauses = new Set("FROM WHERE GROUP HAVING ORDER LIMIT OFFSET UNION EXCEPT INTERSECT".split(" "));
const sqlTableClauses = new Set("FROM JOIN UPDATE INTO".split(" "));
const sqlOperators = new Set([">=", "<=", "<>", "!=", "==", "||", "<<", ">>", "->", "->>"]);
const isSqlDigit = (char) => char >= "0" && char <= "9";
const isSqlSpace = (char) => char !== undefined && /\s/.test(char);
const isSqlWordStart = (char) => char !== undefined && /[A-Za-z_\u0080-\uFFFF]/.test(char) && !isSqlSpace(char);
const isSqlWordPart = (char) => isSqlDigit(char) || char === "$" || isSqlWordStart(char);

function scanSql(source) {
  const tokens = [];
  let pos = 0;
  const digits = () => {
    while (isSqlDigit(source[pos])) {
      pos++;
      if (source[pos] === "_" && isSqlDigit(source[pos + 1])) pos++;
    }
  };
  const quoted = (quote) => {
    while (pos < source.length) {
      if (source[pos++] !== quote) continue;
      if (quote === "]" || source[pos] !== quote) break;
      pos++;
    }
  };
  while (pos < source.length) {
    const start = pos;
    const char = source[pos++];
    const next = source[pos];
    let type = "plain";

    if (isSqlSpace(char)) {
      type = "space";
      while (isSqlSpace(source[pos])) pos++;
    } else if (char === "-" && next === "-") {
      type = "comment";
      pos++;
      while (pos < source.length && source[pos] !== "\n" && source[pos] !== "\r") pos++;
    } else if (char === "/" && next === "*") {
      type = "comment";
      pos++;
      while (pos < source.length && !(source[pos] === "*" && source[pos + 1] === "/")) pos++;
      if (pos < source.length) pos += 2;
    } else if (char === "'" || ((char === "x" || char === "X") && next === "'")) {
      type = "string";
      if (char !== "'") pos++;
      quoted("'");
    } else if (char === '"' || char === "\x60" || char === "[") {
      type = "identifier";
      quoted(char === "[" ? "]" : char);
    } else if (isSqlDigit(char) || (char === "." && isSqlDigit(next))) {
      type = "number";
      if (char === "0" && (next === "x" || next === "X") && /[\da-f]/i.test(source[pos + 1] ?? "")) {
        pos++;
        while (/[\da-f_]/i.test(source[pos] ?? "")) pos++;
      } else {
        pos = start + (char === "." ? 1 : 0);
        digits();
        if (char !== "." && source[pos] === ".") {
          pos++;
          digits();
        }
        if (source[pos] === "e" || source[pos] === "E") {
          let exponent = pos + 1;
          if (source[exponent] === "+" || source[exponent] === "-") exponent++;
          if (isSqlDigit(source[exponent])) {
            pos = exponent;
            digits();
          }
        }
      }
    } else if (char === "?" || ("$:@".includes(char) && isSqlWordPart(next))) {
      type = "parameter";
      if (char === "?") digits();
      else {
        while (isSqlWordPart(source[pos])) pos++;
        if (char === "$") {
          while (source[pos] === ":" && source[pos + 1] === ":" && isSqlWordPart(source[pos + 2])) {
            pos += 2;
            while (isSqlWordPart(source[pos])) pos++;
          }
          if (source[pos] === "(") {
            const end = source.indexOf(")", pos + 1);
            if (end >= 0) pos = end + 1;
          }
        }
      }
    } else if (isSqlWordStart(char)) {
      type = "word";
      while (isSqlWordPart(source[pos])) pos++;
    } else if ("=<>!+-*/%|&~".includes(char)) {
      type = "operator";
      const pair = char + next;
      if (sqlOperators.has(pair)) pos += pair === "->" && source[pos + 1] === ">" ? 2 : 1;
    } else if ("(),;.".includes(char)) {
      type = "punct";
    }
    tokens.push({type, text: source.slice(start, pos)});
  }
  return tokens;
}

function sqlIdentifier(token) {
  if (token?.type === "word") return token.text.toUpperCase();
  if (token?.type !== "identifier") return null;
  const quote = token.text[0];
  const end = quote === "[" ? "]" : quote;
  const value = token.text.slice(1, token.text.endsWith(end) && token.text.length > 1 ? -1 : undefined);
  return (quote === "[" ? value : value.replaceAll(quote + quote, quote)).toUpperCase();
}

function highlightSql(source) {
  const tokens = scanSql(source);
  if (source.length > 50000) {
    for (const token of tokens) {
      if (token.type === "word" && sqlKeywords.has(token.text.toUpperCase())) token.kind = "keyword";
    }
    return tokens;
  }
  const significant = tokens.filter(({type}) => type !== "space" && type !== "comment");
  const names = new Set(), declarations = new Set();
  for (const [index, token] of significant.entries()) {
    if (token.type !== "word" || !sqlTableClauses.has(token.text.toUpperCase())) continue;
    let pos = index + 1;
    let next = significant[pos];
    if (!sqlIdentifier(next) || (next.type === "word" && sqlKeywords.has(sqlIdentifier(next)))) continue;
    declarations.add(next);
    while (significant[pos + 1]?.text === "." && sqlIdentifier(significant[pos + 2])) {
      pos += 2;
      next = significant[pos];
      declarations.add(next);
    }
    names.add(sqlIdentifier(next));
    let alias = significant[pos + 1];
    if (alias?.type === "word" && alias.text.toUpperCase() === "AS") alias = significant[pos + 2];
    const aliasName = sqlIdentifier(alias);
    if (aliasName && (alias.type === "identifier" || (!sqlKeywords.has(aliasName) && !sqlConstants.has(aliasName)))) {
      declarations.add(alias);
      names.add(aliasName);
    }
  }
  for (const [index, token] of significant.entries()) {
    const word = sqlIdentifier(token);
    if (token.type === "string") continue;
    const call = significant[index + 1]?.text === "(";
    let kind = "";
    if (declarations.has(token)) kind = "table";
    else if (token.type === "word" && call && sqlFunctions.has(word)) kind = "function";
    else if (token.type === "word" && sqlKeywords.has(word)) kind = "keyword";
    else if (token.type === "word" && sqlConstants.has(word)) kind = "constant";
    else if (word) {
      kind = significant[index - 1]?.text === "." ? "column" : names.has(word) ? "table" : call ? "function" : "column";
    } else if (["number", "operator", "punct"].includes(token.type)) kind = token.type;
    token.kind = kind;
  }
  return tokens;
}
```

## 3. 编辑器渲染、滚动与格式化

```html
                    <!-- Neon Console：当前行独立于文字覆盖层。 -->
                    <div id="sql-line-track" aria-hidden="true"><span id="sql-current-line"></span></div>
                    <pre class="sql-gutter" id="sql-lines" aria-hidden="true"></pre>
                    <pre class="sql-highlight" id="sql-highlight" aria-hidden="true"><code id="sql-colored"></code></pre>
                    <textarea id="sql-text" class="editor sql-editor" wrap="off" spellcheck="false" autocapitalize="off"></textarea>
```

```javascript
let sqlRenderFrame = 0;
let sqlLineStarts = [0];

function syncEditorLine() {
  const editor = $("sql-text");
  const caret = editor.selectionStart;
  let low = 0, high = sqlLineStarts.length;
  while (low + 1 < high) {
    const middle = (low + high) >>> 1;
    if (sqlLineStarts[middle] <= caret) low = middle;
    else high = middle;
  }
  const style = getComputedStyle(editor);
  const height = parseFloat(style.lineHeight);
  const top = parseFloat(style.paddingTop) + low * height - editor.scrollTop;
  $("sql-current-line").style.transform = "translateY(" + top + "px)";
}

function syncEditorScroll() {
  const editor = $("sql-text");
  $("sql-highlight").scrollTop = $("sql-lines").scrollTop = editor.scrollTop;
  $("sql-highlight").scrollLeft = editor.scrollLeft;
  syncEditorLine();
}

function syncEditorViewport() {
  const editor = $("sql-text");
  if (!editor.clientWidth) return;
  const frame = editor.parentElement;
  frame.style.setProperty("--editor-view-width", editor.clientWidth + "px");
  frame.style.setProperty("--editor-view-height", editor.clientHeight + "px");
  syncEditorScroll();
}

function renderEditor() {
  if (sqlRenderFrame) {
    cancelAnimationFrame(sqlRenderFrame);
    sqlRenderFrame = 0;
  }
  const value = $("sql-text").value;
  const preview = document.createDocumentFragment();
  let plain = "";
  for (const {type, text, kind = type === "comment" || type === "string" ? type : ""} of highlightSql(value)) {
    if (kind) {
      if (plain) preview.append(plain);
      preview.append(element("span", text, "sql-" + kind));
      plain = "";
    } else {
      plain += text;
    }
  }
  if (plain) preview.append(plain);
  $("sql-colored").replaceChildren(preview);
  sqlLineStarts = [0];
  for (let line = value.indexOf("\n"); line >= 0; line = value.indexOf("\n", line + 1)) sqlLineStarts.push(line + 1);
  $("sql-lines").textContent = sqlLineStarts.map((_, index) => index + 1).join("\n");
  syncEditorViewport();
}

function scheduleEditorRender() {
  if (sqlRenderFrame) return;
  sqlRenderFrame = requestAnimationFrame(() => {
    sqlRenderFrame = 0;
    renderEditor();
  });
}

function formatEditor() {
  const editor = $("sql-text");
  const parts = [];
  let depth = 0;
  for (const {type, text} of scanSql(editor.value)) {
    const word = type === "word" && text.toUpperCase();
    if (depth === 0 && sqlClauses.has(word) && /^[\t ]+$/.test(parts.at(-1) ?? "")) {
      parts[parts.length - 1] = "\n";
    }
    parts.push(sqlKeywords.has(word) || sqlConstants.has(word) ? word : text);
    if (text === "(") depth++;
    if (text === ")") depth--;
  }
  const formatted = parts.join("");
  if (formatted !== editor.value) {
    editor.focus();
    editor.select();
    // 原生编辑命令保留撤销记录。
    if (!document.execCommand("insertText", false, formatted)) editor.value = formatted;
  }
  renderEditor();
}
```

```javascript
  const editor = $("sql-text");
  editor.value = examples.pois;
  renderEditor();
  editor.addEventListener("input", scheduleEditorRender);
  editor.addEventListener("scroll", syncEditorScroll);
  editor.addEventListener("select", syncEditorLine);
  document.addEventListener("selectionchange", () => {
    if (document.activeElement === editor && !sqlRenderFrame) syncEditorLine();
  });
  new ResizeObserver(syncEditorViewport).observe(editor);
  editor.addEventListener("keydown", (event) => {
    if (event.key !== "Enter" || !(event.ctrlKey || event.metaKey) || event.isComposing) return;
    event.preventDefault();
    if (!event.repeat) $("sql-run").click();
  });
  $("sql-format").addEventListener("click", formatEditor);
  $("sql-example").addEventListener("change", () => {
    const sql = examples[$("sql-example").value];
    if (sql) {
      editor.value = sql;
      renderEditor();
    }
  });
```

## 4. 字体与编辑器样式

```css
html { font-family: var(--font-sans); font-variant-numeric: tabular-nums; }
code, pre, .mono, .coordinate, .field-type { font-family: var(--font-mono); }
.metric strong:not(.mono), td.is-numeric:not(.mono, .null) { font-family: var(--font-sans); }
.breadcrumb, .page-heading > p, .page-heading > div > p { font-size: var(--text-meta); font-weight: var(--weight-body); }
.metric-config strong:not(.mono) { font-size: var(--text-metric); font-weight: var(--weight-heading); }

/* Neon Console：原生输入和着色层共用文字度量，行带不参与文本布局。 */
.sql-editor-frame {
  --editor-line-height: calc(var(--text-body) * var(--line-editor));
  background: var(--editor-bg);
  border-color: var(--editor-border);
  color-scheme: dark;
}
.sql-editor-frame:focus-within { border-color: var(--editor-caret); }
.sql-editor-frame :is(#sql-text, #sql-highlight) {
  font: var(--weight-body) var(--text-body)/var(--editor-line-height) var(--font-mono);
  font-kerning: none;
  font-variant-ligatures: none;
  padding: var(--space-4);
  padding-inline-start: calc(var(--layout-editor-gutter) + var(--space-4));
  border: 0 solid var(--editor-border);
  letter-spacing: 0;
  word-spacing: 0;
  tab-size: var(--editor-tab);
  white-space: pre;
}
.sql-editor-frame #sql-text { caret-color: var(--editor-caret); }
.sql-editor-frame #sql-highlight {
  inset: 0 auto auto 0;
  width: var(--editor-view-width, 100%);
  height: var(--editor-view-height, 100%);
}
.sql-editor-frame #sql-colored { font-kerning: inherit; font-variant-ligatures: inherit; }
.sql-editor-frame #sql-colored::after { content: "\200b"; }
.sql-editor-frame #sql-lines {
  bottom: auto;
  height: var(--editor-view-height, 100%);
  background: var(--editor-panel);
  border-color: var(--editor-border);
  padding-inline: 2px var(--space-1);
  font: var(--weight-body) var(--text-meta)/var(--editor-line-height) var(--font-sans);
}
#sql-line-track {
  position: absolute;
  inset: 0 auto auto var(--layout-editor-gutter);
  width: calc(var(--editor-view-width, 100%) - var(--layout-editor-gutter));
  height: var(--editor-view-height, 100%);
  overflow: hidden;
  pointer-events: none;
}
#sql-current-line {
  display: block;
  height: var(--editor-line-height);
  background: var(--editor-current-line);
  border-inline-start: 2px solid var(--editor-caret);
}
#sql-colored .sql-keyword { color: var(--editor-keyword); font-weight: var(--weight-label); }
#sql-colored .sql-function { color: var(--editor-function); }
#sql-colored .sql-table { color: var(--editor-table); }
#sql-colored .sql-column { color: var(--editor-column); }
#sql-colored .sql-string { color: var(--editor-string); }
#sql-colored .sql-number { color: var(--editor-number); }
#sql-colored .sql-constant { color: var(--editor-constant); }
#sql-colored .sql-comment { color: var(--editor-comment); }
#sql-colored .sql-operator { color: var(--editor-operator); }
#sql-colored .sql-punct { color: var(--editor-punct); }
#sql-error { background: var(--editor-panel); border-color: var(--editor-border); color: var(--editor-error); }
#sql-error .icon { color: var(--editor-error); }
```

## 自查

- Inter 和 JetBrains Mono 本地加载，中文通过系统字体显示。普通数字使用等宽数字特性。
- SQL 字符串和注释不误着色，表名、别名、字段、窗口函数、常量、数字和运算符分类通过。
- 输入与文本着色层逐字一致，Tab、双轴滚动、当前行、选区、复制和格式化通过。
- 使用文本节点构造高亮层。长输入只保留关键词、字符串与注释着色。
- 两种主题共用 Neon Console 配色。工作区的网格和浅色主题非编辑器区域的布局规则沿用现有样式。
- 按确认方案使用原生光标，2px 宽度用于当前行指示条。
