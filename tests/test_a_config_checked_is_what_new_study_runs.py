"""A config file checked in New study is what its Run starts, and said so.

With "A config I have" checked and accepted, the chip and the line under
Run still said "No config checked yet."; Run in the summary was enabled and
sent the empty form to `/api/run`, which started a study of `{}` that
failed at once for want of a system; the form's download, command and
script were of that empty form too. The check said "1 system(s)".
"""

from __future__ import annotations

import json

import pytest

from tests.test_the_builder_runs_what_it_shows import (  # noqa: F401 - fixtures
    _builder,
    _own_folders,
    browser,
    home_gui,
)

pytest.importorskip("playwright.sync_api")


def test_the_summary_s_run_runs_the_file_checked(browser, home_gui) -> None:  # noqa: F811
    _, studies, url = home_gui
    path = studies / "asis.yml"
    path.write_text("systems:\n  - system: 1L2Y\nsimulation:\n  production_steps: 5000\n",
                    encoding="utf-8")
    page = _builder(browser, url, system=None)
    sent: dict[str, list] = {"run": [], "run-config": []}

    def held(which):
        def answer(route):
            sent[which].append(json.loads(route.request.post_data or "{}"))
            route.fulfill(status=200, content_type="application/json",
                          body=json.dumps({"ok": False, "error": "held by the test"}))
        return answer

    page.route("**/api/run", held("run"))
    page.route("**/api/run-config", held("run-config"))
    page.evaluate("path => { window.FastMDXRun.setStart('config'); "
                  "const box = document.getElementById('run-config-path'); "
                  "box.value = path; box.dispatchEvent(new Event('change')); }", str(path))
    page.wait_for_function("() => !document.getElementById('run-as-is').disabled")

    verdict = page.text_content("#run-config-verdict")
    assert "1 system, 1 setting named." in verdict, verdict
    said = page.evaluate("""() => ({
        status: document.getElementById('run-status').textContent.trim(),
        state: document.getElementById('run-status').dataset.state,
        note: document.getElementById('run-note').textContent.trim(),
        run: document.getElementById('run-start-button').disabled,
        others: ['run-download', 'run-copy-command', 'run-download-script', 'run-elsewhere']
            .map((id) => document.getElementById(id))
            .filter(Boolean).map((button) => button.disabled),
    })""")
    assert said["status"] == "Checks pass" and said["state"] == "ok", said
    assert "No config checked yet" not in said["note"], said
    assert said["run"] is False
    assert said["others"] and all(said["others"]), said

    page.click("#run-start-button")
    page.wait_for_function("() => document.getElementById('run-note').textContent"
                           ".includes('held by the test')")
    assert sent == {"run": [], "run-config": [{"path": str(path)}]}, sent
    assert not page.errors
    page.context.close()


def test_a_refused_start_and_a_path_not_checked_are_said(browser, home_gui) -> None:  # noqa: F811
    """A start the server refused left the chip "Checks pass"; a path typed
    over the one checked was run before its own check came back."""
    _, studies, url = home_gui
    path = studies / "asis.yml"
    path.write_text("systems:\n  - system: 1L2Y\n", encoding="utf-8")
    page = _builder(browser, url, system=None)
    sent: list = []

    def refused(route):
        sent.append(json.loads(route.request.post_data or "{}"))
        route.fulfill(status=200, content_type="application/json",
                      body=json.dumps({"ok": False, "error": "No such file: gone.yml."}))

    page.route("**/api/run-config", refused)
    page.evaluate("path => { window.FastMDXRun.setStart('config'); "
                  "const box = document.getElementById('run-config-path'); "
                  "box.value = path; box.dispatchEvent(new Event('change')); }", str(path))
    page.wait_for_function("() => !document.getElementById('run-start-button').disabled")
    # Clicked twice before an answer: asked once.
    page.evaluate("() => { const run = document.getElementById('run-start-button');"
                  " run.click(); run.click(); }")
    page.wait_for_function("() => document.getElementById('run-status').dataset.state === 'refused'")
    # Said until the file is checked again, not wiped by the summary.
    page.evaluate("() => window.FastMDXRun.setStart('config')")
    assert "No such file" in page.text_content("#run-status")
    assert "No such file" in page.text_content("#run-phone-status")
    # Another path typed: nothing is offered until it is checked.
    page.fill("#run-config-path", str(studies / "other.yml"))
    said = page.evaluate("""() => [document.getElementById('run-start-button').disabled,
        document.getElementById('run-as-is').disabled,
        document.getElementById('run-config-verdict').textContent]""")
    assert said == [True, True, ""], said
    assert sent == [{"path": str(path)}]
    assert not page.errors
    page.context.close()


