# NavStore 数据浏览无闪烁改造

旧加载流程每次发起请求都会重置分页文字、清空表格并重建表结构，再等待数据和 schema 同时完成。新流程把目标与已显示页面分开，保留真实表格到新结果就绪。

## 改动文件

- `web/app.js` 实现分页与 schema 缓存、预取、请求竞态保护和写入失效。
- `web/index.html` 增加常驻的 2px 进度轨道。
- `web/style.css` 实现轨道、延迟反馈、稳定表格高度和页脚。进度使用深浅主题共用的 `--primary`，`console.css` 无需增加规则。
- `work/ui-acceptance.cjs` 增加 `--browse` 浏览器验收模式。

## app.js 可运行代码

完整运行文件为 `web/app.js`。下面摘录当前文件中改动的实现，保持既有离线字体、应用入口与其他页面函数。

```javascript
const tablePageSize = 15;
const tableCacheTtl = 30000;
const tableCacheLimit = 40;
const state = {
  catalog: null, table: "pois", page: 1, keyword: "", schema: null, request: 0, view: "data",
  committed: null, pageCache: new Map(), schemaCache: new Map(), cacheGeneration: 0,
  pageRequests: new Map(), schemaRequests: new Map(),
  loadingTimer: null, skeletonTimer: null, prefetchTimer: null, tablePending: false,
};
```

```javascript
function showTable(target, columns, rows, edit, empty = "没有匹配记录。", reuseHeader = false) {
  const browse = target.id === "data-table";
  const performance = target.id === "perf-table";
  if (!rows.length) {
    target.replaceChildren(emptyState(empty));
    return;
  }
  // 四.3–4 · 分类无语义色，HTTP 只按状态段着色，保留已有的 id 排序。
  const numeric = columns.map((name) => /^(?:id|lon|lat|(?:min|max)_(?:lon|lat)|[xyz]|ms|http|tile_bytes)$|_id$/i.test(name));
  const table = element("table");
  const header = table.createTHead().insertRow();
  for (const [index, name] of (edit ? [...columns, "操作"] : columns).entries()) {
    const th = element("th", name, index === columns.length ? "table-action" : undefined);
    if (numeric[index]) th.classList.add("is-numeric");
    if (!performance && /^[A-Za-z_]\w*$/.test(name)) th.classList.add("mono");
    if (browse && name === "id") {
      const heading = element("span", name, "table-heading");
      heading.append(icon("arrowUp"));
      th.replaceChildren(heading);
      th.setAttribute("aria-sort", "ascending");
      th.title = "按 id 升序";
    }
    th.scope = "col";
    header.append(th);
  }
  const body = table.createTBody();
  for (const row of rows) {
    const tr = body.insertRow();
    for (const [index, value] of row.entries()) {
      const cell = tr.insertCell();
      const text = display(value);
      if (columns[index] === "category" && typeof value === "string" && value) {
        cell.append(element("span", text, "tag"));
      } else if (performance && columns[index] === "HTTP") {
        const badge = element("span", text, "http-status");
        badge.dataset.family = Math.trunc(Number(value) / 100);
        cell.append(badge);
      } else {
        cell.textContent = text;
      }
      if (text.length > 24) cell.title = text;
      if (numeric[index]) cell.classList.add("is-numeric");
      if (coordinateColumn.test(columns[index]) || byteValue.test(text)) cell.classList.add("mono");
      if (value === null) cell.classList.add("null");
    }
    if (edit) {
      const button = element("button", "编辑", "button text-button");
      button.type = "button";
      button.setAttribute("aria-label", `编辑记录 ${row[0]}`);
      button.addEventListener("click", () => edit(row[0]));
      const actions = tr.insertCell();
      actions.className = "table-action";
      actions.append(button);
    }
  }
  const previous = target.firstElementChild;
  if (reuseHeader && previous?.tBodies?.length && !previous.classList.contains("table-skeleton")) {
    previous.tBodies[0].replaceWith(body);
  } else {
    target.replaceChildren(table);
  }
}

function tableSkeleton() {
  const table = element("table", undefined, "table-skeleton");
  table.setAttribute("aria-hidden", "true");
  const heading = table.createTHead().insertRow();
  const body = table.createTBody();
  const rows = state.committed?.pageSize || 8;
  const columns = state.committed?.data.columns.length || state.schemaCache.get(state.table)?.columns.length || 5;
  for (let column = 0; column < columns; column++) {
    const th = element("th");
    th.append(element("span", undefined, "skeleton-line"));
    heading.append(th);
  }
  for (let row = 0; row < rows; row++) {
    const tr = body.insertRow();
    for (let column = 0; column < columns; column++) {
      tr.insertCell().append(element("span", undefined, "skeleton-line"));
    }
  }
  $("data-table").replaceChildren(table);
}
```

