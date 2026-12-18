"use strict";

const el = id => document.getElementById(id);
const bridge = window.NavStoreNative;
const pending = new Map();
let sequence = 0;
if (bridge) bridge.onmessage = event => {
  const message = JSON.parse(event.data);
  const call = pending.get(message.id);
  if (!call) return;
  clearTimeout(call.timer);
  pending.delete(message.id);
  if (message.error) call.reject(new Error(message.error));
  else call.resolve(message.data);
};
function local(action, fields = {}) {
  if (!bridge) return Promise.reject(new Error("请从 NavStore Android 应用打开。"));
  return new Promise((resolve, reject) => {
    const id = ++sequence;
    const timer = setTimeout(() => {
      pending.delete(id);
      reject(new Error("等待本地操作超时，请重新打开此页面。"));
    }, 45000);
    pending.set(id, {resolve, reject, timer});
    try { bridge.postMessage(JSON.stringify({id, action, ...fields})); }
    catch (error) {
      clearTimeout(timer);
      pending.delete(id);
      reject(error);
    }
  });
}

function message(id, text, error = false) {
  const target = el(id);
  target.textContent = text;
  target.classList.toggle("error", error);
}
function token(name) {
  return getComputedStyle(document.documentElement).getPropertyValue("--" + name).trim();
}
function list(id, rows, subtitle) {
  el(id).replaceChildren(...rows.map(row => {
    const item = document.createElement("li"), title = document.createElement("strong");
    const detail = document.createElement("span");
    title.textContent = row.title || row.name;
    detail.textContent = subtitle(row);
    item.append(title, detail);
    return item;
  }));
}

const map = el("map"), ctx = map.getContext("2d");
const tileCache = new Map();
let atlas, frame, drawVersion = 0, tilesLayer, selection, drag, hits = [];

function mercator(lon, lat) {
  return [(lon + 180) / 360, (1 - Math.asinh(Math.tan(lat * Math.PI / 180)) / Math.PI) / 2];
}
function geographic(x, y) {
  return [x * 360 - 180, Math.atan(Math.sinh(Math.PI * (1 - 2 * y))) * 180 / Math.PI];
}
function point(lon, lat) {
  const [x, y] = mercator(lon, lat);
  return [frame.left + (x-frame.west)*frame.scale, frame.top + (y-frame.north)*frame.scale];
}
function inverse(event) {
  const rect = map.getBoundingClientRect();
  const x = frame.west + ((event.clientX - rect.left)*frame.width/rect.width - frame.left)/frame.scale;
  const y = frame.north + ((event.clientY - rect.top)*frame.height/rect.height - frame.top)/frame.scale;
  const [lon, lat] = geographic(x, y);
  const [west,south,east,north] = atlas.bounds;
  return [Math.max(west, Math.min(east, lon)), Math.max(south, Math.min(north, lat))];
}
function bounds(a, b) {
  return [Math.min(a[0],b[0]), Math.min(a[1],b[1]), Math.max(a[0],b[0]), Math.max(a[1],b[1])];
}
function draw() {
  if (!frame) return;
  ctx.drawImage(tilesLayer, 0, 0);
  const box = drag ? bounds(drag.start, drag.end) : selection;
  if (box) {
    const [left,top] = point(box[0], box[3]), [right,bottom] = point(box[2], box[1]);
    ctx.fillStyle = "rgba(129, 140, 248, .2)";
    ctx.strokeStyle = token("focus");
    ctx.lineWidth = 2;
    ctx.fillRect(left,top,right-left,bottom-top);
    ctx.strokeRect(left,top,right-left,bottom-top);
  }
  ctx.fillStyle = token("focus");
  for (const row of hits) {
    const [x,y] = point(row.lon, row.lat);
    ctx.beginPath();
    ctx.arc(x,y,3,0,Math.PI*2);
    ctx.fill();
  }
}