STATE = """() => ({run: document.getElementById('run-start-button').disabled,
    asis: document.getElementById('run-as-is').disabled,
    status: document.getElementById('run-status').textContent,
    state: document.getElementById('run-status').dataset.state,
    phone: document.getElementById('run-phone-status').textContent})"""


def _checked(page, path) -> None:
    page.evaluate("path => { window.FastMDXRun.setStart('config'); "
                  "const box = document.getElementById('run-config-path'); "
                  "box.value = path; box.dispatchEvent(new Event('change')); }", str(path))
    page.wait_for_function("() => !document.getElementById('run-as-is').disabled")


def test_a_start_not_answered_is_said_and_run_offered_again(browser, home_gui) -> None:  # noqa: F811
    _, studies, url = home_gui
    path = studies / "a.yml"
    path.write_text("systems:\n  - system: 1L2Y\n", encoding="utf-8")
    page = _builder(browser, url, system=None)
    _checked(page, path)
    page.route("**/api/run-config", lambda route: route.abort())
    page.click("#run-start-button")
    page.wait_for_function("() => document.getElementById('run-status').dataset.state === 'refused'")
    said = page.evaluate(STATE)
    assert said["run"] is False and "reach the server" in said["status"], said
    page.context.close()


def test_a_refusal_is_said_whole(browser, home_gui) -> None:  # noqa: F811
    _, studies, url = home_gui
    path = studies / "a.yml"
    path.write_text("systems:\n  - system: 1L2Y\n", encoding="utf-8")
    page = _builder(browser, url, system=None)
    _checked(page, path)
    page.route("**/api/run-config", lambda route: route.fulfill(
        status=200, content_type="application/json",
        body=json.dumps({"ok": False, "error": "No such file: /lab/gone.yml"})))
    page.click("#run-start-button")
    page.wait_for_function("() => document.getElementById('run-status').dataset.state === 'refused'")
    said = page.evaluate(STATE)
    assert "/lab/gone.yml" in said["status"] and "/lab/gone.yml" in said["phone"], said
    page.context.close()


def test_a_check_answered_late_is_not_of_the_path_typed_since(browser, home_gui) -> None:  # noqa: F811
    _, studies, url = home_gui
    path = studies / "a.yml"
    path.write_text("systems:\n  - system: 1L2Y\n", encoding="utf-8")
    page = _builder(browser, url, system=None)
    held = []
    page.route("**/api/check-config", lambda route: held.append(route))
    page.evaluate("path => { window.FastMDXRun.setStart('config'); "
                  "const box = document.getElementById('run-config-path'); "
                  "box.value = path; box.dispatchEvent(new Event('change')); }", str(path))
    for _ in range(50):
        if held:
            break
        page.wait_for_timeout(100)
    page.fill("#run-config-path", str(studies / "other.yml"))
    for route in held:
        route.continue_()
    page.unroute("**/api/check-config")
    page.wait_for_timeout(1500)
    said = page.evaluate(STATE)
    assert said["run"] is True and said["asis"] is True, said
    page.context.close()


def test_the_form_s_refusal_is_not_said_of_the_file(browser, home_gui) -> None:  # noqa: F811
    from tests.test_the_builder_runs_what_it_shows import _system

    _, studies, url = home_gui
    path = studies / "a.yml"
    path.write_text("systems:\n  - system: 1L2Y\n", encoding="utf-8")
    page = _builder(browser, url, system=None)
    _checked(page, path)
    page.route("**/api/config", lambda route: route.fulfill(
        status=200, content_type="application/json",
        body=json.dumps({"ok": False, "error": "Form refused here."})))
    page.evaluate("() => window.FastMDXRun.setStart('structure')")
    _system(page, "1L2Y")
    page.wait_for_function("() => document.getElementById('run-status').dataset.state === 'refused'")
    page.evaluate("() => window.FastMDXRun.setStart('config')")
    page.wait_for_function("() => document.getElementById('run-status').dataset.state === 'ok'")
    said = page.evaluate(STATE)
    assert said["status"] == "Checks pass" and said["run"] is False, said
    page.context.close()


