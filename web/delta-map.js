"use strict";

window.NavDeltaMap = (() => {
  const {mercator, geographic} = NavMap25D;
  const kinds = {add: "新增", replace: "替换", delete: "删除"};

  function tileBounds({z, x, y}) {
    const side = 2 ** z;
    return [x / side, y / side, (x + 1) / side, (y + 1) / side];
  }

  function union(rectangles) {
    return rectangles.reduce((a, b) => [
      Math.min(a[0], b[0]), Math.min(a[1], b[1]), Math.max(a[2], b[2]), Math.max(a[3], b[3]),
    ]);
  }

  function open(report) {
    const content = element("div", undefined, "delta-map-dialog");
    const [west, south, east, north] = report.bounds;
    const packageBox = [...mercator(west, north), ...mercator(east, south)];
    const tiles = report.tile_changes.map((tile, index) => ({...tile, index, bounds: tileBounds(tile)}));
    const zooms = [...new Set(tiles.map((tile) => tile.z))].sort((a, b) => a - b);
    const summary = element("p", report.name + " · v" + report.base + " → v" + report.target, "delta-map-summary");
    const stats = element("p", tiles.length + " 张变更瓦片 · 新版 " + report.tile_count +
      " 张 · 差量传输 " + bytes(report.patch_bytes), "muted");
    const stage = element("div", undefined, "delta-map-stage");
    const figure = element("div", undefined, "delta-map-figure");
    const canvas = element("canvas");
    canvas.id = "delta-change-map";
    canvas.setAttribute("role", "img");
    canvas.setAttribute("aria-label", "变更瓦片位置，可使用旁边的 XYZ 列表选择");
    const legend = element("div", undefined, "delta-map-legend");
    for (const [kind, label] of Object.entries(kinds)) {
      const key = element("span", label, "delta-map-key");
      key.dataset.kind = kind;
      legend.append(key);
    }
    legend.append(element("span", "离线包选区", "coverage-key delta-package-key"));
    const credit = element("p", report.attribution, "muted delta-map-credit");
    figure.append(canvas, legend, credit);
    const sidebar = element("div", undefined, "delta-map-sidebar");
    const zoomLabel = element("label", "缩放级别", "field");
    const zoom = element("select");
    zoom.id = "delta-map-zoom";
    zoom.append(new Option("全部级别", ""), ...zooms.map((z) => new Option("Z" + z, z)));
    zoom.disabled = !zooms.length;
    zoomLabel.append(zoom);
    const addressLabel = element("label", "瓦片 XYZ", "field");
    const addresses = element("select");
    addresses.id = "delta-map-addresses";
    addresses.size = 7;
    addressLabel.append(addresses);
    const selected = element("output", "", "delta-map-selection");
    selected.id = "delta-map-selection";
    sidebar.append(zoomLabel, addressLabel, selected);
    stage.append(figure, sidebar);
    content.append(summary, stats, stage);
    openDialog("变更瓦片", content);

    let features = [], displayed = [], hitBoxes = [];
    let extent = packageBox;
    function draw() {
      const {width, height} = canvas.getBoundingClientRect();
      if (!width || !height) return;
      const ratio = Math.min(window.devicePixelRatio || 1, 2);
      canvas.width = Math.round(width * ratio);
      canvas.height = Math.round(height * ratio);
      const ctx = canvas.getContext("2d");
      ctx.setTransform(ratio, 0, 0, ratio, 0, 0);
      ctx.fillStyle = token("map-ground");
      ctx.fillRect(0, 0, width, height);
      const [left, top, right, bottom] = extent;
      const scale = Math.min((width - 24) / (right - left), (height - 24) / (bottom - top));
      const x0 = (width - (right - left) * scale) / 2, y0 = (height - (bottom - top) * scale) / 2;
      const xy = (x, y) => [x0 + (x - left) * scale, y0 + (y - top) * scale];
      const project = (lon, lat) => xy(...mercator(lon, lat));
      const pixels = (box) => {
        const [x, y] = xy(box[0], box[1]);
        return [x, y, (box[2] - box[0]) * scale, (box[3] - box[1]) * scale];
      };
      drawOsmLayers(ctx, features, project);
      hitBoxes = displayed.map((tile) => {
        const rect = pixels(tile.bounds);
        ctx.strokeStyle = ctx.fillStyle = token("delta-" + tile.kind);
        ctx.globalAlpha = .18;
        ctx.fillRect(...rect);
        ctx.globalAlpha = 1;
        ctx.lineWidth = 1.6;
        ctx.strokeRect(...rect);
        return {tile, rect};
      });
      ctx.strokeStyle = token("installed-coverage-line");
      ctx.setLineDash([6, 4]);
      ctx.strokeRect(...pixels(packageBox));
      ctx.setLineDash([]);
      const active = hitBoxes.find(({tile}) => String(tile.index) === addresses.value);
      if (active) {
        ctx.strokeStyle = token("text-primary");
        ctx.lineWidth = 3;
        ctx.strokeRect(...active.rect);
      }
    }

    function showSelection() {
      const tile = displayed.find((item) => String(item.index) === addresses.value);
      selected.textContent = tile ? kinds[tile.kind] + " · " + tile.z + "/" + tile.x + "/" + tile.y : "";
      draw();
    }

    function filter() {
      displayed = zoom.value ? tiles.filter((tile) => tile.z === Number(zoom.value)) : tiles;
      extent = union([packageBox, ...displayed.map((tile) => tile.bounds)]);
      addresses.replaceChildren(...displayed.map((tile) =>
        new Option(kinds[tile.kind] + " · " + tile.z + "/" + tile.x + "/" + tile.y, tile.index)));
      addresses.disabled = !displayed.length;
      if (!displayed.length) addresses.append(new Option("本次无瓦片内容变更", ""));
      showSelection();
    }

    zoom.addEventListener("change", filter);
    addresses.addEventListener("change", showSelection);
    canvas.addEventListener("click", (event) => {
      const box = canvas.getBoundingClientRect();
      const x = event.clientX - box.left, y = event.clientY - box.top;
      const hit = hitBoxes.slice().reverse().find(({rect: [left, top, width, height]}) =>
        x >= left && x <= left + width && y >= top && y <= top + height);
      if (!hit) return;
      addresses.value = hit.tile.index;
      showSelection();
    });
    filter();
    const observer = new ResizeObserver(draw);
    observer.observe(canvas);
    $("dialog").addEventListener("close", () => observer.disconnect(), {once: true});

    const [left, top, right, bottom] = union([packageBox, ...tiles.map((tile) => tile.bounds)]);
    const [w, n] = geographic(left, top), [e, s] = geographic(right, bottom);
    canvas.setAttribute("aria-busy", "true");
    api("/api/osm/map", {method: "POST", body: {bbox: [w, s, e, n]}}).then((result) => {
      if (!content.isConnected) return;
      features = result.features;
      if (!features.length) credit.textContent = "本机无此范围的底图。 " + report.attribution;
      draw();
    }).catch(() => {
      if (content.isConnected) credit.textContent = "本机底图不可用。 " + report.attribution;
    }).finally(() => canvas.removeAttribute("aria-busy"));
  }

  return {open};
})();
