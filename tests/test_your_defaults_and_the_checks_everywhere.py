"""What New study says, checks and writes is the study that runs: with your
defaults in the preview and the scheduling, one pressure where yours is in
atmospheres, a stopping rule judged before Run, and a results folder where the
form says (the reviews of batch-1227, 12-23)."""

from __future__ import annotations

import os

import pytest
import yaml

from fastmdxplora.config.defaults_file import DEFAULTS_FILE, read_defaults
from fastmdxplora.gui.config_builder import config_yaml

#: The home folder the browser is installed under, which ``lab`` changes.
HOME = os.environ.get("HOME", "")
ATOM = "ATOM  {:5d}  {:<3s} GLY A{:4d}    {:8.3f}{:8.3f}{:8.3f}  1.00  0.00           {}\n"


@pytest.fixture
def lab(tmp_path, monkeypatch):
    (tmp_path / "p.pdb").write_text("".join(
        ATOM.format(4 * i + k + 1, name, i + 1, 3.6 * i + 0.4 * k, 0.0, 0.0, name[0])
        for i in range(3) for k, name in enumerate(("N", "CA", "C", "O"))) + "END\n",
        encoding="utf-8")
    monkeypatch.setenv("FASTMDXPLORA_CONFIG_DIR", str(tmp_path / "settings"))
    monkeypatch.setenv("HOME", str(tmp_path))
    return tmp_path


def _yours(folder, data):
    folder.mkdir(parents=True, exist_ok=True)
    (folder / DEFAULTS_FILE).write_text(yaml.safe_dump(data), encoding="utf-8")
    return read_defaults(folder / DEFAULTS_FILE)


def test_the_preview_is_of_the_study_your_defaults_make(lab) -> None:
    from fastmdxplora.gui.preview import system_preview

    yours = _yours(lab, {"setup": {"solvent_padding_nm": 1.2},
                         "simulation": {
        "duration_ns": 100, "trajectory_interval_steps": 500, "platform": "CPU"}})
    form = {"system": str(lab / "p.pdb"), "simulation": {"platform": "CPU"}}
    alone, said = system_preview(form), system_preview(form, defaults=yours)
    assert (alone["estimate"]["padding_nm"], said["estimate"]["padding_nm"]) == (2.0, 1.2)

    def disk(answer):
        return next(line["said"] for line in answer["cost"] if line["kind"] == "disk")

    assert "2,000 frames" in disk(alone) and "100,000 frames" in disk(said)


@pytest.mark.parametrize("given", [{}, {"simulation": {"temperature_K": 310}}])
def test_every_setting_written_over_your_atmospheres_says_one_pressure(lab, given) -> None:
    yours = _yours(lab, {"simulation": {"pressure_atm": 5}})
    built = config_yaml({"system": "1L2Y", **given}, full=True, defaults=yours)
    assert built["ok"], built["error"]
    simulation = yaml.safe_load(built["yaml"])["simulation"]
    assert simulation["pressure_atm"] == 5 and simulation.get("pressure_bar") is None


@pytest.mark.parametrize("full", [False, True])
def test_your_scheduling_alone_is_written(lab, full) -> None:
    """`workers: 4` over a default `mode: sequential` was sequential here and
    parallel where the file was taken."""
    yours = _yours(lab, {"execution": {"mode": "sequential"}})
    built = config_yaml({"system": "1L2Y", "__execution__": {"workers": 4}},
                        full=full, defaults=yours)
    assert yaml.safe_load(built["yaml"])["execution"] == {"mode": "sequential", "workers": 4}
    continued = config_yaml({"system": "1L2Y", "simulation": {"resume_from": "old"}},
                            defaults=yours)
    assert "execution" not in yaml.safe_load(continued["yaml"] or "{}")


RULE = {"measures": [{"analysis": "rg", "standard_error": 0.01}],
        "independent_starts": "not_required"}


@pytest.mark.parametrize("rule, given, said", [
    ({"max_duration_ns": 5}, {"duration_ns": 10}, "below the 10 ns the first piece runs"),
    ({}, {"duration_ns": 1}, "needs `max_duration_ns`"),
    ({"max_duration_ns": 5, "independent_starts": "required"}, {"duration_ns": 1},
     "this study has none"),
])
def test_a_rule_run_refuses_is_refused_by_the_check(rule, given, said) -> None:
    built = config_yaml({"system": "1L2Y", "simulation": {**given, "stop_when": {**RULE, **rule}}})
    assert not built["ok"] and said in built["error"]
    sound = config_yaml({"system": "1L2Y", "simulation": {
        "duration_ns": 1, "stop_when": {**RULE, "max_duration_ns": 5}}})
    assert sound["ok"], sound["error"]