def test_a_start_accepted_after_a_refusal_is_not_said_refused(browser, home_gui) -> None:  # noqa: F811
    _, studies, url = home_gui
    path = studies / "a.yml"
    path.write_text("systems:\n  - system: 1L2Y\n", encoding="utf-8")
    page = _builder(browser, url, system=None)
    _checked(page, path)
    answers = [{"ok": False, "error": "A study is already running."},
               {"ok": True, "config_path": str(path), "study_key": ""}]
    sent: list = []

    def answer(route):
        sent.append(1)
        route.fulfill(status=200, content_type="application/json",
                      body=json.dumps(answers[len(sent) - 1]))

    page.route("**/api/run-config", answer)
    page.route("**/api/explore/**", lambda route: route.abort())
    page.click("#run-start-button")
    page.wait_for_function("() => document.getElementById('run-status').dataset.state === 'refused'")
    page.click("#run-start-button")
    page.wait_for_function("() => document.getElementById('run-note').textContent.includes('Running')")
    said = page.evaluate(STATE)
    assert said["state"] != "refused" and said["run"] is True, said
    assert len(sent) == 2
    page.context.close()


def test_a_refusal_is_said_again_after_another_start_kind(browser, home_gui) -> None:  # noqa: F811
    _, studies, url = home_gui
    path = studies / "a.yml"
    path.write_text("systems:\n  - system: 1L2Y\n", encoding="utf-8")
    page = _builder(browser, url, system=None)
    _checked(page, path)
    page.route("**/api/run-config", lambda route: route.fulfill(
        status=200, content_type="application/json",
        body=json.dumps({"ok": False, "error": "A study is already running."})))
    page.click("#run-start-button")
    page.wait_for_function("() => document.getElementById('run-status').dataset.state === 'refused'")
    page.evaluate("() => { window.FastMDXRun.setStart('structure');"
                  " window.FastMDXRun.setStart('config'); }")
    said = page.evaluate(STATE)
    assert said["state"] == "refused" and "already running" in said["status"], said
    page.context.close()


def test_a_form_answer_landing_after_the_switch_is_dropped(browser, home_gui) -> None:  # noqa: F811
    from tests.test_the_builder_runs_what_it_shows import _system

    _, studies, url = home_gui
    path = studies / "a.yml"
    path.write_text("systems:\n  - system: 1L2Y\n", encoding="utf-8")
    page = _builder(browser, url, system=None)
    _checked(page, path)
    held: list = []
    page.route("**/api/config", lambda route: held.append(route))
    page.evaluate("() => window.FastMDXRun.setStart('structure')")
    _system(page, "1L2Y")
    for _ in range(100):
        if held:
            break
        page.wait_for_timeout(100)
    page.evaluate("() => window.FastMDXRun.setStart('config')")
    for route in held:
        route.fulfill(status=200, content_type="application/json",
                      body=json.dumps({"ok": False, "error": "Form refused here."}))
    page.wait_for_timeout(800)
    said = page.evaluate(STATE)
    assert said["status"] == "Checks pass" and said["run"] is False, said
    page.context.close()


def test_the_file_s_advice_is_counted_on_the_chip(browser, home_gui) -> None:  # noqa: F811
    _, studies, url = home_gui
    path = studies / "a.yml"
    path.write_text("systems:\n  - system: 1L2Y\n", encoding="utf-8")
    page = _builder(browser, url, system=None)

    def advised(route):
        answer = route.fetch().json()
        answer["worth_knowing"] = ["Advice one."]
        route.fulfill(json=answer)

    page.route("**/api/check-config", advised)
    _checked(page, path)
    page.wait_for_timeout(1500)
    assert page.evaluate(STATE)["status"] == "Checks pass; one thing worth knowing"
    page.context.close()


def test_run_as_it_is_then_run_asks_once(browser, home_gui) -> None:  # noqa: F811
    _, studies, url = home_gui
    path = studies / "a.yml"
    path.write_text("systems:\n  - system: 1L2Y\n", encoding="utf-8")
    page = _builder(browser, url, system=None)
    _checked(page, path)
    sent: list = []

    def slow(route):
        sent.append(1)
        page.wait_for_timeout(300)
        route.fulfill(status=200, content_type="application/json",
                      body=json.dumps({"ok": False, "error": "held"}))

    page.route("**/api/run-config", slow)
    page.evaluate("() => { document.getElementById('run-as-is').click();"
                  " document.getElementById('run-start-button').click(); }")
    page.wait_for_function("() => document.getElementById('run-status').dataset.state === 'refused'")
    assert len(sent) == 1
    page.context.close()


