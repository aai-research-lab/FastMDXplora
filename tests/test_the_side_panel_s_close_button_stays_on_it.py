"""The side panel's close button stays on the panel at every width.

The head holds Log, Files, Problems and Timeline and the close button, about
320px since Timeline came, while the panel may be dragged to 280px: the close
button was pushed off the panel's edge. It now keeps its size and place; the
tabs that do not fit leave the row, last first, for a More menu, the open tab
always in the row; choosing one there opens it.
"""

from __future__ import annotations

import pytest

pytest.importorskip("playwright.sync_api")

HEAD = """() => {
    const panel = document.getElementById('side-panel').getBoundingClientRect();
    const close = document.getElementById('side-collapse').getBoundingClientRect();
    const more = document.getElementById('side-tab-more');
    const shown = [...document.querySelectorAll('.side-panel-tabs .side-tab')]
        .filter((t) => t.getBoundingClientRect().width > 0);
    return {
        panelLeft: panel.left, panelRight: panel.right,
        closeLeft: close.left, closeRight: close.right, closeWidth: close.width,
        shown: shown.map((t) => t.dataset.sideTab),
        outside: shown.filter((t) => t.getBoundingClientRect().right > close.left + 0.5)
            .map((t) => t.dataset.sideTab),
        more: !more.hidden && more.getBoundingClientRect().width > 0,
        menu: [...document.querySelectorAll('#side-tab-more-menu .side-tab-more-item')]
            .map((i) => i.dataset.sideTab),
        scheme: document.documentElement.dataset.theme || '',
    };
}"""


@pytest.fixture
def session(tmp_path):
    from fastmdxplora.gui.server import start_dashboard_session
    from tests.test_the_workspace_says_its_studies import _study

    study = _study(tmp_path / "ubiquitin", system="1UBQ")
    started = start_dashboard_session(output=str(study), host="127.0.0.1", port=0)
    yield started
    started.server.shutdown()


def _panel_width(page, px: int) -> None:
    page.evaluate(f"""() => {{
        document.documentElement.style.setProperty('--panel-width', '{px}px');
        window.FastMDXFrame.setCollapsed(false);
    }}""")
    page.wait_for_timeout(200)


@pytest.mark.parametrize("scheme", ["light", "dark"])
def test_at_the_least_width_every_tab_is_reached_and_the_close_button_stays(session, scheme):
    from playwright.sync_api import sync_playwright

    with sync_playwright() as pw:
        browser = pw.chromium.launch(args=["--enable-unsafe-swiftshader"])
        page = browser.new_context(viewport={"width": 1600, "height": 900},
                                   color_scheme=scheme).new_page()
        page.set_default_timeout(60000)
        errors: list[str] = []
        page.on("pageerror", lambda error: errors.append(str(error)))
        page.goto(session.url + "#overview", wait_until="domcontentloaded")
        page.wait_for_selector("body.state-ready")
        _panel_width(page, 420)
        wide = page.evaluate(HEAD)
        _panel_width(page, 280)
        narrow = page.evaluate(HEAD)
        # Each tab left out is reached from More, and opens its pane.
        reached = {}
        for name in narrow["menu"]:
            page.click("#side-tab-more")
            page.click(f"#side-tab-more-menu .side-tab-more-item[data-side-tab='{name}']")
            page.wait_for_selector(f".side-pane[data-side-pane='{name}']:not([hidden])")
            reached[name] = page.evaluate(HEAD)
        browser.close()
    assert errors == []
    # Wide enough: every tab in the row, no More.
    assert wide["shown"] == ["log", "files", "problems", "timeline"] and not wide["more"], wide
    # At 280px the close button is whole and on the panel, no tab under it.
    assert narrow["closeRight"] <= narrow["panelRight"] + 0.5, narrow
    assert narrow["closeLeft"] >= narrow["panelLeft"] and narrow["closeWidth"] > 0, narrow
    assert narrow["outside"] == [], narrow
    assert narrow["more"] and narrow["menu"], narrow
    assert sorted(narrow["shown"] + narrow["menu"]) == sorted(["log", "files", "problems",
                                                                "timeline"]), narrow
    # A tab opened from More is in the row, and the button still on the panel.
    for name, seen in reached.items():
        assert name in seen["shown"], (name, seen)
        assert seen["closeRight"] <= seen["panelRight"] + 0.5 and seen["outside"] == [], seen


