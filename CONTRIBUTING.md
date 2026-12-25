# Contributing to FastMDXplora

Thank you for your interest in contributing to FastMDXplora. We welcome
contributions of all kinds — bug reports, feature requests, documentation
improvements, and code.

## Getting started

```bash
# Clone the repository
git clone https://github.com/aai-research-lab/FastMDXplora.git
cd FastMDXplora

# Create and activate a virtual environment
python -m venv .venv
source .venv/bin/activate

# Install in editable mode with development dependencies
pip install -e ".[dev]"

# Verify the install
fastmdx --version
fastmdx info

# Verify it is *this* install: the path should be inside the checkout
python -c "import fastmdxplora; print(fastmdxplora.__file__)"

pytest
```

### The browser tests

The tests that check the GUI page itself, such as the composer's layout, the
study frame, the molecule viewer and the charts, drive a real browser through
Playwright and skip when it is not installed. The viewer's tests also need
WebGL, which headless Chromium provides in software. To run them locally:

```bash
pip install playwright
python -m playwright install chromium
```

CI runs them on one job, Ubuntu with Python 3.11. Every job checks that each
script the GUI serves parses, with Node where it is installed.

### If you install a released version into the same environment

Don't, unless you mean to. `pip install -U fastmdxplora` replaces an editable
install with an ordinary one, reports success, and says nothing about what it
displaced. Every `pytest` after that imports from `site-packages`, so the code
in your tree is no longer the code under test.

The symptom is not one you would connect to the cause. Tests fail with
`AttributeError` on methods that are visibly present in the file you are
reading, and the search goes to the code, which is fine. An hour has gone into
this once already.

`tests/test_the_tests_run_against_this_checkout.py` now fails first and says
so. To get back:

```bash
pip install -e ".[dev]"
```

To compare against a release without disturbing the checkout, use a separate
environment for it.

## Development workflow

1. Open an issue describing the change you'd like to make (skip this for
   trivial fixes such as typos).
2. Fork the repository and create a topic branch from `main`.
3. Make your changes. Write or update tests under `tests/`.
4. Run the test suite locally (`pytest`).
5. Run the linter. CI gates on the rules that find bugs:

   ```bash
   ruff check src tests --select F,B     # must pass; this is what CI runs
   ruff check src tests                  # everything, including the backlog
   ```

   The second reports a further 378 findings of import order and line
   length. Clearing them is welcome and is a commit of its own; please do not
   fold it into a change about something else, because a 138-file mechanical
   diff hides whatever it is carrying.
6. If you touched setup, chemistry or a guardrail, run the corpus that
   actually builds molecules:

   ```bash
   pytest -m network tests/validation
   ```

   `pytest.ini` deselects these by default because they fetch from RCSB and
   run real dynamics, so an ordinary `pytest` never touches them. They run
   nightly in CI and can be triggered by hand from the Actions tab. They are
   also where this project's defects have historically been found: the note
   at the top of `tests/validation/structures.py` records that every one
   found on 2026-08-07 came from running a real structure while the suite
   stayed green at 1,900 tests.
7. Open a pull request against `main`.

## Coding conventions

- **Python ≥ 3.10.** Use modern type hints and the standard library where possible.
- **`src/` layout.** All package code lives under `src/fastmdxplora/`.
- **Docstrings.** Public functions and classes get NumPy-style docstrings.
- **Tests required for new functionality.** Smoke tests at minimum; full
  numerical/equivalence tests for any analytical code migrated from
  FastMDXplora version 1.
- **A test runs the code.** A test that searches a function's source for a
  phrase passes when written and fails only when the wording changes, never
  when the behaviour breaks. `tests/test_no_test_reads_the_source.py` fails
  on any new test that reads source, unless it is listed there with the
  reason the text itself is what needs checking.
- **Lazy imports for heavy optional dependencies** (OpenMM, PDBFixer,
  python-pptx, etc.).
- **Consistent output structure.** Every phase writes its outputs to
  `output_dir/<phase>/`, including a `*_parameters.json` manifest.

## Smoke campaigns before a release

A smoke campaign runs FastMDXplora over many PDB structures at once, short, to
find what breaks. Real structures are more varied than any test suite: unusual
residues, missing density, exotic cofactors, chain breaks in awkward places.
Running fifty of them for ten picoseconds each finds failures that fifty
unit tests will not.

This is for hardening a release, not for ordinary CI.

```bash
python scripts/run_pdb_smoke_campaign.py \
  --output-root runs/campaign \
  1UBQ 1L2Y 4LYT 181L 1AFO
```

---

## Choosing what to run

Positional arguments are PDB identifiers or paths to local `.pdb` / `.cif`
files. For anything more than a handful, keep them in a file:

```bash
python scripts/run_pdb_smoke_campaign.py \
  --output-root runs/campaign \
  --input-list examples/pdb_list.txt
```

One entry per line; `#` starts a comment.