def test_a_path_typed_while_a_start_is_asked_is_not_offered_after_its_refusal(
        browser, home_gui) -> None:  # noqa: F811
    _, studies, url = home_gui
    path = studies / "a.yml"
    path.write_text("systems:\n  - system: 1L2Y\n", encoding="utf-8")
    page = _builder(browser, url, system=None)
    _checked(page, path)
    held: list = []
    page.route("**/api/run-config", lambda route: held.append(route))
    page.click("#run-start-button")
    for _ in range(50):
        if held:
            break
        page.wait_for_timeout(100)
    page.fill("#run-config-path", str(studies / "other.yml"))
    held[0].fulfill(status=200, content_type="application/json",
                    body=json.dumps({"ok": False, "error": "A study is already running."}))
    page.wait_for_function("() => document.getElementById('run-status').dataset.state !== ''"
                           " && !document.getElementById('run-note').textContent.includes('Starting')")
    said = page.evaluate(STATE)
    assert said["asis"] is True and said["run"] is True, said
    page.context.close()


def test_the_form_s_start_refusal_is_not_left_under_the_file(browser, home_gui) -> None:  # noqa: F811
    from tests.test_the_builder_runs_what_it_shows import _system

    _, studies, url = home_gui
    path = studies / "a.yml"
    path.write_text("systems:\n  - system: 1L2Y\n", encoding="utf-8")
    page = _builder(browser, url, system=None)
    _checked(page, path)
    page.route("**/api/run", lambda route: route.fulfill(
        status=200, content_type="application/json",
        body=json.dumps({"ok": False, "error": "Form start refused."})))
    page.evaluate("() => window.FastMDXRun.setStart('structure')")
    _system(page, "1L2Y")
    page.wait_for_function("() => !document.getElementById('run-start-button').disabled")
    page.click("#run-start-button")
    page.wait_for_function("() => document.getElementById('run-note').textContent"
                           ".includes('Form start refused')")
    page.evaluate("() => window.FastMDXRun.setStart('config')")
    page.wait_for_timeout(500)
    note = page.text_content("#run-note")
    assert "Form start refused" not in note and page.evaluate(STATE)["status"] == "Checks pass", note
    page.context.close()


def test_a_check_while_the_start_is_asked_offers_no_second_start(browser, home_gui) -> None:  # noqa: F811
    _, studies, url = home_gui
    path = studies / "a.yml"
    path.write_text("systems:\n  - system: 1L2Y\n", encoding="utf-8")
    page = _builder(browser, url, system=None)
    _checked(page, path)
    held: list = []
    page.route("**/api/run-config", lambda route: held.append(route))
    page.click("#run-start-button")
    for _ in range(50):
        if held:
            break
        page.wait_for_timeout(100)
    page.click("#run-check-config")
    page.wait_for_timeout(1500)
    said = page.evaluate(STATE)
    assert said["run"] is True and said["asis"] is True, said
    assert "Starting" in page.text_content("#run-note")
    held[0].fulfill(status=200, content_type="application/json",
                    body=json.dumps({"ok": False, "error": "held"}))
    page.wait_for_function("() => !document.getElementById('run-start-button').disabled")
    assert len(held) == 1
    page.context.close()


def test_a_refusal_answered_after_a_switch_is_said_on_the_file_only(browser, home_gui) -> None:  # noqa: F811
    _, studies, url = home_gui
    path = studies / "a.yml"
    path.write_text("systems:\n  - system: 1L2Y\n", encoding="utf-8")
    page = _builder(browser, url, system=None)
    _checked(page, path)
    held: list = []
    page.route("**/api/run-config", lambda route: held.append(route))
    page.click("#run-start-button")
    for _ in range(50):
        if held:
            break
        page.wait_for_timeout(100)
    page.evaluate("() => window.FastMDXRun.setStart('trajectory')")
    held[0].fulfill(status=200, content_type="application/json",
                    body=json.dumps({"ok": False, "error": "Config refused."}))
    page.wait_for_timeout(800)
    said = page.evaluate(STATE)
    assert "Config refused" not in said["status"], said
    page.evaluate("() => window.FastMDXRun.setStart('config')")
    assert "Config refused" in page.evaluate(STATE)["status"]
    page.context.close()


def test_a_run_s_failure_written_under_run_stays(browser, home_gui) -> None:  # noqa: F811
    _, studies, url = home_gui
    path = studies / "a.yml"
    path.write_text("systems:\n  - system: 1L2Y\n", encoding="utf-8")
    page = _builder(browser, url, system=None)
    _checked(page, path)
    page.evaluate("() => { const note = document.getElementById('run-note');"
                  " note.textContent = 'Run failed: X'; note.dataset.ok = 'false'; }")
    page.evaluate("() => window.FastMDXRun.schema(true)")
    page.wait_for_timeout(1000)
    assert page.text_content("#run-note") == "Run failed: X"
    page.context.close()