async function readTile(z, x, y, version) {
  const key = [version,z,x,y].join("/");
  if (tileCache.has(key)) return tileCache.get(key);
  const response = await local("tile", {z,x,y});
  if (!response.pbf) return null;
  const raw = Uint8Array.from(atob(response.pbf), value => value.charCodeAt(0));
  const tile = document.createElement("canvas");
  tile.width = tile.height = 256;
  drawVector(tile.getContext("2d"), raw, tile.width);
  if (version === atlas.version) {
    if (tileCache.size === 70) tileCache.delete(tileCache.keys().next().value);
    tileCache.set(key,tile);
  }
  return tile;
}

async function renderMap() {
  if (!atlas || el("atlas").hidden || !map.clientWidth) return;
  const render = ++drawVersion;
  const {version} = atlas;
  const width = map.width = map.clientWidth, height = map.height = map.clientHeight;
  const [west,south,east,north] = atlas.bounds;
  const [mx0,my0] = mercator(west,north), [mx1,my1] = mercator(east,south);
  const scale = Math.min((width-16)/(mx1-mx0), (height-16)/(my1-my0));
  const left = (width-(mx1-mx0)*scale)/2, top = (height-(my1-my0)*scale)/2;
  frame = {width,height,left,top,west:mx0,north:my0,scale};
  tilesLayer = document.createElement("canvas");
  tilesLayer.width = width;
  tilesLayer.height = height;
  const layer = tilesLayer.getContext("2d");
  layer.fillStyle = token("map-field");
  layer.fillRect(0,0,width,height);
  layer.beginPath();
  layer.rect(left,top,(mx1-mx0)*scale,(my1-my0)*scale);
  layer.clip();
  draw();
  const level = Number(el("zoom").value), n = 2**level, size = scale/n;
  try {
    for (let y = Math.floor(my0*n); y <= Math.floor(my1*n); y++) {
      for (let x = Math.floor(mx0*n); x <= Math.floor(mx1*n); x++) {
        if (render !== drawVersion) return;
        const tile = await readTile(level,x,y,version);
        if (render !== drawVersion) return;
        if (tile) layer.drawImage(tile,left+(x/n-mx0)*scale,top+(y/n-my0)*scale,size+.5,size+.5);
      }
      if (render !== drawVersion) return;
      draw();
    }
    el("startup-status").hidden = true;
  } catch (error) {
    if (render !== drawVersion) return;
    el("startup-status").hidden = false;
    message("startup-status", error.message, true);
  }
}

const select = el("select");
function enableSelection(active) {
  select.setAttribute("aria-pressed", String(active));
  map.classList.toggle("selecting", active);
}
select.addEventListener("click", () => {
  const active = select.getAttribute("aria-pressed") !== "true";
  enableSelection(active);
  if (active) message("query-status", "在地图上拖出矩形。");
});
map.addEventListener("pointerdown", event => {
  if (!frame || drag || select.getAttribute("aria-pressed") !== "true") return;
  const start = inverse(event);
  drag = {id: event.pointerId,start,end:start};
  map.setPointerCapture(event.pointerId);
});
map.addEventListener("pointermove", event => {
  if (!drag || event.pointerId !== drag.id) return;
  drag.end = inverse(event);
  draw();
});
map.addEventListener("pointercancel", event => {
  if (drag && event.pointerId === drag.id) { drag = null; draw(); }
});
map.addEventListener("pointerup", event => {
  if (!drag || event.pointerId !== drag.id) return;
  const box = bounds(drag.start,inverse(event));
  drag = null;
  if (box[2]-box[0] > .00002 && box[3]-box[1] > .00002) {
    selection = box;
    hits = [];
    el("results").replaceChildren();
    enableSelection(false);
    message("query-status", "范围已选定。");
  }
  draw();
});

el("query").addEventListener("click", async event => {
  const button = event.currentTarget;
  button.disabled = select.disabled = true;
  enableSelection(false);
  try {
    const result = await local("query", {box:selection || atlas.bounds});
    hits = result.rows;
    list("results",hits,row => row.category + "  " + row.lon.toFixed(5) + ", " + row.lat.toFixed(5));
    message("query-status", hits.length + " 个兴趣点" + (result.truncated ? "（显示前 300 个）" : "")
      + "  " + (result.indexed ? "R*Tree + 坐标复核" : "坐标筛选"));
    draw();
  } catch (error) { message("query-status", error.message, true); }
  finally { button.disabled = select.disabled = false; }
});