```javascript
function pageCacheKey(table, page, keyword) {
  return JSON.stringify([table, page, keyword]);
}

function readPageCache(key) {
  const entry = state.pageCache.get(key);
  if (!entry) return null;
  state.pageCache.delete(key);
  state.pageCache.set(key, entry);
  return {...entry, fresh: Date.now() - entry.timestamp < tableCacheTtl};
}

function writePageCache(key, data) {
  state.pageCache.delete(key);
  state.pageCache.set(key, {data, timestamp: Date.now(), generation: state.cacheGeneration});
  if (state.pageCache.size > tableCacheLimit) {
    state.pageCache.delete(state.pageCache.keys().next().value);
  }
}

function fetchTablePage(table, page, keyword, {pageSize = tablePageSize, force = false} = {}) {
  const key = pageCacheKey(table, page, keyword);
  const pending = state.pageRequests.get(key);
  if (!force && pending) return pending;
  const generation = state.cacheGeneration;
  const params = new URLSearchParams({page, q: keyword, size: pageSize});
  const task = api(`/api/tables/${table}?${params}`).then((data) => {
    if (generation === state.cacheGeneration && state.pageRequests.get(key) === task) {
      writePageCache(pageCacheKey(table, data.page, keyword), data);
    }
    return data;
  }).finally(() => {
    if (state.pageRequests.get(key) === task) state.pageRequests.delete(key);
  });
  state.pageRequests.set(key, task);
  return task;
}

function fetchTableSchema(table) {
  if (state.schemaCache.has(table)) return Promise.resolve(state.schemaCache.get(table));
  const pending = state.schemaRequests.get(table);
  if (pending) return pending;
  const generation = state.cacheGeneration;
  const task = api(`/api/tables/${table}/schema`).then((schema) => {
    if (generation === state.cacheGeneration) state.schemaCache.set(table, schema);
    return schema;
  }).catch(() => null).finally(() => {
    if (state.schemaRequests.get(table) === task) state.schemaRequests.delete(table);
  });
  state.schemaRequests.set(table, task);
  return task;
}

function clearTableFeedback() {
  clearTimeout(state.loadingTimer);
  clearTimeout(state.skeletonTimer);
  state.loadingTimer = state.skeletonTimer = null;
  $("table-loading-track").classList.remove("is-active");
  $("data-table").classList.remove("is-stale");
}

function updateTablePager(message) {
  const current = state.committed;
  const label = message || (current
    ? `共 ${current.total} 条，每页 ${current.pageSize} 条，第 ${current.page} / ${current.maxPage} 页`
    : "等待数据");
  const node = $("page-label");
  if (node.textContent !== label) node.textContent = label;
  node.title = label;
  $("page-prev").disabled = state.tablePending || !current || current.page <= 1;
  $("page-next").disabled = state.tablePending || !current || current.page >= current.maxPage;
}

function setTablePending(pending) {
  state.tablePending = pending;
  $("data-table").setAttribute("aria-busy", String(pending));
  $("schema-list").setAttribute("aria-busy", String(pending && !state.committed));
  if (!pending) clearTableFeedback();
  updateTablePager();
}

function resetTableReads() {
  state.cacheGeneration++;
  state.pageRequests.clear();
  state.schemaRequests.clear();
  clearTimeout(state.prefetchTimer);
  setTablePending(false);
}

function invalidateTableCache(table) {
  const affected = new Set([table]);
  // R*Tree triggers and ON DELETE SET NULL can modify related rows.
  if (state.catalog.indexes.includes(table)) affected.add(table + "_rtree");
  if (table === "nodes") affected.add("pois");
  if (table === "pois") affected.add("user_data");
  for (const key of state.pageCache.keys()) {
    if (affected.has(JSON.parse(key)[0])) state.pageCache.delete(key);
  }
  for (const name of affected) state.schemaCache.delete(name);
  resetTableReads();
}

function invalidateAllTableCaches() {
  state.pageCache.clear();
  state.schemaCache.clear();
  resetTableReads();
}

function commitTablePage(table, keyword, data, schema) {
  const previous = state.committed;
  const switched = previous?.table !== table;
  const info = state.catalog.tables[table];
  const viewport = $("data-table");
  if (switched) {
    $("table-title").textContent = info ? info.label : "空间索引";
    $("table-code").textContent = table;
    $("table-description").textContent = info ? info.description : "SQLite 触发器会随业务数据更新索引。";
    $("write-tools").hidden = !info;
    $("search-form").hidden = !info?.search;
    $("search").placeholder = info?.search === "layer" ? "按图层查找" : "按名称查找";
  }
  if (switched || previous.data !== data) {
    const scrollLeft = switched ? 0 : viewport.scrollLeft;
    const reuseHeader = !switched && previous.data.columns.length === data.columns.length &&
      previous.data.columns.every((name, column) => data.columns[column] === name);
    viewport.style.setProperty("--data-page-size", data.page_size);
    showTable(viewport, data.columns, data.rows, info ? (id) => editRecord(table, id) : null, undefined, reuseHeader);
    viewport.scrollTop = 0;
    viewport.scrollLeft = scrollLeft;
  }
  state.committed = {
    table, page: data.page, keyword, total: data.total, pageSize: data.page_size,
    maxPage: Math.max(1, Math.ceil(data.total / data.page_size)), data,
  };
  $("schema-list").setAttribute("aria-busy", "false");
  if (switched || state.schema !== schema) {
    state.schema = schema;
    renderSchema();
  }
}

function scheduleTablePrefetch() {
  const {table, page, keyword, maxPage, pageSize} = state.committed;
  if (page >= maxPage || state.view !== "data") return;
  const {request, cacheGeneration} = state;
  state.prefetchTimer = setTimeout(() => {
    if (request !== state.request || cacheGeneration !== state.cacheGeneration || state.view !== "data") return;
    const key = pageCacheKey(table, page + 1, keyword);
    if (!readPageCache(key)?.fresh) fetchTablePage(table, page + 1, keyword, {pageSize}).catch(() => {});
  }, 200);
}

function deferTableFeedback(table, page, keyword, currentRequest) {
  const previous = state.committed;
  if (previous) {
    state.loadingTimer = setTimeout(() => {
      if (!currentRequest()) return;
      $("table-loading-track").classList.add("is-active");
      $("data-table").classList.add("is-stale");
      const message = previous.table !== table ? `正在切换至 ${table}，当前仍显示 ${previous.table}`
        : previous.keyword !== keyword ? "正在搜索，当前仍显示上次结果"
        : previous.page === page ? `正在刷新第 ${page} 页`
        : `正在加载第 ${page} 页，当前显示第 ${previous.page} 页`;
      updateTablePager(message);
    }, 120);
  } else {
    state.skeletonTimer = setTimeout(() => {
      if (!currentRequest() || state.committed || $("data-table").querySelector(".table-skeleton")) return;
      tableSkeleton();
      renderSchema();
    }, 180);
  }
}

async function loadTable({force = false} = {}) {
  const request = ++state.request;
  const {table, page, keyword, cacheGeneration} = state;
  const currentRequest = () => request === state.request && cacheGeneration === state.cacheGeneration &&
    table === state.table && page === state.page && keyword === state.keyword;
  clearTableFeedback();
  clearTimeout(state.prefetchTimer);
  errorText("data-error");
  const cached = force ? null : readPageCache(pageCacheKey(table, page, keyword));
  const skippedSchema = !force && state.committed?.table === table ? state.schema : null;
  const schema = state.schemaCache.get(table) ?? skippedSchema;
  const needsSchema = !state.schemaCache.has(table) && (force || state.committed?.table !== table);

  if (cached) {
    commitTablePage(table, keyword, cached.data, schema);
    if (cached.fresh) {
      state.page = cached.data.page;
      setTablePending(false);
      scheduleTablePrefetch();
      if (needsSchema) {
        const metadata = await fetchTableSchema(table);
        if (request === state.request && cacheGeneration === state.cacheGeneration && metadata && metadata !== state.schema) {
          state.schema = metadata;
          renderSchema();
        }
      }
      return;
    }
  }

  setTablePending(true);
  deferTableFeedback(table, page, keyword, currentRequest);
  const metadata = needsSchema ? fetchTableSchema(table) : null;
  try {
    const data = await fetchTablePage(table, page, keyword, {force});
    if (!currentRequest()) return;
    const resolvedSchema = metadata ? await metadata : schema;
    if (!currentRequest()) return;
    commitTablePage(table, keyword, data, resolvedSchema);
    state.page = data.page;
    setTablePending(false);
    scheduleTablePrefetch();
  } catch (error) {
    if (!currentRequest()) return;
    setTablePending(false);
    if (state.committed) {
      const previous = state.committed;
      state.table = $("table-select").value = previous.table;
      state.page = previous.page;
      state.keyword = $("search").value = previous.keyword;
    } else {
      $("data-table").replaceChildren(emptyState("暂时无法加载数据。"));
      $("page-label").textContent = "加载失败";
      $("page-label").title = "加载失败";
      renderSchema();
    }
    errorText("data-error", error.message);
  }
}
```

