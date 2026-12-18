/* Console：工作区身份与侧栏。 */
window.NavConsole = (() => {
  "use strict";

  const root = document.documentElement;
  const node = (id) => document.getElementById(id);
  const dark = () => root.dataset.theme === "dark";
  let repaint = () => {};
  let railMotion = null;


  /* Console：箭头先切换状态，鼠标下一次移动后恢复自动开合。 */
  function bindRail() {
    const rail = node("console-rail");
    const toggle = node("rail-toggle");
    const shell = rail.parentElement;
    let manual = null, hovered = false, focused = false;
    let pointerX, pointerY;
    const sync = () => {
      const expanded = manual ?? (hovered || focused);
      if (shell.dataset.railExpanded === String(expanded)) return;
      shell.dataset.railExpanded = String(expanded);
      toggle.setAttribute("aria-expanded", String(expanded));
      toggle.title = expanded ? "收起侧栏" : "展开侧栏";
      toggle.setAttribute("aria-label", toggle.title);
      /* Console：过渡时保留当前画面，结束后按最终宽度重绘。 */
      const motion = shell.getAnimations().find((item) => item.transitionProperty === "grid-template-columns");
      if (motion) {
        railMotion = motion;
        const finish = () => {
          if (railMotion !== motion) return;
          railMotion = null;
          repaint();
        };
        motion.finished.then(finish, finish);
      }
    };
    document.addEventListener("pointermove", (event) => {
      if (event.pointerType === "touch" || (event.clientX === pointerX && event.clientY === pointerY)) return;
      pointerX = event.clientX;
      pointerY = event.clientY;
      if (toggle.contains(event.target)) return;
      const overRail = rail.contains(event.target);
      if (manual === null && !focused && hovered === overRail) return;
      manual = null;
      hovered = overRail;
      focused = false;
      sync();
    }, {passive: true});
    root.addEventListener("pointerleave", (event) => {
      if (event.pointerType === "touch") return;
      pointerX = pointerY = undefined;
      manual = null;
      hovered = false;
      sync();
    });
    rail.addEventListener("focusin", (event) => {
      focused = event.target.matches(":focus-visible");
      if (focused) manual = null;
      sync();
    });
    rail.addEventListener("focusout", (event) => {
      if (rail.contains(event.relatedTarget) || event.relatedTarget === toggle) return;
      focused = false;
      sync();
    });
    toggle.addEventListener("blur", (event) => {
      if (rail.contains(event.relatedTarget)) return;
      focused = false;
      sync();
    });
    toggle.addEventListener("click", () => {
      manual = shell.dataset.railExpanded !== "true";
      sync();
    });
    sync();
  }

  function init(redraw) {
    repaint = redraw;
    bindRail();
    arrangeGeo();
    arrangeOffline();
    const queryToggle = node("geo-query-toggle");
    queryToggle.addEventListener("click", () => {
      const open = queryToggle.getAttribute("aria-expanded") !== "true";
      queryToggle.setAttribute("aria-expanded", String(open));
      if (open) node("geo-table").focus();
    });
    node("geo-query-panel").addEventListener("keydown", (event) => {
      if (event.key === "Escape" && queryToggle.offsetWidth) {
        queryToggle.setAttribute("aria-expanded", "false");
        queryToggle.focus();
      }
    });
    bindDock("geo");
    bindDock("offline");
    node("offline-dock-list").addEventListener("click", () => {
      offlinePreview(false);
      node("offline-packs").focus();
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

  return {dark, init, geoStatus, sceneInsets, toggleDock, offlinePreview, railResizing: () => railMotion !== null};
})();
