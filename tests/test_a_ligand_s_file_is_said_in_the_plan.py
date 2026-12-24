"""New study's plan reads the ligand files it is given.

With no file, the neutral ideal file or one of the charged form, it said the
same "Ligands BEN", net charge and ions, and "Ligands BEN" for a file named
for no residue there, which setup could not place. An Agent's plan named the
file as a Python list of its whole path (Design & Review, 12-24, D and I).
"""

from __future__ import annotations

from pathlib import Path

import pytest

from fastmdxplora.setup.estimate import supplied_ligand

IDEAL = Path(__file__).parent / "data" / "ligands_real" / "BEN_ideal.sdf"


def _atom(serial, name, resname, number, x, element, record="ATOM  "):
    return (f"{record}{serial:5d}  {name:<3s} {resname} A{number:4d}    "
            f"{x:8.3f}{0.0:8.3f}{0.0:8.3f}  1.00  0.00          {element:>2s}\n")


@pytest.fixture
def files(tmp_path):
    text = "".join(_atom(4 * i + k + 1, name, "GLY", i + 1, 3.6 * i + 0.4 * k, name[0])
                   for i in range(3) for k, name in enumerate(("N", "CA", "C", "O")))
    text += "".join(_atom(20 + k, f"C{k}", "BEN", 301, 14.0 + 1.4 * k, "C", "HETATM")
                    for k in range(9))
    (tmp_path / "p.pdb").write_text(text + "END\n", encoding="utf-8")
    neutral = IDEAL.read_text(encoding="utf-8")
    (tmp_path / "ideal.sdf").write_text(neutral, encoding="utf-8")
    # The same atoms with a charge line: what is read is the file's word.
    (tmp_path / "charged.sdf").write_text(
        neutral.replace("M  END", "M  CHG  1   9   1\nM  END"), encoding="utf-8")
    return tmp_path


def _said(folder: Path, ligand=None, name=None, words=False, **more) -> dict:
    from fastmdxplora.gui.preview import preview_of_config

    setup = {"solvent_padding_nm": 1.2, **more}
    if ligand:
        setup["ligand"] = (str(folder / ligand) if isinstance(ligand, str)
                           else [str(folder / one) for one in ligand])
    if name:
        setup["ligand_name"] = name
    answer = preview_of_config({"systems": [{"system": str(folder / "p.pdb")}], "setup": setup,
                                "simulation": {"platform": "CPU"}})
    assert answer["ok"], answer
    return answer["ligand_files"] if words else answer["estimate"]


def test_its_atoms_and_its_charge_are_counted(files) -> None:
    neutral, charged = _said(files, "ideal.sdf", "BEN"), _said(files, "charged.sdf", "BEN")
    assert neutral["ligands"] == charged["ligands"] == ["BEN"]
    assert (neutral["net_charge"], charged["net_charge"]) == (0, 1)
    assert charged["ions_negative"] - charged["ions_positive"] == 1
    [one] = charged["supplied"]
    assert (one["file"], one["atoms"], one["charge"], one["in_the_structure"]) == (
        "charged.sdf", 17, 1, True)
    # Read from the file, and not the structure's nine atoms doubled too.
    assert _said(files)["solute_atoms"] - neutral["solute_atoms"] == 18 - 17
    assert _said(files)["supplied"] == []


def test_a_file_named_for_no_residue_there_says_so(files) -> None:
    [one] = _said(files, "ideal.sdf")["supplied"]
    assert one["name"] == "LIG" and not one["in_the_structure"] and one["held"] == ["BEN"]
    several = _said(files, ["ideal.sdf", "charged.sdf"])["supplied"]
    assert [one["name"] for one in several] == ["IDE", "CHA"]
    # The default a record writes names no one of several.
    several = _said(files, ["ideal.sdf", "charged.sdf"], "LIG")["supplied"]
    assert [one["name"] for one in several] == ["IDE", "CHA"]
    [said] = _said(files, "ideal.sdf", words=True)
    assert said.startswith("The structure holds BEN and no LIG. If the file is of it, name")
    # Started where the file has it, on purpose; and named rightly.
    assert _said(files, "ideal.sdf", words=True, ligand_pose="file") == [
        "The structure's BEN is left out: no file gives it."]
    assert _said(files, "ideal.sdf", "BEN", words=True) == []