```javascript
function dialogSubmit(form, submit, callback, table) {
  form.addEventListener("submit", async (event) => {
    event.preventDefault();
    errorText("dialog-error");
    submit.disabled = true;
    $("dialog-close").disabled = true;
    form.dataset.pending = "true";
    try {
      const message = await callback();
      $("dialog").close();
      toast(message);
      await refreshData(table);
    } catch (error) {
      errorText($("dialog").open ? "dialog-error" : "global-error", error.message);
    } finally {
      submit.disabled = false;
      $("dialog-close").disabled = false;
      delete form.dataset.pending;
    }
  });
}
```

```javascript
function recordForm(table, row = null) {
  const form = element("form");
  const grid = element("div", undefined, "form-grid");
  const inputs = [];
  for (const [name, label, kind, required, initial, hint] of fields[table]) {
    const wrapper = element("label", label, "field" + (["json", "file"].includes(kind) ? " wide" : ""));
    const control = element(Array.isArray(kind) ? "select" : kind === "json" ? "textarea" : "input");
    control.name = name;
    control.required = Boolean(required) && !(row && kind === "file");
    if (Array.isArray(kind)) {
      control.append(...kind.map((option) => new Option(option, option)));
    } else if (kind === "json") {
      control.spellcheck = false;
    } else {
      control.type = ["int", "real"].includes(kind) ? "number" : kind;
      if (kind === "int" || kind === "real") control.step = kind === "int" ? "1" : "any";
    }
    const value = row ? row[name] : initial;
    if (kind !== "file" && value !== undefined && value !== null) {
      control.value = kind === "json" ? JSON.stringify(value) : value;
    }
    wrapper.append(control);
    if (hint) wrapper.append(element("small", hint));
    if (kind === "file" && row) {
      const link = element("a", `下载当前瓦片 (${bytes(row.tile_bytes)})`);
      link.href = `/api/tables/tiles/${row.id}/content`;
      link.download = "";
      wrapper.append(link);
    }
    grid.append(wrapper);
    inputs.push([name, kind, control]);
  }
  const actions = element("div", undefined, "actions dialog-actions");
  const submit = element("button", row ? "保存更改" : "新增记录", "button primary");
  submit.type = "submit";
  actions.append(submit);
  if (row) {
    const remove = element("button", "删除记录", "button danger");
    remove.type = "button";
    remove.addEventListener("click", async () => {
      if (form.dataset.pending || !await confirmAction(`删除 ${table} 中的记录 #${row.id}？`, "删除记录")) return;
      remove.disabled = true;
      submit.disabled = true;
      $("dialog-close").disabled = true;
      try {
        await api(`/api/tables/${table}/${row.id}`, {method: "DELETE"});
        $("dialog").close();
        toast(`记录 #${row.id} 已删除。`);
        await refreshData(table);
      } catch (error) {
        errorText($("dialog").open ? "dialog-error" : "global-error", error.message);
      } finally {
        remove.disabled = false;
        submit.disabled = false;
        $("dialog-close").disabled = false;
      }
    });
    actions.append(remove);
  }
  form.append(grid, actions);
  dialogSubmit(form, submit, async () => {
    const payload = {};
    for (const [name, kind, control] of inputs) {
      if (kind === "file") {
        if (control.files.length) payload[name] = await fileBase64(control.files[0]);
      } else if (kind === "json") {
        try {
          payload[name] = control.value.trim() ? JSON.parse(control.value) : name === "geometry" ? null : {};
        } catch {
          throw new Error(`${name} 包含无效的 JSON。`);
        }
      } else if (kind === "int" || kind === "real") {
        payload[name] = control.value === "" ? null : control.valueAsNumber;
      } else {
        payload[name] = control.value;
      }
    }
    const result = await api(`/api/tables/${table}${row ? "/" + row.id : ""}`,
                             {method: row ? "PATCH" : "POST", body: payload});
    return `记录 #${result.id} 已${row ? "更新" : "新增"}。`;
  }, table);
  return form;
}

