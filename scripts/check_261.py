"""Look through studies made by FastMDXplora 2.6.1 for what 2.6.2 corrects.

    python check_261.py FOLDER        (the folder that holds your studies)

It reads records only and changes nothing. Each line it prints has the number
of a row in "From 2.6.1 to 2.6.2" (docs/upgrading.md), which says what to do.
Run it with the Python that has FastMDXplora installed: it needs PyYAML.
"""
import hashlib
import json
import os
import re
import shlex
import sys
import zipfile

import yaml

CV = {"collective_variable", "selection", "site_selection", "bilayer_selection",
      "axis_selection", "ligand_resname", "ligand_name", "select_atoms",
      "select_atoms_a", "select_atoms_b", "selection_a", "selection_b",
      "q_cutoff", "q_beta", "q_lambda", "q_min_seq_separation", "coordination_r0"}
HILLS = {"height_kjmol", "pace_steps", "bias_factor"}
ONE = CV | HILLS | {"sigma", "walls", "funnel", "unbounded", "variables"}
IN_A_VARIABLE = CV | {"sigma", "walls", "unbounded"}
STEERED = CV | {"to", "from", "force_constant", "steps", "sigma"}
INSIDE = {"walls": {"upper", "lower", "kappa"},
          "funnel": {"axis_selection", "alpha_rad", "switch_distance_nm",
                     "cylinder_radius_nm", "kappa"}}
#: The longest value, in nm, that each analysis length is taken at now.
LONGEST = {("sasa", "probe_radius"): 1.0, ("hbonds", "distance_cutoff"): 1.0,
           ("pl_contacts", "cutoff"): 2.0, ("qvalue", "cutoff"): 2.0,
           ("water_sites", "cutoff_nm"): 2.0, ("water_sites", "eps_nm"): 1.0}
#: What 2.6.2 writes on a bundle that names nobody.
NAMES_NOBODY = (b"FastMDXplora project bundle, 2", b"FastMDXplora data deposit, 2")


def load(path, how=json.load):
    """The record at ``path`` as a mapping, empty where it cannot be read."""
    try:
        with open(path, encoding="utf-8") as opened:
            found = how(opened)
    except Exception:  # noqa: BLE001 - a record that cannot be read, however
        return {}
    return found if isinstance(found, dict) else {}


def inside(holder, *names):
    """``holder[a][b]...`` as a mapping, empty where one of them is not."""
    for name in names:
        holder = holder.get(name) if isinstance(holder, dict) else None
    return holder if isinstance(holder, dict) else {}


def same(one, other):
    """Whether two files hold the same bytes."""
    if os.path.getsize(one) != os.path.getsize(other):
        return False
    sums = []
    for path in (one, other):
        digest = hashlib.sha256()
        with open(path, "rb") as opened:
            for piece in iter(lambda: opened.read(1 << 20), b""):
                digest.update(piece)
        sums.append(digest.digest())
    return sums[0] == sums[1]


def not_used(block, kind):
    """The settings of a biased block that no run used, each by its place:
    ``height``, ``walls.kappaa``, ``variables[1].pace_steps``."""
    if not isinstance(block, dict):
        return []
    entries = block.get("variables") if kind == "metadynamics" else None
    pair = isinstance(entries, list) and len(entries) > 0
    takes = {"metadynamics": HILLS | {"variables"} if pair else ONE, "steered": STEERED,
             "first": IN_A_VARIABLE | HILLS, "later": IN_A_VARIABLE}[kind]
    wrong = [str(key) for key in block if key not in takes]
    if pair:
        first = entries[0] if isinstance(entries[0], dict) else {}
        wrong += [key for key in sorted(HILLS) if key in block and key in first]
        for i, entry in enumerate(entries):
            wrong += [f"variables[{i}].{key}" for key in
                      not_used(entry, "later" if i else "first")]
    for name, known in INSIDE.items():
        if isinstance(block.get(name), dict) and name not in wrong:
            wrong += [f"{name}.{key}" for key in block[name] if key not in known]
    return wrong