def test_more_is_used_from_the_keyboard_and_keeps_the_focus(session):
    """Chosen from More with the keyboard, a tab opens and takes the focus
    (the fit after it hid More and sent the focus to the page); Escape
    closes the menu wherever the focus is; a focus leaving it closes it."""
    from playwright.sync_api import sync_playwright

    focused = "() => document.activeElement && (document.activeElement.dataset.sideTab || " \
              "document.activeElement.id || document.activeElement.tagName)"
    with sync_playwright() as pw:
        browser = pw.chromium.launch(args=["--enable-unsafe-swiftshader"])
        page = browser.new_page(viewport={"width": 1600, "height": 900})
        page.set_default_timeout(60000)
        errors: list[str] = []
        page.on("pageerror", lambda error: errors.append(str(error)))
        page.goto(session.url + "#overview", wait_until="domcontentloaded")
        page.wait_for_selector("body.state-ready")
        _panel_width(page, 280)
        first = page.evaluate(HEAD)["menu"][-1]
        page.focus("#side-tab-more")
        page.keyboard.press("Enter")
        page.keyboard.press("End")
        page.keyboard.press("Enter")
        page.wait_for_selector(f".side-pane[data-side-pane='{first}']:not([hidden])")
        page.wait_for_timeout(200)
        after_choice = page.evaluate(focused)
        page.focus("#side-tab-more")
        page.keyboard.press("Enter")
        page.focus("#side-tab-more")
        page.keyboard.press("Escape")
        escaped = page.get_attribute("#side-tab-more", "aria-expanded"), page.evaluate(focused)
        page.keyboard.press("ArrowDown")
        opened = page.get_attribute("#side-tab-more", "aria-expanded")
        for _ in page.evaluate(HEAD)["menu"]:
            page.keyboard.press("Tab")
        left = page.get_attribute("#side-tab-more", "aria-expanded"), \
            page.is_hidden("#side-tab-more-menu")
        browser.close()
    assert errors == []
    assert after_choice == first, after_choice
    assert escaped == ("false", "side-tab-more"), escaped
    assert opened == "true"
    assert left == ("false", True), left


def test_the_menu_keeps_the_focus_as_the_panel_widens_and_closes_with_it(session):
    """An item focused as the panel widens hands the focus to More, or to the
    open tab once every tab fits; a menu open as the panel closes is closed,
    and does not come back open with it."""
    from playwright.sync_api import sync_playwright

    focused = "() => document.activeElement && (document.activeElement.dataset.sideTab || " \
              "document.activeElement.id || document.activeElement.tagName)"
    with sync_playwright() as pw:
        browser = pw.chromium.launch(args=["--enable-unsafe-swiftshader"])
        page = browser.new_page(viewport={"width": 1600, "height": 900})
        page.set_default_timeout(60000)
        errors: list[str] = []
        page.on("pageerror", lambda error: errors.append(str(error)))
        page.goto(session.url + "#overview", wait_until="domcontentloaded")
        page.wait_for_selector("body.state-ready")
        _panel_width(page, 280)
        page.focus("#side-tab-more")
        page.keyboard.press("Enter")
        _panel_width(page, 500)
        widened = page.evaluate(focused), page.is_hidden("#side-tab-more")
        _panel_width(page, 280)
        page.focus("#side-tab-more")
        page.keyboard.press("Enter")
        page.evaluate("() => window.FastMDXFrame.setCollapsed(true)")
        page.wait_for_timeout(300)
        closed = page.get_attribute("#side-tab-more", "aria-expanded")
        page.evaluate("() => window.FastMDXFrame.setCollapsed(false)")
        page.wait_for_timeout(300)
        reopened = page.is_hidden("#side-tab-more-menu")
        browser.close()
    assert errors == []
    assert widened[0] not in ("BODY", None) and widened[1], widened
    assert closed == "false" and reopened, (closed, reopened)


