/* The side panel's head: its tabs, a More menu, and its close button.
 *
 * The head holds Log, Files, Problems and Timeline and the button that
 * closes the panel. Since Timeline came it needs about 320px, while the
 * panel may be dragged to 280px (frame.js `LIMITS`), and at that width the
 * close button was pushed off the panel's edge. The close button now never
 * shrinks; the tabs that do not fit beside it, from the last, leave the row
 * for a More menu, the open tab always kept in the row. Choosing a tab
 * there opens it as its own button does (frame.js `showTab`).
 */
(function () {
  "use strict";

  function byId(id) { return document.getElementById(id); }

  var head, more, menu;

  function tabs() { return Array.prototype.slice.call(head.querySelectorAll(".side-tab")); }

  function closeMenu() {
    if (!menu || menu.hidden) return;
    menu.hidden = true;
    more.setAttribute("aria-expanded", "false");
  }

  function openMenu() {
    // Under the head wherever the panel is placed (beside the page, or in
    // the phone's sheet, where the panel is not the menu's container).
    menu.style.top = (head.offsetTop + head.offsetHeight) + "px";
    menu.hidden = false;
    more.setAttribute("aria-expanded", "true");
    if (menu.firstChild) menu.firstChild.focus();
  }

  function fillMenu(left) {
    menu.innerHTML = "";
    left.forEach(function (tab) {
      var item = document.createElement("button");
      item.type = "button";
      item.className = "side-tab-more-item";
      item.setAttribute("role", "menuitem");
      // One stop for Tab, the menu: the arrows move among its items.
      item.tabIndex = -1;
      item.textContent = tab.textContent;
      item.dataset.sideTab = tab.dataset.sideTab;
      item.addEventListener("click", function () {
        closeMenu();
        tab.click();
        // Opened, the tab is in the row: the focus goes to it.
        fit();
        tab.focus();
      });
      menu.appendChild(item);
    });
  }

  var leftSaid = null;

  /* Every tab in the row, then the last ones out, one at a time, until the
   * row fits its head; the open tab stays. More is shown while measuring,
   * so a focused More is never hidden by the measuring; it is hidden only
   * when every tab fits without it. A closed panel's head (its padding
   * alone) is left as it was. */
  function fit() {
    if (!head || !more) return;
    // A closed or hidden panel: its menu is closed with it, never left open
    // to come back with the panel.
    if (head.clientWidth < 120) { closeMenu(); return; }
    var focused = document.activeElement;
    var inMenu = menu.contains(focused);
    var all = tabs();
    all.forEach(function (tab) { tab.hidden = false; });
    var wasHidden = more.hidden;
    more.hidden = false;
    var moreTakes = more.getBoundingClientRect().width + 4;
    var left = [];
    if (head.scrollWidth - moreTakes > head.clientWidth) {
      for (var i = all.length - 1; i >= 0 && head.scrollWidth > head.clientWidth; i--) {
        if (all[i].classList.contains("active")) continue;
        all[i].hidden = true;
        left.unshift(all[i]);
      }
    }
    var said = left.map(function (tab) { return tab.dataset.sideTab; }).join(",");
    if (said !== leftSaid) {
      leftSaid = said;
      more.setAttribute("aria-label", left.length
        ? "More tabs: " + left.map(function (tab) { return tab.textContent; }).join(", ")
        : "More tabs");
      fillMenu(left);
      if (inMenu) more.focus();
    }
    if (!left.length) {
      closeMenu();
      more.hidden = true;
      if (focused === more || inMenu) {
        var open = head.querySelector(".side-tab.active");
        if (open) open.focus();
      }
    } else if (wasHidden) {
      more.hidden = false;
    }
  }

  function attach() {
    head = document.querySelector(".side-panel-tabs");
    more = byId("side-tab-more");
    menu = byId("side-tab-more-menu");
    if (!head || !more || !menu) return;
    more.addEventListener("click", function () {
      if (menu.hidden) openMenu(); else closeMenu();
    });
    more.addEventListener("keydown", function (event) {
      if (event.key === "ArrowDown" && menu.hidden) { event.preventDefault(); openMenu(); }
      if (event.key === "Tab") closeMenu();
    });
    menu.addEventListener("keydown", function (event) {
      var items = Array.prototype.slice.call(menu.querySelectorAll(".side-tab-more-item"));
      var at = items.indexOf(document.activeElement);
      if (!items.length) return;
      if (event.key === "ArrowDown") { event.preventDefault(); items[(at + 1) % items.length].focus(); }
      if (event.key === "ArrowUp") {
        event.preventDefault(); items[(at - 1 + items.length) % items.length].focus();
      }
      if (event.key === "Home") { event.preventDefault(); items[0].focus(); }
      if (event.key === "End") { event.preventDefault(); items[items.length - 1].focus(); }
      // Shift+Tab goes back to More, the menu closed; Tab goes on past the
      // menu, which closes as the focus leaves it.
      if (event.key === "Tab" && event.shiftKey) { event.preventDefault(); closeMenu(); more.focus(); }
    });
    // Escape closes it wherever the focus is, and a focus that leaves it
    // (Tab past its last item) or a click outside it closes it.
    // Taken first (the capture phase), so the Escape that closes the menu
    // does nothing else (the Viewer clears its picks on Escape); a menu
    // not seen is closed without taking the key.
    document.addEventListener("keydown", function (event) {
      if (event.key !== "Escape" || menu.hidden) return;
      if (!menu.getClientRects().length) { closeMenu(); return; }
      event.preventDefault();
      event.stopPropagation();
      closeMenu();
      more.focus();
    }, true);
    menu.addEventListener("focusout", function (event) {
      var to = event.relatedTarget;
      if (to && !menu.contains(to) && to !== more) closeMenu();
    });
    document.addEventListener("click", function (event) {
      if (!menu.hidden && !menu.contains(event.target) && event.target !== more) closeMenu();
    });
    // The open tab changes by its button, the menu, or the page (frame.js):
    // the row is fitted again so it stays in it.
    tabs().forEach(function (tab) {
      new MutationObserver(fit).observe(tab, { attributes: true, attributeFilter: ["class"] });
    });
    if (window.ResizeObserver) new ResizeObserver(fit).observe(head);
    window.addEventListener("resize", fit);
    fit();
  }

  if (document.readyState === "loading") document.addEventListener("DOMContentLoaded", attach);
  else attach();

  window.FastMDXSidePanelHead = { fit: fit };
}());