def made_by_an_earlier(manifest, batch):
    """Which of a study's phases an earlier version than 2.6.2 ran: each has
    the version that ran it, since a phase can be run again by a later one."""
    def earlier(version):
        found = re.match(r"(\d+)\.(\d+)\.(\d+)", str(version or ""))
        return not found or tuple(map(int, found.groups())) < (2, 6, 2)

    whole = earlier(manifest.get("version") or batch.get("version"))
    ran = {phase.get("name"): inside(phase, "produced_by").get("version")
           for phase in manifest.get("phases") or [] if isinstance(phase, dict)}
    return {name for name in ("setup", "simulation", "analysis", "report")
            if (earlier(ran[name]) if ran.get(name) else whole)}


def names_somebody(path):
    """What an archive holds, where it was written before 2.6.2; else None."""
    try:
        with zipfile.ZipFile(path) as archive:
            return None if archive.comment in NAMES_NOBODY else archive.namelist()
    except (OSError, zipfile.BadZipFile):
        return None


def differ(one, other):
    """Whether two recorded settings are both given and not the same."""
    if one is None or other is None:
        return False
    try:
        return abs(float(one) - float(other)) > 1e-9
    except (TypeError, ValueError):
        return str(one) != str(other)


def look(study):
    """What there is to say of the study, or the run of one, in ``study``."""
    def at(*names):
        return os.path.join(study, *names)

    said = []
    config = load(at("resolved_config.yml"), yaml.safe_load)
    manifest = load(at("manifest.json"))
    batch = load(at("batch_manifest.json"))
    earlier = made_by_an_earlier(manifest, batch)
    own_blocks = [inside(entry, "simulation") for entry in config.get("systems") or []
                  if isinstance(entry, dict)]
    shared = inside(config, "simulation")
    blocks = [shared, *own_blocks]
    ran = load(at("simulation", "simulation_parameters.json"))
    ran_with = inside(ran, "parameters")
    setup = load(at("setup", "setup_parameters.json"))
    runs = [os.path.join(at("runs"), name) for name in
            (sorted(os.listdir(at("runs"))) if os.path.isdir(at("runs")) else [])
            if os.path.isdir(at("runs", name))]

    # 1. A modified residue in a chain: an ATOM's backbone, written as HETATM.
    atoms = {}
    if setup and "setup" in earlier and os.path.exists(at("setup", "input.pdb")):
        with open(at("setup", "input.pdb"), encoding="utf-8", errors="replace") as opened:
            for line in opened:
                if line.startswith("HETATM"):
                    residue = (line[17:20].strip(), line[21].strip(), line[22:27].strip())
                    atoms.setdefault(residue, set()).add(line[12:16].strip())
    modified = [f"{name} {chain}{number}" for (name, chain, number), held in atoms.items()
                if {"N", "CA", "C"} <= held]
    if modified:
        said.append("1. modified residues in the structure, which setup may have removed: "
                    + ", ".join(modified[:8]) + (" ..." if len(modified) > 8 else ""))

    # 2. A supplied ligand started where its file has it, the deposited one removed.
    poses = [pose for pose in setup.get("ligand_poses") or []
             if isinstance(pose, dict) and pose.get("pose") == "file"]
    prepared = inside(setup, "parameters")
    if "setup" in earlier and poses and prepared.get("ligand_pose") in (None, "auto"):
        try:
            with open(at("fastmdxplora.log"), encoding="utf-8", errors="replace") as opened:
                log = opened.read()
        except OSError:
            log = ""
        if "Removed heterogens:" in log:
            removed = log.split("Removed heterogens:")[1].split("\n")[0].split(".")[0].strip()
            said.append(f"2. ligand {', '.join(str(pose.get('name')) for pose in poses)} started at "
                        f"the coordinates in its file; removed from the structure: {removed}")

    if "simulation" in earlier:
        # 3. A setting that a biased block does not have.
        for block in blocks:
            for kind in ("metadynamics", "steered"):
                wrong = not_used(block.get(kind), kind)
                if wrong:
                    said.append(f"3. {kind} was given {', '.join(wrong)}, which no run used: "
                                "simulation/plumed.dat says what ran")

        # 4. Another pressure than the one given in atm.
        atm = next((block["pressure_atm"] for block in reversed([ran_with, *blocks])
                    if block.get("pressure_atm") is not None), None)
        used = ran.get("pressure_bar_used")
        if atm is not None and used is not None and differ(round(float(atm) * 1.01325, 3),
                                                           round(float(used), 3)):
            said.append(f"4. given {atm} atm ({float(atm) * 1.01325:.4f} bar); ran at {used} bar")

    # 5 and 6. An umbrella's windows, and a sweep over them.
    windows = any(isinstance(block.get("umbrella"), dict) for block in blocks)
    seeded = [run for run in runs if "simulation" in made_by_an_earlier(
        load(os.path.join(run, "manifest.json")), {})]
    named = next((block["setup_from"] for block in blocks if block.get("setup_from")), None)
    if (windows and seeded and os.path.exists(at("seeds", "seeds.json")) and named
            and not re.search(r"(^|/)seeds/window-\d+/?$", str(named).replace("\\", "/"))):
        said.append(f"5. a pull made the windows' starts, and every window began from {named}. Run "
                    f"again: fastmdx explore -c {shlex.quote(at('resolved_config.yml'))} "
                    f"--output {shlex.quote(study)} "
                    f"--rerun-window {' '.join(windows_of(runs))}")
    curve = load(at("pmf.json"))
    sweep = {axis: values for axis, values in inside(config, "sweep").items()
             if isinstance(values, list) and len(values) > 1}
    if windows and sweep and curve.get("pmf"):
        said.append(f"6. one free energy for a sweep of {', '.join(sweep)}: it is the last value's")

    # 7 and 8. No thermostat; a checkpoint of constant pressure at constant volume.
    if "simulation" in earlier and ran.get("n_production_frames"):
        if ran_with.get("friction_per_ps") == 0:
            said.append("7. it ran with no thermostat (friction_per_ps 0)")
        resumed = str(ran_with.get("resume_from") or "")
        if (resumed.endswith(".chk") and not ran_with.get("ensemble")
                and str(shared.get("ensemble")).lower() == "nvt"):
            said.append(f"8. it went on from {resumed} at constant volume, with no `ensemble` given: "
                        "right only where that run was at constant volume too")

    # 9. Analyzed from another study's trajectory, by whichever version.
    read = load(at("analysis", "analysis_manifest.json")).get("trajectory_input")
    own = [path for path in (at("joined", "production.dcd"), at("simulation", "production.dcd"))
           if os.path.exists(path)]
    if (read and own and os.path.isabs(str(read)) and os.path.isfile(read)
            and not os.path.realpath(read).startswith(os.path.realpath(study) + os.sep)
            and not any(same(read, path) for path in own)):
        said.append(f"9. analyzed from {read}: another study's trajectory, unless this one was "
                    f"copied. Analyze again: fastmdx analyze --output {shlex.quote(study)} --rerun "
                    f"--trajectory {shlex.quote(own[0])}")

    # 10 to 12. A free energy surface, reweighted averages; an umbrella's curve.
    if "analysis" in earlier and os.path.exists(at("simulation", "HILLS")):
        said.append("10. metadynamics: its surface and its reweighted averages change when it is "
                    "analyzed again")
    if "analysis" in earlier and windows and curve.get("pmf") and not sweep:
        at_kelvin = [inside(load(os.path.join(run, "simulation", "simulation_parameters.json")),
                            "parameters").get("temperature_K") for run in runs]
        other = next((kelvin for kelvin in at_kelvin
                      if differ(kelvin, curve.get("temperature_K"))), None)
        said.append(f"11. the windows ran at {other} K and the free energy is of "
                    f"{curve.get('temperature_K')} K: analyze it again" if other is not None else
                    "12. umbrella sampling: the zero of its curve may move when it is analyzed again")

    if "analysis" in earlier:
        # 13. A coordination number counted within a cutoff read from g(r).
        shell = inside(load(at("analysis", "coordination_number", "options.json")),
                       "findings", "shell")
        if shell.get("cutoff_from_rdf_nm") is not None:
            said.append("13. coordination number counted within "
                        f"{float(shell['cutoff_from_rdf_nm']):.3f} nm, read from g(r)")

        # 14. A length given in angstrom.
        options = inside(config, "analysis", "options")
        for (analysis, name), longest in LONGEST.items():
            value = inside(options, analysis).get(name)
            if isinstance(value, (int, float)) and value > longest:
                said.append(f"14. {analysis}.{name}: {value} was read as {value} nm")

        # 15. A ligand's charge guessed, where setup was given its file.
        chemistry = inside(load(at("analysis", "pl_interactions", "options.json")),
                           "findings", "ligand_chemistry")
        if chemistry.get("source") == "perceived" and prepared.get("ligand"):
            said.append(f"15. the bonds of {chemistry.get('resname')} were guessed, its charge as "
                        f"{chemistry.get('formal_charge')}, though setup was given {prepared['ligand']}")

    # 16. The record against what ran.
    wrong = [f"{name} {ran_as.get(name)}, recorded as {says.get(name)}"
             for ran_as, says, names in (
                 (ran_with, shared, ("temperature_K", "friction_per_ps", "timestep_fs",
                                     "pressure_bar", "hydrogen_mass_amu")),
                 (prepared, inside(config, "setup"), ("ph", "ion_concentration_M", "water_model",
                                                      "forcefield", "box_shape")))
             for name in names if differ(ran_as.get(name), says.get(name))]
    if wrong and not any(own_blocks):
        said.append(f"16. it ran with {'; '.join(wrong)} in resolved_config.yml")

    # 18. What is the person's alone, in what was made to be given away.
    for name in archives(study):
        held = names_somebody(at(name))
        if held is None:
            continue
        private = [what for what, there in (
            ("your conversations with the Agent",
             any(re.search(r"(^|/)agent/conversations", one) for one in held)),
            ("your tags and note",
             any(one.split("/")[-1] == "study_tags.json" for one in held))) if there]
        said.append(f"18. {name} names your home folder and your computer"
                    + (f", and holds {' and '.join(private)}" if private else ""))
    return said


