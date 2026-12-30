"""A CI job GitHub never gave a runner is asked for again, and a job
that ran and failed never is.

`scripts/ask_for_a_runner_again.py` is driven here against a stand-in for
GitHub's REST API.
"""

from __future__ import annotations

import http.server
import importlib.util
import json
import re
import sys
import threading
from pathlib import Path

import pytest
import yaml

ROOT = Path(__file__).resolve().parent.parent
REPO = "lab/project"
RUN = f"repos/{REPO}/actions/runs/7"
MESSAGE = "The job was not acquired by Runner of type hosted even after multiple attempts"

spec = importlib.util.spec_from_file_location(
    "ask_for_a_runner_again", ROOT / "scripts" / "ask_for_a_runner_again.py")
again = importlib.util.module_from_spec(spec)
sys.modules[spec.name] = again
spec.loader.exec_module(again)


def job(number, conclusion="success", *, ran=True, says=""):
    return {"id": number, "name": f"job {number}", "conclusion": conclusion,
            "runner_id": 3 if ran else 0, "runner_name": "GitHub Actions 3" if ran else "",
            "steps": [{"name": "Set up job"}] if ran else [], "says": says}


def lost(number, conclusion="failure"):
    return job(number, conclusion, ran=False, says=MESSAGE)


class GitHub:
    def __init__(self, *jobs, attempt=1, status="completed", runs=((40, 1),), answer=201,
                 branch="a&b", total=None, faults=()):
        self.jobs, self.answer = jobs, answer
        self.total = len(jobs) if total is None else total
        self.runs = [{"run_number": n, "head_repository": {"id": fork}} for n, fork in runs]
        self.run = {"status": status, "run_attempt": attempt, "run_number": 40,
                    "conclusion": "cancelled", "workflow_id": 5, "head_branch": branch,
                    "head_repository": {"id": 1}, "event": "pull_request"}
        self.faults = list(faults)
        self.asked = []
        self.attempt = attempt

    def __call__(self, method, path):
        if method == "POST":
            self.asked.append(path)
            return self.answer, None
        if self.faults:
            return self.faults.pop(0), None
        bare, _, query = path.partition("?")
        if bare == RUN:
            return 200, self.run
        if bare == f"{RUN}/attempts/{self.attempt}/jobs":
            page = int(query.rsplit("page=", 1)[1])
            return 200, {"total_count": self.total,
                         "jobs": list(self.jobs[100 * (page - 1):100 * page])}
        if bare == f"repos/{REPO}/actions/workflows/5/runs":
            assert query == "branch=a%26b&event=pull_request&per_page=100"
            return 200, {"workflow_runs": self.runs}
        for one in self.jobs:
            if bare == f"repos/{REPO}/check-runs/{one['id']}/annotations":
                return 200, [{"message": None}, {"message": one["says"]}]
        raise AssertionError(f"unexpected call {method} {path}")


@pytest.fixture(autouse=True)
def _no_waits(monkeypatch):
    monkeypatch.setattr(again.time, "sleep", lambda seconds: None)


@pytest.mark.parametrize("conclusion", ["failure", "cancelled"])
def test_one_job_never_given_a_runner_is_asked_for_alone(conclusion):
    github = GitHub(job(1), job(2, "skipped"), job(4, "neutral"), lost(3, conclusion))
    assert again.ask_again(github, REPO, 7).endswith("never given a runner: job 3.")
    assert github.asked == [f"repos/{REPO}/actions/jobs/3/rerun"]


def test_several_are_asked_for_together():
    github = GitHub(*[job(n) for n in range(1, 101)], lost(101), lost(102))
    assert "job 101, job 102" in again.ask_again(github, REPO, 7)
    assert github.asked == [f"{RUN}/rerun-failed-jobs"]


@pytest.mark.parametrize("other", [
    job(9, "failure"),
    job(9, "timed_out"),
    job(9, "cancelled"),
    # Cancelled while it waited: no runner and no step either, but no message.
    job(9, "cancelled", ran=False),
    # It ran, whatever is written on it: any one sign is enough.
    job(9, "failure", says=MESSAGE),
    {**lost(9), "runner_id": 3},
    {**lost(9), "runner_name": "GitHub Actions 3"},
    {**lost(9), "steps": [{"name": "Set up job"}]},
    lost(9, "timed_out"),
], ids=["failed", "timed out", "cancelled", "cancelled waiting", "quotes the message",
        "a runner's id", "a runner's name", "a step", "timed out and quotes it"])
@pytest.mark.parametrize("beside", [(), (lost(3),)], ids=["alone", "beside one"])
def test_what_did_not_pass_for_its_own_reason_is_left_red(other, beside):
    github = GitHub(job(1), other, *beside)
    said = again.ask_again(github, REPO, 7)
    assert "cancelled for another reason: job 9." in said
    assert ("Never given a runner: job 3." in said) == bool(beside)
    assert github.asked == []


