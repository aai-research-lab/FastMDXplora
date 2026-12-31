"""A deposited file writes the chains' other molecules after every chain's
protein (2HHB, 1HHO). The viewer groups the atoms as it reads them; an atom
is still numbered as the file has it, which is how the server's selection
strings and the analyses number it."""

from __future__ import annotations

from pathlib import Path

import pytest

pytest.importorskip("mdtraj")

from tests import viewer_hooks as hooks  # noqa: E402


def _write_split(root: Path) -> list[tuple[str, int, str]]:
    """Chains A and B, then A's and B's molecules; (chain, resi, atom) of
    each atom, in the file's order."""
    atoms, lines, ter = [], [], []

    def atom(record, name, resname, chain, resi, x, y):
        atoms.append((chain, resi, name))
        lines.append(f"{record:<6}{len(atoms):>5}  {name:<3} {resname} {chain}{resi:>4}    "
                     f"{x:8.3f}{y:8.3f}{0.0:8.3f}  1.00  0.00           {name[0]}")

    for chain, y in (("A", 0.0), ("B", 8.0)):
        for resi in (1, 2, 3):
            for n, name in enumerate(("N", "CA", "C", "O")):
                atom("ATOM", name, "ALA", chain, resi, 3.6 * resi + 0.9 * n, y + 0.3 * n)
        lines.append("TER")
    # A's ligand, B's phosphate, B's ligand: not grouped by molecule, as
    # 2HHB writes them.
    for chain, resname, resi, y in (("A", "LIG", 101, 3.0), ("B", "SO4", 102, 14.0),
                                    ("B", "LIG", 101, 11.0)):
        for n, name in enumerate(("C1", "C2", "C3")):
            atom("HETATM", name, resname, chain, resi, 4.0 + 1.4 * n, y)
    (root / "setup").mkdir(parents=True)
    (root / "setup" / "topology.pdb").write_text("\n".join(lines) + "\nEND\n", encoding="utf-8")
    return atoms


def test_every_atom_is_numbered_as_the_file_has_it(tmp_path):
    pytest.importorskip("playwright.sync_api")
    from playwright.sync_api import sync_playwright

    from fastmdxplora.gui.server import start_dashboard_session

    state = "window.FastMDXMoleculeViewer.STATE"
    written = _write_split(tmp_path / "study")
    session = start_dashboard_session(output=str(tmp_path / "study"), host="127.0.0.1", port=0)
    try:
        with sync_playwright() as pw:
            browser = pw.chromium.launch(args=["--enable-unsafe-swiftshader"])
            page = browser.new_page(viewport={"width": 1400, "height": 900})
            page.set_default_timeout(60000)
            page.goto(session.url + "#viewer", wait_until="domcontentloaded")
            if not page.evaluate("() => !!document.createElement('canvas').getContext('webgl')"):
                pytest.skip("this browser has no WebGL, so the viewer cannot render")
            page.wait_for_function(f"() => window.FastMDXMoleculeViewer && {state}.model")
            page.wait_for_function(f"() => {state}.engine.atomCount() === {len(written)}")
            found = page.evaluate(f"() => {state}.engine.find({{}}).map("
                                  "(a) => [a.index, a.chain, a.resi, a.atom])")
            asked = page.evaluate(f"() => {state}.engine.atoms([{len(written) - 1}]).map("
                                  "(a) => [a.index, a.chain, a.resi, a.atom])")
            residue = page.evaluate(f"() => {state}.engine.atomsOfResidues("
                                    "[['A', 101, '', 'LIG']])")
            hooks.tool(page, "side-info")
            page.click('.info-tab[data-tab="selection"]')
            hooks.click(page, resi=101, atom="C2", chain="A")
            page.wait_for_selector('#selection-strings .selection-string[data-of="atom"]')
            string = page.text_content('#selection-strings [data-of="atom"] code')
            browser.close()
    finally:
        session.server.shutdown()
    numbered = {(c, r, n): i for i, (c, r, n) in enumerate(written)}
    wrong = [a for a in found if numbered[(a[1], a[2], a[3])] != a[0]]
    assert wrong == [], wrong
    assert asked == [[len(written) - 1, "B", 101, "C3"]]
    assert sorted(residue) == [numbered[("A", 101, n)] for n in ("C1", "C2", "C3")]
    assert string == "chainid 2 and resSeq 101 and name C2", string


def _write_hydrogens_last(root: Path) -> dict[tuple[str, int], list[int]]:
    """Two chains and a ligand, each residue's hydrogen written after
    everything else, as some tools that add hydrogens write them; the file's
    indices of each protein residue's atoms."""
    heavy, hydrogens, residues = [], [], {}
    for chain, y in (("A", 0.0), ("B", 8.0)):
        for resi in (1, 2, 3):
            for n, name in enumerate(("N", "CA", "C", "O")):
                heavy.append(("ATOM", name, "ALA", chain, resi, 3.6 * resi + 0.9 * n, y + 0.3 * n))
            hydrogens.append(("ATOM", "H", "ALA", chain, resi, 3.6 * resi, y - 1.0))
    heavy += [("HETATM", name, "LIG", "A", 101, 4.0 + 1.4 * n, 3.0)
              for n, name in enumerate(("C1", "C2", "C3"))]
    lines = []
    for i, (record, name, resname, chain, resi, x, y) in enumerate(heavy + hydrogens):
        lines.append(f"{record:<6}{i + 1:>5}  {name:<3} {resname} {chain}{resi:>4}    "
                     f"{x:8.3f}{y:8.3f}{0.0:8.3f}  1.00  0.00           {name[0]}")
        if resname == "ALA":
            residues.setdefault((chain, resi), []).append(i)
    (root / "setup").mkdir(parents=True)
    (root / "setup" / "topology.pdb").write_text("\n".join(lines) + "\nEND\n", encoding="utf-8")
    return residues


def test_a_residue_written_in_two_places_is_its_own_atoms(tmp_path):
    pytest.importorskip("playwright.sync_api")
    from playwright.sync_api import sync_playwright

    from fastmdxplora.gui.server import start_dashboard_session

    state = "window.FastMDXMoleculeViewer.STATE"
    residues = _write_hydrogens_last(tmp_path / "study")
    session = start_dashboard_session(output=str(tmp_path / "study"), host="127.0.0.1", port=0)
    try:
        with sync_playwright() as pw:
            browser = pw.chromium.launch(args=["--enable-unsafe-swiftshader"])
            page = browser.new_page(viewport={"width": 1400, "height": 900})
            page.set_default_timeout(60000)
            page.goto(session.url + "#viewer", wait_until="domcontentloaded")
            if not page.evaluate("() => !!document.createElement('canvas').getContext('webgl')"):
                pytest.skip("this browser has no WebGL, so the viewer cannot render")
            page.wait_for_function(f"() => window.FastMDXMoleculeViewer && {state}.model")
            page.click("#sequence-strip > summary")
            page.click("#seq-0")
            page.wait_for_function(f"() => {state}.selection?.atoms?.length")
            chosen = page.evaluate(f"() => {state}.selection.atoms.slice()")
            hooks.click(page, resi=3, atom="CA", chain="A")
            marked = page.wait_for_function(
                "() => { const on = [...document.querySelectorAll('#seq-scroll [aria-selected=true]')];"
                " return on.length === 1 && on[0].dataset.k !== '0' && on[0].dataset.k; }"
            ).json_value()
            browser.close()
    finally:
        session.server.shutdown()
    assert sorted(chosen) == residues[("A", 1)], chosen
    assert marked == "2"
