"use strict";

window.NavOffline = (() => {
  const root = "/api/offline";
  const fields = ["west", "south", "east", "north"].map((name) => $("offline-" + name));
  const statusLabels = {queued: "等待下载", downloading: "下载中", paused: "已暂停",
                        failed: "下载失败", ready: "已安装"};
  const tierLabels = {memory: "内存 LRU", disk: "磁盘 LRU", mbtiles: "MBTiles 原包"};
  const updates = new Map();
  let initialized = false, busy = false, source = null, sourceRequest = 0;
  let packSignature = "", packs = [], preview = null, tileRequest = 0;
  let draft = null, frame = null, mapBounds = null;
  let viewMode = "pan", mapRequest = 0, mapKey = "";
  let estimateKey = "", estimateTimer = 0, coverageKey = "";
  /* 2.5D：同一套 Web Mercator 用于预览、落地坐标与瓦片估算。 */
  const {mercator} = NavMap25D;
  const mapCanvas = $("offline-map");
  const planarSize = {width: mapCanvas.width, height: mapCanvas.height};
  const offlineMap25D = NavMap25D.create(mapCanvas, {token, font: canvasFont, canvasText, readout: $("offline-map-poi")});

  function tileRange(bounds, zoom) {
    const [west, south, east, north] = bounds;
    const [left, top] = mercator(west, north, zoom);
    const [right, bottom] = mercator(east, south, zoom);
    const limit = 2 ** zoom - 1;
    const clamp = (value) => Math.max(0, Math.min(limit, value));
    const x = clamp(Math.floor(left)), y = clamp(Math.floor(top));
    return [x, y, Math.max(x, clamp(Math.ceil(right) - 1)), Math.max(y, clamp(Math.ceil(bottom) - 1))];
  }

  function chosenBounds() {
    return fields.map((input) => input.valueAsNumber);
  }

  function downloadSelection() {
    return {source: source.id, version: $("offline-version").value, bounds: chosenBounds(),
      minzoom: $("offline-minzoom").valueAsNumber, maxzoom: $("offline-maxzoom").valueAsNumber};
  }

  function overlap(a, b) {
    const bounds = [Math.max(a[0], b[0]), Math.max(a[1], b[1]), Math.min(a[2], b[2]), Math.min(a[3], b[3])];
    return bounds[0] < bounds[2] && bounds[1] < bounds[3] ? bounds : null;
  }

  function showCoverage(selection) {
    const node = $("offline-coverage");
    node.hidden = !selection;
    if (!selection) return;
    const matches = packs.filter((pack) => pack.installed_version && pack.installed_bytes &&
      overlap(pack.bounds, selection.bounds));
    const complete = matches.find((pack) => pack.source === selection.source &&
      pack.installed_version === selection.version && pack.minzoom <= selection.minzoom &&
      pack.maxzoom >= selection.maxzoom && pack.bounds.every((value, i) =>
        i < 2 ? value <= selection.bounds[i] : value >= selection.bounds[i]));
    node.textContent = complete ? "已有同版本离线包覆盖选区和所选缩放级别。"
      : matches.length ? "与 " + formatNumber.format(matches.length) + " 个已安装区域重叠。"
      : "所选区域与已安装范围无重叠。";
    node.title = matches.map((pack) => uiText(pack.name) + " · v" + pack.installed_version +
      " · Z" + pack.minzoom + "–" + pack.maxzoom).join("\n");
  }

  function requestEstimate(selection, count) {
    const key = selection ? JSON.stringify([selection, source.provider === "http" ? coverageKey : ""]) : "";
    if (key === estimateKey) return;
    estimateKey = key;
    clearTimeout(estimateTimer);
    const amount = $("offline-estimate"), detail = $("offline-estimate-detail");
    detail.hidden = true;
    if (!selection) return;
    const label = formatNumber.format(count) + " 张瓦片";
    amount.textContent = label + " · 估算中…";
    estimateTimer = setTimeout(async () => {
      try {
        const estimate = await api(root + "/estimate", {method: "POST", body: selection});
        if (key !== estimateKey) return;
        const prefix = formatNumber.format(estimate.tile_count) + " 张瓦片";
        const known = estimate.payload_bytes !== null;
        amount.textContent = prefix + (known ? " · " + (estimate.basis === "exact" ? "载荷 " : "预计 ") +
          bytes(estimate.payload_bytes) : " · 暂无容量估算");
        detail.textContent = estimate.basis === "sampled" ? "按 " + estimate.sample_count + " 张分层样本估算，不含 MBTiles 开销。"
          : estimate.basis === "history" ? "按同版本已安装瓦片估算，不含 MBTiles 开销。"
          : known ? "按瓦片内容计算，不含 MBTiles 开销。" : "此远程源缺少覆盖所选级别的同版本样本。";
        detail.hidden = false;
      } catch (error) {
        if (key !== estimateKey) return;
        amount.textContent = label + " · 容量估算失败";
        detail.textContent = error.message;
        detail.hidden = false;
      }
    }, 260);
  }

  function regionName() {
    const options = $("offline-preset");
    return options.value ? options.selectedOptions[0].textContent : uiText(source?.name) + " 自选区域";
  }

  function showEstimate() {
    const [w, s, e, n] = chosenBounds();
    const low = $("offline-minzoom").valueAsNumber, high = $("offline-maxzoom").valueAsNumber;
    const valid = source && w < e && s < n && w >= source.bounds[0] && s >= source.bounds[1]
      && e <= source.bounds[2] && n <= source.bounds[3] && Number.isInteger(low) && Number.isInteger(high)
      && source.minzoom <= low && low <= high && high <= source.maxzoom;
    let count = 0;
    if (valid) {
      for (let z = low; z <= high; z++) {
        const [x, y, toX, toY] = tileRange([w, s, e, n], z);
        count += (toX - x + 1) * (toY - y + 1);
      }
    }
    const eligible = valid && count > 0 && count <= 4096;
    const selection = eligible ? downloadSelection() : null;
    if (!eligible) $("offline-estimate").textContent = !valid ? "请检查选区和缩放范围"
      : formatNumber.format(count) + " 张，超出 4,096 上限";
    showCoverage(valid ? downloadSelection() : null);
    requestEstimate(selection, count);
    const create = $("offline-create");
    create.disabled = !eligible || create.getAttribute("aria-busy") === "true";
    $("offline-focus").disabled = !valid && !mapBounds;
  }

  function usePreset() {
    if (!source) return;
    const value = $("offline-preset").value;
    const preset = value ? source.presets[Number(value)-1] : null;
    const bounds = preset?.bounds ?? source.bounds;
    mapBounds = null;
    $("offline-focus").textContent = "聚焦选区";
    fields.forEach((field, i) => { field.value = bounds[i]; });
    $("offline-minzoom").value = preset?.minzoom ?? source.minzoom;
    $("offline-maxzoom").value = preset?.maxzoom ?? Math.min(source.maxzoom, source.minzoom + 2);
    $("offline-name").value = regionName();
    drawMap();
    showEstimate();
    refreshMapFeatures();
  }

  function setAttribution() {
    const node = $("offline-attribution");
    node.replaceChildren();
    if (source.provider === "local" || source.provider === "bundled") {
      const link = element("a", uiText(source.attribution));
      link.href = "https://www.openstreetmap.org/copyright";
      link.target = "_blank";
      link.rel = "noopener";
      node.append(link);
    } else {
      node.textContent = uiText(source.attribution);
    }
  }

  async function changeSource() {
    const request = ++sourceRequest;
    source = null;
    mapBounds = null;
    draft = frame = null;
    offlineMap25D.setAvailable(false);
    mapKey = "";
    mapRequest++;
    errorText("offline-form-error");
    showEstimate();
    try {
      const data = await api(`${root}/sources/${$("offline-source").value}`);
      if (request !== sourceRequest) return;
      source = data;
      const versions = $("offline-version");
      versions.replaceChildren(...data.versions.map((version) => new Option(version, version)));
      versions.value = data.initial_version || data.version;
      const presets = $("offline-preset");
      presets.replaceChildren(...data.presets.map((preset, i) => new Option(uiText(preset.name), i+1)),
                              new Option("自选区域", ""));
      if (state.catalog.city && data.provider === "local" && data.id !== "hubei-osm-pbf") {
        const cityPreset = data.presets.findIndex((item) => item.name.includes("城区"));
        if (cityPreset >= 0) presets.value = String(cityPreset + 1);
        if (data.versions.includes("2.0")) versions.value = "2.0";
      }
      for (const name of ["minzoom", "maxzoom"]) {
        $("offline-" + name).min = data.minzoom;
        $("offline-" + name).max = data.maxzoom;
      }
      for (const input of [...fields, $("offline-minzoom"), $("offline-maxzoom"), presets, $("offline-select")]) {
        input.disabled = !!data.fixed_selection;
      }
      setAttribution();
      setViewMode("pan");
      usePreset();
    } catch (error) {
      if (request === sourceRequest) {
        drawMap();
        errorText("offline-form-error", error.message);
      }
    }
  }

  function setViewMode(mode) {
    viewMode = mode;
    offlineMap25D.setAvailable(source?.real);
    $("offline-map-tools").hidden = !source?.real;
    $("offline-pan").setAttribute("aria-pressed", String(mode === "pan"));
    $("offline-select").setAttribute("aria-pressed", String(mode === "select"));
    $("offline-map").classList.toggle("map-movable", !!source?.real && mode === "pan");
    $("offline-map").title = $("offline-map-hint").textContent = source?.real && mode === "pan"
      ? "拖动移动地图，滚轮缩放"
      : offlineMap25D.active() ? "在地图上拖动框选地面范围" : "在地图上拖动选择矩形";
  }

  async function refreshMapFeatures() {
    if (!source?.real) return;
    const bounds = mapBounds || source.bounds;
    const key = bounds.join(",");
    if (key === mapKey) return;
    mapKey = key;
    const request = ++mapRequest;
    try {
      const result = await api("/api/osm/map", {method: "POST", body: {bbox: bounds}});
      if (request !== mapRequest) return;
      source.features = result.features;
      drawMap();
    } catch (error) {
      if (request !== mapRequest) return;
      mapKey = "";
      errorText("offline-form-error", error.message);
    }
  }

  function drawMap() {
    const canvas = mapCanvas;
    const insets = NavConsole.sceneInsets(canvas);
    const bounds = mapBounds || source?.bounds;
    const coverage = bounds ? packs.filter((pack) => pack.installed_version && pack.installed_bytes)
      .map((pack) => overlap(pack.bounds, bounds)).filter(Boolean) : [];
    $("offline-coverage-key").hidden = !coverage.length;
    /* 2.5D：选区和拖拽草稿走共享投影；2D 保持原画布尺寸与绘制。 */
    if (source && offlineMap25D.active()) {
      const projection = offlineMap25D.render(bounds,
        {features: source.features, box: draft || chosenBounds(), coverage, insets});
      frame = projection ? {projection} : null;
      return;
    }
    /* Console：M3 平面模式也使用全尺寸场景；框选仍反算同一个绘制坐标系。 */
    const dark = NavConsole.dark();
    const {width, height} = dark ? canvas.getBoundingClientRect() : planarSize;
    if (!width || !height) return;
    const ratio = dark ? Math.min(2, window.devicePixelRatio || 1) : 1;
    const pixelWidth = Math.round(width * ratio), pixelHeight = Math.round(height * ratio);
    if (canvas.width !== pixelWidth) canvas.width = pixelWidth;
    if (canvas.height !== pixelHeight) canvas.height = pixelHeight;
    const ctx = canvas.getContext("2d");
    ctx.setTransform(ratio, 0, 0, ratio, 0, 0);
    ctx.fillStyle = token("map-ground");
    ctx.fillRect(0, 0, width, height);
    if (!source) {
      canvasText(ctx, "选择瓦片源以查看覆盖范围", width / 2, height / 2, "center");
      frame = null;
      return;
    }
    const [w, s, e, n] = bounds;
    const [x0, y0] = mercator(w, n), [x1, y1] = mercator(e, s);
    const availableWidth = width - (insets.right || 0), availableHeight = height - (insets.bottom || 0) - (insets.top || 0);
    const scale = Math.min(Math.max(1, availableWidth - 116) / (x1-x0), Math.max(1, availableHeight - 75) / (y1-y0));
    const dw = (x1-x0)*scale, dh = (y1-y0)*scale;
    const left = (availableWidth-dw)/2, top = (insets.top || 0) + (availableHeight-dh)/2;
    const xy = (lon, lat) => {
      const [x,y] = mercator(lon, lat);
      return [left+(x-x0)*scale, top+(y-y0)*scale];
    };
    frame = {left, top, dw, dh, x0, y0, scale, width, height};
    ctx.fillStyle = token("map-field");
    ctx.fillRect(left, top, dw, dh);
    ctx.strokeStyle = token("map-grid");
    ctx.lineWidth = Number(token("map-grid-width"));
    for (let i = 1; i < 8; i++) {
      const x = left + i*dw/8, y = top + i*dh/8;
      ctx.beginPath();
      ctx.moveTo(x, top); ctx.lineTo(x, top+dh);
      ctx.moveTo(left, y); ctx.lineTo(left+dw, y);
      ctx.stroke();
    }
    ctx.strokeStyle = token("map-edge");
    ctx.strokeRect(left, top, dw, dh);
    if (source.features) {
      ctx.save();
      ctx.beginPath();
      ctx.rect(left, top, dw, dh);
      ctx.clip();
      drawOsmLayers(ctx, source.features, xy);
      ctx.restore();
    }
    canvasText(ctx, w.toFixed(3) + "°", left, top+dh+22);
    canvasText(ctx, e.toFixed(3) + "°", left+dw, top+dh+22, "right");
    canvasText(ctx, n.toFixed(3) + "°", left-9, top+5, "right");
    canvasText(ctx, s.toFixed(3) + "°", left-9, top+dh, "right");
    const [west, south, east, north] = draft || chosenBounds();
    if (west < e && east > w && south < n && north > s) {
      const [startX, startY] = xy(Math.max(w, west), Math.min(n, north));
      const [endX, endY] = xy(Math.min(e, east), Math.max(s, south));
      // 使用地图专用的高对比选区颜色。
      ctx.fillStyle = token("map-selection");
      ctx.fillRect(startX, startY, endX-startX, endY-startY);
      ctx.strokeStyle = token("map-selection-line");
      ctx.lineWidth = Number(token("map-selection-width"));
      ctx.strokeRect(startX, startY, endX-startX, endY-startY);
      ctx.fillStyle = token("map-selection-line");
      const handle = Number(token("map-handle-size"));
      for (const x of [startX, endX]) {
        for (const y of [startY, endY]) ctx.fillRect(x - handle / 2, y - handle / 2, handle, handle);
      }
    }
    NavMap25D.installedCoverage(ctx, coverage, xy);
    for (const poi of source.points) {
      if (poi.lon < w || poi.lon > e || poi.lat < s || poi.lat > n) continue;
      const [x, y] = xy(poi.lon, poi.lat);
      ctx.beginPath();
      ctx.arc(x, y, Number(token("map-point-radius")), 0, 2*Math.PI);
      ctx.fillStyle = token("map-road");
      ctx.fill();
      ctx.strokeStyle = token("surface");
      ctx.lineWidth = Number(token("map-point-outline"));
      ctx.stroke();
    }
    if (source.provider === "local" && !source.real && !mapBounds) {
      const [x, y] = xy(114.395, 30.556);
      canvasText(ctx, "武 汉", x, y, "center");
      const [wx, wy] = xy(114.367, 30.526);
      canvasText(ctx, "珞珈山", wx + 8, wy + 14);
    }
  }

  function toggleFocus() {
    if (!source) return;
    if (mapBounds) {
      mapBounds = null;
    } else {
      const [w,s,e,n] = chosenBounds();
      const [sw,ss,se,sn] = source.bounds;
      const dx = (e-w)*.4, dy = (n-s)*.4;
      mapBounds = [Math.max(sw,w-dx), Math.max(ss,s-dy), Math.min(se,e+dx), Math.min(sn,n+dy)];
    }
    $("offline-focus").textContent = mapBounds ? "完整覆盖" : "聚焦选区";
    drawMap();
    showEstimate();
    refreshMapFeatures();
  }

  function mapCoordinate(event) {
    const canvas = mapCanvas, rect = canvas.getBoundingClientRect();
    if (frame.projection) {
      const xy = [event.clientX - rect.left, event.clientY - rect.top];
      return {xy, geo: frame.projection.inverseProject(...xy, source.bounds)};
    }
    const px = (event.clientX-rect.left) * frame.width/rect.width;
    const py = (event.clientY-rect.top) * frame.height/rect.height;
    const {left, top, dw, dh, x0, y0, scale} = frame;
    const x = Math.min(left+dw, Math.max(left, px)), y = Math.min(top+dh, Math.max(top, py));
    const lon = (x0+(x-left)/scale)*360-180;
    const lat = Math.atan(Math.sinh(Math.PI*(1-2*(y0+(y-top)/scale)))) * 180/Math.PI;
    const normalized = Number(lon.toFixed(6)), latRounded = Number(lat.toFixed(6));
    return {xy: [x, y], geo: [Math.max(source.bounds[0], Math.min(source.bounds[2], normalized)),
      Math.max(source.bounds[1], Math.min(source.bounds[3], latRounded))]};
  }

  function bindMap() {
    const canvas = mapCanvas;
    const cancelSelection = bindMapBoxSelection(canvas, (event) => frame && mapCoordinate(event),
      () => frame && (!source?.real || viewMode === "select"),
      (bounds) => {
        draft = bounds;
        drawMap();
      }, (bounds) => {
        $("offline-preset").value = "";
        $("offline-name").value = regionName();
        fields.forEach((field, i) => { field.value = bounds[i]; });
        showEstimate();
        drawMap();
      });
    offlineMap25D.bind($("offline-map-dimension"), () => {
      cancelSelection();
      setViewMode(viewMode);
      drawMap();
    });
    bindOsmViewport(canvas, $("offline-map-tools"), () => mapBounds || source?.bounds, () => source.bounds,
      (bounds, commit) => {
        mapBounds = bounds;
        $("offline-focus").textContent = "完整覆盖";
        drawMap();
        if (commit) refreshMapFeatures();
      }, () => source?.real && viewMode === "pan", () => offlineMap25D.projection);
    new ResizeObserver(() => {
      if (!NavConsole.railResizing() && (offlineMap25D.active() || NavConsole.dark())) drawMap();
    }).observe(canvas);
    canvas.addEventListener("pointerdown", () => {
      if (NavConsole.railResizing()) drawMap();
    }, {capture: true});
  }

  async function create(event) {
    event.preventDefault();
    if (!source) return;
    errorText("offline-form-error");
    const body = {...downloadSelection(), name: $("offline-name").value};
    const button = $("offline-create");
    button.disabled = true;
    button.setAttribute("aria-busy", "true");
    syncDownloadButton();
    try {
      await api(root + "/packs", {method: "POST", body});
      await refreshStatus();
      toast("已创建离线下载任务。");
    } catch (error) {
      errorText("offline-form-error", error.message);
    } finally {
      button.removeAttribute("aria-busy");
      syncDownloadButton();
      showEstimate();
    }
  }

  function packageAction(pack, action, label, className = "secondary") {
    const type = {pause: "pause", resume: "play", remove: "trash"}[action];
    const button = type ? rowAction(label, type, action === "remove") : element("button", label, "button " + className);
    button.type = "button";
    button.dataset.action = action;
    button.dataset.pack = pack.id;
    button.addEventListener("click", async () => {
      if (action === "remove" && !await confirmAction(`删除「${uiText(pack.name)}」及其瓦片缓存？`, "删除离线包")) return;
      button.disabled = true;
      errorText("offline-error");
      try {
        const base = `${root}/packs/${pack.id}`;
        if (action === "remove") {
          await api(base, {method: "DELETE"});
          updates.delete(pack.id);
        } else if (action === "preview") {
          setPreview(pack);
          NavConsole.offlinePreview(true);
          if (!NavConsole.dark()) $("offline-preview").scrollIntoView({block: "nearest"});
        } else {
          const result = await api(`${base}/${action}`, {method: "POST"});
          if (action === "check") {
            updates.set(pack.id, result.available ? result.latest : null);
            toast(result.available ? `有新版本 ${result.latest}` : "当前为最新版本。");
          } else if (action === "update") {
            updates.delete(pack.id);
            toast("已排入整包更新。");
          }
        }
        await refreshStatus();
      } catch (error) {
        errorText("offline-error", error.message);
      } finally {
        button.disabled = false;
      }
    });
    return button;
  }

  /* Console：M3 创建按钮反映队列进度，沿用现有的校验与提交入口。 */
  function syncDownloadButton() {
    const button = $("offline-create");
    const active = packs.find((pack) => pack.state === "queued" || pack.state === "downloading");
    const busy = button.getAttribute("aria-busy") === "true";
    const progress = !busy && NavConsole.dark() && active?.total ? Math.round(active.done / active.total * 100) : null;
    button.textContent = busy ? "正在创建…" : progress === null ? "开始下载" : `下载中 ${progress}%`;
    button.classList.toggle("console-downloading", progress !== null);
    button.style.setProperty("--job-progress", (progress ?? 0) + "%");
    if (progress === null) button.removeAttribute("aria-label");
    else button.setAttribute("aria-label", `当前下载进度 ${progress}%，开始新下载`);
  }

  function renderPackages(next) {
    const signature = JSON.stringify([next, [...updates]]);
    if (signature === packSignature) return;
    packSignature = signature;
    const target = $("offline-packs");
    const active = document.activeElement;
    target.replaceChildren();
    $("offline-list-info").textContent = `${next.length} 个任务或离线包`;
    if (!next.length) {
      target.append(emptyState("尚无下载任务。", ["开始下载", () => $("offline-source").focus()]));
    }
    for (const pack of next) {
      const row = element("article", undefined, "pack-row");
      row.dataset.state = pack.state;
      const desc = element("div");
      const update = updates.get(pack.id);
      const version = pack.installed_version ? `已安装 v${pack.installed_version}` : `目标 v${pack.version}`;
      desc.append(element("h3", uiText(pack.name)),
                  element("p", `${pack.format.toUpperCase()} Z${pack.minzoom}–${pack.maxzoom}，${version}`, "muted"));
      if (update) desc.append(element("p", `可更新到 v${update}`));
      if (pack.error) desc.append(element("p", uiText(pack.error), "pack-error"));
      const progress = element("div", undefined, "pack-progress");
      const bar = element("progress");
      bar.value = pack.done;
      bar.max = pack.total;
      bar.setAttribute("aria-label", uiText(pack.name) + "下载进度");
      const percent = Math.round(pack.done / pack.total * 100);
      const size = pack.state === "ready" ? bytes(pack.installed_bytes) : bytes(pack.received) + (pack.speed ? `，${bytes(pack.speed)}/s` : "");
      const state = statusLabels[pack.state] + (pack.installed_version && pack.state !== "ready" ? "（旧版可读）" : "");
      progress.append(element("p", `${state} ${pack.done}/${pack.total} (${percent}%)`), bar, element("p", size, "muted"));
      const actions = element("div", undefined, "actions");
      if (pack.state === "queued" || pack.state === "downloading") actions.append(packageAction(pack, "pause", "暂停"));
      if (pack.state === "paused" || pack.state === "failed") actions.append(packageAction(pack, "resume", "继续下载", "primary"));
      if (pack.installed_version) {
        actions.append(packageAction(pack, "preview", "预览"));
        const exportLink = element("a", "导出", "button secondary");
        exportLink.href = `${root}/packs/${pack.id}/file`;
        exportLink.download = "";
        actions.append(exportLink);
        if (pack.state === "ready") {
          actions.append(packageAction(pack, "check", "检查更新"));
          if (update) actions.append(packageAction(pack, "update", "下载新版", "primary"));
        }
      }
      actions.append(packageAction(pack, "remove", "删除", "danger"));
      row.append(desc, progress, actions);
      target.append(row);
    }
    if (active?.dataset.pack) {
      target.querySelector(`[data-pack="${active.dataset.pack}"][data-action="${active.dataset.action}"]`)?.focus({preventScroll: true});
    }
  }

  async function refreshStatus() {
    if (busy || state.view !== "offline") return;
    busy = true;
    try {
      const data = await api(root + "/status");
      packs = data.packs;
      const coverage = JSON.stringify(packs.filter((pack) => pack.installed_version && pack.installed_bytes)
        .map((pack) => [pack.id, pack.installed_version, pack.installed_bytes]));
      if (coverage !== coverageKey) {
        coverageKey = coverage;
        drawMap();
        showEstimate();
      }
      syncDownloadButton();
      const cache = data.cache;
      renderPackages(packs);
      metrics("offline-summary", [
        // UI：统计对象并入标签，省去重复说明。
        ["已安装离线地图包", String(packs.filter((pack) => pack.installed_version).length)],
        ["离线包占用", bytes(data.installed_bytes + data.partial_bytes), "已安装文件及续传文件"],
        ["缓存命中率", cache.requests ? new Intl.NumberFormat("zh-CN", {style: "percent", maximumFractionDigits: 1}).format(cache.hit_rate) : "—", "当前会话的内存与磁盘缓存"],
        // UI：磁盘范围并入标签，数值已含单位。
        ["当前卷可用空间", bytes(data.disk_free)],
      ]);
      const facts = [
        ["内存缓存", `${bytes(cache.memory_bytes)} / ${bytes(cache.memory_limit)}`],
        ["磁盘缓存", `${bytes(cache.disk_bytes)} / ${bytes(cache.disk_limit)}`],
        ["磁盘缓存文件", bytes(data.cache_file_bytes)],
        ["读取次数", cache.requests], ["内存 / 磁盘命中", `${cache.memory} / ${cache.disk}`],
        ["LRU 淘汰", `${cache.memory_evictions} / ${cache.disk_evictions}`],
        ["邻近瓦片预加载", cache.prefetched], ["未完成下载文件", bytes(data.partial_bytes)],
      ];
      $("offline-cache-facts").replaceChildren(...facts.map(([title, value]) => {
        const line = element("div");
        line.append(element("dt", title), element("dd", String(value), "mono"));
        return line;
      }));
      if (preview) {
        const selected = packs.find((pack) => pack.id === preview.pack.id);
        if (!selected?.installed_version) {
          preview = null;
          $("offline-preview").hidden = true;
          NavConsole.offlinePreview(false);
        } else if (selected.installed_version !== preview.pack.installed_version) {
          setPreview(selected);
        }
      }
    } catch (error) {
      errorText("offline-error", error.message);
    } finally {
      busy = false;
    }
  }

  function setPreview(pack) {
    preview = {pack, z: pack.minzoom, x: 0, y: 0};
    $("offline-preview").hidden = false;
    $("offline-preview-title").textContent = uiText(pack.name);
    $("offline-preview-credit").textContent = uiText(pack.installed_attribution);
    const select = $("offline-tile-zoom");
    select.replaceChildren(...Array.from({length: pack.maxzoom - pack.minzoom + 1},
                                       (_, i) => new Option(pack.minzoom+i, pack.minzoom+i)));
    select.value = pack.minzoom;
    centerTile();
  }

  function centerTile() {
    preview.z = Number($("offline-tile-zoom").value);
    const [x0, y0, x1, y1] = tileRange(preview.pack.bounds, preview.z);
    preview.x = Math.floor((x0+x1)/2);
    preview.y = Math.floor((y0+y1)/2);
    readTile();
  }

  function* protobuf(raw) {
    let pos = 0;
    const number = () => {
      let value = 0, multiplier = 1;
      while (pos < raw.length && multiplier <= 2**63) {
        const byte = raw[pos++];
        value += (byte & 127) * multiplier;
        if (byte < 128) return value;
        multiplier *= 128;
      }
      throw new Error("PBF 字段不完整。");
    };
    while (pos < raw.length) {
      const key = number(), tag = Math.floor(key/8), wire = key%8;
      if (wire === 0) yield [tag, number()];
      else if (wire === 2) {
        const length = number();
        if (length > raw.length-pos) throw new Error("PBF 字段长度无效。");
        yield [tag, raw.subarray(pos, pos+length)];
        pos += length;
      } else if (wire === 1 || wire === 5) pos += wire === 1 ? 8 : 4;
      else throw new Error("PBF 编码类型不受支持。");
    }
  }

  function packedIntegers(raw) {
    const values = [];
    let value = 0, multiplier = 1;
    for (const byte of raw) {
      value += (byte & 127)*multiplier;
      multiplier *= 128;
      if (byte < 128) { values.push(value); value = 0; multiplier = 1; }
      else if (multiplier > 2**35) throw new Error("几何命令超出范围。");
    }
    if (multiplier !== 1) throw new Error("几何命令不完整。");
    return values;
  }

  function drawVector(ctx, raw, size) {
    let count = 0;
    ctx.fillStyle = token("map-field");
    ctx.fillRect(0, 0, size, size);
    const delta = (value) => value % 2 ? -(value+1)/2 : value/2;
    for (const [tag, layer] of protobuf(raw)) {
      if (tag !== 3 || !(layer instanceof Uint8Array)) continue;
      const info = [...protobuf(layer)];
      const layerName = new TextDecoder().decode(info.find(([key, value]) => key === 1 && value instanceof Uint8Array)?.[1]);
      const color = {water: "map-water", buildings: "map-building", roads: "map-road", pois: "map25d-point"}[layerName];
      const scale = size/(info.find(([key]) => key === 5)?.[1] || 4096);
      for (const [key, feature] of info) {
        if (key !== 2 || !(feature instanceof Uint8Array)) continue;
        const fields = new Map(protobuf(feature)), geometry = fields.get(4), type = fields.get(3);
        if (!(geometry instanceof Uint8Array) || ![1,2,3].includes(type)) continue;
        const commands = packedIntegers(geometry);
        let x = 0, y = 0, pos = 0;
        ctx.beginPath();
        while (pos < commands.length) {
          const command = commands[pos++], code = command % 8, repeats = Math.floor(command/8);
          if (code === 7 && repeats === 1) { ctx.closePath(); continue; }
          if (![1,2].includes(code) || pos+2*repeats > commands.length) throw new Error("无法解析矢量几何。");
          for (let i = 0; i < repeats; i++) {
            x += delta(commands[pos++]); y += delta(commands[pos++]);
            if (type === 1) {
              ctx.moveTo(x*scale+4, y*scale); ctx.arc(x*scale, y*scale, 4, 0, 2*Math.PI);
            } else if (code === 1) ctx.moveTo(x*scale, y*scale);
            else ctx.lineTo(x*scale, y*scale);
          }
        }
        ctx.fillStyle = token(color || (type === 1 ? "text-secondary" : "map-polygon"));
        ctx.strokeStyle = token(color || "text-secondary");
        ctx.lineWidth = color ? 1 : 2;
        if (type !== 2) ctx.fill("evenodd");
        if (type !== 1) ctx.stroke();
        count++;
      }
    }
    return count;
  }

  async function readTile() {
    const {pack, z, x, y} = preview;
    const request = ++tileRequest;
    const url = `${root}/packs/${pack.id}`;
    const start = performance.now();
    const ctx = $("offline-tile").getContext("2d");
    ctx.canvas.classList.toggle("osm-tile", /^(wuhan|hubei)-osm-/.test(pack.source));
    const size = ctx.canvas.width;
    ctx.clearRect(0, 0, size, size);
    $("offline-preview-source").textContent = `${pack.installed_format.toUpperCase()} v${pack.installed_version}`;
    $("offline-tile-address").textContent = `XYZ ${z} / ${x} / ${y}`;
    $("offline-tile-info").textContent = "读取中";
    try {
      const response = await fetch(`${url}/tiles/${z}/${x}/${y}`);
      if (!response.ok) throw new Error("此瓦片不可用。");
      const tier = tierLabels[response.headers.get("X-NavStore-Cache")] || "本地读取";
      let details = "";
      if (pack.installed_format === "png") {
        const image = await createImageBitmap(await response.blob());
        if (request === tileRequest) ctx.drawImage(image, 0, 0, size, size);
        image.close();
      } else {
        let raw = new Uint8Array(await response.arrayBuffer());
        if (raw[0] === 31 && raw[1] === 139) {
          const stream = new Blob([raw]).stream().pipeThrough(new DecompressionStream("gzip"));
          raw = new Uint8Array(await new Response(stream).arrayBuffer());
        }
        if (request === tileRequest) details = `，${drawVector(ctx, raw, size)} 个要素`;
      }
      if (request !== tileRequest) return;
      $("offline-tile-info").textContent = `${tier}，耗时 ${(performance.now()-start).toFixed(1)} ms${details}`;
      api(url + "/prefetch", {method: "POST", body: {z,x,y}}).catch(() => {});
      refreshStatus();
    } catch (error) {
      if (request === tileRequest) $("offline-tile-info").textContent = error.message;
    }
  }

  function bind() {
    $("offline-form").addEventListener("submit", create);
    $("offline-focus").addEventListener("click", toggleFocus);
    $("offline-pan").addEventListener("click", () => setViewMode("pan"));
    $("offline-select").addEventListener("click", () => setViewMode("select"));
    $("offline-source").addEventListener("change", changeSource);
    $("offline-version").addEventListener("change", showEstimate);
    $("offline-preset").addEventListener("change", usePreset);
    for (const field of fields) field.addEventListener("input", () => {
      $("offline-preset").value = "";
      drawMap();
      showEstimate();
    });
    for (const name of ["minzoom", "maxzoom"]) $("offline-"+name).addEventListener("input", showEstimate);
    $("offline-tile-zoom").addEventListener("change", centerTile);
    $("offline-tile-reload").addEventListener("click", readTile);
    $("offline-tile-directions").addEventListener("click", (event) => {
      const button = event.target.closest("button");
      if (!button || !preview) return;
      const [x0,y0,x1,y1] = tileRange(preview.pack.bounds, preview.z);
      preview.x = Math.max(x0, Math.min(x1, preview.x+Number(button.dataset.dx)));
      preview.y = Math.max(y0, Math.min(y1, preview.y+Number(button.dataset.dy)));
      readTile();
    });
    $("offline-clear").addEventListener("click", async (event) => {
      const button = event.currentTarget;
      if (!await confirmAction("清空内存和磁盘中的瓦片缓存？", "清空缓存")) return;
      button.disabled = true;
      try {
        await api(root + "/cache/clear", {method: "POST"});
        await refreshStatus();
        toast("瓦片缓存已清空。");
      } catch (error) {
        errorText("offline-error", error.message);
      } finally {
        button.disabled = false;
      }
    });
    bindMap();
    setInterval(refreshStatus, 850);
  }

  async function open() {
    refreshStatus();
    if (initialized) drawMap();
    if (!initialized) {
      try {
        const catalog = await api(root + "/catalog");
        $("offline-source").replaceChildren(...catalog.sources.map((item) => new Option(uiText(item.name), item.id)));
        bind();
        initialized = true;
        await changeSource();
      } catch (error) { errorText("offline-form-error", error.message); }
    }
  }

  return {open, redraw() { drawMap(); syncDownloadButton(); }};
})();