@pytest.mark.parametrize(("github", "why"), [
    (GitHub(job(1), lost(3), attempt=8), "the last"),
    (GitHub(job(1), lost(3), runs=((41, 1), (40, 1))), "a later run"),
    (GitHub(job(1), lost(3), runs=()), "does not hold this one"),
    (GitHub(job(1), lost(3), runs=((39, 1),)), "does not hold this one"),
    (GitHub(job(1), lost(3), branch=None), "names no branch"),
    (GitHub(), "(cancelled) with no job in it"),
    (GitHub(job(1), lost(3), status="in_progress"), "still going"),
    (GitHub(job(1)), "every job passed"),
], ids=["last attempt", "superseded", "not listed", "only older listed", "no branch", "no jobs", "going", "passed"])
def test_and_nothing_is_asked_for_where_it_should_not_be(github, why):
    assert why in again.ask_again(github, REPO, 7)
    assert github.asked == []


def test_a_later_attempt_waits_and_then_looks_for_a_later_run(monkeypatch):
    waited = []
    github = GitHub(job(1), lost(3), attempt=3)
    monkeypatch.setattr(again.time, "sleep", waited.append)
    assert "attempt 4" in again.ask_again(github, REPO, 7)
    assert waited == [again.WAIT_S] and len(github.asked) == 1
    # One pushed while it waited: the old run is not started again.
    monkeypatch.setattr(again.time, "sleep", lambda seconds: github.runs.append(
        {"run_number": 41, "head_repository": {"id": 1}}))
    assert "a later run" in again.ask_again(github, REPO, 7)
    assert len(github.asked) == 1


def test_another_fork_s_branch_of_the_same_name_is_not_a_later_run():
    github = GitHub(lost(3), runs=((41, 2), (40, 1)))
    again.ask_again(github, REPO, 7)
    assert github.asked == [f"repos/{REPO}/actions/jobs/3/rerun"]


def test_a_list_cut_short_is_not_taken_for_the_whole():
    github = GitHub(lost(3), total=102)
    with pytest.raises(SystemExit, match="listed 1 of the run's 102 jobs"):
        again.ask_again(github, REPO, 7)
    assert github.asked == []


def test_a_refusal_is_said():
    with pytest.raises(SystemExit, match="answered 403 when asked again for job 3"):
        again.ask_again(GitHub(lost(3), answer=403), REPO, 7)


def test_github_at_fault_is_asked_again_and_a_refusal_is_not():
    github = GitHub(lost(3), faults=(502, 0))
    again.ask_again(github, REPO, 7)
    assert len(github.asked) == 1
    for faults in ((502, 502, 502), (403,)):
        github = GitHub(lost(3), faults=faults)
        with pytest.raises(SystemExit, match=f"status {faults[0]}.*Re-run failed jobs"):
            again.ask_again(github, REPO, 7)
        assert github.asked == github.faults == []


def test_a_job_s_name_cannot_give_the_log_a_command(capsys):
    name = "a\n::error:::forged ##[error]too"
    said = again.ask_again(GitHub({**job(9, "failure"), "name": name}), REPO, 7)
    for text in (said, capsys.readouterr().out.strip()):
        assert "forged" in text
        assert not any(mark in text for mark in ("\n", "::", "##["))


def test_the_calls_go_out_with_the_token_and_a_fault_is_a_status():
    class Handler(http.server.BaseHTTPRequestHandler):
        def do_GET(self):
            body = json.dumps([self.command, self.path, self.headers["Authorization"]]).encode()
            self.send_response(404 if self.path == "/gone" else 200)
            self.send_header("Content-Length", str(len(body) + 9 * (self.path == "/short")))
            self.end_headers()
            self.wfile.write(body)

        do_POST = do_GET

        def log_message(self, *args):
            pass

    server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    api = again.Api("made-up\n", f"http://127.0.0.1:{server.server_port}/")
    try:
        assert api.call("POST", "x") == (200, ["POST", "/x", "Bearer made-up"])
        assert api.call("GET", "gone") == (404, None)
        assert api.call("GET", "short") == (0, None)
    finally:
        server.shutdown()
        server.server_close()
    assert api.call("GET", "x") == (0, None)
    with pytest.raises(SystemExit) as refused:
        again.Api("made\nup")
    assert "made" not in str(refused.value)


def test_the_workflow_runs_the_default_branch_s_script_until_the_last_attempt():
    text = (ROOT / ".github" / "workflows" / "runner-again.yml").read_text(encoding="utf-8")
    flow = yaml.safe_load(text)
    asked_for = [yaml.safe_load((ROOT / ".github" / "workflows" / name).read_text(
        encoding="utf-8"))["name"] for name in ("tests.yml", "macos.yml")]
    # YAML reads the key `on` as true.
    assert flow[True] == {"workflow_run": {"workflows": asked_for, "types": ["completed"]}}
    assert flow["permissions"] == {"actions": "write", "checks": "read", "contents": "read"}
    ask = flow["jobs"]["ask"]
    assert ask["if"] == ("github.event.workflow_run.conclusion != 'success' "
                         f"&& github.event.workflow_run.run_attempt < {again.MOST_ATTEMPTS}")
    assert 60 * ask["timeout-minutes"] > again.WAIT_S + 600
    checkout, run = ask["steps"]
    assert re.fullmatch(r"actions/checkout@[0-9a-f]{40}", checkout["uses"])
    assert checkout["with"] == {
        "ref": "${{ github.event.repository.default_branch }}",
        "persist-credentials": False,
        "sparse-checkout": "scripts/ask_for_a_runner_again.py",
        "sparse-checkout-cone-mode": False}
    assert run["env"]["RUN_ID"] == "${{ github.event.workflow_run.id }}"
    assert run["run"] == "python3 scripts/ask_for_a_runner_again.py"
