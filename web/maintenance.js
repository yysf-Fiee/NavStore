"use strict";

window.NavMaintenance = (() => {
  let sources = [];
  let snapshots = [];
  let storageHover = null;
  let migrating = false;
  let listing = false;
  const series = [
    ["db_bytes", "数据库", "primary", "chart-series"],
    ["pack_bytes", "离线包", "map-hit", "chart-pack"],
    ["cache_bytes", "缓存", "text-secondary", "chart-cache"],
  ];

  function selectSource() {
    const selected = sources.find((item) => item.name === $("migration-source").value);
    $("migration-run").disabled = migrating || !selected || !!selected.error;
    $("migration-preview").textContent = selected
      ? `v${selected.schema} → v${selected.target} (${bytes(selected.bytes)})`
      : "收件目录中没有可迁移的 NavStore 数据库。";
  }

  async function open() {
    if (listing || migrating) return;
    listing = true;
    $("maintenance-refresh").disabled = true;
    errorText("migration-error");
    try {
      const data = await api("/api/maintenance/status");
      const select = $("migration-source");
      const previous = select.value;
      sources = data.sources;
      select.replaceChildren(new Option("选择 SQLite 文件", ""), ...sources.map((item) => {
      const option = new Option(uiText(item.name) + (item.error ? "（不兼容）" : ""), item.name);
        option.disabled = !!item.error;
        option.title = item.error || "";
        return option;
      }));
      const first = sources.find((item) => !item.error)?.name || "";
      select.value = sources.some((item) => !item.error && item.name === previous) ? previous : first;
    $("migration-version").textContent = `活动库 v${data.schema}`;
      $("migration-inbox").textContent = data.inbox;
      $("migration-backups").replaceChildren(...(data.backups.length ? data.backups : ["暂无升级备份"])
        .map((name) => element("li", name)));
      $("city-mode-label").textContent = data.city?.real ? "真实 OSM" : data.city ? "演示运行中" : "独立数据集";
    if (data.city) $("city-mode-info").textContent = uiText(data.city.coverage);
      selectSource();
    } catch (error) {
      errorText("migration-error", error.message);
    } finally {
      listing = false;
      $("maintenance-refresh").disabled = false;
    }
  }

  async function migrate() {
    if (migrating || listing || !$("migration-source").value) return;
    migrating = true;
    selectSource();
    $("maintenance-refresh").disabled = true;
    errorText("migration-error");
    $("migration-result").textContent = "正在复制和校验数据库…";
    try {
      const data = await api("/api/maintenance/migrate", {method: "POST", body: {name: $("migration-source").value}});
      $("migration-result").replaceChildren(`已从 v${data.from} 迁移到 v${data.schema}，大小 ${bytes(data.bytes)} `,
        element("code", data.location, "local-path"));
      toast("数据库迁移副本已生成。");
    } catch (error) {
      $("migration-result").textContent = "";
      errorText("migration-error", error.message);
    } finally {
      migrating = false;
      $("maintenance-refresh").disabled = false;
      selectSource();
    }
  }

  async function analyze() {
    const button = $("sql-analyze");
    const sql = $("sql-text").value;
    button.disabled = true;
    $("optimizer-panel").hidden = false;
    $("optimizer-info").textContent = "正在分析…";
    $("optimizer-plan").replaceChildren();
    $("optimizer-tips").replaceChildren();
    errorText("optimizer-error");
    try {
      const data = await api("/api/optimizer/analyze", {method: "POST", body: {sql}});
      $("optimizer-info").textContent = data.execution.error ? data.execution.error
        : `耗时 ${data.execution.ms} ms，返回 ${data.execution.rows}${data.execution.truncated ? "+" : ""} 行`;
      showTable($("optimizer-plan"), data.plan.columns, data.plan.rows);
      if (data.recommendations.length) {
        for (const item of data.recommendations) {
          $("optimizer-tips").append(
          element("h3", `候选索引 ${item.table}(${item.columns.join(", ")})`),
            element("pre", item.sql),
          element("p", "测试使用同结构临时库，实际收益取决于数据分布。", "muted"),
          element("p", `原计划 ${item.before.join(" / ")}`, "mono muted"),
          element("p", `候选计划 ${item.after.join(" / ")}`, "mono muted"));
        }
      } else {
        $("optimizer-tips").append(element("p", "当前查询未找到可通过临时库验证的索引建议。", "muted"));
      }
      if (sql !== $("sql-text").value) $("optimizer-info").textContent += "，编辑器内容已变更";
    } catch (error) {
      $("optimizer-info").textContent = "";
      errorText("optimizer-error", error.message);
    } finally {
      button.disabled = false;
    }
  }

  async function refreshPlanner() {
    const button = $("optimizer-refresh");
    button.disabled = true;
    errorText("optimizer-refresh-error");
    $("optimizer-refresh-info").textContent = "正在采样…";
    try {
      const data = await api("/api/optimizer/refresh", {method: "POST"});
      $("optimizer-refresh-info").textContent = `已刷新 ${data.tables} 张表的统计，采样上限 ${data.analysis_limit}。`;
    } catch (error) {
      $("optimizer-refresh-info").textContent = "";
      errorText("optimizer-refresh-error", error.message);
    } finally {
      button.disabled = false;
    }
  }

  function drawStorage() {
    const canvas = $("storage-chart");
    const tooltip = $("storage-tooltip");
    tooltip.hidden = true;
    const {clientWidth: width, clientHeight: height} = canvas;
    if (!width || !height || !snapshots.length) return;
    const ratio = window.devicePixelRatio || 1;
    const pixelWidth = Math.round(width * ratio);
    const pixelHeight = Math.round(height * ratio);
    if (canvas.width !== pixelWidth) canvas.width = pixelWidth;
    if (canvas.height !== pixelHeight) canvas.height = pixelHeight;
    const ctx = canvas.getContext("2d");
    ctx.setTransform(ratio, 0, 0, ratio, 0, 0);
    ctx.clearRect(0, 0, width, height);
    const left = 82, right = width - 8, top = 12, bottom = height - 24;
    const largest = Math.max(1024, ...snapshots.flatMap((snapshot) => series.map(([key]) => snapshot[key])));
    const magnitude = 10 ** Math.floor(Math.log10(largest));
    const max = Math.ceil(largest / magnitude) * magnitude;
    const first = snapshots[0].time, last = snapshots.at(-1).time;
    const x = (time) => last === first ? (left + right) / 2 : left + (right - left) * (time - first) / (last - first);
    const y = (value) => bottom - (bottom - top) * value / max;
    const dark = NavConsole.dark();
    const dash = Number(token("chart-grid-dash"));
    if (dark) ctx.setLineDash([dash, dash]);
    ctx.strokeStyle = token("chart-grid");
    ctx.lineWidth = Number(token("chart-grid-width"));
    for (let i = 0; i <= 3; i++) {
      const value = i * max / 3;
      const position = y(value);
      ctx.beginPath();
      ctx.moveTo(left, position);
      ctx.lineTo(right, position);
      ctx.stroke();
      canvasText(ctx, bytes(value), left - 8, position + 4, "right");
    }
    ctx.setLineDash([]);
    canvasText(ctx, timeLabel(first), x(first), height - 5, first === last ? "center" : "left");
    if (first !== last) canvasText(ctx, timeLabel(last), right, height - 5, "right");
    /* Console：M4 暗色趋势仅突出实际悬停时间点，沿用采样值与比例尺。 */
    const sample = !dark ? snapshots.at(-1) : storageHover === null ? null :
      snapshots.reduce((closest, current) =>
        Math.abs(x(current.time) - storageHover) < Math.abs(x(closest.time) - storageHover) ? current : closest);
    for (const [key, , color, consoleColor] of series) {
      ctx.strokeStyle = ctx.fillStyle = token(consoleColor) || token(color);
      ctx.lineWidth = Number(token("chart-line-width"));
      ctx.beginPath();
      snapshots.forEach((point, i) => {
        if (i === 0) ctx.moveTo(x(point.time), y(point[key]));
        else ctx.lineTo(x(point.time), y(point[key]));
      });
      ctx.stroke();
      if (sample) {
        ctx.beginPath();
        ctx.arc(x(sample.time), y(sample[key]), Number(token("chart-point-radius")), 0, Math.PI * 2);
        ctx.fill();
      }
    }
    if (dark && sample) {
      tooltip.replaceChildren(element("strong", timeLabel(sample.time), "mono"),
        ...series.map(([key, label]) => element("div", label + " " + bytes(sample[key]), "mono")));
      tooltip.hidden = false;
      tooltip.style.left = canvas.offsetLeft + Math.max(0, Math.min(x(sample.time) + 8, width - tooltip.offsetWidth)) + "px";
      tooltip.style.top = canvas.offsetTop + top + "px";
    }
  }

  function showStorage(data) {
    snapshots = data;
    $("storage-sample-count").textContent = `${snapshots.length} 条（当前会话）`;
    const current = snapshots.at(-1);
    $("storage-legend").replaceChildren(...series.map(([key, label]) => {
      const item = element("li");
      item.dataset.series = key;
      item.append(label, element("code", current ? bytes(current[key]) : "—"));
      return item;
    }));
    drawStorage();
  }

  function bind() {
    $("maintenance-refresh").addEventListener("click", open);
    $("migration-source").addEventListener("change", selectSource);
    $("migration-run").addEventListener("click", migrate);
    $("optimizer-refresh").addEventListener("click", refreshPlanner);
    $("sql-analyze").addEventListener("click", analyze);
    for (const button of document.querySelectorAll("[data-city-view]")) {
      const destination = $("navigation").querySelector(`[data-view="${button.dataset.cityView}"]`);
      button.disabled = destination.hidden;
      button.addEventListener("click", () => selectView(destination));
    }
    const chart = $("storage-chart");
    chart.addEventListener("pointermove", (event) => {
      if (!NavConsole.dark()) return;
      storageHover = event.clientX - chart.getBoundingClientRect().left;
      drawStorage();
    });
    chart.addEventListener("pointerleave", () => {
      storageHover = null;
      drawStorage();
    });
    new ResizeObserver(drawStorage).observe(chart);
  }

  return {bind, open, showStorage, redrawStorage: drawStorage};
})();
