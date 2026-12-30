"""Ask again for the jobs of a CI run that GitHub never gave a runner.

GitHub's macOS runners are sometimes all taken. A job then waits, and ends
with "The job was not acquired by Runner of type hosted even after multiple
attempts": no step of it ran, and the run is red with nothing tested.

`.github/workflows/runner-again.yml` runs this when a run of `Tests` or
`macOS` ends. It asks for those jobs again only where that hides nothing:

- the run is before its last attempt (`MOST_ATTEMPTS`): the first is asked
  for again at once, each later one after a wait, some hours in all, since
  a shortage of machines lasts longer than the 15 minutes a job waits;
- every job that did not pass was never given a runner. A job is one of
  those when it has no runner and no step and GitHub's own message says so.
  A job that ran and failed is never run again here, and while a run has one,
  nothing in it is: the run is red for that job whatever the others would say;
- no later run of the same branch and event exists. `tests.yml` lets one run
  of a branch at a time go on, so an old run started again would cancel a
  new one. (One pushed in the moment between this look and the asking is not
  seen; its run is then asked for again by hand.)

Every attempt stays in the run's history on GitHub, and what was asked for is
said in this job's log.
"""

from __future__ import annotations

import http.client
import json
import os
import re
import sys
import time
import urllib.error
import urllib.parse
import urllib.request
from typing import Any, Callable

NEVER_ACQUIRED = re.compile(r"not acquired by runner", re.IGNORECASE)
PASSED = frozenset({"success", "skipped", "neutral"})
MOST_ATTEMPTS = 8               # runner-again.yml's `if` holds it too
WAIT_S = 20 * 60                # before every asking but the first

Call = Callable[[str, str], tuple[int, Any]]


class Api:
    """The few REST calls needed, with the job's token."""

    def __init__(self, token: str, root: str = "https://api.github.com/"):
        # Python's client quotes a header it cannot send, the token in it.
        self.token = token.strip()
        if not (self.token.isascii() and self.token.isprintable()):
            raise SystemExit("GITHUB_TOKEN holds a character a token cannot have. "
                             "It is not shown here.")
        self.root = root

    def call(self, method: str, path: str) -> tuple[int, Any]:
        request = urllib.request.Request(
            self.root + path, method=method,
            headers={"Authorization": f"Bearer {self.token}",
                     "Accept": "application/vnd.github+json",
                     "X-GitHub-Api-Version": "2022-11-28",
                     "User-Agent": "fastmdxplora-runner-again"})
        try:
            with urllib.request.urlopen(request, timeout=30) as response:
                raw = response.read()
                return response.status, json.loads(raw) if raw else None
        except urllib.error.HTTPError as error:
            error.close()
            return error.code, None
        except (OSError, http.client.HTTPException, ValueError) as error:
            # Not reached, or an answer cut short.
            print(f"No whole answer from GitHub: {type(error).__name__}.")
            return 0, None


def _get(call: Call, path: str, tries: int = 3, wait_s: float = 10) -> Any:
    """What GitHub answers, asked again where it was not reached or was at
    fault: nothing else starts this script a second time."""
    for left in reversed(range(tries)):
        status, data = call("GET", path)
        if status == 200:
            return data
        if left and (status == 0 or status >= 500):
            time.sleep(wait_s)
            continue
        break
    raise SystemExit("Nothing asked for: GitHub did not say what the run's jobs did "
                     f"(status {status or 'none'}). If a job was never given a runner, "
                     "use Re-run failed jobs on the run's page.")


def _plain(name: Any) -> str:
    """A job's name as the log may show it. A pull request writes its jobs'
    names, and the runner reads `::error::` and `##[error]` in a log as
    commands."""
    text = "".join(c if c.isprintable() else " " for c in str(name))
    return re.sub(r":(?=:)", ": ", text).replace("##[", "## [")[:100]


def _named(jobs: list[dict]) -> str:
    return ", ".join(_plain(job.get("name")) for job in jobs)


