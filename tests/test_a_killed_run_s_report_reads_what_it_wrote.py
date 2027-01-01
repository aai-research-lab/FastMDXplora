"""A run killed in production wrote no `simulation_parameters.json`. Its report said
that its parameters, its length and its target temperature were not recorded, beside a
Config and rows of energies that give them."""

from __future__ import annotations

import numpy as np

from fastmdxplora.report import document


def _killed(root):
    (root / "simulation").mkdir(parents=True)
    (root / "setup").mkdir()
    (root / "setup" / "setup_parameters.json").write_text('{"n_atoms_solvated": 1000}')
    (root / "resolved_config.yml").write_text(
        "simulation:\n  temperature_K: 310.0\n  timestep_fs: 2.0\n  plumed: null\n")
    rng = np.random.default_rng(2)
    rows = "".join(f"{10 + 0.02 * i:.3f},{-29000 + 60 * rng.standard_normal():.2f},"
                   f"{310 + 4 * rng.standard_normal():.2f}\n" for i in range(200))
    (root / "simulation" / "energy.csv").write_text(
        '"Time (ps)","Potential Energy (kJ/mole)","Temperature (K)"\n' + rows)
    return root


def test_its_length_and_temperature_are_read(tmp_path) -> None:
    judged = document._assess_this_run(_killed(tmp_path))
    details = {check["check"]: check["detail"] for check in judged["checks"]}
    assert "not recorded" not in details["energy"] + details["temperature"]


def test_its_settings_are_its_config_s(tmp_path) -> None:
    said = document._methods_section(
        _killed(tmp_path), document.PhaseContext(simulation_present=True)).replace("\\", "")
    assert "stopped before it recorded what it ran with. Its Config gave:" in said
    assert "**temperature_K**: `310.0`" in said and "plumed" not in said
    assert "parameters were not recorded" not in said
    # What the Config leaves to the run, as a run that ended lists it.
    assert "**ensemble**: `npt`" in said and "**pressure_bar**: `1.0`" in said


def test_the_first_piece_s_energies_are_said_to_be_its_own(tmp_path, monkeypatch) -> None:
    """Killed, carried on and killed again: "16 ps in 2 pieces" stood beside a
    convergence of the first piece's 12."""
    from fastmdxplora.simulation import resume

    root = _killed(tmp_path)
    assert "of the first piece alone" not in document._convergence_section(root)
    monkeypatch.setattr(resume, "extended_production", lambda study: (0.016, 2))
    said = document._convergence_section(root)
    assert "ran in 2 pieces" in said and "of the first piece alone" in said
