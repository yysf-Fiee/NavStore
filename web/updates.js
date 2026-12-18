"use strict";

window.NavUpdates = (() => {
  const root = "/api/stage3";
  const phases = {queued: "等待下载", preparing: "准备差量", receiving: "接收差量", applying: "校验并应用",
                  done: "已应用", paused: "已暂停", cancelled: "已取消", failed: "更新失败"};
  const panels = ["delta", "compression", "private"];
  let panel = "delta";
  let packs = [];
  let latestCheck = null;
  let statusBusy = false;
  let records = null;
  let editing = null;
  let signature = "";
  const roadBounds = () => $("road-scope").value === "extent" ? geoCriteria().bbox : null;

  function roadArchiveLink() {
    const bounds = roadBounds();
    const valid = !bounds || (bounds.every(Number.isFinite) && bounds[0] < bounds[2] && bounds[1] < bounds[3]);
    const link = $("road-archive");
    link.hidden = !valid;
    if (valid) link.href = root + "/roads/archive" + (bounds ? "?" + new URLSearchParams({bbox: bounds.join(",")}) : "");
    $("road-measure").disabled = !valid;
    return valid;
  }

  const post = (route, body) => api(root + route, {method: "POST", body});
  const version = (item) => item ? "v" + item : "—";
  const elapsed = (value) => value === undefined ? "—" : `${formatNumber.format(value)} ms`;
  const quantity = (value) => value === undefined ? "—" : bytes(value);
  const savings = (before, after) => before ? `${formatNumber.format((1-after/before)*100)}%` : "—";

  function facts(id, items) {
    $(id).replaceChildren(...items.map(([label, value]) => {
      const pair = element("div");
      pair.append(element("dt", label), element("dd", value));
      return pair;
    }));
  }

  function options(id, items, empty) {
    const select = $(id), before = select.value;
    const expected = items.map(([value, label]) => [value, label]);
    const existing = [...select.options].map((option) => [option.value, option.label]);
    const next = expected.length ? expected : [["", empty]];
    if (JSON.stringify(existing) !== JSON.stringify(next)) {
    select.replaceChildren(...next.map(([value, label]) => new Option(uiText(label), value)));
      if (next.some(([value]) => value === before)) select.value = before;
    }
  }

  function currentPack() {
    return packs.find((item) => item.id === $("delta-pack").value);
  }

  function drawUpdate(log) {
    const pack = currentPack(), id = pack?.id;
    const entry = log.find((item) => item.pack === id);
    const checked = latestCheck?.id === id && latestCheck?.current === pack?.installed_version ? latestCheck : null;
    $("delta-base").textContent = pack?.installed_version ? version(pack.installed_version) : "未安装";
    const target = checked?.latest ?? entry?.target;
    $("delta-target").textContent = target ? version(target) : (pack ? "待检查" : "—");
    $("delta-target").parentElement.parentElement.dataset.update = checked?.available ? "available" : "idle";
    $("delta-check").disabled = !id || pack.state !== "ready";
    $("delta-apply").disabled = !checked?.delta_available || pack.state !== "ready";
    $("delta-resume").hidden = !entry || !["paused", "failed"].includes(entry.phase) || pack.strategy !== "delta";
    const explanation = checked
      ? checked.delta_available ? "可下载适用的差量包。" : checked.available ? "该源未提供对应版本的差量。" : "已是源的最新版本。"
      : id ? "检查当前版本是否有差量更新。" : "先在离线地图包页面安装一个版本。";
    $("delta-phase").textContent = entry ? phases[entry.phase] + (entry.detail ? `，${uiText(entry.detail)}` : "") : explanation;
    const progress = $("delta-progress");
    progress.hidden = !entry;
    $("delta-open-offline").hidden = !!pack;
    if (entry?.phase === "receiving" && !entry.transfer_total) {
      progress.removeAttribute("value");
    } else {
      progress.max = entry?.transfer_total || 1;
      progress.value = entry?.received ?? 0;
    }
    $("delta-bytes").textContent = entry?.received ? `${quantity(entry.received)} / ${entry.transfer_total ? quantity(entry.transfer_total) : "未知"}` : "";
    const result = entry?.result;
    const mapButton = $("delta-map-open");
    mapButton.hidden = !entry?.has_map;
    mapButton.dataset.task = entry?.has_map ? entry.id : "";
    $("delta-map-unavailable").hidden = entry?.phase !== "done" || entry.has_map;
    facts("delta-facts", [
      ["差量传输", quantity(result?.patch_bytes)], ["全量瓦片载荷", quantity(result?.full_payload_bytes)],
      ["传输节省", savings(result?.full_payload_bytes, result?.patch_bytes)], ["变更 / 总瓦片", result ? `${result.changes} / ${result.tile_count}` : "—"],
      ["更新前 MBTiles", quantity(result?.before_bytes)], ["更新后 MBTiles", quantity(result?.after_bytes)],
      ["校验与应用", elapsed(result?.apply_ms)], ["任务用时", elapsed(result?.elapsed_ms)],
    ]);
    const next = JSON.stringify(log);
    if (next !== signature) {
      signature = next;
      const table = $("delta-log");
      showTable(table, ["离线包", "版本", "阶段", "接收", "时间", "操作"], log.map((item) => [
      item.name, `${item.base} → ${item.target}`, phases[item.phase] + (item.detail ? `，${item.detail}` : ""),
        item.received ? quantity(item.received) : "—", new Date(item.updated * 1000).toLocaleString("zh-CN"), "—",
      ]), null, "尚无差量更新记录。");
      for (const [index, row] of [...table.querySelectorAll("tbody tr")].entries()) {
        if (!log[index].has_map) continue;
        const button = element("button", "查看地图", "button secondary compact");
        button.type = "button";
        button.dataset.task = log[index].id;
        button.setAttribute("aria-label", "查看 " + log[index].name + " 的变更瓦片");
        row.lastElementChild.replaceChildren(button);
      }
    }
  }

  function clearRecord() {
    editing = null;
    $("vault-save").reset();
    $("record-clear").hidden = true;
  }

  function showVault(info) {
    const locked = !info.unlocked;
    $("vault-unlock").hidden = !locked;
    $("vault-content").hidden = locked;
    $("sync-content").hidden = locked;
    $("sync-locked").hidden = !locked;
    $("vault-unlock-button").textContent = info.initialized ? "解锁" : "创建加密库";
    $("vault-password").autocomplete = info.initialized ? "current-password" : "new-password";
    $("vault-mode").textContent = info.engine === "sqlcipher" ? "SQLCipher" : info.engine === "aes-gcm" ? "AES-256-GCM" : "尚未创建";
    $("vault-note").textContent = info.engine === "sqlcipher" ? `页级加密${info.cipher_version ? ` (SQLCipher ${info.cipher_version})` : ""}。`
      : info.sqlcipher_ready ? "SQLCipher 可用。新库会采用页级加密。"
      : "敏感内容使用 AES-256-GCM 字段加密。安装 SQLCipher 后可启用页级加密。";
    $("vault-cipher").hidden = !(info.sqlcipher_ready && info.engine === "aes-gcm");
    if (locked && records) {
      records = null;
      $("vault-records").replaceChildren();
      $("sync-peers").replaceChildren();
      $("sync-device").textContent = $("sync-result").textContent = "";
      $("sync-password").value = $("sync-file").value = "";
      clearRecord();
    }
  }

  async function refreshStatus() {
    if (statusBusy || state.view !== "updates") return;
    statusBusy = true;
    try {
      const data = await api(root + "/status");
      packs = data.packs.filter((item) => item.installed_version);
    const installed = packs.map((item) => [item.id, `${item.name} v${item.installed_version}`]);
      options("delta-pack", installed, "尚无已安装离线包");
      options("archive-pack", installed, "尚无已安装离线包");
      $("archive-codec").options[1].disabled = !data.zstd;
      setArchiveLink();
      drawUpdate(data.updates);
      showVault(data.vault);
      const last = data.updates.find((item) => item.result)?.result;
      metrics("updates-summary", [
        // UI：已安装本身表明可用本机版本。
        ["已安装离线包", String(installed.length)],
        ["最近差量传输", quantity(last?.patch_bytes), "压缩后接收字节"],
        ["最近应用耗时", elapsed(last?.apply_ms), "校验、写入和整理"],
        ["加密库", data.vault.unlocked ? "已解锁" : data.vault.initialized ? "已锁定" : "未创建", "敏感记录单独存储"],
      ]);
    } catch (error) { errorText("updates-error", error.message); }
    finally { statusBusy = false; }
  }

  function setArchiveLink() {
    const pack = $("archive-pack").value;
    const codec = $("archive-codec").value;
    $("archive-measure").disabled = !pack;
    $("archive-save").hidden = !pack;
    if (pack) {
      $("archive-save").href = `${root}/tiles/archive/${codec}/${pack}`;
      $("archive-save").textContent = `导出 .mbtiles.${codec === "zstd" ? "zst" : "gz"}`;
    }
  }

  async function reloadVault() {
    const data = await post("/vault/state");
    records = data;
    $("sync-device").textContent = data.device;
    $("sync-cursor").textContent = `本机变更序号 ${data.sequence}`;
    options("sync-peer", [["", "首次配对（任意其他设备）"], ...data.peers.map((peer) => [peer.device, peer.device])]);
    const target = $("vault-records");
    target.replaceChildren();
    if (!data.entries.length) target.append(emptyState("暂无加密记录。"));
    for (const record of data.entries) {
      const row = element("div", undefined, "stage3-record");
      const main = element("div");
      main.append(element("strong", record.title), element("small", `修订 ${record.rev}`, "muted"));
      const actions = element("div", undefined, "actions");
      const edit = rowAction("编辑", "pencil");
      const remove = rowAction("删除", "trash", true);
      edit.addEventListener("click", () => {
        editing = record.id;
        $("record-title").value = record.title;
        $("record-value").value = record.value;
        $("record-clear").hidden = false;
        $("record-title").focus();
      });
      remove.addEventListener("click", async () => {
        if (!await confirmAction(`删除「${record.title}」？删除标记会随同步传给其他设备。`, "删除记录")) return;
        action(remove, "vault-error", async () => {
          await post("/vault/delete", {id: record.id});
          if (editing === record.id) clearRecord();
          await reloadVault();
          toast("已记录加密删除标记。");
        });
      });
      actions.append(edit, remove);
      row.append(main, actions);
      target.append(row);
    }
    const peers = $("sync-peers");
    peers.replaceChildren();
    for (const peer of data.peers) {
      const row = element("div", undefined, "stage3-peer");
      row.append(element("code", peer.device), element("p",
        `接收至 ${peer.seen}，对方确认至 ${peer.ack}，已处理 ${peer.conflicts} 次冲突`, "muted"));
      peers.append(row);
    }
  }

  async function action(button, errorId, run) {
    button.disabled = true;
    errorText(errorId);
    try { await run(); }
    catch (error) { errorText(errorId, error.message); }
    finally { button.disabled = false; }
  }

  function switchPanel(name) {
    panel = name;
    for (const item of panels) {
      $("stage3-" + item).hidden = item !== name;
      document.querySelector(`[data-stage3="${item}"]`).setAttribute("aria-pressed", String(item === name));
    }
    if (name === "private" && !$("vault-content").hidden && !records) {
      reloadVault().catch((error) => errorText("vault-error", error.message));
    }
    if (name === "compression") roadArchiveLink();
  }

  document.querySelectorAll("[data-stage3]").forEach((button) => button.addEventListener("click", () => switchPanel(button.dataset.stage3)));
  $("delta-pack").addEventListener("change", () => { latestCheck = null; $("delta-apply").disabled = true; refreshStatus(); });
  async function openUpdateMap(button) {
    if (!button.dataset.task || button.disabled) return;
    button.disabled = true;
    try {
      const report = await api(root + "/delta-map/" + encodeURIComponent(button.dataset.task));
      NavDeltaMap.open(report);
    } catch (error) {
      errorText("updates-error", error.message);
    } finally {
      button.disabled = false;
    }
  }
  $("delta-map-open").addEventListener("click", (event) => openUpdateMap(event.currentTarget));
  $("delta-log").addEventListener("click", (event) => {
    const button = event.target.closest("button[data-task]");
    if (button) openUpdateMap(button);
  });
  $("delta-open-offline").addEventListener("click", () => {
    $("offline-nav").click();
    $("offline-source").focus();
  });

  for (const button of $("view-updates").querySelectorAll(".panel-help")) {
    const tip = $(button.getAttribute("aria-describedby"));
    let closeTimer;
    const show = () => {
      clearTimeout(closeTimer);
      if (!tip.matches(":popover-open")) tip.showPopover();
      const anchor = button.getBoundingClientRect(), box = tip.getBoundingClientRect();
      const left = Math.max(8, Math.min(anchor.left, document.documentElement.clientWidth - box.width - 8));
      tip.style.left = left + "px";
      tip.style.top = (anchor.bottom + box.height + 6 < innerHeight
        ? anchor.bottom + 6 : Math.max(8, anchor.top - box.height - 6)) + "px";
    };
    const close = () => {
      clearTimeout(closeTimer);
      tip.hidePopover();
    };
    const leave = () => {
      closeTimer = setTimeout(() => {
        if (!button.matches(":focus-visible,:hover") && !tip.matches(":hover")) close();
      }, 130);
    };
    button.addEventListener("pointerenter", e => { if (e.pointerType !== "touch") show(); });
    button.addEventListener("pointerleave", leave);
    button.addEventListener("focus", show);
    button.addEventListener("blur", leave);
    button.addEventListener("click", show);
    tip.addEventListener("pointerenter", () => clearTimeout(closeTimer));
    tip.addEventListener("pointerleave", leave);
    tip.addEventListener("toggle", () => {
      const open = tip.matches(":popover-open");
      for (const type of ["scroll", "resize"]) {
        if (open) window.addEventListener(type, close, true);
        else window.removeEventListener(type, close, true);
      }
    });
  }

  $("delta-check").addEventListener("click", async (event) => {
    const id = $("delta-pack").value;
    await action(event.currentTarget, "updates-error", async () => {
      latestCheck = {...await post("/check", {id}), id};
      toast(latestCheck.available ? `源版本 ${version(latestCheck.latest)}` : "已经是源的最新版本。");
    });
    refreshStatus();
  });
  $("delta-apply").addEventListener("click", async (event) => {
    const id = $("delta-pack").value;
    await action(event.currentTarget, "updates-error", async () => {
      await post("/apply", {id});
      latestCheck = null;
      toast("差量更新已排队。");
    });
    $("delta-apply").disabled = true;
    refreshStatus();
  });
  $("delta-resume").addEventListener("click", (event) => action(event.currentTarget, "updates-error", async () => {
    const id = $("delta-pack").value;
    await api(`/api/offline/packs/${id}/resume`, {method: "POST"});
    refreshStatus();
  }));
  $("road-scope").addEventListener("change", () => {
    roadArchiveLink();
    $("road-facts").replaceChildren();
    errorText("archive-error");
  });
  $("road-measure").addEventListener("click", (event) => action(event.currentTarget, "archive-error", async () => {
    const report = await post("/roads/measure", {bbox: roadBounds()});
    facts("road-facts", [
      ["路段 / 坐标点", `${report.edges} / ${report.vertices}`],
      ["原始路网 JSON", quantity(report.original_bytes)], ["普通 gzip", quantity(report.ordinary_gzip_bytes)],
      ["差分 + gzip", quantity(report.compressed_bytes)], ["总压缩节省", savings(report.original_bytes, report.compressed_bytes)],
      ["坐标 JSON / 差分字节", `${quantity(report.coordinate_json_bytes)} / ${quantity(report.coordinate_delta_bytes)}`],
    ]);
  }));
  $("archive-pack").addEventListener("change", () => { $("archive-facts").replaceChildren(); setArchiveLink(); });
  $("archive-codec").addEventListener("change", () => { $("archive-facts").replaceChildren(); setArchiveLink(); });
  $("archive-measure").addEventListener("click", (event) => action(event.currentTarget, "archive-error", async () => {
    const id = $("archive-pack").value;
    const codec = $("archive-codec").value;
    const report = await post("/tiles/measure", {id, codec});
    facts("archive-facts", [["原始 MBTiles", quantity(report.original_bytes)], [`${codec} 归档`, quantity(report.compressed_bytes)],
                            ["压缩节省", savings(report.original_bytes, report.compressed_bytes)]]);
  }));
  $("vault-unlock").addEventListener("submit", (event) => {
    event.preventDefault();
    const password = $("vault-password").value;
    $("vault-password").value = "";
    action($("vault-unlock-button"), "vault-error", async () => {
      showVault(await post("/vault/unlock", {password}));
      await reloadVault();
      toast("加密库已解锁。");
    });
  });
  $("vault-lock").addEventListener("click", (event) => action(event.currentTarget, "vault-error", async () => {
    showVault(await post("/vault/lock"));
    errorText("sync-error");
    toast("加密库已锁定。");
  }));
  $("vault-cipher").addEventListener("click", (event) => action(event.currentTarget, "vault-error", async () => {
    showVault(await post("/vault/enable"));
    toast("SQLCipher 页级加密已启用。");
  }));
  $("vault-save").addEventListener("submit", (event) => {
    event.preventDefault();
    action(event.submitter, "vault-error", async () => {
      await post("/vault/save", {id: editing, title: $("record-title").value, value: $("record-value").value});
      clearRecord();
      await reloadVault();
      toast("加密记录已保存。");
    });
  });
  $("record-clear").addEventListener("click", clearRecord);
  $("sync-export").addEventListener("click", (event) => action(event.currentTarget, "sync-error", async () => {
    const result = await post("/sync/export", {password: $("sync-password").value, peer: $("sync-peer").value});
    const url = URL.createObjectURL(new Blob([result.bundle], {type: "application/octet-stream"}));
    const link = element("a");
    link.href = url;
    link.download = "navstore-" + records.device.slice(0, 8) + ".nsync";
    link.click();
    setTimeout(() => URL.revokeObjectURL(url), 30000);
    $("sync-result").textContent = `已导出 ${result.count} 条变更，进度 ${result.base} → ${result.head}。`;
  }));
  $("sync-import").addEventListener("click", (event) => action(event.currentTarget, "sync-error", async () => {
    const file = $("sync-file").files[0];
    if (!file || file.size > 4 * 1024**2 + 8) throw new Error("请选择不超过 4 MiB 的同步文件。");
    const result = await post("/sync/import", {password: $("sync-password").value, bundle: (await file.text()).trim()});
    $("sync-file").value = "";
    $("sync-result").textContent = result.replayed ? "此批变更已经接收。" :
      `已合并 ${result.applied} 条变更，处理 ${result.conflicts} 次冲突，接收进度 ${result.seen}。`;
    await reloadVault();
  }));
  setInterval(refreshStatus, 900);

  return {open: async () => { await refreshStatus(); switchPanel(panel); }};
})();