def _jobs(call: Call, run: str, attempt: int) -> list[dict]:
    """Every job of the run's attempt, 100 at a time."""
    jobs: list[dict] = []
    page = 1
    while True:
        said = _get(call, f"{run}/attempts/{attempt}/jobs?per_page=100&page={page}")
        jobs += said["jobs"]
        if len(jobs) >= said["total_count"]:
            return jobs
        if not said["jobs"]:
            raise SystemExit(f"Nothing asked for: GitHub listed {len(jobs)} of the run's "
                             f"{said['total_count']} jobs.")
        page += 1


def never_given_a_runner(call: Call, repo: str, job: dict) -> bool:
    """No runner, no step, and GitHub's message that none was acquired. A job
    cancelled while it waited also has no runner and no step."""
    if job.get("conclusion") not in ("failure", "cancelled"):
        return False
    if job.get("runner_id") or job.get("runner_name") or job.get("steps"):
        return False
    notes = _get(call, f"repos/{repo}/check-runs/{job['id']}/annotations?per_page=100")
    return any(NEVER_ACQUIRED.search(note.get("message") or "") for note in notes)


def ask_again(call: Call, repo: str, run_id: int) -> str:
    """Ask for the run's jobs that never got a runner; what was done."""
    where = f"repos/{repo}/actions/runs/{run_id}"
    run = _get(call, where)
    if run["status"] != "completed":
        return "Nothing asked for: the run is still going."
    attempt = run["run_attempt"]
    if attempt >= MOST_ATTEMPTS:
        return (f"Nothing asked for: this is attempt {attempt}, the last. GitHub had no machine "
                "for hours: use Re-run failed jobs on the run's page another day.")
    jobs = _jobs(call, where, attempt)
    if not jobs:
        return f"Nothing asked for: the run ended ({run['conclusion']}) with no job in it."
    not_passed = [job for job in jobs if job.get("conclusion") not in PASSED]
    if not not_passed:
        return "Nothing asked for: every job passed or was skipped."
    lost = [job for job in not_passed if never_given_a_runner(call, repo, job)]
    others = [job for job in not_passed if job not in lost]
    if others:
        # How GitHub reports a job with no runner is not written down: this
        # says what it gave, should a lost one be read as another.
        for job in others:
            print(f"{_plain(job.get('name'))}: {job.get('conclusion')}, runner "
                  f"{job.get('runner_id')}, {len(job.get('steps') or [])} steps")
        return (f"Nothing asked for: failed or cancelled for another reason: {_named(others)}."
                + (f" Never given a runner: {_named(lost)}." if lost else ""))
    if not run.get("head_branch"):
        return "Nothing asked for: the run names no branch, so a later run cannot be looked for."
    if attempt > 1:
        # Looked for a later run after the wait, not before it.
        time.sleep(WAIT_S)
    query = urllib.parse.urlencode({"branch": run["head_branch"], "event": run["event"],
                                    "per_page": 100})
    said = _get(call, f"repos/{repo}/actions/workflows/{run['workflow_id']}/runs?{query}")
    # Two forks can each have a branch of this name.
    fork = (run.get("head_repository") or {}).get("id")
    same = [other["run_number"] for other in said["workflow_runs"]
            if (other.get("head_repository") or {}).get("id") == fork]
    if not same or max(same) < run["run_number"]:
        return "Nothing asked for: GitHub's list of the branch's runs does not hold this one."
    if max(same) > run["run_number"]:
        return "Nothing asked for: the branch has a later run."
    names = _named(not_passed)
    if len(not_passed) == 1:
        path = f"repos/{repo}/actions/jobs/{not_passed[0]['id']}/rerun"
    else:
        path = f"{where}/rerun-failed-jobs"
    status, _ = call("POST", path)
    if status != 201:
        raise SystemExit(f"GitHub answered {status or 'nothing'} when asked again for {names}. "
                         "If they are not running, use Re-run failed jobs on the run's page.")
    return f"Asked again, attempt {attempt + 1}, for what was never given a runner: {names}."


def main() -> int:
    print(ask_again(Api(os.environ["GITHUB_TOKEN"]).call,
                    os.environ["GITHUB_REPOSITORY"], int(os.environ["RUN_ID"])))
    return 0


if __name__ == "__main__":
    sys.exit(main())