async function editRecord(table, id) {
  try {
    const row = await api(`/api/tables/${table}/${id}`);
    openDialog("编辑记录", recordForm(table, row), {drawer: true, code: `${table} #${id}`});
  } catch (error) {
    errorText("data-error", error.message);
  }
}

async function refreshData(table) {
  if (table) invalidateTableCache(table);
  else invalidateAllTableCaches();
  const catalog = loadCatalog();
  const page = state.view === "data" ? loadTable({force: true}) : null;
  await Promise.all([catalog, page]);
}

function batchDialog(mixed) {
  const table = state.committed?.table ?? state.table;
  const form = element("form");
  const caption = mixed
    ? "按顺序执行操作。每项包含 table、action 和所需的 data 或 id；任一项失败时整批回滚。"
    : `粘贴 ${table} 的 JSON 对象数组。每项代表一条记录，任一项失败时整批回滚。`;
  const textarea = element("textarea", undefined, "editor");
  textarea.required = true;
  textarea.spellcheck = false;
  textarea.setAttribute("aria-label", "事务 JSON");
  textarea.placeholder = "粘贴 JSON 对象数组";
  if (state.catalog.demo || state.catalog.city && !state.catalog.city.real) {
    textarea.value = JSON.stringify(mixed
      ? [{table: "roads", action: "insert", data: {name: "示范道路"}},
         {table: "user_data", action: "insert", data: {kind: "search", label: "校园服务"}}]
      : samples[table], null, 2);
  }
  const submit = element("button", mixed ? "提交事务" : "写入数据库", "button primary");
  submit.type = "submit";
  const actions = element("div", undefined, "dialog-actions");
  actions.append(submit);
  form.append(element("p", caption, "dialog-hint"), textarea, actions);
  dialogSubmit(form, submit, async () => {
    let values;
    try { values = JSON.parse(textarea.value); }
    catch { throw new Error("请检查 JSON 的括号、逗号和双引号。"); }
    if (!Array.isArray(values)) throw new Error("请提供 JSON 数组。");
    const operations = mixed ? values : values.map((data) => ({table, action: "insert", data}));
    const result = await api("/api/transaction", {method: "POST", body: operations});
      return `已提交 ${result.count} 项事务操作。`;
  }, mixed ? undefined : table);
  openDialog(mixed ? "事务写入" : "批量导入", form, {code: mixed ? "" : table});
}
```

```javascript
  $("table-select").addEventListener("change", () => {
    state.table = $("table-select").value;
    state.page = 1;
    state.keyword = $("search").value = "";
    loadTable();
  });
  $("search-form").addEventListener("submit", (event) => {
    event.preventDefault();
    if (!state.catalog.tables[state.table]?.search) return;
    state.page = 1;
    state.keyword = $("search").value;
    loadTable();
  });
  for (const [id, delta] of [["page-prev", -1], ["page-next", 1]]) {
    $(id).addEventListener("click", () => {
      const current = state.committed;
      if (!current || state.tablePending) return;
      const page = current.page + delta;
      if (page < 1 || page > current.maxPage) return;
      state.table = current.table;
      state.page = page;
      state.keyword = current.keyword;
      loadTable();
    });
  }
  bindSchemaTabs();
  $("dialog-close").addEventListener("click", () => $("dialog").close());
  $("dialog").addEventListener("cancel", (event) => {
    if ($("dialog-close").disabled) event.preventDefault();
  });
  $("insert-open").addEventListener("click", () => {
    const table = state.committed?.table;
    if (table) openDialog("新增记录", recordForm(table), {drawer: true, code: table});
  });
  $("batch-open").addEventListener("click", () => batchDialog(false));
  $("tx-open").addEventListener("click", () => batchDialog(true));