def test_a_file_of_several_is_read_as_setup_divides_it(files) -> None:
    ideal = (files / "ideal.sdf").read_text(encoding="utf-8")
    other = (IDEAL.parent / "AZM_ideal.sdf").read_text(encoding="utf-8")
    (files / "two.sdf").write_text(ideal + other, encoding="utf-8")
    two = _said(files, "two.sdf")["supplied"]
    assert [(one["name"], one["file"], one["atoms"]) for one in two] == [
        ("BEN", "two.sdf", 17), ("AZM", "two.sdf", 19)]
    said = _said(files, "two.sdf", "BEN", words=True, ligand_net_charge=1)
    assert said[0] == ("The files give 2 ligands and 1 name is given: setup refuses that. "
                       "Give one name for each, or none.")
    assert said[1].startswith("One net charge is given and the files give 2 ligands")


def test_an_error_s_path_is_not_shown(files, monkeypatch) -> None:
    from fastmdxplora.setup import ligand

    def denied(*_a, **_k):
        raise PermissionError(13, "Permission denied", "/srv/secret/ideal.sdf")

    monkeypatch.setattr(ligand, "expand_ligand_files", denied)
    [said] = _said(files, "ideal.sdf", "BEN", words=True)
    assert said == "ideal.sdf could not be read here: the structure's BEN is counted for it."


def test_what_setup_will_refuse_or_leave_out_is_said(files) -> None:
    # Not there: the structure's own is counted, and said.
    gone = _said(files, "nothere.sdf", "BEN")
    assert gone["solute_atoms"] == _said(files)["solute_atoms"]
    assert _said(files, "nothere.sdf", "BEN", words=True) == [
        "nothere.sdf is not a file there: the structure's BEN is counted for it."]
    [said] = _said(files, "ideal.sdf", "BEN", words=True, ligand_net_charge=1)
    assert said == ("The net charge given is +1 and ideal.sdf says 0: setup refuses "
                    "the two together.")
    text = (files / "p.pdb").read_text(encoding="utf-8").replace("END\n", "")
    (files / "p.pdb").write_text(text + "".join(
        _atom(40 + k, f"C{k}", "AZM", 302, 40.0 + 1.4 * k, "C", "HETATM") for k in range(9))
        + "END\n", encoding="utf-8")
    assert _said(files, "ideal.sdf", "BEN", words=True) == [
        "The structure's AZM is left out: no file gives it."]


def test_one_molecule_a_file_whatever_the_assembly(files) -> None:
    from fastmdxplora.setup import estimate

    one = {"name": "BEN", "atoms": 17, "charge": 1}
    plain = estimate.estimate_system(files / "p.pdb", {}, supplied=[one])
    text = (files / "p.pdb").read_text(encoding="utf-8")
    lines = ["REMARK 350 BIOMOLECULE: 1", "REMARK 350 APPLY THE FOLLOWING TO CHAINS: A"]
    for n, shift in ((1, 0.0), (2, 60.0), (3, 120.0)):
        lines += [f"REMARK 350   BIOMT{row}{n:4d}  "
                  + "".join(f"{1.0 if row == k else 0.0:10.6f}" for k in (1, 2, 3))
                  + f"     {shift if row == 2 else 0.0:10.5f}" for row in (1, 2, 3)]
    (files / "p.pdb").write_text("\n".join(lines) + "\n" + text, encoding="utf-8")
    three = estimate.estimate_system(files / "p.pdb", {}, supplied=[one])
    assert three.copies == 3
    assert three.solute_atoms == 3 * (plain.solute_atoms - 17) + 17
    assert three.net_charge == 1


def test_a_file_that_may_not_be_read_is_named_and_nothing_said_of_it(files) -> None:
    from fastmdxplora.gui.preview import _ligand_files

    [one] = _ligand_files({"ligand": "/etc/x.sdf"}, files / "p.pdb", lambda _path: None)
    assert one["unread"] == "is not read here" and one["file"] == "x.sdf" and one["atoms"] is None and one["charge"] is None
    [one] = _ligand_files({"ligand": "/not/there.sdf"}, files / "p.pdb", None)
    assert one["charge"] is None