def test_a_rule_is_judged_with_your_length(lab) -> None:
    """Its ceiling is over your 1 ns, and under FastMDXplora's 2 ns."""
    from fastmdxplora.gui.config_builder import check_config, render_config

    yours = _yours(lab, {"simulation": {"duration_ns": 1}})

    def study():
        return {"systems": [{"system": "1L2Y"}],
                "simulation": {"stop_when": {**RULE, "max_duration_ns": 1.5}}}

    assert not render_config(study())["ok"] and not check_config(study(), to_run=True)["ok"]
    assert render_config(study(), defaults=yours)["ok"]
    assert check_config(study(), to_run=True, defaults=yours)["ok"]


def test_the_form_s_own_value_over_yours_is_named_as_a_change(lab) -> None:
    yours = _yours(lab, {"simulation": {"pressure_atm": 5}})
    form = {"system": "1L2Y", "simulation": {"pressure_bar": 1.0}}
    assert config_yaml(form, defaults=yours)["own_over_yours"] == ["simulation.pressure_bar"]
    assert config_yaml(form)["own_over_yours"] == []


def test_a_name_leading_out_of_the_workspace_is_refused_with_why(lab) -> None:
    from fastmdxplora.gui.exploration import DashboardRuntime

    runtime = DashboardRuntime(workspace_root=lab / "ws", exploration_root=lab / "work",
                               active_root=None)
    said = runtime.folder_refused({"output": "../x"})
    assert "is " + str((lab / "work").resolve()) + " itself" in runtime.folder_refused(
        {"output": "a/.."})
    assert "../x leads out of" in said and str(lab / "work") in said
    assert runtime._output_folder("a/../b") == (lab / "work" / "b").resolve()


def test_a_start_waits_a_moment_for_a_page_that_asks(lab, monkeypatch) -> None:
    import fcntl
    import types

    from fastmdxplora import runs_here
    from fastmdxplora.runs_here import STARTING_FILE, StartRefused, starting_in

    held = os.open(lab / STARTING_FILE, os.O_RDWR | os.O_CREAT)
    fcntl.flock(held, fcntl.LOCK_EX)
    with pytest.raises(StartRefused):
        with starting_in(lab):
            pass
    # Let go while the start waits: at its first wait, not by the clock, which
    # a busy machine outran.
    waits = []

    def let_go(seconds):
        waits.append(seconds)
        if len(waits) == 1:
            os.close(held)

    monkeypatch.setattr(runs_here, "time", types.SimpleNamespace(monotonic=lambda: 0.0, sleep=let_go))
    with starting_in(lab):
        pass
    assert len(waits) == 1


def test_the_banner_says_the_settings_of_the_call(lab, monkeypatch) -> None:
    """`explore(options=...)` announced pH 7.4 and 300 K of a run at others."""
    from fastmdxplora.orchestrator import FastMDXplora, PhaseResult

    said = []
    study = FastMDXplora(system=str(lab / "p.pdb"), output_dir=lab / "out",
                         options={"simulation": {"temperature_K": 280, "timestep_fs": 1.0}})
    monkeypatch.setattr(type(study._presenter), "banner",
                        lambda self, **fields: said.append(fields))
    monkeypatch.setattr(FastMDXplora, "_run_phase", lambda self, phase, _given: PhaseResult(
        name=phase, status="ok", output_dir=self.output_dir / phase))
    study.explore(include_phase=["setup", "simulation"], options={
        "setup": {"ph": 3.5, "force_field": ["a.xml", "b.xml"]},
        "simulation": {"temperature_K": 290, "production_steps": 4}})
    [fields] = said
    assert (fields["temperature_K"], fields["production_steps"], fields["timestep_fs"]) == (
        "290", "4", "1.0")
    assert (fields["setup_ph"], fields["setup_force_field"]) == ("3.5", "a.xml, b.xml")
    # At the same settings, not again; at others, those.
    study.explore(include_phase=["setup", "simulation"], force=True, options={
        "setup": {"ph": 3.5, "force_field": ["a.xml", "b.xml"]},
        "simulation": {"temperature_K": 290, "production_steps": 4}})
    assert len(said) == 1
    # Each phase alone, with what it is given: the one before is not in it.
    study.setup(ph=5.0)
    study.simulate(temperature_K=305)
    assert [one["phases"] for one in said] == ["setup,simulation", "setup", "simulation"]
    assert said[1]["setup_ph"] == "5.0" and "temperature_K" not in said[1]
    assert said[2]["temperature_K"] == "305" and "setup_ph" not in said[2]