def test_the_file_s_refusal_is_not_left_under_the_form(browser, home_gui) -> None:  # noqa: F811
    """A config start refused, then the form chosen and its check passing:
    "Config refused here." stayed under the form's Run beside its "Checks
    pass"."""
    from tests.test_the_builder_runs_what_it_shows import _system

    _, studies, url = home_gui
    path = studies / "a.yml"
    path.write_text("systems:\n  - system: 1L2Y\n", encoding="utf-8")
    page = _builder(browser, url)
    _checked(page, path)
    page.route("**/api/run-config", lambda route: route.fulfill(
        status=200, content_type="application/json",
        body=json.dumps({"ok": False, "error": "Config refused here."})))
    page.click("#run-start-button")
    page.wait_for_function("() => document.getElementById('run-status').dataset.state === 'refused'")
    page.evaluate("() => window.FastMDXRun.setStart('structure')")
    _system(page, "1L2Y")
    page.wait_for_function("() => /Checks pass/.test(document.getElementById('run-status').textContent)")
    assert "Config refused" not in page.text_content("#run-note")
    page.context.close()


def test_a_file_started_is_not_offered_again_until_checked(browser, home_gui) -> None:  # noqa: F811
    _, studies, url = home_gui
    path = studies / "a.yml"
    path.write_text("systems:\n  - system: 1L2Y\n", encoding="utf-8")
    page = _builder(browser, url, system=None)
    _checked(page, path)
    page.route("**/api/run-config", lambda route: route.fulfill(
        status=200, content_type="application/json",
        body=json.dumps({"ok": True, "config_path": str(path), "study_key": ""})))
    page.evaluate("() => { window.FastMDXDashboard.navigate = () => {}; }")
    page.click("#run-start-button")
    page.wait_for_function("() => document.getElementById('run-note').textContent.includes('Running')")
    page.evaluate("() => { window.FastMDXRun.setStart('structure');"
                  " window.FastMDXRun.setStart('config'); }")
    said = page.evaluate(STATE)
    assert said["run"] is True, said
    page.context.close()


def test_the_file_s_refusal_is_cleared_from_the_form_each_time(browser, home_gui) -> None:  # noqa: F811
    from tests.test_the_builder_runs_what_it_shows import _system

    _, studies, url = home_gui
    path = studies / "a.yml"
    path.write_text("systems:\n  - system: 1L2Y\n", encoding="utf-8")
    page = _builder(browser, url)
    _checked(page, path)
    page.route("**/api/run-config", lambda route: route.fulfill(
        status=200, content_type="application/json",
        body=json.dumps({"ok": False, "error": "Config refused here."})))
    page.click("#run-start-button")
    page.wait_for_function("() => document.getElementById('run-status').dataset.state === 'refused'")
    for _ in range(2):
        page.evaluate("() => window.FastMDXRun.setStart('structure')")
        _system(page, "1L2Y")
        page.wait_for_function(
            "() => /Checks pass/.test(document.getElementById('run-status').textContent)")
        page.wait_for_timeout(300)
        assert "Config refused" not in page.text_content("#run-note")
        page.evaluate("() => window.FastMDXRun.setStart('config')")
        assert "Config refused" in page.evaluate(STATE)["status"]
    page.context.close()


def test_a_refusal_of_a_file_checked_over_is_not_said_of_the_new_one(browser, home_gui) -> None:  # noqa: F811
    _, studies, url = home_gui
    first, second = studies / "a.yml", studies / "b.yml"
    for path in (first, second):
        path.write_text("systems:\n  - system: 1L2Y\n", encoding="utf-8")
    page = _builder(browser, url, system=None)
    _checked(page, first)
    held: list = []
    page.route("**/api/run-config", lambda route: held.append(route))
    page.click("#run-start-button")
    for _ in range(50):
        if held:
            break
        page.wait_for_timeout(100)
    page.fill("#run-config-path", str(second))
    page.click("#run-check-config")
    page.wait_for_function("() => !document.getElementById('run-as-is').disabled"
                           " || document.getElementById('run-config-verdict').textContent")
    held[0].fulfill(status=200, content_type="application/json",
                    body=json.dumps({"ok": False, "error": "a.yml refused."}))
    page.wait_for_timeout(800)
    assert "a.yml refused" not in page.evaluate(STATE)["status"]
    page.context.close()