def test_what_a_file_says_of_its_charge(tmp_path) -> None:
    def read(name, text):
        (tmp_path / name).write_text(text, encoding="utf-8")
        said = supplied_ligand(tmp_path / name)
        return said["atoms"], said["charge"]

    ideal = IDEAL.read_text(encoding="utf-8")
    assert read("a.sdf", ideal) == (17, 0)
    assert read("two.sdf", ideal + ideal) == (34, 0)
    assert read("field.sdf", ideal.replace("$$$$", "> <COST>\nis $$$$ a lot\n\n$$$$")) == (17, 0)
    assert read("b.sdf", "junk") == (None, None)
    mol2 = ("@<TRIPOS>MOLECULE\nX\n@<TRIPOS>ATOM\n"
            "1 N1 0 0 0 N.4 1 X {}\n2 H1 0 0 0 H 1 X {}\n@<TRIPOS>BOND\n1 1 2 1\n")
    assert read("c.mol2", mol2.format("0.60", "0.40")) == (2, 1)
    # A file with every charge zero says none, and one that adds up to none.
    assert read("d.mol2", mol2.format("0.0", "0.0")) == (2, None)
    assert read("f.mol2", mol2.format("-0.4", "0.4")) == (2, 0)
    assert read("e.mol2", mol2.format("0.5", "0.2")) == (2, None)


@pytest.mark.parametrize("setup, said", [
    ({"ligand": ["/home/me/BEN_ideal.sdf"], "ligand_name": "BEN"}, "BEN_ideal.sdf (BEN)"),
    ({"ligand": ["/a/x.sdf", "/a/y.sdf"], "ligand_name": ["AAA", "BBB"]},
     "x.sdf (AAA), y.sdf (BBB)"),
    ({"ligand": ["/a/x.sdf", "/a/y.sdf"]}, "x.sdf, y.sdf"),
])
def test_the_agent_s_plan_names_the_files(setup, said) -> None:
    from fastmdxplora.gui.plan import plan_of

    lines = {line["label"]: line["value"] for line in plan_of(
        {"systems": [{"system": "3PTB"}], "setup": setup})}
    assert lines["Ligand"] == said


def test_new_study_says_them(files, monkeypatch) -> None:
    sync_api = pytest.importorskip("playwright.sync_api")
    from fastmdxplora.gui import preview
    from fastmdxplora.gui.server import start_dashboard_session

    monkeypatch.setenv("FASTMDXPLORA_CONFIG_DIR", str(files / "config"))
    monkeypatch.setattr(preview, "_platform", lambda requested, precision: ("CPU", precision))
    session = start_dashboard_session(output=str(files / "study"), host="127.0.0.1", port=0)
    try:
        with sync_api.sync_playwright() as pw:
            browser = pw.chromium.launch()
            page = browser.new_page(viewport={"width": 1440, "height": 900})
            page.set_default_timeout(30000)
            page.goto(session.url.rstrip("/") + "/#run", wait_until="domcontentloaded")
            page.wait_for_function("() => window.FastMDXRun && window.FastMDXRun.ready")
            page.evaluate("() => window.FastMDXRun.setStart('structure')")

            def given(name):
                page.evaluate("""([ligand, name]) => {
                    const s = window.FastMDXRun.state;
                    s.values.setup = Object.assign({}, s.values.setup, {ligand: ligand});
                    if (name) s.values.setup.ligand_name = name; else delete s.values.setup.ligand_name;
                }""", [str(files / "charged.sdf"), name])
                page.fill("#run-system", "")
                page.fill("#run-system", str(files / "p.pdb"))
                page.wait_for_function(
                    "(name) => document.querySelector('#run-system-preview').textContent"
                    ".includes(name + ' from charged.sdf, net charge +1 in it')", arg=name or "LIG")
                return page.text_content("#run-system-preview")

            assert "The structure holds BEN and no LIG." in given(None)
            assert "The structure holds" not in given("BEN")
            browser.close()
    finally:
        session.server.shutdown()