function showAtlas(data) {
  atlas = data;
  el("version").textContent = data.version;
  el("credit").textContent = data.attribution;
  el("apply").disabled = data.version === data.target;
  if (data.update) {
    const log = data.update;
    message("update-status", "已更新至 " + data.version + "，变更 " + log.changes + " 张，差量 "
      + log.bytes + " B。" + new Date(log.applied).toLocaleString());
  } else message("update-status", "可更新至 " + data.target + "。差量随应用存放。");
}
el("apply").addEventListener("click", async () => {
  el("apply").disabled = true;
  message("update-status", "正在校验并应用本地差量…");
  try {
    const data = await local("update");
    tileCache.clear();
    showAtlas(data);
    renderMap();
  } catch (error) {
    message("update-status", error.message, true);
    el("apply").disabled = false;
  }
});
el("zoom").addEventListener("change", renderMap);
window.addEventListener("resize", renderMap);

let vaultEpoch = 0, initialized = false;
function clearRecordForm() {
  el("title").value = "";
  el("note").value = "";
}
function forgetVault() {
  vaultEpoch++;
  el("records").replaceChildren();
  clearRecordForm();
  el("password").value = "";
  showVault({initialized,unlocked:false});
}
function showVault(state) {
  initialized = state.initialized;
  el("unlocked").hidden = !state.unlocked;
  el("unlock-form").hidden = state.unlocked;
  el("unlock").textContent = initialized ? "解锁" : "创建加密库";
  message("vault-status", state.unlocked ? "已解锁，SQLCipher " + state.version
    : initialized ? "已锁定" : "口令至少 12 字符。");
}
async function vaultAction(label, action, fields, success) {
  const epoch = vaultEpoch;
  const control = el(label);
  if (control) control.disabled = true;
  try {
    const result = await local(action, fields);
    if (epoch === vaultEpoch) await success(result, epoch);
  } catch (error) {
    if (epoch === vaultEpoch) message("vault-status",error.message,true);
  } finally {
    if (control) control.disabled = false;
  }
}
el("unlock-form").addEventListener("submit", event => {
  event.preventDefault();
  const password = el("password").value;
  el("password").value = "";
  vaultAction("unlock","unlock",{password},async (state,epoch) => {
    showVault(state);
    const records = await local("records");
    if (epoch === vaultEpoch) list("records",records.rows,row => row.note);
  });
});
el("record-form").addEventListener("submit", event => {
  event.preventDefault();
  if (event.submitter) event.submitter.disabled = true;
  vaultAction(null,"save",{title:el("title").value,note:el("note").value},result => {
    clearRecordForm();
    list("records",result.rows,row => row.note);
    message("vault-status","已保存加密记录。");
  }).finally(() => { if (event.submitter) event.submitter.disabled = false; });
});
el("lock").addEventListener("click", () => {
  forgetVault();
  vaultAction("lock","lock",{},showVault);
});

for (const button of document.querySelectorAll("nav [data-view]")) {
  button.addEventListener("click", () => {
    const view = button.dataset.view;
    el("atlas").hidden = view !== "atlas";
    el("private").hidden = view !== "private";
    document.querySelector("nav [aria-current]")?.removeAttribute("aria-current");
    button.setAttribute("aria-current","page");
    if (view === "atlas") renderMap();
    else vaultAction(null,"vault",{},showVault);
  });
}

(async function start() {
  if (!bridge) {
    message("startup-status","请在 NavStore Android 应用内打开。",true);
    return;
  }
  try {
    showAtlas(await local("map"));
    const options = [];
    for (let i = atlas.minzoom; i <= atlas.maxzoom; i++) options.push(new Option(i,i));
    el("zoom").replaceChildren(...options);
    el("zoom").value = Math.min(15, atlas.maxzoom);
    el("zoom").disabled = el("select").disabled = el("query").disabled = false;
    await renderMap();
  } catch (error) { message("startup-status",error.message,true); }
})();