def test_closing_and_opening_the_panel_keeps_the_focus(session):
    """Closed from the keyboard, the panel took the focus with it to the
    page; opened again from its button, the focus stayed on the button at
    the page's edge. Now: the button that opens it, then the tab open in it."""
    from playwright.sync_api import sync_playwright

    focused = "() => document.activeElement && (document.activeElement.dataset.sideTab || " \
              "document.activeElement.id || document.activeElement.tagName)"
    with sync_playwright() as pw:
        browser = pw.chromium.launch(args=["--enable-unsafe-swiftshader"])
        page = browser.new_page(viewport={"width": 1600, "height": 900})
        page.set_default_timeout(60000)
        errors: list[str] = []
        page.on("pageerror", lambda error: errors.append(str(error)))
        page.goto(session.url + "#overview", wait_until="domcontentloaded")
        page.wait_for_selector("body.state-ready")
        _panel_width(page, 400)
        page.click(".side-panel-tabs .side-tab[data-side-tab='files']")
        page.focus("#side-collapse")
        page.keyboard.press("Enter")
        page.wait_for_selector("body.panel-collapsed")
        closed = page.evaluate(focused)
        page.keyboard.press("Enter")
        page.wait_for_selector("body:not(.panel-collapsed)")
        page.wait_for_timeout(200)
        opened = page.evaluate(focused)
        # A tab focused as the panel is closed some other way.
        page.focus(".side-panel-tabs .side-tab[data-side-tab='files']")
        page.evaluate("() => window.FastMDXFrame.setCollapsed(true)")
        page.wait_for_selector("body.panel-collapsed")
        other = page.evaluate(focused)
        browser.close()
    assert errors == []
    assert closed == "side-expand", closed
    assert opened == "files", opened
    assert other == "side-expand", other


def _point_at_its_button(page) -> None:
    """The pointer moved onto the folded panel's button from away, in steps, as
    a hand moves it. A page's first move from nowhere is reported with no
    movement by Chromium 161, as a pointer at rest is, and the panel is rightly
    not shown for that (frame.js, peekWhilePointedAt)."""
    spot = page.locator("#side-expand").bounding_box()
    page.mouse.move(400, 450)
    page.mouse.move(spot["x"] + spot["width"] / 2, spot["y"] + spot["height"] / 2, steps=5)


def test_the_focus_stays_with_the_panel_as_the_window_folds_it(session):
    """Folded to fit a narrower window with the focus in it, the panel left
    the focus to the page (each fit tried the panel shown again, hiding its
    button); a peeked panel kept open by the pointer lost it on any fit."""
    from playwright.sync_api import sync_playwright

    focused = "() => document.activeElement && (document.activeElement.dataset.sideTab || " \
              "document.activeElement.id || document.activeElement.tagName)"
    with sync_playwright() as pw:
        browser = pw.chromium.launch(args=["--enable-unsafe-swiftshader"])
        page = browser.new_page(viewport={"width": 1600, "height": 900})
        page.set_default_timeout(60000)
        errors: list[str] = []
        page.on("pageerror", lambda error: errors.append(str(error)))
        page.goto(session.url + "#overview", wait_until="domcontentloaded")
        page.wait_for_selector("body.state-ready")
        page.evaluate("() => window.FastMDXFrame.setCollapsed(false, false)")
        page.wait_for_selector("body:not(.panel-collapsed)")
        page.focus(".side-panel-tabs .side-tab[data-side-tab='log']")
        page.set_viewport_size({"width": 1000, "height": 900})
        page.wait_for_selector("body.panel-collapsed")
        page.wait_for_timeout(300)
        folded = page.evaluate(focused)
        page.set_viewport_size({"width": 1001, "height": 900})
        page.wait_for_timeout(300)
        refitted = page.evaluate(focused)
        page.set_viewport_size({"width": 1600, "height": 900})
        page.wait_for_selector("body:not(.panel-collapsed)")
        page.wait_for_timeout(300)
        widened = page.evaluate(focused)
        # A peek: the pointer on the button shows the panel; a fit while a
        # tab in it has the focus leaves the focus there.
        page.evaluate("() => window.FastMDXFrame.setCollapsed(true)")
        page.wait_for_selector("body.panel-collapsed")
        _point_at_its_button(page)
        page.wait_for_selector("body.panel-peek")
        page.focus(".side-panel-tabs .side-tab[data-side-tab='log']")
        page.evaluate("() => window.FastMDXFrame.fitThePage()")
        peeked = page.evaluate(focused), page.evaluate("() => document.body.classList.contains('panel-peek')")
        browser.close()
    assert errors == []
    assert folded == "side-expand", folded
    assert refitted == "side-expand", refitted
    assert widened == "log", widened
    assert peeked == ("log", True), peeked