def windows_of(runs):
    """The numbers of an umbrella's windows, from the names of its runs."""
    found = (re.match(r"window-(\d+)", os.path.basename(run)) for run in runs)
    return [str(number) for number in sorted({int(one[1]) for one in found if one})]


def archives(study):
    """The bundle of a study's report, and its data deposits."""
    found = ["report/project_bundle.zip"]
    deposits = os.path.join(study, "deposit")
    if os.path.isdir(deposits):
        found += [f"deposit/{name}" for name in sorted(os.listdir(deposits)) if name.endswith(".zip")]
    return found


def unreadable(study):
    """The records of a study that are there and cannot be read."""
    return [name for name, how in (("resolved_config.yml", yaml.safe_load),
                                   ("manifest.json", json.load))
            if os.path.exists(os.path.join(study, name))
            and not load(os.path.join(study, name), how)]


#: Rows that only say what a bundle holds: said last, in one line each.
LAST = "18. "


def main():
    for stream in (sys.stdout, sys.stderr):  # a folder's name, whatever the console holds
        stream.reconfigure(errors="backslashreplace")
    if len(sys.argv) != 2 or sys.argv[1] in ("-h", "--help"):
        print(__doc__.strip())
        return 2
    top = sys.argv[1]
    if not os.path.isdir(top):
        print(f"{top} is not a folder.", file=sys.stderr)
        return 2
    read, named, given, failed = 0, 0, [], []
    for root, folders, files in os.walk(top, onerror=lambda wrong: failed.append(str(wrong))):
        folders[:] = sorted(name for name in folders
                            if name not in ("previous", "superseded") and not name.startswith("."))
        if not ("resolved_config.yml" in files or {"setup", "analysis"} & set(folders)):
            continue
        read += 1
        try:
            said = look(root)
        except Exception as wrong:  # noqa: BLE001 - one odd record hides no other study
            said = []
            failed.append(f"{root}: {type(wrong).__name__}: {wrong}")
        failed += [os.path.join(root, name) for name in unreadable(root)]
        given += [f"{root}: {one[len(LAST):]}" for one in said if one.startswith(LAST)]
        said = [one for one in said if not one.startswith(LAST)]
        if said:
            named += 1
            print("\n    ".join([root, *said]))
    if given:
        print("\n18. Before you give one of these to somebody, make it again:")
        print("\n".join(f"    {one}" for one in given))
    if failed:
        print("\nNot read:")
        print("\n".join(f"    {one}" for one in failed))
    print(f"\n{read} studies and runs of studies read, {named} with something to look at. The rows "
          "are in docs/upgrading.md: 1 to 8 are run again, 9 to 15 analyzed again.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