```

## HTML 与样式增量

```html
              <div id="table-loading-track" class="table-loading-track" aria-hidden="true"></div>
              <div id="data-table" class="table-scroll" tabindex="0" aria-label="数据表" aria-busy="true"></div>
```

```css
#data-table {
  flex: 0 0 auto;
  min-height: min(var(--layout-table-max), calc(var(--size-table-head) + var(--data-page-size, 15) * var(--size-row)));
}
.table-loading-track {
  position: relative;
  flex: 0 0 2px;
  height: 2px;
  overflow: hidden;
}
.table-loading-track.is-active::after {
  content: "";
  position: absolute;
  inset: 0 auto 0 0;
  width: 100%;
  background: var(--primary);
  animation: table-progress 900ms ease-in-out infinite;
}
@keyframes table-progress {
  from { transform: translateX(-100%) scaleX(.3); }
  to { transform: translateX(100%) scaleX(.3); }
}
#data-table tbody { transition: opacity 80ms ease-out; }
#data-table.is-stale tbody { opacity: .45; }
.table-panel .table-footer { flex-wrap: nowrap; }
.table-panel #page-label { min-width: 0; overflow: hidden; text-overflow: ellipsis; white-space: nowrap; }
.table-panel .table-footer .actions { flex: 0 0 auto; flex-wrap: nowrap; }
```

## 缓存失效调用点

| 成功入口 | 范围与原因 |
|---|---|
| `recordForm()` 新增或保存编辑 | 经 `dialogSubmit()` 调用 `refreshData(table)`。清理该表及可能变化的关联缓存。 |
| `recordForm()` 确认删除 | 调用 `refreshData(table)`。清理当前表、相关 R*Tree 和 `ON DELETE SET NULL` 影响的表。 |
| `batchDialog(false)` 单表导入 | 经 `dialogSubmit()` 按目标表失效。 |
| `batchDialog(true)` 混合事务 | 经 `dialogSubmit()` 调用不带表名的 `refreshData()`，清理全部缓存。 |

每次失效递增代数，旧请求即使返回也无法写回分页和 schema 缓存。受影响的已缓存页面移除，其他表保留。浏览页当前可见时发起强制刷新。SQL 查询、独立加密库的同步、优化器统计刷新和生成迁移副本继续使用原流程。重新打开工作台时内存缓存重新初始化。

## 延迟验收

使用临时 SQLite 副本，在 Chromium 中模拟 0、80、350、800 和 1500ms 响应延迟。

| 序号 | 验收项 |
|---|---|
| 1 | 同表翻页保留真实表头与旧表体，收到新页后一次替换表体。 |
| 2 | 80ms 搜索请求没有出现进度条或骨架。 |
| 3 | 800ms 翻页出现 2px 进度反馈，表格容器高度不变。 |
| 4 | 首次慢请求先保留页面占位，超过 180ms 显示骨架。 |
| 5 | 首次骨架为 8 行 5 列，骨架和首批数据显示时容器高度相同。 |
| 6 | 同表翻页和搜索复用 schema。 |
| 7 | 下一页预取写入缓存，当前页码、内容和按钮状态保持稳定。 |
| 8 | 翻页后快速切表，旧响应返回时新表仍正确显示。 |
| 9 | 翻页和切表失败保留旧数据、旧页码和 schema。首次失败显示空态。仅 schema 失败时表数据仍可显示。 |
| 10 | 无搜索结果显示正常空态。 |
| 11 | 保存记录后立即看到新值，旧代数的预取响应不能回写。 |
| 12 | 返回已访问页直接命中缓存，过期缓存先显示再校验。LRU 限制为 40 项。 |
| 13 | 回归检查表结构标签、编辑弹窗、SQL 工作台及其他视图。 |
