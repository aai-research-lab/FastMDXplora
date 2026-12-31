/* The frame: three columns, a side panel, a settings popup, a theme.
 *
 * None of this knows what page is in the middle. The sidebar is the study,
 * the side panel is the run's own narration and files, and both are the
 * same whatever task is showing. That is the point: you never lose the run
 * to look at the molecule.
 *
 * Column widths and the theme are remembered in localStorage, which is
 * right for a preference and wrong for anything about a study -- nothing
 * about a run is kept here.
 */
(function () {
  "use strict";

  function el(id) { return document.getElementById(id); }
  // The page shown, as its address names it.
  function currentPage() { return (location.hash || "#overview").slice(1).split("/")[0] || "overview"; }
  function $$(sel, root) { return Array.from((root || document).querySelectorAll(sel)); }

  var store = {
    get: function (key, fallback) {
      try { var v = localStorage.getItem("fmx." + key); return v === null ? fallback : v; }
      catch (e) { return fallback; }
    },
    set: function (key, value) {
      try { localStorage.setItem("fmx." + key, String(value)); } catch (e) { /* private mode */ }
    }
  };

  /* ---- Theme -------------------------------------------------------- */
  /* System, Light or Dark. System, the default, follows the operating
   * system as it changes; Light or Dark is kept once chosen. Graphite and
   * Ink, the dark schemes chosen before, are Dark, and Paper is Light. */
  var CHOICES = { system: 1, light: 1, dark: 1 };
  var FORMER = { graphite: "dark", ink: "dark", paper: "light" };

  function chosenScheme() {
    var kept = store.get("theme", null);
    if (kept && FORMER[kept]) { kept = FORMER[kept]; store.set("theme", kept); }
    return CHOICES[kept] ? kept : "system";
  }

  function systemScheme() {
    try {
      if (window.matchMedia && window.matchMedia("(prefers-color-scheme: light)").matches) {
        return "light";
      }
    } catch (e) { /* no media queries */ }
    return "dark";
  }

  /* `choice` is system, light or dark (a former name is read as its
   * scheme); the page is drawn in light or dark. Kept only when chosen:
   * stored every time, the scheme the system asked for on a first visit
   * was remembered as though chosen, and a system that went dark at
   * sunset left the page light for good. */
  function applyTheme(choice, chosen) {
    choice = FORMER[choice] || (CHOICES[choice] ? choice : "system");
    var name = choice === "system" ? systemScheme() : choice;
    document.documentElement.dataset.theme = name;
    document.body.dataset.theme = name;
    $$(".seg-btn[data-theme]").forEach(function (b) {
      var on = b.dataset.theme === choice;
      b.classList.toggle("active", on);
      b.setAttribute("aria-pressed", String(on));
    });
    if (chosen) store.set("theme", choice);
    document.dispatchEvent(new CustomEvent("fmx:theme", { detail: name }));
  }

  /* ---- Accent ------------------------------------------------------ */
  /* One of five (theme.css), set as data-accent on the root element; Cyan,
   * the default, as none. Kept once chosen, over the service's default,
   * which theme-first.js applied before the first paint. */
  var ACCENTS = ["cyan", "blue", "violet", "magenta", "graphite"];

  function accentShown() {
    var named = document.documentElement.getAttribute("data-accent");
    return ACCENTS.indexOf(named) >= 0 ? named : "cyan";
  }

  function applyAccent(name, chosen) {
    if (ACCENTS.indexOf(name) < 0) name = "cyan";
    if (name === "cyan") document.documentElement.removeAttribute("data-accent");
    else document.documentElement.setAttribute("data-accent", name);
    $$(".accent-swatch[data-accent]").forEach(function (b) {
      b.setAttribute("aria-pressed", String(b.dataset.accent === name));
    });
    if (chosen) store.set("accent", name);
    document.dispatchEvent(new CustomEvent("fmx:accent", { detail: name }));
  }

  /* With System chosen, the page follows the system as it changes. */
  function followTheSystem() {
    try {
      var query = window.matchMedia("(prefers-color-scheme: light)");
      var follow = function () {
        if (chosenScheme() === "system") applyTheme("system", false);
      };
      if (query.addEventListener) query.addEventListener("change", follow);
      else if (query.addListener) query.addListener(follow);
    } catch (e) { /* no media queries */ }
  }

  /* ---- Column widths ------------------------------------------------ */
  var LIMITS = { sidebar: [180, 320], panel: [280, 640] };
  /* The log's width until someone drags it. It was 560, which left the page
   * itself 640 pixels of a 1440-pixel window, and the viewer's canvas 240. */
  var PANEL_WIDTH = 420;

  function setWidth(which, px) {
    var lim = LIMITS[which];
    px = Math.max(lim[0], Math.min(lim[1], px));
    document.documentElement.style.setProperty("--" + which + "-width", px + "px");
    store.set(which + "Width", px);
  }

  function wireHandle(handle) {
    var which = handle.dataset.handle;
    handle.addEventListener("mousedown", function (down) {
      down.preventDefault();
      var startX = down.clientX;
      var startW = parseFloat(getComputedStyle(document.documentElement)
        .getPropertyValue("--" + which + "-width")) || (which === "sidebar" ? 232 : PANEL_WIDTH);
      handle.classList.add("dragging");
      document.body.classList.add("col-dragging");
      var moved = false;
      function move(e) {
        // The sidebar grows to the right; the panel grows to the left.
        var delta = e.clientX - startX;
        if (!moved && !delta) return;
        // Widened or narrowed by the person: kept, as they made it; a press
        // or a double-click that moves nothing is not a width chosen.
        moved = true;
        widened[which === "sidebar" ? "sidebar" : "panel"] = true;
        setWidth(which, which === "sidebar" ? startW + delta : startW - delta);
      }
      function up() {
        handle.classList.remove("dragging");
        document.body.classList.remove("col-dragging");
        window.removeEventListener("mousemove", move);
        window.removeEventListener("mouseup", up);
        // Widened, the column is the person's; the other folds to make room.
        fitThePage();
      }
      window.addEventListener("mousemove", move);
      window.addEventListener("mouseup", up);
    });
    // Double-click puts it back, and the column is fitted again as any.
    handle.addEventListener("dblclick", function () {
      setWidth(which, which === "sidebar" ? 232 : PANEL_WIDTH);
      // Its width is no longer the person's; opened by hand, it still is.
      widened[which === "sidebar" ? "sidebar" : "panel"] = false;
      fitThePage();
    });
  }

  /* ---- Side panel: tabs and collapse -------------------------------- */
  function showTab(name) {
    $$(".side-tab").forEach(function (t) {
      var on = t.dataset.sideTab === name;
      t.classList.toggle("active", on);
      t.setAttribute("aria-selected", String(on));
    });
    $$(".side-pane").forEach(function (p) { p.hidden = p.dataset.sidePane !== name; });
    store.set("sideTab", name);
    if (name === "files") loadFiles();
  }

  /* What each column is off the Viewer, and on it. The Viewer gives the
   * molecule the window: both columns close as it opens, and come back as
   * they were when another page opens. Brought back on the Viewer with
   * their button, they stay there, on the Viewer, until closed again. */
  var sidebarClosed = false;
  var panelClosed = false;
  var onTheViewer = false;
  var keptOnTheViewer = { sidebar: false, panel: false };
  /* The Config Builder has the study's summary where the side panel is,
   * so the panel is closed there, and opened there only with its button. */
  var onTheBuilder = false;
  var keptOnTheBuilder = false;

  /* The page fitted to the window (user, 10-15: "the Whole GUI that the
   * user is seeing should be responsive to the current view and adjust
   * unless user insist otherwise"). Each page says the least width its
   * content needs (`--page-least` in dashboard.css: the Viewer's tools and
   * the Config Builder's summary stay beside the page down to it, and go
   * under it below). Where the window leaves the page less, the columns
   * beside it fold, in this order: the sidebar to its strip of icons, then
   * the side panel. The Agent beside a page with its own right panel
   * (`--own-right-panel`) folds the sidebar too, whatever the room
   * (user, 10-12). A column a person opens, closes or widens is theirs
   * until the page changes (and, for the sidebar folded for the Agent,
   * until the Agent closes). */
  var fitFold = { sidebar: false, panel: false };
  var heldOpen = { sidebar: false, panel: false };
  // A column whose seam the person dragged: its width theirs, on this page.
  var widened = { sidebar: false, panel: false };
  /* The Agent's fold is apart from the person's own choice: opened beside
   * a page with its own right panel, the Agent folds the sidebar, opened
   * by hand before or not; reopened by the person then, it is open until
   * the Agent closes; and as the Agent closes, the sidebar is as it was. */
  var agentFold = false;
  var reopenedBeside = false;
  var fitting = false;

  function agentBeside() { return document.body.classList.contains("agent-beside"); }

  function shownPage() {
    var name = document.documentElement.getAttribute("data-page");
    return document.querySelector('.page[data-page="' + name + '"]');
  }

  // The width the page's container queries read, to the fraction of a
  // pixel: its box less its borders, a scroll bar and its padding.
  function pageRoom(page) {
    var style = getComputedStyle(page);
    return page.getBoundingClientRect().width - (page.offsetWidth - page.clientWidth)
      - (parseFloat(style.paddingLeft) || 0) - (parseFloat(style.paddingRight) || 0);
  }

  /* The focus in the side panel, or on the button that opens it, as the
   * columns are fitted: kept with the panel's own controls, never left to
   * the page. Trial folds while fitting hide and show the button, so the
   * focus is placed once the columns are decided. */
  function focusInThePanel() {
    var side = el("side-panel");
    var active = document.activeElement;
    if (side && side.contains(active)) return "panel";
    if (active && active === el("side-expand")) return "button";
    return null;
  }
  function keepTheFocus(had) {
    if (!had) return;
    var closed = document.body.classList.contains("panel-collapsed")
      && !document.body.classList.contains("panel-peek");
    var expand = el("side-expand");
    if (closed && expand && !expand.hidden && focusInThePanel() !== "button") {
      expand.focus({ preventScroll: true });
    } else if (!closed && had === "button" && focusInThePanel() !== "panel"
               && !document.body.classList.contains("panel-peek")) {
      // Opened, not shown by the pointer: the button keeps a peek's focus.
      focusTheOpenTab();
    }
  }
  function focusTheOpenTab() {
    var open = document.querySelector("#side-panel .side-tab[aria-selected='true']");
    if (open && !open.hidden && open.offsetParent !== null) open.focus({ preventScroll: true });
  }

  function fitThePage() {
    var had = focusInThePanel();
    try {
      fitTheColumns();
    } finally {
      keepTheFocus(had);
    }
  }

  function fitTheColumns() {
    var page = shownPage();
    fitFold = { sidebar: false, panel: false };
    agentFold = false;
    if (!page || window.innerWidth <= 800) { showTheColumns(); return; }
    var style = getComputedStyle(page);
    var least = parseFloat(style.getPropertyValue("--page-least")) || 0;
    var ownRight = style.getPropertyValue("--own-right-panel").trim() === "1";
    agentFold = agentBeside() && ownRight && !reopenedBeside;
    /* Each fold tried and checked in one go, shown once it is decided: a
     * column shown by the pointer (a peek) is left to the pointer. */
    fitting = true;
    try {
      showTheColumns();
      ["sidebar", "panel"].forEach(function (which) {
        if (heldOpen[which] || widened[which] || (which === "sidebar" && reopenedBeside)) return;
        if (document.body.classList.contains(which + "-collapsed")) return;
        if (pageRoom(page) >= least) return;
        fitFold[which] = true;
        showTheColumns();
      });
      // The side panel folded, the sidebar may have room again: no column
      // stays folded that the page does not need folded.
      if (fitFold.sidebar && fitFold.panel) {
        fitFold.sidebar = false;
        showTheColumns();
        if (pageRoom(page) < least) {
          fitFold.sidebar = true;
          showTheColumns();
        }
      }
    } finally {
      fitting = false;
    }
    showTheColumns();
  }

  var fitPending = 0;
  function fitSoon() {
    if (fitPending) return;
    fitPending = requestAnimationFrame(function () { fitPending = 0; fitThePage(); });
  }

  function showTheColumns() {
    var sidebar = !reopenedBeside && ((onTheViewer ? !keptOnTheViewer.sidebar : sidebarClosed)
      || (fitFold.sidebar && !heldOpen.sidebar && !widened.sidebar) || agentFold);
    var panel = (onTheViewer ? !keptOnTheViewer.panel
      : onTheBuilder ? !keptOnTheBuilder : panelClosed)
      || (fitFold.panel && !heldOpen.panel && !widened.panel);
    document.body.classList.toggle("sidebar-collapsed", sidebar);
    document.body.classList.toggle("panel-collapsed", panel);
    var expand = el("sidebar-expand");
    if (expand) expand.hidden = !sidebar;
    expand = el("side-expand");
    if (expand) expand.hidden = !panel;
    panelSaidShown();
    if (fitting) return;
    if (!sidebar && document.body.classList.contains("sidebar-peek")) peek("sidebar", false);
    if (!panel && document.body.classList.contains("panel-peek")) peek("panel", false);
  }

  function setCollapsed(yes, chosen) {
    // Opened by the person: theirs, on this page, not folded to fit. Nor
    // closed by the study's status, arriving after (its first, or its run
    // finishing): by its key or from the status bar, as by its buttons.
    if (chosen !== false) {
      heldOpen.panel = !yes;
      panelChosen = true;
    }
    if (onTheBuilder && !onTheViewer && chosen !== false) {
      keptOnTheBuilder = !yes;
      store.set("builderPanelOpen", yes ? "0" : "1");
    } else if (onTheViewer && chosen !== false) {
      keptOnTheViewer.panel = !yes;
      store.set("viewerPanelOpen", yes ? "0" : "1");
    } else {
      panelClosed = yes;
      if (chosen !== false) store.set("panelCollapsed", yes ? "1" : "0");
    }
    fitThePage();
  }

  /* Pointing at a closed column's button shows it over the page for as
   * long as the pointer stays on the button or the column; a click on the
   * button keeps it. Leaving it is given a moment, so the pointer can
   * cross from the button to the column. */
  var peekTimers = {};
  /* The panel's buttons say whether it is shown, a peek counted as shown. */
  function panelSaidShown() {
    var shown = !document.body.classList.contains("panel-collapsed")
      || document.body.classList.contains("panel-peek");
    ["side-collapse", "side-expand"].forEach(function (id) {
      var button = el(id);
      if (button) button.setAttribute("aria-expanded", shown ? "true" : "false");
    });
  }
  function peek(which, on) {
    clearTimeout(peekTimers[which]);
    document.body.classList.toggle(which + "-peek", on);
    if (which === "panel") panelSaidShown();
    var button = el(which === "sidebar" ? "sidebar-expand" : "side-expand");
    var name = which === "sidebar" ? "sidebar" : "panel";
    // A peek ended with the focus in the panel: to the button, not the page.
    if (!on && which === "panel" && button && !button.hidden
        && document.body.classList.contains("panel-collapsed") && focusInThePanel() === "panel") {
      button.focus({ preventScroll: true });
    }
    if (button) button.title = on ? "Keep the " + name + " open" : "Show " + name;
    // Said shown while it peeks, so named for what pressing it then does.
    if (button && which === "panel") {
      button.setAttribute("aria-label", on ? "Keep the side panel open" : "Show side panel");
    }
  }
  function peekWhilePointedAt(which, button, column, keep) {
    if (!button || !column) return;
    var cls = which === "sidebar" ? "sidebar-collapsed" : "panel-collapsed";
    var enter = function () {
      if (document.body.classList.contains(cls)) peek(which, true);
    };
    /* The column keeps a column shown, but does not show it: the folded
     * sidebar is a strip of icons to be used as it is, and pointing at one
     * opened the whole sidebar over the page. */
    var stay = function () {
      if (document.body.classList.contains(which + "-peek")) clearTimeout(peekTimers[which]);
    };
    var leave = function () {
      clearTimeout(peekTimers[which]);
      peekTimers[which] = setTimeout(function () { peek(which, false); }, 250);
    };
    /* Shown by the pointer moved onto the button, not by the button
     * appearing under a pointer at rest: the folded sidebar's mark is in
     * the window's corner, where a pointer often is as the Viewer opens,
     * and the sidebar came over the page by itself. */
    button.addEventListener("mousemove", function (e) {
      if (e.movementX || e.movementY) enter();
    });
    column.addEventListener("mouseenter", stay);
    [button, column].forEach(function (node) {
      node.addEventListener("mouseleave", leave);
    });
    /* A click on the column shown, anywhere but on something of its own
     * to use, keeps it, as its button does: the button alone was a small
     * place to find with the column already open under the pointer. */
    column.addEventListener("click", function (e) {
      if (!document.body.classList.contains(which + "-peek") || !keep) return;
      if (e.target.closest("a, button, input, select, textarea, label, summary, details, [role='button'], [tabindex]")) return;
      keep();
    });
  }

  var pageFollowed = null;
  function followThePage() {
    var page = document.documentElement.getAttribute("data-page");
    var viewer = page === "viewer";
    var builder = page === "run";
    // Another page: what the person chose on the last one is theirs there.
    if (page !== pageFollowed) {
      heldOpen = { sidebar: false, panel: false };
      widened = { sidebar: false, panel: false };
      reopenedBeside = false;
    }
    pageFollowed = page;
    onTheViewer = viewer;
    onTheBuilder = builder;
    fitThePage();
  }

  /* Until someone opens or closes the log, it is open while a study runs,
   * when it is the running commentary, and closed once it has finished,
   * when it is a record the Files and Report pages hold better and the
   * page wants the width. A choice made with the buttons is kept. */
  var panelChosen = false;
  var studyLive = null;
  function followTheStudy(live) {
    if (panelChosen || live === studyLive) return;
    studyLive = live;
    setCollapsed(!live, false);
  }

  /* A study with no live record, nothing going and nothing narrated (a
   * trajectory analysed) has no narration to show: the panel is closed,
   * not open and empty. Either may be learned first, so both ask here. */
  var noLiveRecord = false;
  var nothingNarrated = false;
  var processGoing = false;
  function closeIfSilent() {
    if (noLiveRecord && nothingNarrated && !processGoing) followTheStudy(false);
  }

  function setSidebarCollapsed(yes, chosen) {
    if (chosen !== false) {
      // Reopened while the Agent holds it folded: open until the Agent
      // closes, then as it was before, nothing of it kept.
      if (!yes && agentFold) {
        reopenedBeside = true;
        fitThePage();
        return;
      }
      // Folded again while the Agent is beside: the Agent's fold, as before
      // the person reopened it; nothing of it kept for after.
      if (yes && reopenedBeside) {
        reopenedBeside = false;
        fitThePage();
        return;
      }
      reopenedBeside = false;
      heldOpen.sidebar = !yes;
    }
    if (onTheViewer && chosen !== false) {
      keptOnTheViewer.sidebar = !yes;
      store.set("viewerSidebarOpen", yes ? "0" : "1");
    } else {
      sidebarClosed = yes;
      if (chosen !== false) store.set("sidebarCollapsed", yes ? "1" : "0");
    }
    fitThePage();
  }

  /* ---- The log ------------------------------------------------------ */
  var logFilter = "all";
  var lastSeen = 0;

  /* What the CLI prints, sorted into what a reader wants to filter on.
   * The explain text -- the "why" blocks -- arrives as ordinary info
   * events with a citation on the end, and a refusal arrives as an error
   * whose message names its code. Neither is tagged; this reads the shape. */
  function classify(ev) {
    var msg = String(ev.message || "");
    var level = String(ev.level || "info").toLowerCase();
    if (level === "explain") return { kind: "why", level: "info" };
    if (level === "error" || /refused|Refusal|\b[a-z]+\.[a-z_]+\.[a-z_]+\b.*(?:refus|cannot|must)/.test(msg)) {
      return { kind: "refused", level: "error" };
    }
    if (/^QUALIFIED|qualif/i.test(msg) && level !== "info") return { kind: "qualified", level: "warning" };
    if (/→ .+ \d{4}|\(doi:|et al\./.test(msg)) return { kind: "why", level: level };
    if (/complete|Resumed from|✓/.test(msg) && level !== "error") return { kind: "line", level: "success" };
    return { kind: "line", level: level };
  }

  /* A log line's time, in Settings' 12 or 24 hours as every time on the
   * page: it was always 24 ("19:04:07" beside a clock saying 7:04 PM). */
  function stamp(iso) {
    if (!iso) return "";
    var d = new Date(iso);
    if (isNaN(d)) return "";
    var choice = el("setting-time-format");
    var twelve = !!choice && choice.value === "12h";
    return d.toLocaleTimeString([], { hour: twelve ? "numeric" : "2-digit", minute: "2-digit",
                                      second: "2-digit", hour12: twelve });
  }

  /* An explanation is folded behind the line it explains, as "why", and
   * opened there: printed in full under every stage, the narration of a
   * short run was 420 pixels of prose for each line of what happened.
   * Under the "why" filter, the explanations are what was asked for and
   * stand open. A refusal or a qualification is never folded. Which were
   * opened is kept across the panel's redraws, by the line's place. */
  var openWhy = {};

  function lineOf(ev, c) {
    var line = document.createElement("div");
    line.className = "side-log-line";
    line.dataset.level = c.level;
    var ts = document.createElement("span");
    ts.className = "side-log-ts";
    ts.textContent = stamp(ev.timestamp);
    var text = document.createElement("span");
    text.className = "side-log-text";
    text.textContent = String(ev.message || "");
    line.appendChild(ts);
    line.appendChild(text);
    return line;
  }

  function renderLog(events) {
    var box = el("side-log");
    if (!box) return;
    var wasAtBottom = box.scrollHeight - box.scrollTop - box.clientHeight < 24;
    box.innerHTML = "";
    var shown = 0;
    var lastLine = null;   // {row, key, folded}: where the next explanation goes
    events.forEach(function (ev) {
      var c = classify(ev);
      if (logFilter === "refusals" && c.kind !== "refused") return;
      if (logFilter === "why" && c.kind !== "why" && c.kind !== "qualified") return;
      shown += 1;
      /* An explanation with no line before it to explain (the first of
       * the window, or one after a refusal) stands open on its own. */
      if (c.kind === "why" && logFilter !== "why" && lastLine) {
        if (!lastLine.folded) {
          var fold = document.createElement("details");
          fold.className = "side-log-entry";
          fold.dataset.key = lastLine.key;
          fold.open = Boolean(openWhy[lastLine.key]);
          var summary = document.createElement("summary");
          summary.className = "side-log-summary";
          lastLine.row.replaceWith(fold);
          summary.appendChild(lastLine.row);
          var mark = document.createElement("span");
          mark.className = "side-log-why-mark";
          mark.textContent = "why";
          lastLine.row.appendChild(mark);
          fold.appendChild(summary);
          var body = document.createElement("div");
          body.className = "side-log-block";
          body.dataset.kind = "why";
          fold.appendChild(body);
          fold.addEventListener("toggle", function () {
            if (fold.open) openWhy[fold.dataset.key] = true;
            else delete openWhy[fold.dataset.key];
          });
          lastLine.folded = body;
        }
        var said = document.createElement("p");
        said.textContent = String(ev.message || "");
        lastLine.folded.appendChild(said);
        return;
      }
      if (c.kind === "why" || c.kind === "refused" || c.kind === "qualified") {
        var block = document.createElement("div");
        block.className = "side-log-block";
        block.dataset.kind = c.kind;
        if (c.kind !== "why") {
          var kind = document.createElement("span");
          kind.className = "side-log-kind";
          kind.textContent = c.kind;
          block.appendChild(kind);
        }
        block.appendChild(document.createTextNode(String(ev.message || "")));
        box.appendChild(block);
        lastLine = null;
      } else {
        var row = lineOf(ev, c);
        box.appendChild(row);
        /* Kept by what the line says and when: the panel shows the last
         * hundred events, so a place in the list moves as a run writes. */
        lastLine = { row: row, key: String(ev.timestamp || "") + "|" + String(ev.message || "") };
      }
    });
    if (!shown) {
      // The page's one block (page-states.js), found by its class.
      var said = events.length
        ? { kind: "empty", title: "Nothing matches this filter" }
        : { kind: "empty", title: "Nothing yet", detail: "The run's narration appears here as it happens." };
      var empty = window.FastMDXPageState ? window.FastMDXPageState.block(said) : document.createElement("div");
      if (!window.FastMDXPageState) empty.textContent = said.title + (said.detail ? ". " + said.detail : ".");
      empty.classList.add("side-log-empty");
      box.appendChild(empty);
    }
    var follow = el("side-follow");
    if ((follow && follow.checked) || wasAtBottom) box.scrollTop = box.scrollHeight;
  }

  var cachedEvents = [];
  // The log's times said again as soon as Settings' Time choice changes.
  document.addEventListener("change", function (event) {
    if (event.target && event.target.id === "setting-time-format") renderLog(cachedEvents);
  });
  function loadLog() {
    return fetch("/api/events").then(function (r) { return r.json(); }).then(function (d) {
      if (window.FastMDXDashboard?.ofAnotherStudy?.(d)) return;
      cachedEvents = Array.isArray(d.events) ? d.events : [];
      renderLog(cachedEvents);
      // A refusal written since is saved with the page's notices (notices.js).
      window.dispatchEvent(new CustomEvent("fmx:events", { detail: {
        events: cachedEvents, refused: function (ev) { return classify(ev).kind === "refused"; } } }));
      nothingNarrated = !cachedEvents.length;
      closeIfSilent();
    }).catch(function () { /* the panel is not load-bearing */ });
  }

  /* ---- Files -------------------------------------------------------- */
  var filesLoaded = false;
  var lastArtifacts = [];

  function human(size) {
    var n = Number(size);
    if (!isFinite(n)) return "";
    if (n < 1024) return n + " B";
    if (n < 1048576) return (n / 1024).toFixed(0) + " KB";
    return (n / 1048576).toFixed(1) + " MB";
  }

  /* ---- The file preview ------------------------------------------------
   *
   * Two modes. Code is the bytes, with line numbers, and it is the
   * default for anything scientific: a person checking a config wants
   * the file, not a rendering of it. View is the convenience, and means
   * something different per type -- a table for CSV, structure for JSON
   * and YAML, a document for Markdown, a header summary for a structure
   * file, levels coloured for a log. The choice is remembered.
   * -------------------------------------------------------------------- */

  var VIEWABLE = {
    md: "doc", markdown: "doc",
    csv: "table", tsv: "table", dat: "table",
    json: "tree", yml: "tree", yaml: "tree", toml: "tree", ini: "tree", cfg: "tree",
    xml: "tree",                     /* OpenMM's state.xml and system.xml fold by their indentation */
    log: "log", txt: "log", sha256: "log",
    pdb: "structure", cif: "structure",
    sdf: "molecule", mol2: "molecule",  /* a ligand: name, atoms and bonds before the text */
    /* .py has no View: Code is the view. */
  };

  function escapeText(s) {
    return String(s == null ? "" : s)
      .replace(/&/g, "&amp;").replace(/</g, "&lt;").replace(/>/g, "&gt;");
  }

  function renderCode(host, data) {
    var wrap = document.createElement("div");
    wrap.className = "file-code";
    var lines = String(data.text || "").split("\n");
    var gutter = document.createElement("div");
    gutter.className = "gutter";
    gutter.textContent = lines.map(function (_, i) { return i + 1; }).join("\n");
    var pre = document.createElement("pre");
    pre.className = "lines";
    pre.textContent = data.text || "";
    wrap.appendChild(gutter);
    wrap.appendChild(pre);
    host.appendChild(wrap);
  }

  function renderFileLog(host, text) {
    text.split("\n").slice(0, 5000).forEach(function (line) {
      var div = document.createElement("div");
      var upper = line.toUpperCase();
      div.className = "log-line" + (/ERROR|REFUS|FAIL|TRACEBACK/.test(upper) ? " error"
        : /WARN/.test(upper) ? " warn"
        : /\u2713|DONE|COMPLETE|WROTE/.test(upper) ? " ok" : "");
      div.textContent = line;
      host.appendChild(div);
    });
  }

  function renderStructure(host, text) {
    /* What the file holds, before the file: atoms, residues, chains,
     * models. A structure file is thousands of lines that all look the
     * same, and the counts are what a person is checking. */
    var atoms = 0, models = 0;
    var residues = {}, chains = {};
    text.split("\n").forEach(function (line) {
      if (line.indexOf("ATOM") === 0 || line.indexOf("HETATM") === 0) {
        atoms += 1;
        chains[line.substr(21, 1)] = true;
        residues[line.substr(21, 1) + line.substr(22, 5)] = true;
      } else if (line.indexOf("MODEL") === 0) { models += 1; }
    });
    if (atoms) {
      var note = document.createElement("div");
      note.className = "summary";
      note.textContent = atoms.toLocaleString() + " atoms \u00b7 "
        + Object.keys(residues).length.toLocaleString() + " residues \u00b7 "
        + Object.keys(chains).length + " chain(s)"
        + (models > 1 ? " \u00b7 " + models + " models" : "");
      host.appendChild(note);
    }
    var pre = document.createElement("pre");
    pre.textContent = text;
    host.appendChild(pre);
  }

  function renderMolecule(host, text, suffix) {
    /* An SDF's header is three lines then a counts line, "  9  8" for
     * atoms and bonds; a MOL2 says @<TRIPOS>MOLECULE, then the name, then
     * the counts. The counts are what a person is checking. */
    var lines = text.split("\n");
    var name = "", atoms = null, bonds = null;
    if (suffix === "sdf") {
      name = (lines[0] || "").trim();
      var counts = (lines[3] || "").trim().split(/\s+/);
      atoms = parseInt(counts[0], 10); bonds = parseInt(counts[1], 10);
    } else {
      var at = lines.findIndex(function (l) { return l.indexOf("@<TRIPOS>MOLECULE") === 0; });
      if (at !== -1) {
        name = (lines[at + 1] || "").trim();
        var c2 = (lines[at + 2] || "").trim().split(/\s+/);
        atoms = parseInt(c2[0], 10); bonds = parseInt(c2[1], 10);
      }
    }
    var note = document.createElement("div");
    note.className = "summary";
    note.textContent = (name ? name + " \u00b7 " : "")
      + (isNaN(atoms) || atoms === null ? "" : atoms + " atoms")
      + (isNaN(bonds) || bonds === null ? "" : " \u00b7 " + bonds + " bonds");
    if (note.textContent) host.appendChild(note);
    var pre = document.createElement("pre");
    pre.textContent = text;
    host.appendChild(pre);
  }

  /* The figures and links a study's document names beside itself, pointed at
   * the study's files: read against the GUI's own address, every figure of
   * report.md was missing here. ``folder``: the document's, its parts. An
   * address of any other scheme is left a path, so it leads nowhere. */
  function besideTheDocument(doc, folder) {
    var under = "/artifacts/" + folder.map(function (part) { return encodeURIComponent(part) + "/"; }).join("");
    Array.prototype.forEach.call(doc.querySelectorAll("img"), function (img) {
      var src = img.getAttribute("src") || "";
      if (src && !/^(https?:|\/|data:)/i.test(src)) img.setAttribute("src", under + src.replace(/^\.\//, ""));
    });
    Array.prototype.forEach.call(doc.querySelectorAll("a[href]"), function (a) {
      var href = a.getAttribute("href") || "";
      if (!href || href.charAt(0) === "#") return;
      if (!/^(https?:|\/|mailto:)/i.test(href)) a.setAttribute("href", under + href.replace(/^\.\//, ""));
      a.target = "_blank";
      a.rel = "noopener";
    });
  }

  function renderDoc(host, data) {
    /* The server renders Markdown with the same library the report page
     * uses, so a .md reads the same on both and nothing is vendored. On
     * an install without the library the text is shown as written,
     * exactly as the report page does. */
    var div = document.createElement("div");
    div.className = "report-document";
    if (data.html) {
      // Read apart first: put in the page as it is, each figure was asked
      // for at the GUI's own address before it was pointed at the study's.
      var read = new DOMParser().parseFromString(data.html, "text/html").body;
      besideTheDocument(read, previewed ? previewed.path.split("/").slice(0, -1) : []);
      div.append.apply(div, Array.prototype.slice.call(read.childNodes));
      div.addEventListener("click", function (event) {
        // A place in the document, not a page of the GUI.
        var to = event.target.closest && event.target.closest('a[href^="#"]');
        if (!to) return;
        event.preventDefault();
        var named = to.getAttribute("href").slice(1);
        try { named = decodeURIComponent(named); } catch (error) { /* as written */ }
        var place = named && div.querySelector("[id=\"" + CSS.escape(named) + "\"]");
        if (place) place.scrollIntoView({ block: "start" });
      });
    } else {
      var pre = document.createElement("pre");
      pre.textContent = data.text || "";
      div.appendChild(pre);
    }
    host.appendChild(div);
  }

  /* ---- A collapsible tree for JSON, and for YAML by its indentation ---- */

  function treeNode(key, value, depth) {
    var row = document.createElement("div");
    row.className = "tree-row";
    row.style.paddingLeft = (depth * 14 + 4) + "px";
    var isObj = value && typeof value === "object";
    var isArr = Array.isArray(value);
    if (isObj) {
      var n = isArr ? value.length : Object.keys(value).length;
      var toggle = document.createElement("button");
      toggle.type = "button";
      toggle.className = "tree-toggle";
      toggle.textContent = depth < 1 ? "\u25be" : "\u25b8";
      var label = document.createElement("span");
      label.className = "tree-key";
      label.textContent = key === null ? "" : key;
      var meta = document.createElement("span");
      meta.className = "tree-meta";
      meta.textContent = (isArr ? "[" + n + "]" : "{" + n + "}");
      row.appendChild(toggle); row.appendChild(label); row.appendChild(meta);
      var kids = document.createElement("div");
      kids.className = "tree-kids";
      kids.hidden = depth >= 1;
      (isArr ? value.map(function (v, i) { return [i, v]; })
             : Object.keys(value).map(function (k) { return [k, value[k]]; }))
        .forEach(function (pair) { kids.appendChild(treeNode(pair[0], pair[1], depth + 1)); });
      toggle.addEventListener("click", function () {
        kids.hidden = !kids.hidden;
        toggle.textContent = kids.hidden ? "\u25b8" : "\u25be";
      });
      var wrap = document.createElement("div");
      wrap.appendChild(row); wrap.appendChild(kids);
      return wrap;
    }
    var k = document.createElement("span");
    k.className = "tree-key";
    k.textContent = key === null ? "" : key;
    var v = document.createElement("span");
    v.className = "tree-val " + (value === null ? "null" : typeof value);
    v.textContent = value === null ? "null" : typeof value === "string" ? value : String(value);
    row.appendChild(k); row.appendChild(v);
    return row;
  }

  function renderJsonTree(host, text) {
    var data;
    try { data = JSON.parse(text); } catch (e) { return false; }
    var tree = document.createElement("div");
    tree.className = "file-tree";
    if (data && typeof data === "object") {
      (Array.isArray(data) ? data.map(function (v, i) { return [i, v]; })
                           : Object.keys(data).map(function (k) { return [k, data[k]]; }))
        .forEach(function (pair) { tree.appendChild(treeNode(pair[0], pair[1], 0)); });
    } else {
      tree.appendChild(treeNode(null, data, 0));
    }
    host.appendChild(tree);
    return true;
  }

  function renderYamlTree(host, text) {
    /* YAML is its indentation. Each line becomes a row at its depth; a
     * line whose next line is deeper gets a toggle that folds what is
     * under it. No parser, so what is shown is what the file says. */
    var lines = text.split("\n");
    var tree = document.createElement("div");
    tree.className = "file-tree";
    var rows = [];
    lines.forEach(function (line, i) {
      if (!line.trim() || line.trim().indexOf("#") === 0) return;
      var indent = line.match(/^ */)[0].length;
      var next = null;
      for (var j = i + 1; j < lines.length; j++) {
        if (lines[j].trim() && lines[j].trim().indexOf("#") !== 0) { next = lines[j].match(/^ */)[0].length; break; }
      }
      rows.push({ text: line.trim(), depth: indent, parent: next !== null && next > indent });
    });
    var stack = [];
    rows.forEach(function (r) {
      while (stack.length && stack[stack.length - 1].depth >= r.depth) stack.pop();
      var row = document.createElement("div");
      row.className = "tree-row";
      row.style.paddingLeft = (r.depth * 7 + 4) + "px";  /* a space of YAML is 7px of tree */
      var parts = r.text.match(/^(-?\s*[^:]+?:)(\s.*)?$/);
      if (r.parent) {
        var toggle = document.createElement("button");
        toggle.type = "button"; toggle.className = "tree-toggle"; toggle.textContent = "\u25be";
        row.appendChild(toggle);
      }
      var k = document.createElement("span"); k.className = "tree-key";
      var v = document.createElement("span"); v.className = "tree-val string";
      if (parts) { k.textContent = parts[1]; v.textContent = (parts[2] || "").trim(); }
      else { k.textContent = r.text; }
      row.appendChild(k); row.appendChild(v);
      var kids = document.createElement("div");
      kids.className = "tree-kids";
      var wrap = document.createElement("div");
      wrap.appendChild(row); wrap.appendChild(kids);
      (stack.length ? stack[stack.length - 1].kids : tree).appendChild(wrap);
      if (r.parent) {
        var t = row.querySelector(".tree-toggle");
        t.addEventListener("click", function () {
          kids.hidden = !kids.hidden; t.textContent = kids.hidden ? "\u25b8" : "\u25be";
        });
        stack.push({ depth: r.depth, kids: kids });
      }
    });
    host.appendChild(tree);
    return true;
  }

  /* ---- A table that sorts on a click of its header ---------------------- */

  /* A file too long to send whole comes as its start, a line saying how
   * much of its middle is not shown, and its end (agent_panel's preview),
   * each cut where its bytes ran out. Read as a table, the line between was
   * a row of one cell and the rows either side of it were cut mid-row. The
   * start's last line and the end's first are whole where the server says
   * so (`start_ends_mid_line`, `end_begins_mid_line`): a line cut just
   * before its newline cannot be told from a whole one by its text. Each side shows at most 2,500 rows, and the
   * row between says the rest. */
  var MIDDLE_NOT_SHOWN = /\n\n\[\u2026 ([\d,]+) bytes from the middle of the file not shown \u2026\]\n\n/;
  var ROWS_EACH_SIDE = 2500;

  function notBlank(line) { return line.trim() !== ""; }

  /* A table of words (.dat, as MD programs write them) keeps its notes on
   * lines starting with "#" or "@", and GROMACS a "&" between its sets.
   * Read as rows, its first note was the header and the others rows of
   * words. Its columns are named, where it names them, as the program that
   * wrote it does: PLUMED on "#! FIELDS"; GROMACS by its x axis label and
   * each set's legend ("@ s0 legend"), or its two axis labels; any other by
   * a "#" line just before its numbers, or a first line of words. Not a
   * "#" line that has as many words by chance: GROMACS's "# Command line:"
   * and PLUMED's "#! SET" lines were taken for names. Else numbered. */
  function isNote(line) { return /^\s*([#@]|&\s*$)/.test(line); }

  function quoted(line) {
    var found = line.match(/"([^"]*)"/);
    return found ? found[1] : null;
  }

  function namesFrom(notes, justBefore, count, wordsFirst) {
    // The first FIELDS, the one over the first rows (a restart writes more).
    var fields = notes.filter(function (n) { return /^\s*#!\s*FIELDS\s/.test(n); })[0];
    if (fields !== undefined) {
      var named = fields.trim().replace(/^#!\s*FIELDS\s+/, "").split(/\s+/);
      return named.length === count ? named : null;
    }
    var marks = notes.filter(function (n) { return /^\s*@/.test(n); });
    if (marks.length) {
      var label = function (axis) {
        var line = marks.filter(function (n) {
          return new RegExp("^\\s*@\\s*" + axis + "axis\\s+label\\s").test(n);
        }).pop();
        return line === undefined ? null : quoted(line);
      };
      var legends = marks.filter(function (n) { return /^\s*@\s*s\d+\s+legend\s/.test(n); })
        .map(quoted);
      var x = label("x");
      if (x !== null && legends.length && legends.length + 1 === count) return [x].concat(legends);
      var y = label("y");
      if (x !== null && y !== null && count === 2) return [x, y];
      return null;
    }
    var namesIn = function (note) {
      var words = note.trim().replace(/^#+\s*/, "").split(/,?\s+/);
      return words.length === count && words.every(function (w) { return NAME.test(w); })
        ? words : null;
    };
    // The "#" lines just before the numbers, the nearest of names: numpy
    // writes its names last, under notes. Not units ("# ps nm") under names.
    for (var j = justBefore.length - 1; j >= 0; j--) {
      var near = namesIn(justBefore[j]);
      if (near && !near.every(function (w) { return UNIT.test(w); })) return near;
    }
    // A first line of words names its columns before a "#" line further up.
    if (wordsFirst) return null;
    // Else the first "#" line of names alone, as FastMDXplora's own files
    // name their columns before notes in words ("# coordinate work_kjmol").
    var hashes = notes.filter(function (n) { return /^\s*#/.test(n); });
    for (var i = 0; i < hashes.length; i++) {
      if (namesIn(hashes[i])) return namesIn(hashes[i]);
    }
    return null;
  }

  // A column's name: any word ("phi:2", "3-10", "ASP_1@OD1-ARG_3@NH1",
  // "energy_kJ/mol"), not a sentence's ("rmsd:", "header.", "nm;") nor a
  // whole number.
  var NAME = /^(?!\d+$)\S*[^\s:;,.!?]$/;
  // A unit, alone or in brackets, as a line of units under names writes one.
  var UNIT = /^[\[(]?(fs|ps|ns|us|ms|s|nm|A|\u00c5|K|bar|atm|deg|degrees?|rad|kJ\/mol|kcal\/mol|nm\^?[23]|\u00c5\^?[23]|e|a\.u\.?)[\])]?$/i;
  // A number as a table of words writes one, nan and inf among them.
  var NUMBER = /^[-+]?((\d+\.?\d*|\.\d+)([eEdD][-+]?\d+)?|nan|inf(inity)?)$/i;

  function numbered(count) {
    var names = [];
    for (var k = 1; k <= count; k++) names.push("column " + k);
    return names;
  }

  function renderTable(host, text, sep, cut) {
    cut = cut || {};
    // A .dat written as CSV (FastMDXplora's tables of frames: "frame,cluster"):
    // its first line not a note holds commas and no spaces.
    var csvDat = false;
    if (sep instanceof RegExp) {
      var plain = text.replace(MIDDLE_NOT_SHOWN, "\n").split("\n").filter(function (line) {
        return line.trim() !== "" && !isNote(line);
      })[0];
      if (plain !== undefined && /,/.test(plain) && !/\s/.test(plain.trim())) {
        sep = ",";
        csvDat = true;
      } else if (plain !== undefined && /^\s*[^,\s]+(,\s+[^,\s]+)+\s*$/.test(plain)) {
        sep = /\s*,\s*/;  // numpy's delimiter=", "
      }
    }
    var words = sep instanceof RegExp;
    var split = function (line) { return (words ? line.trim() : line).split(sep); };
    var middle = text.match(MIDDLE_NOT_SHOWN);
    var gap = null;
    var start, end = [];
    if (middle) {
      start = text.slice(0, middle.index).split("\n");
      end = text.slice(middle.index + middle[0].length).split("\n");
      if (cut.start_ends_mid_line !== false) start.pop();  // a line cut short
      if (cut.end_begins_mid_line !== false) end.shift();  // the rest of one
      end = end.filter(notBlank);
    } else {
      start = text.trim().split("\n");
    }
    start = start.filter(notBlank);
    var header;
    // The notes in words a reader would read ("# provisional: ..."), shown
    // above the table: not the names line, FIELDS, xmgrace's "@" or "&".
    var said = [];
    var sayNotes = function (noted) {
      var named = header ? header.map(function (c) { return String(c).trim(); }).join(" ") : null;
      said = noted.filter(function (line) {
        if (!/^\s*#/.test(line) || /^\s*#!\s*FIELDS\s/.test(line)) return false;
        var bare = line.trim().replace(/^#+!?\s*/, "");
        if (bare === "") return false;
        return bare.split(/,?\s+|,/).join(" ") !== named;
      }).map(function (line) { return line.trim(); })
        // A restart writes its notes again: said once.
        .filter(function (line, k, all) { return all.indexOf(line) === k; });
    };
    if (words) {
      var notes = start.filter(isNote);
      var noted = start.concat(end).filter(isNote);
      var firstRow = start.findIndex(function (line) { return !isNote(line); });
      var justBefore = [];
      for (var b = firstRow - 1; b >= 0 && /^\s*#/.test(start[b]); b--) justBefore.unshift(start[b]);
      start = start.filter(function (line) { return !isNote(line); });
      end = end.filter(function (line) { return !isNote(line); });
      var first = start[0] !== undefined ? start[0] : end[0];
      if (first !== undefined) {
        var count = split(first).length;
        var wordsFirst = start.length > 0 && !NUMBER.test(split(first)[0]);
        header = namesFrom(notes, justBefore, count, wordsFirst);
        // A first line of words, not numbers, names the columns itself.
        if (header === null && wordsFirst) {
          header = split(start.shift());
        }
        if (header === null) header = numbered(count);
      }
      sayNotes(noted);
    } else if (csvDat) {
      // Notes kept out of its rows too; numpy's "# time,rmsd" names them.
      var notedCsv = start.concat(end).filter(isNote);
      var at = start.findIndex(function (line) { return !isNote(line); });
      var above = at > 0 ? start[at - 1] : undefined;
      start = start.filter(function (line) { return !isNote(line); });
      end = end.filter(function (line) { return !isNote(line); });
      var lead = start[0] !== undefined ? start[0] : end[0];
      if (lead !== undefined) {
        var width = split(lead).length;
        var hashed = above !== undefined && /^\s*#/.test(above)
          ? split(above.trim().replace(/^#+\s*/, "")) : null;
        if (start.length && !NUMBER.test(split(lead)[0].trim())) header = split(start.shift());
        else if (hashed && hashed.length === width) header = hashed;
        else header = numbered(width);
      }
      sayNotes(notedCsv);
    } else {
      header = start.length ? split(start.shift()) : undefined;
    }
    if (middle) {
      var more = Math.max(start.length - ROWS_EACH_SIDE, 0) + Math.max(end.length - ROWS_EACH_SIDE, 0);
      start = start.slice(0, ROWS_EACH_SIDE);
      end = end.slice(Math.max(end.length - ROWS_EACH_SIDE, 0));
      gap = { after: start.length, bytes: middle[1], rows: more };
    } else {
      // At most 5,000 rows of a file sent whole.
      start = start.slice(0, 5000);
    }
    var rows = header === undefined ? [] : [header].concat(start.concat(end).map(split));
    if (!rows.length) return false;
    var table = document.createElement("table");
    table.className = "file-table";
    var thead = document.createElement("thead");
    var head = document.createElement("tr");
    var body = document.createElement("tbody");
    var data = rows.slice(1);
    var sorted = false;
    function gapRow() {
      var said = document.createElement("tr");
      said.className = "file-table-gap";
      var td = document.createElement("td");
      td.colSpan = rows[0].length;
      td.textContent = gap.bytes + " bytes from the middle of the file not shown"
        + (gap.rows ? ", nor " + gap.rows.toLocaleString() + " rows beside them" : "");
      said.appendChild(td);
      return said;
    }
    function fill() {
      body.innerHTML = "";
      if (gap && !sorted && gap.after === 0) body.appendChild(gapRow());
      data.forEach(function (r, k) {
        var tr = document.createElement("tr");
        r.forEach(function (c) { var td = document.createElement("td"); td.textContent = String(c).trim(); tr.appendChild(td); });
        body.appendChild(tr);
        // The middle not shown, between the rows either side of it, as long
        // as the rows are in the file's order.
        if (gap && !sorted && gap.after > 0 && k === gap.after - 1) body.appendChild(gapRow());
      });
    }
    rows[0].forEach(function (c, i) {
      var th = document.createElement("th");
      th.scope = "col";
      // A button, so a column is sorted from the keyboard too.
      var sort = document.createElement("button");
      sort.type = "button";
      sort.className = "file-table-sort";
      sort.textContent = String(c).trim();
      sort.title = "Sort by " + sort.textContent;
      th.appendChild(sort);
      // The whole heading sorts on a click, as it did, not only its words.
      th.addEventListener("click", function (event) { if (event.target === th) sort.click(); });
      var asc = true;
      sort.addEventListener("click", function () {
        data.sort(function (a, b) {
          var x = a[i], y = b[i];
          var nx = parseFloat(x), ny = parseFloat(y);
          var cmp = (!isNaN(nx) && !isNaN(ny)) ? nx - ny : String(x).localeCompare(String(y));
          return asc ? cmp : -cmp;
        });
        Array.prototype.forEach.call(head.children, function (h) {
          h.classList.remove("sorted");
          // Only the sorted column says how it is sorted.
          h.removeAttribute("aria-sort");
        });
        th.classList.add("sorted");
        th.setAttribute("aria-sort", asc ? "ascending" : "descending");
        asc = !asc;
        sorted = true;
        fill();
      });
      head.appendChild(th);
    });
    thead.appendChild(head);
    table.appendChild(thead);
    table.appendChild(body);
    fill();
    if (said.length) {
      // A few open, a banner's many folded.
      var notesBox = document.createElement("details");
      notesBox.className = "file-table-notes";
      notesBox.open = said.length <= 4;
      var summary = document.createElement("summary");
      summary.textContent = said.length === 1 ? "1 note in the file" : said.length + " notes in the file";
      var pre = document.createElement("pre");
      pre.textContent = said.join("\n");
      notesBox.appendChild(summary);
      notesBox.appendChild(pre);
      host.appendChild(notesBox);
    }
    host.appendChild(table);
    return true;
  }

  function showText(body, data, mode) {
    body.innerHTML = "";
    if (data.truncated) {
      var cut = document.createElement("div");
      cut.className = "cut";
      cut.textContent = "Shown: the start and the end of the file. The middle is "
        + "not here; download it to read the whole.";
      body.appendChild(cut);
    }
    if (mode === "code") { renderCode(body, data); return; }
    var host = document.createElement("div");
    host.className = "file-view";
    var kind = VIEWABLE[data.suffix] || "log";
    var text = data.text || "";
    if (kind === "table") {
      if (!renderTable(host, text, data.suffix === "tsv" ? "\t" : data.suffix === "dat" ? /\s+/ : ",",
                       data)) {
        renderFileLog(host, text);
      }
    } else if (kind === "tree") {
      var ok = data.suffix === "json" ? renderJsonTree(host, text) : renderYamlTree(host, text);  /* yaml, toml, ini, xml: by indentation */
      if (!ok) renderFileLog(host, text);
    } else if (kind === "structure") {
      renderStructure(host, text);
    } else if (kind === "molecule") {
      renderMolecule(host, text, data.suffix);
    } else if (kind === "doc") {
      renderDoc(host, data);
    } else {
      renderFileLog(host, text);
    }
    body.appendChild(host);
  }

  /* The file last opened in the reader, and the study it is of: what the
   * Agent is told the person has open (`agent-panel.js` `pageHints`). */
  var previewed = null;
  var previewAsked = 0;
  function studyOpen() {
    var dash = window.FastMDXDashboard && window.FastMDXDashboard.state;
    return (dash && dash.appState && dash.appState.active_run) || null;
  }
  /* The file open in the reader, by its path in the study open: only while
   * the reader is on screen (the Files tab shown, the panel open or peeking),
   * and none once another study is open. The reader stays filled when the
   * panel turns to the Log or folds, and a file read an hour ago is not what
   * is looked at. A folded panel is hidden by visibility, so its own class
   * says so, not the reader's layout. */
  function previewing() {
    var pane = el("side-preview");
    if (!previewed || !pane || pane.hidden || pane.offsetParent === null) return null;
    var body = document.body.classList;
    if (body.contains("panel-collapsed") && !body.contains("panel-peek")) return null;
    // With no study open there is no file of it to read (one opened from a
    // list of a study closed reads as not found).
    var open = studyOpen();
    return open && previewed.study === open ? previewed.path : null;
  }

  /* Where the links a report writes lead outside the study. */
  var REPORT_LINKS = /^https:\/\/(doi\.org|molstar\.org|fastmdxplora\.readthedocs\.io|github\.com\/aai-research-lab)\//;
  var followed = { at: 0, asked: "" };

  /* The study the server has open, asked of it now; null where none is. */
  function studyAsked() {
    return fetch("/api/app-state", { cache: "no-store" }).then(function (r) { return r.json(); })
      .then(function (app) { return (app && app.active_run) || null; });
  }

  /* A file's address made from its listed path, a segment at a time: a
   * folder named "%2e%2e" is that folder, never the way out of it. */
  function artifactAddress(path) {
    return "/artifacts/" + path.split("/").map(encodeURIComponent).join("/");
  }

  /* A link pressed in a study's page shown here, which its sandbox keeps
   * from opening a tab or saving a file: the GUI follows it. Any page of a
   * study can ask, so nothing of its asking is trusted: only while a
   * person's own press in it is under way (the browser says so: for about
   * 5 s), a link at a time, only of the study the server has open, and only
   * to one of its files as the server lists them, at an address made here,
   * or to a site a report links to. What opens is as sandboxed as it was, and the page is told
   * nothing. */
  function followFromThePage(event) {
    var said = event.data;
    var frame = document.querySelector("#side-preview-body iframe[sandbox]");
    if (!frame || event.source !== frame.contentWindow || !previewed
        || !said || said.fastmdx !== "follow" || typeof said.href !== "string") return;
    if (!navigator.userActivation || !navigator.userActivation.isActive
        || document.activeElement !== frame) return;
    // A double click follows a link once; two links pressed in turn, both.
    var since = Date.now() - followed.at;
    var asked = (said.download ? "save " : "open ") + said.href;
    if (since < 400 || (since < 1000 && followed.asked === asked)) return;
    followed = { at: Date.now(), asked: asked };
    var tell = function (words) { window.FastMDXDashboard.toast(words, "warning"); };
    var at, path;
    try {
      // As the browser reads it, "..", "%2e" and all, before it is judged.
      at = new URL(said.href, location.origin + artifactAddress(previewed.path));
    } catch (error) { return; }
    if (at.origin !== location.origin) {
      if (REPORT_LINKS.test(at.href) && !/%2f|%5c/i.test(at.pathname)) {
        window.open(at.href, "_blank", "noopener,noreferrer");
      } else if (/^https?:$/.test(at.protocol)) {
        tell("This link leads outside the study, to " + (at.host.length > 60
          ? at.host.slice(0, 20) + "\u2026" + at.host.slice(-38) : at.host)
          + ". Ctrl-click it (\u2318-click on a Mac) to open it.");
      }
      return;
    }
    try {
      path = at.pathname.indexOf("/artifacts/") === 0
        ? decodeURIComponent(at.pathname.slice("/artifacts/".length)) : "";
    } catch (error) { path = ""; }
    var kept = previewed;
    var listed = function () { return lastArtifacts.some(function (it) { return it.path === path; }); };
    // A file written since the list was read, perhaps: the list read again.
    // Then the study open asked of the server itself: this page hears of a
    // switch made elsewhere up to a second late, and saved the other
    // study's file of the same name.
    var ofStudy = null;
    Promise.resolve(kept.ofStudy).then(function (study) {
      ofStudy = study;
      return listed() || loadFiles();
    }).then(studyAsked).then(function (open) {
      if (previewed !== kept) return;
      if (!ofStudy) {
        tell("Which study this page is of could not be told as it was shown. Show it again "
          + "to follow its links.");
      } else if (ofStudy !== open) {
        tell("This page is of a study no longer open here. Open that study to follow its links.");
      } else if (!path || !listed()) {
        tell("That link leads to no file of this study.");
      } else if (said.download) {
        var save = document.createElement("a");
        save.href = artifactAddress(path) + "?download=1";
        save.download = "";
        save.click();
      } else {
        // A press holds for about 5 s: after it a browser opens nothing.
        if (navigator.userActivation.isActive) {
          window.open(artifactAddress(path), "_blank", "noopener");
        } else {
          tell("The server was slow to answer. Press the link again.");
        }
      }
    }).catch(function () { tell("The server did not answer, so the link was not followed."); });
  }
  window.addEventListener("message", followFromThePage);

  /* What a page of a study names beside itself and does not get here: its
   * sandbox sends no key with what it asks for, and only images are given
   * without one. Said above it, where a page with no style or a dead script
   * looked broken. Read from the page's text, nothing in it run or loaded. */
  var NOT_LOADED = [
    // (The last: read as the page comes, so from its own folder where it is
    // named before a `<base>`. The others wait for the page.)
    ["script[src]", "src", "script", "scripts", true],
    ["link[rel~='stylesheet' i][href]", "href", "style sheet", "style sheets", true],
    ["video[src], video source[src]", "src", "video", "videos"],
    ["audio[src], audio source[src]", "src", "sound", "sounds"],
    ["iframe[src], frame[src]", "src", "page or file in a frame", "pages or files in frames", true],
    ["embed[src]", "src", "page or file in a frame", "pages or files in frames"],
    ["object[data]", "data", "page or file in a frame", "pages or files in frames"],
  ];
  function sayWhatIsNotLoaded(item, kept, body) {
    fetch(item.href).then(function (r) { return r.ok ? r.text() : ""; }).then(function (text) {
      if (previewed !== kept || !text) return;
      var page = new DOMParser().parseFromString(text, "text/html");
      var own = location.origin + artifactAddress(item.path);
      var beside = own;
      var base = page.querySelector("base[href]");
      try { if (base) beside = new URL(base.getAttribute("href"), own).href; } catch (error) { /* as none */ }
      var counted = {};
      NOT_LOADED.forEach(function (kind) {
        var seen = {};
        Array.prototype.forEach.call(page.querySelectorAll(kind[0]), function (one) {
          var at;
          var before = kind[4] && base
            && (one.compareDocumentPosition(base) & Node.DOCUMENT_POSITION_FOLLOWING);
          try { at = new URL(one.getAttribute(kind[1]), before ? own : beside); } catch (error) { return; }
          if (at.origin !== location.origin || /\.(png|jpe?g|gif|svg|webp)$/i.test(at.pathname)) return;
          seen[at.href] = true;
        });
        var n = Object.keys(seen).length;
        if (n) counted[kind[2]] = { n: n + ((counted[kind[2]] || {}).n || 0), many: kind[3] };
      });
      var said = Object.keys(counted).map(function (one) {
        return counted[one].n + " " + (counted[one].n === 1 ? one : counted[one].many);
      });
      if (!said.length) return;
      var note = document.createElement("div");
      note.className = "side-preview-note side-preview-not-loaded";
      note.setAttribute("role", "status");
      note.textContent = "Not loaded here: " + (said.length > 1
        ? said.slice(0, -1).join(", ") + " and " + said[said.length - 1] : said[0])
        + " named beside this page. Of the files beside a study's page the GUI loads its images "
        + "alone. Open the file from its folder to see it whole.";
      body.insertBefore(note, body.firstChild);
    }).catch(function () { /* The page itself is shown, or says why not. */ });
  }

  function preview(item) {
    var pane = el("side-preview");
    var body = el("side-preview-body");
    if (!pane || !body) return;
    previewAsked += 1;   // a View still waiting for the list says nothing over this
    var kept = previewed = { path: item.path, study: studyOpen() };
    pane.hidden = false;
    var seam = el("side-seam");
    if (seam) seam.hidden = false;
    el("side-preview-name").textContent = item.path;
    el("side-preview-facts").textContent = "";
    el("side-preview-download").href = item.download_href || item.href;
    el("side-preview-download").hidden = false;
    el("side-preview-open").href = item.href;
    body.innerHTML = "";
    var modes = el("side-preview-modes");
    if (modes) modes.hidden = true;
    var ext = (item.name || "").split(".").pop().toLowerCase();
    /* Open shows the file the way the browser would: a PDF in its
     * viewer, an image at full size, an HTML report. For text it is
     * pointless -- you are reading it -- so it is offered only where it
     * means something. Download stays: the study may be on a machine
     * the browser is not. */
    el("side-preview-open").hidden = ["png", "jpg", "jpeg", "gif", "svg", "webp", "pdf", "html"].indexOf(ext) === -1;
    if (["png", "jpg", "jpeg", "gif", "svg", "webp"].indexOf(ext) !== -1) {
      var img = document.createElement("img");
      img.src = item.href;
      img.alt = item.name;
      body.appendChild(img);
      return;
    }
    if (ext === "pdf" || ext === "html") {
      var frame = document.createElement("iframe");
      /* A page from the study runs as a page from nowhere: its scripts
       * work, and it cannot reach this one or act as it. The server sends
       * the same sandbox, for Open. A PDF is left out because Chrome will
       * not show one in a sandboxed frame, and a PDF runs no page script. */
      if (ext === "html") frame.setAttribute("sandbox", "allow-scripts");
      frame.title = item.name;
      body.appendChild(frame);
      if (ext === "html") sayWhatIsNotLoaded(item, kept, body);
      if (ext !== "html") { frame.src = item.href; return; }
      // Whose page it is, for the links pressed in it (followFromThePage):
      // the study the server has open before it is asked for and once it is
      // in, where the two agree. This page's own word of the study is up to
      // a second late, and a report shown just after a switch was taken for
      // the other study's.
      var shown = new Promise(function (done) {
        frame.addEventListener("load", function () { if (frame.src) done(); });
      });
      kept.ofStudy = studyAsked().catch(function () { return null; }).then(function (before) {
        if (previewed !== kept) return null;
        frame.src = item.href;
        return shown.then(studyAsked).then(function (after) {
          return before === after ? after : null;
        });
      }).catch(function () { return null; });
      return;
    }
    /* Everything the Agent's + accepts, read by the same reader over the
     * same list of types. The old preview had a shorter list of its own
     * and a 512 KB cliff with no explanation. */
    fetch("/api/file-text?path=" + encodeURIComponent(item.path))
      .then(function (r) { return r.json(); })
      .then(function (data) {
        // Another file opened since, or this one again: an answer late
        // shows nothing over it, and says nothing of it.
        if (previewed !== kept) return;
        // Of the study the server read it from: on a page just loaded the
        // page may not know its study yet (the file was kept as of none, and
        // never said), and the study may change as the list is read.
        if (data && data.ok && data.study) kept.study = data.study;
        // Gone since the list was read: said as a file not held, and the
        // list read again (it said "No such file: <absolute path>").
        if (data && !data.ok && /^No such file/.test(String(data.error || "")) && studyOpen()) {
          notAmongTheFiles(item.path);
          loadFiles();
          return;
        }
        if (!data || !data.ok) {
          var note = document.createElement("div");
          note.className = "side-preview-note";
          note.textContent = (data && data.error)
            || "Could not read it here. Open or download it instead.";
          body.appendChild(note);
          return;
        }
        el("side-preview-facts").textContent =
          (data.size < 1024 ? data.size + " B"
           : data.size < 1048576 ? (data.size / 1024).toFixed(1) + " KB"
           : (data.size / 1048576).toFixed(1) + " MB")
          + " \u00b7 " + data.lines.toLocaleString() + " lines \u00b7 " + data.sha256;
        var canView = Object.prototype.hasOwnProperty.call(VIEWABLE, data.suffix);
        var mode = canView ? (store.get("previewMode", "code") === "view" ? "view" : "code") : "code";
        if (modes && canView) {
          modes.hidden = false;
          Array.prototype.forEach.call(modes.querySelectorAll(".mode-btn"), function (b) {
            b.setAttribute("aria-pressed", String(b.dataset.mode === mode));
            b.onclick = function () {
              mode = b.dataset.mode;
              store.set("previewMode", mode);
              Array.prototype.forEach.call(modes.querySelectorAll(".mode-btn"), function (o) {
                o.setAttribute("aria-pressed", String(o.dataset.mode === mode));
              });
              showText(body, data, mode);
            };
          });
        }
        showText(body, data, mode);
      })
      .catch(function () {
        if (previewed !== kept) return;
        var note = document.createElement("div");
        note.className = "side-preview-note";
        note.textContent = "Could not read it here. Open or download it instead.";
        body.appendChild(note);
      });
  }

  function renderFiles(items) {
    var box = el("side-files");
    if (!box) return;
    box.innerHTML = "";
    if (!items.length) {
      var empty = window.FastMDXPageState ? window.FastMDXPageState.block({ kind: "empty", title: "Nothing written yet" })
        : document.createElement("div");
      if (!window.FastMDXPageState) empty.textContent = "Nothing written yet.";
      empty.classList.add("side-log-empty");
      box.appendChild(empty);
      return;
    }
    // Group by top-level directory, in the order a study runs, with what
    // is kept aside last. The live view's snapshots, two hundred of them,
    // are one line: the Files page lists them, folded.
    var order = ["", "setup", "simulation", "analysis", "report", "scenes", "movies", "deposit",
                 "previous", "superseded", "viewer_runs", "viewer_beside"];
    var groups = {};
    var snapshots = 0;
    items.forEach(function (it) {
      if (it.path.indexOf("/live_frames/") !== -1) { snapshots += 1; return; }
      var top = it.path.indexOf("/") === -1 ? "" : it.path.split("/")[0];
      (groups[top] = groups[top] || []).push(it);
    });
    if (snapshots) {
      groups.simulation = groups.simulation || [];
      groups.simulation.push({ path: "simulation/live_frames/", name: "live_frames/",
                               snapshots: snapshots });
    }
    Object.keys(groups).sort(function (a, b) {
      var ia = order.indexOf(a), ib = order.indexOf(b);
      return (ia === -1 ? 99 : ia) - (ib === -1 ? 99 : ib) || a.localeCompare(b);
    }).forEach(function (top) {
      if (top) {
        var dir = document.createElement("div");
        dir.className = "side-file side-file-dir";
        dir.innerHTML = '<span class="side-file-name"></span><span class="side-file-meta"></span>';
        dir.querySelector(".side-file-name").textContent = top + "/";
        dir.querySelector(".side-file-meta").textContent = groups[top].length + " files";
        box.appendChild(dir);
      }
      groups[top].forEach(function (it) {
        if (it.snapshots) {
          var line = document.createElement("div");
          line.className = "side-file side-file-dir";
          line.style.paddingLeft = "24px";
          line.innerHTML = '<span class="side-file-name"></span><span class="side-file-meta"></span>';
          line.querySelector(".side-file-name").textContent = it.name;
          line.querySelector(".side-file-meta").textContent = it.snapshots + " live view snapshots";
          box.appendChild(line);
          return;
        }
        var btn = document.createElement("button");
        btn.type = "button";
        btn.className = "side-file";
        btn.dataset.path = it.path;
        btn.style.paddingLeft = top ? "24px" : "10px";
        btn.innerHTML = '<span class="side-file-name"></span><span class="side-file-meta"></span>';
        btn.querySelector(".side-file-name").textContent = it.name;
        btn.querySelector(".side-file-meta").textContent = human(it.size);
        btn.addEventListener("click", function () {
          $$(".side-file.active").forEach(function (b) { b.classList.remove("active"); });
          btn.classList.add("active");
          preview(it);
        });
        box.appendChild(btn);
      });
    });
  }

  /* The study's files, listed; true once a list was read, false where it
   * could not be (nothing listed is then said not held). */
  function loadFiles() {
    return fetch("/api/artifacts").then(function (r) { return r.json(); }).then(function (d) {
      if (!d || !Array.isArray(d.artifacts)) return false;
      filesLoaded = true;
      lastArtifacts = d.artifacts;
      renderFiles(lastArtifacts);
      return true;
    }).catch(function () { return false; });
  }

  /* ---- Settings popup ----------------------------------------------- */
  function setPopup(open) {
    var popup = el("settings-popup");
    var trigger = el("settings-open");
    if (!popup || !trigger) return;
    popup.hidden = !open;
    trigger.setAttribute("aria-expanded", String(open));
  }

  /* Whose AI the Agent asks, by the provider's name, or none. Never the AI
   * model: it is said only in the Agent's own settings (user, 10-18). */
  function loadAgentStatus() {
    fetch("/api/agent/model", {
      method: "POST", headers: {"content-type": "application/json"}, body: "{}"
    }).then(function (r) { return r.json(); }).then(function (d) {
      var cur = d && d.current;
      var engine = el("settings-engine");
      if (!engine) return;
      var spec = cur ? (d.providers || []).filter(function (p) {
        return p.id === cur.provider;
      })[0] : null;
      engine.textContent = cur ? (spec ? spec.label : cur.provider) : "none";
    }).catch(function () { /* fine */ });
  }

  /* ---- Wire it up --------------------------------------------------- */
  document.addEventListener("DOMContentLoaded", function () {
    if (!el("side-panel")) return;

    applyTheme(chosenScheme(), false);
    followTheSystem();
    $$(".seg-btn[data-theme]").forEach(function (b) {
      b.addEventListener("click", function () { applyTheme(b.dataset.theme, true); });
    });
    applyAccent(accentShown(), false);
    $$(".accent-swatch[data-accent]").forEach(function (b) {
      b.addEventListener("click", function () { applyAccent(b.dataset.accent, true); });
    });

    var sw = parseInt(store.get("sidebarWidth", "232"), 10);
    var pw = parseInt(store.get("panelWidth", String(PANEL_WIDTH)), 10);
    if (sw) setWidth("sidebar", sw);
    if (pw) setWidth("panel", pw);
    $$(".col-handle").forEach(wireHandle);

    keptOnTheViewer.sidebar = store.get("viewerSidebarOpen", "0") === "1";
    keptOnTheViewer.panel = store.get("viewerPanelOpen", "0") === "1";
    keptOnTheBuilder = store.get("builderPanelOpen", "0") === "1";
    var remembered = store.get("panelCollapsed", null);
    panelChosen = remembered !== null;
    setCollapsed(remembered === "1", false);
    el("side-collapse").addEventListener("click", function () {
      panelChosen = true;
      setCollapsed(true);
    });
    function keepThePanel() {
      // Opened from its button, the focus goes to the tab open in it
      // (fitThePage, as the button had it).
      panelChosen = true;
      setCollapsed(false);
    }
    el("side-expand").addEventListener("click", keepThePanel);
    if (window.FastMDXDashboard && window.FastMDXDashboard.on) {
      window.FastMDXDashboard.on("app-state", function (s) {
        processGoing = !!(s && s.process_running);
        if (processGoing) followTheStudy(true);
      });
      window.FastMDXDashboard.on("status-updated", function (update) {
        var status = String(((update || {}).status || {}).status || "").toLowerCase();
        noLiveRecord = !status;
        if (!status) { closeIfSilent(); return; }
        followTheStudy(processGoing || status === "running" || status === "starting");
      });
    }
    setSidebarCollapsed(store.get("sidebarCollapsed", "0") === "1", false);
    el("sidebar-collapse").addEventListener("click", function () { setSidebarCollapsed(true); });
    el("sidebar-expand").addEventListener("click", function () { setSidebarCollapsed(false); });
    peekWhilePointedAt("sidebar", el("sidebar-expand"), document.querySelector(".sidebar"),
                       function () { setSidebarCollapsed(false); });
    peekWhilePointedAt("panel", el("side-expand"), el("side-panel"), keepThePanel);
    followThePage();
    new MutationObserver(followThePage).observe(document.documentElement,
      { attributes: true, attributeFilter: ["data-page"] });
    window.addEventListener("resize", fitSoon);
    // The centre column's width changes with nothing else changing where
    // scroll bars take room: a page grown long enough to scroll loses the
    // bar's width. Fitted again then too; not while a seam is dragged.
    var centre = document.querySelector(".main");
    if (centre && window.ResizeObserver) {
      new ResizeObserver(function () {
        if (!document.body.classList.contains("col-dragging")) fitSoon();
      }).observe(centre);
    }
    document.addEventListener("fmx:agent-beside", function () {
      reopenedBeside = false;
      fitThePage();
    });
    fitThePage();

    $$(".side-tab").forEach(function (t) {
      t.addEventListener("click", function () { showTab(t.dataset.sideTab); });
    });
    showTab(store.get("sideTab", "log"));

    $$(".side-filter").forEach(function (f) {
      f.addEventListener("click", function () {
        logFilter = f.dataset.logFilter;
        $$(".side-filter").forEach(function (g) { g.classList.toggle("active", g === f); });
        renderLog(cachedEvents);
      });
    });

    el("settings-open").addEventListener("click", function (e) {
      e.stopPropagation();
      setPopup(el("settings-popup").hidden);
    });
    document.addEventListener("click", function (e) {
      var popup = el("settings-popup");
      if (popup && !popup.hidden && !popup.contains(e.target)) setPopup(false);
    });
    document.addEventListener("keydown", function (e) {
      if (e.key === "Escape") setPopup(false);
    });
    /* The version is in the Cite dialog, filled in by the server. Read it
     * from there rather than asking for a second copy. */
    /* One button. Open opens the folder where the browser can, and the
     * path goes to the clipboard either way, so the button is useful on
     * a machine the browser is not on. Four buttons in a 232px sidebar
     * was too many. */
    var openOut = el("open-output");
    if (openOut) {
      openOut.addEventListener("click", function () {
        openOut._fmxCopied = null;
        var path = (el("sidebar-output-folder") || {}).textContent || "";
        if (!path || path === "\u2014") return;
        // The menu closes on the click: the card that opened it ticks.
        // Copied here, in the click, where a page with no clipboard can
        // still copy; the folder's answer comes later, and says this.
        openOut._fmxCopied = {
          path: path.trim(),
          done: window.FastMDXIcons.copy(el("study-card"), path.trim(), "Path copied",
                                         "Could not copy the path"),
        };
      }, true);
    }

    /* The study card opens the studies to switch to; Escape, a click
     * elsewhere or a choice closes it, and focus goes back to the card. */
    var studyCard = el("study-card");
    var studyMenu = el("study-menu");
    function setStudyMenu(open) {
      if (!studyCard || !studyMenu) return;
      studyMenu.hidden = !open;
      studyCard.setAttribute("aria-expanded", String(open));
      if (open) {
        var first = studyMenu.querySelector(".study-menu-item");
        if (first) first.focus();
      }
    }
    if (studyCard && studyMenu) {
      studyCard.addEventListener("click", function (e) {
        e.stopPropagation();
        setStudyMenu(studyMenu.hidden);
      });
      studyMenu.addEventListener("click", function (e) {
        var item = e.target.closest(".study-menu-item");
        var page = item && item.getAttribute("data-menu-page");
        if (page && window.FastMDXDashboard && window.FastMDXDashboard.navigate) {
          e.preventDefault();
          window.FastMDXDashboard.navigate(page);
        }
        // The folder picker opens over the page; the menu goes first.
        if (item) setStudyMenu(false);
        e.stopPropagation();
      });
      // A menu's keys: the arrows move between its items, round from the
      // last to the first, Home and End to either end, Tab leaves it.
      studyMenu.addEventListener("keydown", function (e) {
        var items = Array.prototype.filter.call(
          studyMenu.querySelectorAll(".study-menu-item"),
          function (item) { return !item.hidden && item.offsetParent !== null; });
        if (!items.length) return;
        var at = items.indexOf(document.activeElement);
        var to = null;
        if (e.key === "ArrowDown") to = (at + 1) % items.length;
        else if (e.key === "ArrowUp") to = at < 0 ? items.length - 1 : (at - 1 + items.length) % items.length;
        else if (e.key === "Home") to = 0;
        else if (e.key === "End") to = items.length - 1;
        else if (e.key === "Tab") { setStudyMenu(false); return; }
        if (to == null) return;
        e.preventDefault();
        items[to].focus();
      });
      document.addEventListener("click", function () {
        if (!studyMenu.hidden) setStudyMenu(false);
      });
      document.addEventListener("keydown", function (e) {
        if (e.key === "Escape" && !studyMenu.hidden) {
          setStudyMenu(false);
          studyCard.focus();
        }
      });
    }

    /* The skip link moves the keyboard into the page without touching the
     * address, which names the page. */
    $$("[data-skip-to]").forEach(function (a) {
      a.addEventListener("click", function (e) {
        var to = el(a.getAttribute("data-skip-to"));
        if (!to) return;
        e.preventDefault();
        to.focus();
      });
    });

    /* "What would fix it" in the progress card: the Overview, at its card. */
    $$("[data-fix-link]").forEach(function (a) {
      a.addEventListener("click", function () {
        setTimeout(function () {
          var card = el("fixes-card");
          if (card && !card.hidden) card.scrollIntoView({ block: "start" });
        }, 60);
      });
    });

    /* Every way to another study asks first whether a switch would lose
     * work here; the dashboard says why it is held. One that goes on is
     * marked as in flight (the strip is busy) until it is answered. */
    function switchHeld() {
      var dashboard = window.FastMDXDashboard;
      return Boolean(dashboard && dashboard.beginStudySwitch && dashboard.beginStudySwitch());
    }
    function switchEnded() {
      var dashboard = window.FastMDXDashboard;
      if (dashboard && dashboard.endStudySwitch) dashboard.endStudySwitch();
    }
    var loadStudy = el("load-study");
    var loadStudyLabel = loadStudy ? loadStudy.textContent : "";
    function restoreLoadStudy() {
      if (!loadStudy) return;
      loadStudy.disabled = false;
      loadStudy.textContent = loadStudyLabel;
    }
    /* Asked of the server by folder; opened as a step of its own. */
    function switchToFolder(folder, page, refused) {
      if (switchHeld()) return false;
      fetch("/api/explore/switch", {
        method: "POST", headers: { "content-type": "application/json" },
        body: JSON.stringify({ folder: folder })
      }).then(function (r) { return r.json(); }).then(function (d) {
        restoreLoadStudy();
        if (d && d.ok) { window.FastMDXDashboard.studyOpened(d, page); return; }
        switchEnded();
        if (refused) refused((d && d.error) || "Could not open that study.");
        else window.FastMDXDashboard.toast((d && d.error) || "Could not open that study.", "warning");
      }).catch(function () {
        restoreLoadStudy();
        switchEnded();
        if (refused) refused("Could not reach the server.");
        else window.FastMDXDashboard.toast("Could not reach the server.", "warning");
      });
      return true;
    }

    var loadPath = el("load-study-path");
    if (loadStudy && loadPath && window.FastMDXPicker) {
      loadStudy.addEventListener("click", function () {
        // The same folder picker the builder uses, opening into a hidden
        // input. When it writes a folder, load that study.
        window.FastMDXPicker.open({ into: "load-study-path", mode: "folder" });
      });
      loadPath.addEventListener("change", function () {
        var folder = loadPath.value.trim();
        if (!folder) return;
        loadPath.value = "";
        // Work a switch would lose holds it, with the reason said. The new
        // study is read at once, on its overview, as a step of its own.
        var asked = switchToFolder(folder, undefined, function (why) {
          window.alert(why === "Could not open that study." ? "Could not load that folder." : why);
        });
        if (!asked) return;
        loadStudy.disabled = true;
        loadStudy.textContent = "Loading\u2026";
      });
    }

    /* The seam between the file list and the preview. Drag it; either
     * side can take the whole panel. Double-click resets. Remembered,
     * as the column seams are. */
    var seam = el("side-seam");
    var files = el("side-files");
    if (seam && files) {
      function setFilesHeight(pct) {
        var bounded = Math.max(0, Math.min(100, pct));
        document.documentElement.style.setProperty("--side-files-height", bounded + "%");
        store.set("sideFilesHeight", String(bounded));
      }
      setFilesHeight(parseFloat(store.get("sideFilesHeight", "45")) || 45);
      seam.addEventListener("mousedown", function (e) {
        e.preventDefault();
        seam.classList.add("dragging");
        var pane = files.parentElement;
        function move(ev) {
          var box = pane.getBoundingClientRect();
          if (box.height <= 0) return;
          setFilesHeight(((ev.clientY - box.top) / box.height) * 100);
        }
        function up() {
          seam.classList.remove("dragging");
          document.removeEventListener("mousemove", move);
          document.removeEventListener("mouseup", up);
        }
        document.addEventListener("mousemove", move);
        document.addEventListener("mouseup", up);
      });
      seam.addEventListener("dblclick", function () { setFilesHeight(45); });
    }

    var version = el("settings-version");
    var cite = el("cite-version");
    if (version && cite) {
      version.textContent = cite.textContent.trim();
      version.title = version.textContent;
    }

    /* "Settings…" leads to the Settings page (settings.js), every setting
     * there; the popup closes as it goes, as it does for the Agent's. */
    var settingsLink = el("settings-page-link");
    if (settingsLink) {
      settingsLink.addEventListener("click", function () { setPopup(false); });
    }

    /* "Agent settings…" opens the Agent's own dialog. Landing on the page
     * and leaving somebody to find the button was the same as not
     * linking it. */
    var agentLink = el("settings-agent-link");
    if (agentLink) {
      agentLink.addEventListener("click", function (e) {
        e.preventDefault();
        setPopup(false);
        // Focus goes back to the gear when the dialog closes.
        el("settings-open").focus();
        /* No navigation. The dialog is at body level and opens over
         * whatever page is showing; changing the page to open a
         * settings dialog is a detour nobody asked for. */
        if (window.FastMDXAgent && window.FastMDXAgent.openSettings) {
          window.FastMDXAgent.openSettings();
        }
      });
    }

    loadLog();
    loadAgentStatus();
    // Follow the run. The dashboard already polls app-state; the log rides
    // the same cadence rather than adding its own.
    if (window.FastMDXDashboard && window.FastMDXDashboard.on) {
      window.FastMDXDashboard.on("app-state", function () {
        loadLog();
        // Only while the Files tab is shown: no element bears the id this
        // tested, so the list was fetched on every poll, shown or not.
        var filesPane = document.querySelector('.side-pane[data-side-pane="files"]');
        var folded = document.body.classList.contains("panel-collapsed")
          && !document.body.classList.contains("panel-peek");
        if (filesLoaded && filesPane && !filesPane.hidden && !folded) loadFiles();
      });
    } else {
      setInterval(loadLog, 5000);
    }
  });

  /* Open a file in the panel's reader by its path, for the centre Files
   * page's View button. The panel's tab shows, the list loads if it has
   * not, the row is marked, and the file opens. */
  function previewPath(path) {
    /* Asked for, so kept: the study's first status, arriving after (a
     * study finished, or silent), closed the panel under the file (CI on
     * 99b21cc6). */
    panelChosen = true;
    setCollapsed(false);
    // At a phone's width the panel is a sheet, opened for it: shown nowhere,
    // the file was asked for and nothing came.
    if (window.FastMDXStudySheet) window.FastMDXStudySheet.open();
    showTab("files");
    var open = function () {
      var item = lastArtifacts.find(function (it) { return it.path === path; });
      if (!item) return false;
      $$(".side-file.active").forEach(function (b) { b.classList.remove("active"); });
      $$("#side-files .side-file").forEach(function (b) {
        if (b.dataset.path === path) { b.classList.add("active"); b.scrollIntoView({ block: "nearest" }); }
      });
      preview(item);
      return true;
    };
    if (open()) return;
    var asked = ++previewAsked;
    loadFiles().then(function (read) {
      if (asked !== previewAsked || open()) return;
      notAmongTheFiles(path, !read);
    });
  }

  /* A path asked for that the study's files do not hold (moved or taken
   * away since the page was made): said in the reader, where nothing was
   * said before. */
  function notAmongTheFiles(path, unlisted) {
    var pane = el("side-preview");
    var body = el("side-preview-body");
    if (!pane || !body) return;
    pane.hidden = false;
    var seam = el("side-seam");
    if (seam) seam.hidden = false;
    el("side-preview-name").textContent = path;
    el("side-preview-facts").textContent = "";
    el("side-preview-open").hidden = true;
    el("side-preview-download").hidden = true;
    var modes = el("side-preview-modes");
    if (modes) modes.hidden = true;
    body.innerHTML = "";
    var said = document.createElement("div");
    said.className = "side-preview-note";
    said.setAttribute("role", "status");
    previewed = null;
    said.textContent = unlisted
      ? "The study's files could not be listed, so " + path + " could not be found. "
        + "Try again in a moment."
      : path + " is not among this study's files: it may have been moved or taken away "
        + "since the page was made. The Files page lists what is there now.";
    body.appendChild(said);
  }

  window.FastMDXFrame = { showTab: showTab, setCollapsed: setCollapsed, applyTheme: applyTheme,
                          applyAccent: applyAccent, fitThePage: fitThePage,
                          previewPath: previewPath, previewing: previewing,
                          besideTheDocument: besideTheDocument };
})();