def test_a_phase_alone_says_its_own_section_only() -> None:
    import io

    from fastmdxplora.utils.presenter import SessionPresenter

    shown = io.StringIO()
    SessionPresenter(stream=shown).banner(System="p.pdb", Output="out", Version="1",
                                          temperature_K="290", of_the_run="yes",
                                          phases="simulation")
    assert "290" in shown.getvalue() and "pH" not in shown.getvalue()


@pytest.fixture
def form(lab, monkeypatch):
    """New study on a structure, in a browser, its workspace ``lab``."""
    sync_api = pytest.importorskip("playwright.sync_api")
    from fastmdxplora.gui import preview
    from fastmdxplora.gui.server import start_dashboard_session

    monkeypatch.setattr(preview, "_platform", lambda requested, precision: ("CPU", precision))
    monkeypatch.chdir(lab)
    session = start_dashboard_session(output=str(lab), host="127.0.0.1", port=0, home_mode=True)
    playing = sync_api.sync_playwright()
    with monkeypatch.context() as at_home:
        at_home.setenv("HOME", HOME)
        pw = playing.__enter__()
    try:
        browser = pw.chromium.launch()
        page = browser.new_page(viewport={"width": 1440, "height": 900})
        page.set_default_timeout(30000)

        def opened():
            page.goto(session.url.rstrip("/") + "/#run", wait_until="domcontentloaded")
            page.wait_for_function("() => window.FastMDXRun && window.FastMDXRun.ready")
            page.evaluate("() => window.FastMDXRun.setStart('structure')")
            page.fill("#run-system", str(lab / "p.pdb"))
            page.dispatch_event("#run-system", "change")
            return page

        yield opened
        browser.close()
    finally:
        playing.__exit__(None, None, None)
        session.server.shutdown()


def test_the_page_s_preview_and_changes_are_of_the_run(lab, form) -> None:
    _yours(lab, {"setup": {"solvent_padding_nm": 1.2}, "simulation": {
        "pressure_atm": 5, "duration_ns": 100, "trajectory_interval_steps": 500, "platform": "CPU"}})
    page = form()
    page.wait_for_function("() => /1\\.2 nm|from 1\\.2 to/.test("
                           "document.getElementById('run-system-preview').textContent)")
    page.wait_for_function("() => /100,000 frames/.test(document.body.textContent)")
    page.evaluate("""() => { const s = window.FastMDXRun.state;
        s.values.simulation = {pressure_bar: 1}; window.FastMDXRun.setStart('structure'); }""")
    page.fill("#run-system", "")
    page.fill("#run-system", str(lab / "p.pdb"))
    page.dispatch_event("#run-system", "change")
    page.wait_for_function("() => /1 bar, over your defaults/.test("
                           "document.getElementById('run-changed').textContent)")


def test_the_preview_follows_the_results_folder(lab, form, tmp_path_factory) -> None:
    """Its captions and plan did, and the box and the frames did not."""
    _yours(lab, {"simulation": {"duration_ns": 100, "trajectory_interval_steps": 500,
                                "platform": "CPU"}})
    other = tmp_path_factory.mktemp("other")
    page = form()
    page.wait_for_function("() => /100,000 frames/.test(document.body.textContent)")
    page.fill("#run-output", str(other / "new"))
    page.dispatch_event("#run-output", "change")
    page.wait_for_function("() => /2,000 frames/.test(document.body.textContent)"
                           " && !/100,000 frames/.test(document.body.textContent)")
    # And a file changed and read again (Read the defaults again).
    page.fill("#run-output", "")
    page.dispatch_event("#run-output", "change")
    page.wait_for_function("() => /100,000 frames/.test(document.body.textContent)")
    _yours(lab, {"simulation": {"duration_ns": 33, "trajectory_interval_steps": 500,
                                "platform": "CPU"}})
    page.evaluate("() => window.FastMDXRun.schema(true)")
    page.wait_for_function("() => /33,000 frames/.test(document.body.textContent)")


def test_a_file_the_run_does_not_read_does_not_hold_run(lab, form, tmp_path_factory) -> None:
    (lab / DEFAULTS_FILE).write_text("simulation: {temperature_K: -5}\n", encoding="utf-8")
    other = tmp_path_factory.mktemp("other")
    _yours(other, {"simulation": {"temperature_K": 310}})
    page = form()
    page.wait_for_function("() => /defaults file is refused/.test(document.body.textContent)")
    assert page.is_disabled("#run-start-button")
    page.fill("#run-output", str(other / "new"))
    page.dispatch_event("#run-output", "change")
    page.wait_for_function("() => !document.getElementById('run-start-button').disabled")
    page.fill("#run-output", "here")
    page.dispatch_event("#run-output", "change")
    page.wait_for_function("() => document.getElementById('run-start-button').disabled")