A good list mixes the easy and the awkward: a small soluble protein, one with
a ligand, one with a metal, one with a nucleic acid, one with missing loops,
one that is large. The point is coverage of what breaks, not of what works.

---

## Keeping it short and bounded

The defaults are already short. The flags that matter are the ones that stop a
single structure eating the campaign:

| | |
|---|---|
| `--nvt-steps`, `--npt-steps`, `--production-steps` | shorter still |
| `--max-input-mb` | skip a structure whose file is larger |
| `--max-setup-atoms` | skip one that solvates to more atoms than this |
| `--platform` | force CPU or CUDA |
| `--no-report` | skip the reporting phase |

The two limits are what keep a campaign finishing overnight. A ribosome will
otherwise consume the time budget for everything after it.

---

## Letting it finish

```bash
python scripts/run_pdb_smoke_campaign.py \
  --output-root runs/campaign \
  --input-list examples/pdb_list.txt \
  --continue-on-error
```

`--continue-on-error` is the point of a campaign: one structure failing is a
result, not a reason to stop. `--stop-on-error` does the opposite when you are
chasing one specific failure.

---

## Reading the results

Two summaries are written to the output root:

- **`campaign_summary.csv`** — one row per structure, for sorting and
  filtering
- **`campaign_summary.json`** — the same with the detail

Each structure gets one of these:

| | |
|---|---|
| `ok` | ran through |
| `expected_limitation` | refused something it should refuse — a structure the software correctly declines |
| `validation_failed` | produced output that did not pass its own checks |
| `failed` | a phase raised |
| `skipped` | over a size limit |
| `error` | the campaign itself had a problem |

Each run's own directory is beside the summaries, so a failure can be opened
and read like any other run.

---

## What counts as a bug

**`expected_limitation` is not a bug.** A structure with an unparameterisable
cofactor, a charge that cannot be settled, or geometry the force field has no
templates for *should* be refused. A campaign with several of these is
working.

**`validation_failed` usually is.** It means a phase produced output and the
output was wrong, which is worse than refusing.

**`failed` needs reading.** A phase raising with a clear message naming what it
could not do is close to `expected_limitation`. A phase raising with a
traceback from inside a library is a bug, and the message is where to start.

The distinction is the whole reason the statuses are separate: software that
refuses cleanly and software that breaks look the same in a pass/fail count.

---

## Reporting issues

Use the [bug report form](https://github.com/aai-research-lab/FastMDXplora/issues/new?template=bug_report.yml).
Reports are public. Before posting a command, traceback or diagnostic output,
replace credentials with `<REDACTED_TOKEN>`, personal directories with
`<WORKSPACE>`, and private structure/data names with `<PRIVATE_INPUT>`.
Keep the exception type, message structure, relevant module names and line
numbers so somebody can still follow the failure. Review attached files too.

If `fastmdx info` itself fails, say so and include the command, exit status,
your Python and operating-system versions, and the redacted error. For example
(invented values, not an actual report):

```text
Command: fastmdx info
Exit status: 1
Python: 3.12; OS: Linux
fastmdx --version: <INSTALLED_VERSION>
Traceback (most recent call last):
  File "<WORKSPACE>/example.py", line 12, in <module>
    main()
RuntimeError: <ERROR_MESSAGE_WITH_PRIVATE_VALUES_REMOVED>
```

Do not invent successful info output if the command failed. If even the
version command fails, include that failure instead.

Please include:

- The output of `fastmdx info`
- The command line you ran (or the Python code snippet)
- The full error message and traceback
- A minimal reproducing example if possible

## Code of conduct

By participating in this project, you agree to abide by our
[Code of Conduct](CODE_OF_CONDUCT.md).

## Contributor License Agreement

FastMDXplora is released under the [MIT License](LICENSE), and so are the
contributions to it. Before a pull request is merged, each of its authors
signs the [FastMDXplora Contributor License Agreement](CLA.md) once. You
keep the copyright in your work; you grant Adekunle Aina, who maintains the
project, a licence to use it, including under any patents of yours it uses,
so that FastMDXplora can go on being released under the MIT License and under
other terms where that is needed.

- **To sign**, post the comment the check asks for on your pull request:
  `I have read the FastMDXplora Contributor License Agreement and I hereby sign it`.
  The check records it in the `cla-signatures` branch, and later pull
  requests pass.
- **Work that is not all yours.** Where a commit includes someone else's
  work, end its message with a `Co-authored-by: Name <address>` line for
  them (or keep the `(cherry picked from commit ...)` line
  `git cherry-pick -x` writes). They sign the agreement too: a second check
  asks each of them on the pull request, as the first asks the authors.
  Someone with no GitHub account linked to that address signs a copy, which
  the maintainer records.
- **If you are under 18**, a parent or guardian also signs a copy of the
  agreement; the form is at its end.
- **If you contributed before the agreement existed**, sign a copy of it too:
  it covers past contributions as well as later ones.
- **If your employer or university has rights in what you write**, get their
  permission before you contribute, as the agreement asks.