def test_the_panel_s_buttons_say_what_they_show_and_whether_it_is_shown(session):
    """The buttons that close and open the panel named nothing they
    controlled and said nothing of whether it was shown: now each names the
    panel, and says it shown or not, a peek counted as shown, the open
    button then named for keeping it open."""
    from playwright.sync_api import sync_playwright

    said = """() => ['side-collapse', 'side-expand'].map((id) => {
        const b = document.getElementById(id);
        return [b.getAttribute('aria-controls'), b.getAttribute('aria-expanded')];
    })"""
    named = "() => document.getElementById('side-expand').getAttribute('aria-label')"
    with sync_playwright() as pw:
        browser = pw.chromium.launch(args=["--enable-unsafe-swiftshader"])
        page = browser.new_page(viewport={"width": 1600, "height": 900})
        page.set_default_timeout(60000)
        errors: list[str] = []
        page.on("pageerror", lambda error: errors.append(str(error)))
        page.goto(session.url + "#overview", wait_until="domcontentloaded")
        page.wait_for_selector("body.state-ready")
        _panel_width(page, 400)
        shown = page.evaluate(said)
        page.click("#side-collapse")
        page.wait_for_selector("body.panel-collapsed")
        closed = page.evaluate(said)
        _point_at_its_button(page)
        page.wait_for_selector("body.panel-peek")
        peeked = page.evaluate(said), page.evaluate(named)
        page.click("#side-expand")
        page.wait_for_selector("body:not(.panel-collapsed)")
        reopened = page.evaluate(said)
        page.click("#side-collapse")
        page.wait_for_selector("body.panel-collapsed")
        unpeeked = page.evaluate(named)
        browser.close()
    assert errors == []
    assert shown == [["side-panel", "true"], ["side-panel", "true"]], shown
    assert closed == [["side-panel", "false"], ["side-panel", "false"]], closed
    assert peeked == ([["side-panel", "true"], ["side-panel", "true"]],
                      "Keep the side panel open"), peeked
    assert reopened == shown, reopened
    assert unpeeked == "Show side panel", unpeeked


def test_the_more_menu_is_one_stop_for_tab(session):
    """Each of More's items was a stop for Tab, and Shift+Tab from the first
    went on to the close button with the menu still open: now the arrows
    move among the items, and Tab or Shift+Tab leaves the menu, closed,
    Shift+Tab back to More."""
    from playwright.sync_api import sync_playwright

    focused = "() => document.activeElement && (document.activeElement.dataset.sideTab || " \
              "document.activeElement.id || document.activeElement.tagName)"
    with sync_playwright() as pw:
        browser = pw.chromium.launch(args=["--enable-unsafe-swiftshader"])
        page = browser.new_page(viewport={"width": 1600, "height": 900})
        page.set_default_timeout(60000)
        errors: list[str] = []
        page.on("pageerror", lambda error: errors.append(str(error)))
        page.goto(session.url + "#overview", wait_until="domcontentloaded")
        page.wait_for_selector("body.state-ready")
        _panel_width(page, 280)
        page.focus("#side-tab-more")
        page.keyboard.press("Enter")
        stops = page.evaluate("""() => [...document.querySelectorAll(
            '#side-tab-more-menu .side-tab-more-item')].map((i) => i.tabIndex)""")
        page.keyboard.press("Shift+Tab")
        back = page.evaluate(focused), page.is_hidden("#side-tab-more-menu")
        page.keyboard.press("Enter")
        page.keyboard.press("End")
        page.keyboard.press("Tab")
        on = page.evaluate(focused), page.is_hidden("#side-tab-more-menu")
        browser.close()
    assert errors == []
    assert stops and all(stop == -1 for stop in stops), stops
    assert back == ("side-tab-more", True), back
    assert on[0] not in ("side-tab-more", "side-collapse") and on[1], on
