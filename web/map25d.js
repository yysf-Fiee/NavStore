/* 2.5D：独立渲染模块，经本地静态资源 app.js 在页面中加载。 */
window.NavMap25D = (() => {
  "use strict";

  const radians = Math.PI / 180;
  const circumference = 2 * Math.PI * 6378137;
  const circle = 2 * Math.PI;
  const clamp = (value, min, max) => Math.max(min, Math.min(max, value));
  const rounded = (value) => Number(value.toFixed(6));
  const initialMode = () => matchMedia("(prefers-reduced-motion: reduce)").matches ? "2d" : "25d";
  const corners = ([w, s, e, n]) => [[w, n], [e, n], [e, s], [w, s]];
  const validBox = (box) => box?.every(Number.isFinite) && box[0] < box[2] && box[1] < box[3];
  const intersects = (a, b) => a[0] <= b[2] && a[2] >= b[0] && a[1] <= b[3] && a[3] >= b[1];
  const overlaps = (a, b) => a.left < b.right && a.right > b.left && a.top < b.bottom && a.bottom > b.top;

  /* 2.5D：离线瓦片同坐标系。归一坐标的 Y 已朝南，再换算成米。 */
  function mercator(lon, lat, zoom = 0) {
    const scale = 2 ** zoom;
    return [(lon + 180) / 360 * scale,
      (1 - Math.asinh(Math.tan(clamp(lat, -85.05112878, 85.05112878) * radians)) / Math.PI) / 2 * scale];
  }

  function geographic(x, y) {
    return [x * 360 - 180, Math.atan(Math.sinh(Math.PI * (1 - 2 * y))) / radians];
  }

  function extent(points) {
    const bounds = [Infinity, Infinity, -Infinity, -Infinity];
    for (const [x, y] of points) {
      bounds[0] = Math.min(bounds[0], x);
      bounds[1] = Math.min(bounds[1], y);
      bounds[2] = Math.max(bounds[2], x);
      bounds[3] = Math.max(bounds[3], y);
    }
    return bounds;
  }

  function fit(bounds, width, height, mode = "25d", insets = {}) {
    /* Console：保留全尺寸场景，在 HUD 留出的区域内适配视野。 */
    const areaWidth = width - (insets.right || 0);
    const areaHeight = height - (insets.top || 0) - (insets.bottom || 0);
    const cx = areaWidth / 2, cy = (insets.top || 0) + areaHeight / 2;
    const [nw, , se] = corners(bounds).map(([lon, lat]) => mercator(lon, lat));
    const mid = [(nw[0] + se[0]) / 2, (nw[1] + se[1]) / 2];
    const [centerLon, centerLat] = geographic(...mid);
    const bearing = mode === "25d" ? -18 : 0, pitch = mode === "25d" ? 50 : 0;
    const cos = Math.cos(bearing * radians), sin = Math.sin(bearing * radians);
    const tilt = mode === "25d" ? Math.sin(pitch * radians) : 1;
    const lift = mode === "25d" ? Math.cos(pitch * radians) : 0;
    const rotate = (x, y) => {
      const u = (x - mid[0]) * circumference, v = (y - mid[1]) * circumference;
      return [u * cos - v * sin, u * sin + v * cos];
    };
    const [left, top, right, bottom] = extent(corners(bounds).map(([lon, lat]) => {
      const [x, y] = rotate(...mercator(lon, lat));
      return [x, y * tilt];
    }));
    const scale = Math.min(Math.max(areaWidth - 96, areaWidth / 4, 1) / Math.max(1, right - left),
      Math.max(areaHeight - 80, areaHeight / 4, 1) / Math.max(1, bottom - top));
    const view = {centerLon, centerLat, scale, bearing, pitch, mode};
    const project = (lon, lat, heightMeters = 0) => {
      const [x, y] = rotate(...mercator(lon, lat));
      return [cx + x * scale, cy + (y * tilt - heightMeters * lift) * scale];
    };
    const ground = (px, py) => {
      const rx = (px - cx) / (scale * circumference);
      const ry = (py - cy) / (tilt * scale * circumference);
      return [mid[0] + rx * cos + ry * sin, mid[1] - rx * sin + ry * cos];
    };
    const inverseProject = (px, py, limit) => geographic(...ground(px, py)).map((value, i) =>
      limit ? clamp(rounded(value), limit[i], limit[i + 2]) : rounded(value));
    const shift = (box, dx, dy) => {
      const anchor = ground(0, 0), moved = ground(dx, dy);
      const translate = (lon, lat) => mercator(lon, lat).map((value, i) => value + anchor[i] - moved[i]);
      return [...geographic(...translate(box[0], box[1])), ...geographic(...translate(box[2], box[3]))];
    };
    const visible = extent(corners([0, 0, width, height]).map(([x, y]) => geographic(...ground(x, y))));
    return {view, project, inverseProject, shift, visible, depth: (lon, lat) => rotate(...mercator(lon, lat))[1]};
  }

  /* 2.5D：API 没有要素 ID 时以几何与名称作稳定标识，避免重绘时跳高。 */
  function buildingHeight(feature) {
    const identity = String(feature.id ?? (feature.name + "|" + JSON.stringify(feature.geometry.coordinates)));
    let hash = 2166136261;
    for (let i = 0; i < identity.length; i++) hash = Math.imul(hash ^ identity.charCodeAt(i), 16777619);
    return 9 + ((hash >>> 0) % 6) * 3;
  }

  const indexed = new WeakMap();
  const empty = [];
  function index(features) {
    if (indexed.has(features)) return indexed.get(features);
    const items = [];
    for (const feature of features) {
      const {kind, name, geometry} = feature;
      const {type, coordinates} = geometry;
      const polygons = type === "Polygon" ? [coordinates] : type === "MultiPolygon" ? coordinates : [];
      const point = type === "Point" ? coordinates : null;
      const lines = type === "LineString" ? [coordinates] : type === "MultiLineString" ? coordinates : [];
      const paths = polygons.length ? polygons.flat() : lines;
      const points = point ? [point] : paths.flat();
      if (!points.length) continue;
      const bounds = extent(points);
      const main = paths[0];
      const label = point || main[Math.floor(main.length / 2)];
      items.push({kind, name, point, paths, polygons, bounds, label,
        height: kind === "buildings" && polygons.length ? buildingHeight(feature) : 0});
    }
    indexed.set(features, items);
    return items;
  }

  function trace(path, points, close = false, offset = 0) {
    if (!points.length) return;
    path.moveTo(points[0][0], points[0][1] + offset);
    for (let i = 1; i < points.length; i++) path.lineTo(points[i][0], points[i][1] + offset);
    if (close) path.closePath();
  }

  function shade(color, factor) {
    const rgb = color.match(/[\da-f]{2}/gi).map((channel) => Math.round(parseInt(channel, 16) * factor));
    return `rgb(${rgb.join(",")})`;
  }

  function extrusion(ctx, building, projection, style) {
    const {project, view} = projection;
    const elevation = building.height * view.scale * Math.cos(view.pitch * radians);
    const roof = new Path2D(), footprint = new Path2D();
    const sides = [new Path2D(), new Path2D()];
    for (const polygon of building.polygons) {
      for (const [ringIndex, ring] of polygon.entries()) {
        const base = ring.map(([lon, lat]) => project(lon, lat));
        if (base.length < 3) continue;
        trace(footprint, base, true);
        trace(roof, base, true, -elevation);
        let area = 0;
        for (let i = 0; i < base.length; i++) {
          const [x, y] = base[i], [nx, ny] = base[(i + 1) % base.length];
          area += x * ny - nx * y;
        }
        const normal = Math.sign(area) * (ringIndex ? -1 : 1);
        for (let i = 0; i < base.length; i++) {
          const [x, y] = base[i], [nx, ny] = base[(i + 1) % base.length];
          if ((x - nx) * normal <= 0) continue;
          const side = (ny - y) * normal < 0 ? 0 : 1;
          trace(sides[side], [[x, y], [nx, ny], [nx, ny - elevation], [x, y - elevation]], true);
        }
      }
    }
    ctx.save();
    ctx.translate(Math.min(7, 1 + elevation * .55), Math.min(5, 1 + elevation * .35));
    ctx.fillStyle = style.shadow;
    ctx.fill(footprint, "evenodd");
    ctx.restore();
    ctx.fillStyle = style.left;
    ctx.fill(sides[0]);
    ctx.fillStyle = style.right;
    ctx.fill(sides[1]);
    ctx.fillStyle = style.roof;
    ctx.fill(roof, "evenodd");
    ctx.strokeStyle = style.roofEdge;
    ctx.lineWidth = 1;
    ctx.stroke(roof);
  }

  function groundLayers(ctx, projection, bounds, items, style, width, height) {
    const {project, depth} = projection;
    ctx.fillStyle = style.ground;
    ctx.fillRect(0, 0, width, height);
    const [w, s, e, n] = bounds;
    const grid = new Path2D();
    for (let i = 0; i <= 8; i++) {
      const lon = w + (e - w) * i / 8, lat = s + (n - s) * i / 8;
      trace(grid, [project(lon, s), project(lon, n)]);
      trace(grid, [project(w, lat), project(e, lat)]);
    }
    ctx.lineWidth = style.gridWidth;
    ctx.strokeStyle = style.grid;
    ctx.stroke(grid);

    /* 2.5D：道路合批；面逐个填充，保留水系内环且不抵消重合水面。 */
    const roads = new Path2D(), waterLines = new Path2D(), buildings = [];
    for (const item of items) {
      if (item.height) {
        const [x, y, right, bottom] = item.bounds;
        buildings.push([depth((x + right) / 2, (y + bottom) / 2), item]);
      } else if (item.kind === "roads" || item.kind === "water") {
        const target = item.kind === "roads" ? roads : waterLines;
        for (const polygon of item.polygons) {
          const path = new Path2D();
          for (const ring of polygon) trace(path, ring.map(([lon, lat]) => project(lon, lat)), true);
          ctx.fillStyle = item.kind === "water" ? style.water : style.road;
          ctx.fill(path, "evenodd");
        }
        if (!item.polygons.length) {
          for (const line of item.paths) trace(target, line.map(([lon, lat]) => project(lon, lat)));
        }
      }
    }
    ctx.lineJoin = ctx.lineCap = "round";
    ctx.strokeStyle = style.water;
    ctx.stroke(waterLines);
    ctx.strokeStyle = style.road;
    ctx.lineWidth = style.baseRoadWidth;
    ctx.stroke(roads);
    for (const [, item] of buildings.sort((a, b) => a[0] - b[0])) extrusion(ctx, item, projection, style);
  }

  function dot(ctx, x, y, radius, fill, outline, lineWidth) {
    ctx.beginPath();
    ctx.arc(x, y, radius, 0, circle);
    ctx.fillStyle = fill;
    ctx.fill();
    if (outline) {
      ctx.lineWidth = lineWidth;
      ctx.strokeStyle = outline;
      ctx.stroke();
    }
  }

  function selection(ctx, bounds, project, style) {
    if (!validBox(bounds)) return;
    const points = corners(bounds).map(([lon, lat]) => project(lon, lat));
    const path = new Path2D();
    trace(path, points, true);
    ctx.fillStyle = style.selection;
    ctx.fill(path);
    ctx.lineWidth = style.selectionWidth;
    ctx.strokeStyle = ctx.fillStyle = style.selectionEdge;
    ctx.stroke(path);
    const size = style.handleSize;
    for (const [x, y] of points) ctx.fillRect(x - size / 2, y - size / 2, size, size);
  }

  /* 2.5D：两种视图共用原有的四方向候选与查询标签阈值。 */
  function hitLabels(ctx, points, area, font, paint, placed = []) {
    if (points.length >= 18) return placed;
    ctx.font = font;
    for (const {name, px, py} of points) {
      const label = name.length > 20 ? name.slice(0, 19) + "…" : name;
      const width = ctx.measureText(label).width;
      for (const [x, y] of [[px + 9, py - 8], [px - 9 - width, py - 8],
                            [px + 9, py + 19], [px - 9 - width, py + 19]]) {
        const rect = {left: x - 2, right: x + width + 2, top: y - 15, bottom: y + 2};
        if (rect.left < area.left || rect.right > area.right || rect.top < area.top || rect.bottom > area.bottom) continue;
        if (placed.some((other) => overlaps(rect, other))) continue;
        if (points.some((p) => p.px + 5 > rect.left && p.px - 5 < rect.right &&
            p.py + 5 > rect.top && p.py - 5 < rect.bottom)) continue;
        paint(label, x, y);
        placed.push(rect);
        break;
      }
    }
    return placed;
  }

  function baseLabels(ctx, items, project, dimensions, style, paint, placed, usedNames) {
    const cells = new Set();
    let count = 0;
    for (const {kind, name, label} of items) {
      if (count === 25) break;
      if (!label || !name || kind === "buildings" || name.startsWith("未命名道路") || usedNames.has(name)) continue;
      const [x, y] = project(label[0], label[1]);
      const {width, height} = dimensions;
      if (x <= 60 || x >= width - 60 || y <= 25 || y >= height - 25) continue;
      const cell = `${Math.floor(x / 100)}:${Math.floor(y / 34)}`;
      if (cells.has(cell)) continue;
      const text = name.length > 14 ? name.slice(0, 13) + "…" : name;
      const half = ctx.measureText(text).width / 2 + 3;
      const rect = {left: x - half, right: x + half, top: y - 17, bottom: y + 1};
      if (placed.some((other) => overlaps(rect, other))) continue;
      paint(text, x, y - 4, "center", kind === "water" ? style.waterLabel : style.label);
      cells.add(cell);
      usedNames.add(name);
      placed.push(rect);
      count++;
    }
  }

  /* 2.5D：每个画布独立持有视图、静态缓存与屏幕拾取结果。 */
  function create(canvas, {token, font, canvasText, readout, onPick}) {
    const panel = canvas.closest(".panel");
    const layer = document.createElement("canvas");
    let mode = initialMode(), available = false, button, projection, cache;
    let picks = [], pressed = null;
    const active = () => available && mode === "25d";
    const sync = () => {
      panel.classList.toggle("map-dark", active());
      if (button) {
        button.textContent = active() ? "2.5D" : "2D";
        button.setAttribute("aria-pressed", String(active()));
      }
      if (!active()) {
        projection = null;
        readout.hidden = true;
      }
    };
    function setAvailable(value) {
      available = Boolean(value);
      sync();
    }
    function bind(toggle, repaint) {
      button = toggle;
      sync();
      toggle.addEventListener("click", () => {
        if (!available) return;
        mode = mode === "25d" ? "2d" : "25d";
        sync();
        repaint();
      });
      canvas.addEventListener("pointerdown", (event) => {
        if (active() && event.button === 0) pressed = [event.pointerId, event.clientX, event.clientY];
      });
      canvas.addEventListener("pointercancel", () => { pressed = null; });
      canvas.addEventListener("pointerup", (event) => {
        const down = pressed;
        pressed = null;
        if (!active() || down?.[0] !== event.pointerId || Math.hypot(event.clientX - down[1], event.clientY - down[2]) > 4) return;
        const rect = canvas.getBoundingClientRect();
        const x = event.clientX - rect.left, y = event.clientY - rect.top;
        let closest = null, distance = 10;
        for (const point of picks) {
          const delta = Math.hypot(point.px - x, point.py - y);
          if (delta <= distance) [closest, distance] = [point, delta];
        }
        readout.hidden = !closest;
        if (closest) readout.textContent = closest.name;
        if (closest?.index !== undefined) onPick?.(closest.index);
      });
    }

    let style;
    function render(bounds, {features = empty, rows = empty, box, selected, insets = {}} = {}) {
      const {width, height} = canvas.getBoundingClientRect();
      if (!width || !height || !validBox(bounds)) return null;
      if (!style) {
        const t = (key) => token("map25d-" + key);
        style = {ground: t("ground"), grid: t("grid"), road: t("road"), water: t("water"),
          roof: t("roof"), roofEdge: t("roof-edge"), shadow: t("shadow"), left: shade(t("roof"), .72),
          right: shade(t("roof"), .55), label: t("label"), waterLabel: t("water-label"), point: t("point"),
          hit: t("hit"), haloOuter: t("halo-outer"), haloMiddle: t("halo-middle"), haloCore: t("halo-core"),
          selection: t("selection"), selectionEdge: t("selection-edge"), selectionWidth: +token("map-selection-width"),
          handleSize: +token("map-handle-size"), baseRoadWidth: +t("road-width"), hitWidth: +token("map-road-width"),
          gridWidth: +token("map-grid-width"), pointOutline: +token("map-point-outline")};
      }
      const ratio = Math.min(2, window.devicePixelRatio || 1);
      const pixelWidth = Math.round(width * ratio), pixelHeight = Math.round(height * ratio);
      if (canvas.width !== pixelWidth) canvas.width = pixelWidth;
      if (canvas.height !== pixelHeight) canvas.height = pixelHeight;
      const key = [mode, width, height, ratio, ...bounds, insets.right, insets.bottom, insets.top].join(",");
      if (cache?.key !== key || cache.features !== features) {
        if (cache?.key !== key) readout.hidden = true;
        projection = fit(bounds, width, height, mode, insets);
        const items = index(features).filter((item) => intersects(item.bounds, projection.visible));
        layer.width = pixelWidth;
        layer.height = pixelHeight;
        const ctx = layer.getContext("2d");
        ctx.setTransform(ratio, 0, 0, ratio, 0, 0);
        groundLayers(ctx, projection, bounds, items, style, width, height);
        cache = {key, features, items};
      } else if (!projection) {
        projection = fit(bounds, width, height, mode, insets);
      }
      const {project, visible} = projection;
      const ctx = canvas.getContext("2d");
      ctx.setTransform(1, 0, 0, 1, 0, 0);
      ctx.drawImage(layer, 0, 0);
      ctx.setTransform(ratio, 0, 0, ratio, 0, 0);
      ctx.lineJoin = ctx.lineCap = "round";
      selection(ctx, box, project, style);

      picks = [];
      const namedHits = [];
      for (const item of cache.items) {
        if (item.kind !== "pois" || !item.point) continue;
        const [px, py] = project(...item.point);
        dot(ctx, px, py, 2, style.point);
        if (item.name) picks.push({name: item.name, px, py});
      }
      const lines = new Path2D();
      for (const [index, row] of rows.entries()) {
        if (row.geometry) {
          trace(lines, row.geometry.map(([lon, lat]) => project(lon, lat)));
          continue;
        }
        const {lon, lat, name} = row;
        if (!intersects([lon, lat, lon, lat], visible)) continue;
        const [px, py] = project(lon, lat);
        dot(ctx, px, py, 14, style.haloOuter);
        dot(ctx, px, py, 8, style.haloMiddle);
        dot(ctx, px, py, 3, style.haloCore, style.ground, style.pointOutline);
        if (selected === row) dot(ctx, px, py, 7, style.haloMiddle, style.hit, 1.5);
        picks.push({name: name || "#" + row.id, px, py, index});
        if (name) namedHits.push({name, px, py});
      }
      ctx.strokeStyle = style.hit;
      ctx.lineWidth = style.hitWidth;
      ctx.stroke(lines);
      if (selected?.geometry) {
        const path = new Path2D();
        trace(path, selected.geometry.map(([lon, lat]) => project(lon, lat)));
        ctx.lineWidth = style.hitWidth + 2;
        ctx.strokeStyle = style.haloCore;
        ctx.stroke(path);
      }
      const paint = (label, x, y, align = "left", fill = style.label) =>
        canvasText(ctx, label, x, y, align, font, fill, style.ground);
      const placed = hitLabels(ctx, namedHits, {left: 0, top: 0, right: width, bottom: height}, font, paint);
      ctx.font = font;
      baseLabels(ctx, cache.items, project, {width, height}, style, paint, placed,
        new Set(namedHits.length < 18 ? namedHits.map((point) => point.name) : []));
      return projection;
    }
    return {active, setAvailable, bind, render, get projection() { return projection; }};
  }

  return {mercator, fit, buildingHeight, hitLabels, create};
})();
