"""Setup pipeline: prepare a simulation-ready system.

This module's public surface is the :func:`run` function called by the
FastMDXplora orchestrator. Starting in v0.2.0 it performs the full
chemistry pipeline:

  1. Resolve input form: file path, PDB ID (4 chars), or sequence.
  2. For a PDB ID, fetch the structure from RCSB.
  3. Run PDBFixer to repair missing residues/atoms and add hydrogens
     at the requested pH (see :func:`fastmdxplora.setup.pdbfix.fix_pdb_with_pdbfixer`).
  4. Solvate, ionize, parameterize with OpenMM and serialize the
     resulting ``System`` + ``State`` XMLs plus a topology PDB
     (see :func:`fastmdxplora.setup.prepare.prepare_system`).

Defaults are sensible general-purpose settings so users
between the two tools see consistent parameterization.

Graceful degradation
--------------------
PDBFixer and OpenMM are conda-forge-only packages in the optional
``[setup]`` extras. When they are not installed, this module still
classifies the input, writes the parameters manifest, and reserves the
canonical artifact paths. It records the ImportError in the manifest
and emits a presenter warning so users see exactly what is missing.
"""

from __future__ import annotations

import json
import os
import re
import shutil
import time
from contextvars import ContextVar
from pathlib import Path
from typing import TYPE_CHECKING, Any

from fastmdxplora.dependencies import dependency_error_message, missing_dependencies
from fastmdxplora.config.schema import SETUP
from fastmdxplora.provenance import structure_provenance
from fastmdxplora.utils.logging import get_logger
from fastmdxplora.refusals import StudyError
from fastmdxplora.refusals import MissingPathError

if TYPE_CHECKING:
    from fastmdxplora.orchestrator import FastMDXplora

logger = get_logger("setup")

#: The recorder of this preparation, where `setup.preparation_audit` asks for
#: one (`setup/audit.py`); read by the repair however deep it is called, so
#: it never rides in the parameters the manifest records.
_RECORDER: ContextVar[Any] = ContextVar("preparation_recorder", default=None)


# Default parameters. The CHARMM36 + CHARMM36 water choice matches
# sensible protein-only defaults so users
# between the two tools see identical out-of-the-box parameterization.
#: What each option starts as, read from the schema that declares it.
#: This was a second copy of those values, and the two drifted: the pH
#: default was 7.4 in the schema and 7.0 here. There is one declaration
#: now, and a phase reads it rather than restating it.
DEFAULTS: dict[str, Any] = SETUP.defaults()


def _starting_temperature(params: dict[str, Any], orchestrator: Any) -> float:
    """`setup.temperature_K`, or the run's simulation temperature when unset.

    A study fills it before setup runs; setup called directly through Python
    may not have, and is told what it gets.
    """
    if params.get("temperature_K") is not None:
        return float(params["temperature_K"])
    options = getattr(orchestrator, "options", None) or {}
    given = (options.get("simulation") or {}).get("temperature_K")
    if given is not None:
        logger.info("Starting velocities at %s K, the simulation temperature: "
                    "setup.temperature_K is not set.", float(given))
        return float(given)
    logger.info("Starting velocities at 300 K: neither setup.temperature_K "
                "nor simulation.temperature_K is set.")
    return 300.0


def _the_list_is_the_name(name: Any, xmls: Any) -> bool:
    """Whether a raw force-field list is exactly what a named one resolves to."""
    from fastmdxplora.setup.forcefields import resolve_forcefield

    try:
        return list(resolve_forcefield(str(name)).xmls) == [str(x) for x in xmls]
    except Exception:  # noqa: BLE001 - an unknown name is refused below
        return False


def _files_of(name: Any) -> tuple[str, ...]:
    from fastmdxplora.setup.forcefields import resolve_forcefield

    return tuple(resolve_forcefield(str(name)).xmls)


def _the_list_was_the_name(name: Any, xmls: Any) -> bool:
    """Whether a raw force-field list is what a named one resolved to in an
    earlier release: a study prepared then, carried on."""
    from fastmdxplora.setup.forcefields import resolve_forcefield

    try:
        given = tuple(str(x) for x in xmls)
        return given in resolve_forcefield(str(name)).earlier_xmls
    except Exception:  # noqa: BLE001 - an unknown name is refused below
        return False


def _classify_input(system: str | None) -> str:
    """Return one of ``{"pdb_file", "pdb_id", "sequence"}``.

    Heuristics:
      - existing path with .pdb / .cif extension -> pdb_file
      - 4-character alphanumeric string -> pdb_id
      - longer alphabetic-only string -> sequence
    """
    if system is None:
        raise StudyError("setup phase requires a system input", code="config.option.conflicting")

    p = Path(system)
    structure_suffixes = {".pdb", ".cif", ".pdbx"}
    if p.suffix.lower() in structure_suffixes:
        if p.exists():
            return "pdb_file"
        # Named a structure file and there is none. Falling through to the
        # message below told the author to supply a .pdb, which is what they
        # had just supplied -- so a path typed one directory off read as a
        # complaint about the file type. The path is relative to where the
        # command was run, not to the config that names it, and saying so is
        # most of the fix.
        raise MissingPathError(
            f"No structure at {system!r}. The path is read from where "
            f"fastmdx was run ({Path.cwd()}), not from the config file that "
            "names it, so a config beside a structure still needs the path "
            "written from the working directory.", code="environment.path.not_found")
    if len(system) == 4 and system.isalnum():
        return "pdb_id"
    if system.isalpha():
        return "sequence"
    raise StudyError(
        f"Could not classify system input {system!r}. Expected the path to a "
        ".pdb, .cif or .pdbx file, or a 4-character PDB ID.\n\n"
        # A one-letter sequence is recognised below and then refused, because
        # building a structure from one needs a predictor this software does
        # not carry. Listing it here as an accepted form -- which this message
        # used to do -- sends somebody to try it, and it also found its way
        # into a manuscript describing the software.
        "A one-letter amino-acid sequence is recognised but cannot yet be "
        "built into a structure; predict one first and pass the file."
    , code="setup.input.unrecognised")


#: The waits before each try after the first, in seconds. RCSB dropped one
#: connection in the nightly validation on 2.6.0 (6B73, setup over in 0.1 s,
#: as the fetch was made once); a request that drops is now made again
#: before the study stops on it.
_FETCH_WAITS_S = (2.0, 8.0)
_sleep = time.sleep


def _passes(exc: BaseException) -> bool:
    """Whether a failed request is one that a later try can get past: the
    connection reset, aborted or cut off once it was made, the transfer cut
    short, or the service busy (429) or failing (5xx). Not a name that does
    not resolve, no route, a connection refused or never answered (a
    firewalled cluster node times out this way, and would wait out every
    try), or an entry that is not there."""
    import http.client
    import ssl
    import urllib.error

    if isinstance(exc, urllib.error.HTTPError):
        return exc.code == 429 or exc.code >= 500
    if isinstance(exc, (urllib.error.ContentTooShortError, http.client.HTTPException)):
        return True
    if isinstance(exc, urllib.error.URLError):
        # Raised while connecting or sending: a timeout there is a request
        # nothing answered, and is not tried again.
        reason = exc.reason
        if isinstance(reason, TimeoutError):
            return False
    else:
        reason = exc
    if isinstance(reason, ConnectionRefusedError):
        return False
    return isinstance(reason, (ConnectionError, TimeoutError, ssl.SSLEOFError))


#: How long a fetch waits on RCSB to connect, or to send more once it has,
#: in seconds. `urlretrieve` takes no timeout, so a connection that stalled
#: rather than dropped held setup for as long as the socket stayed open,
#: and the read timeout `_passes` tries again was never raised.
_FETCH_TIMEOUT_S = 60.0


def _download(url: str, dest: Path) -> None:
    """Fetch ``url`` to ``dest`` once, as `urlretrieve` does, but with a
    timeout: a connect that times out is raised as a `URLError`, a read
    that does as a bare `TimeoutError`, and a body shorter than its
    `Content-Length` as a `ContentTooShortError`."""
    import urllib.error
    import urllib.request

    with urllib.request.urlopen(url, timeout=_FETCH_TIMEOUT_S) as answer, \
            open(dest, "wb") as out:  # noqa: S310 -- trusted URL
        shutil.copyfileobj(answer, out)
        written = out.tell()
        said = answer.headers.get("Content-Length")
    try:
        expected = int(said) if said is not None else None
    except ValueError:
        expected = None
    if expected is not None and written < expected:
        raise urllib.error.ContentTooShortError(
            f"retrieval incomplete: got only {written} out of {expected} bytes", None)


def _retrieve(url: str, dest: Path) -> None:
    """Fetch ``url`` to ``dest``, tried again while the failure is one that
    passes; the last failure is raised, and nothing is left at ``dest``."""
    import http.client

    for wait in (*_FETCH_WAITS_S, None):
        try:
            _download(url, dest)
            return
        except (OSError, http.client.HTTPException) as exc:
            try:
                dest.unlink(missing_ok=True)
            except OSError:
                pass
            if wait is None or not _passes(exc):
                raise
            logger.info("The request to RCSB failed (%s); trying again in %.0f s", exc, wait)
            _sleep(wait)


#: What Python says where an HTTPS proxy does not open the way.
_PROXY_ANSWERED = re.compile(r"Tunnel connection failed: (\d+)")


def _step_of(exc: BaseException) -> dict[str, str]:
    """The step a proxy asks for, as the refusal's own: waiting does not
    change its answer, and "once the service answers again" was the fix."""
    proxy = _PROXY_ANSWERED.search(str(exc))
    if not proxy or proxy.group(1) >= "500":
        return {}
    return {"step": "Give the proxy its name and password in its address (`https_proxy`), "
                    "as your site says." if proxy.group(1) == "407" else
                    "Ask for the proxy on the way out to let files.rcsb.org through."}


def _not_fetched(pdb_id: str, url: str, exc: BaseException) -> str:
    """What a study is told of a fetch that failed, by what failed."""
    proxy = _PROXY_ANSWERED.search(str(exc))
    if proxy:
        did, then = {
            "407": ("asks for a name and password",
                    "Give them in the proxy's address (`https_proxy`), as your site says"),
            "403": ("refused it", "Ask for it to let files.rcsb.org through"),
        }.get(proxy.group(1), ("could not reach it", "Carry the study on later")
              if proxy.group(1) >= "500" else
              ("did not let it through", "Ask for it to let files.rcsb.org through"))
        said = (f"Could not fetch {pdb_id.upper()} from RCSB: the proxy on the way out "
                f"{did} ({getattr(exc, 'reason', exc)}).\n\n{then}, or fetch the structure on "
                "a machine that reaches RCSB and pass the file:\n\n")
    elif _passes(exc):
        said = (f"Could not fetch {pdb_id.upper()} from RCSB in "
                f"{len(_FETCH_WAITS_S) + 1} tries: {exc}.\n\n"
                "Each time the connection was dropped or went quiet, or "
                "RCSB answered that it could not serve the file. Carry the "
                "study on later, or fetch the structure on a machine that "
                "reaches RCSB and pass the file:\n\n")
    else:
        # A machine with no route out raises this as `[Errno -3] Temporary
        # failure in name resolution`, which is Python's words for a
        # situation the reader can act on and cannot act on from that
        # sentence. Clusters are commonly airgapped and this is the first
        # thing a run does there, so it is worth saying plainly.
        said = (f"Could not fetch {pdb_id.upper()} from RCSB: {exc}.\n\n"
                "Where the machine has no route to the internet -- a cluster "
                "compute node, commonly -- fetch the structure somewhere that "
                "does and pass the file:\n\n")
    return said + _as_a_file(url)


def _refused(url: str, exc: BaseException) -> str:
    """What a study is told where the answer was a refusal: a site's proxy
    gives one (403) for an address it does not let out."""
    return (f"RCSB refused {url}: {exc}.\n\nA proxy on the way out can answer so in its "
            "place. Fetch the structure on a machine that reaches RCSB and pass the "
            f"file:\n\n{_as_a_file(url)}")


def _as_a_file(url: str) -> str:
    return (f"    curl -O {url}\n\n"
            "then name it in place of the identifier. The path is read from "
            "where fastmdx was run.")


def _fetch_pdb_from_rcsb(pdb_id: str, dest: Path) -> Path:
    """Fetch ``{pdb_id}.pdb``, or its mmCIF read as PDB, from RCSB to
    ``dest``, trying again a failure that passes; raises StudyError."""
    import http.client
    import urllib.error

    url = f"https://files.rcsb.org/download/{pdb_id.upper()}.pdb"
    logger.info("Fetching PDB from RCSB: %s", url)
    dest.parent.mkdir(parents=True, exist_ok=True)
    try:
        _retrieve(url, dest)
    except urllib.error.HTTPError as exc:
        if exc.code != 404:
            if _passes(exc):
                raise StudyError(_not_fetched(pdb_id, url, exc),
                                 code="environment.service.unreachable", url=url) from exc
            raise StudyError(_refused(url, exc),
                             code="environment.service.unreachable", url=url) from exc
        # Entries too large for the PDB format are deposited as mmCIF only.
        cif_url = f"https://files.rcsb.org/download/{pdb_id.upper()}.cif"
        logger.info("RCSB has no PDB-format file for %s; fetching %s", pdb_id.upper(), cif_url)
        # Beside the file asked for, by its name (input.cif for setup's
        # input.pdb), so two entries fetched at once keep apart.
        cif = dest.with_suffix(".cif")
        try:
            _retrieve(cif_url, cif)
        except urllib.error.HTTPError as cif_exc:
            if _passes(cif_exc):
                raise StudyError(_not_fetched(pdb_id, cif_url, cif_exc),
                                 code="environment.service.unreachable", url=cif_url) from cif_exc
            if cif_exc.code != 404:
                raise StudyError(_refused(cif_url, cif_exc),
                                 code="environment.service.unreachable", url=cif_url) from cif_exc
            raise StudyError(f"Could not fetch {pdb_id.upper()} from RCSB as PDB or mmCIF: "
                             f"{cif_exc}.", code="environment.service.unreachable") from cif_exc
        except (OSError, http.client.HTTPException) as cif_exc:
            raise StudyError(_not_fetched(pdb_id, cif_url, cif_exc),
                             code="environment.service.unreachable", url=cif_url,
                             **_step_of(cif_exc)) from cif_exc
        _write_mmcif_as_pdb(cif, dest)
    except (OSError, http.client.HTTPException) as exc:
        raise StudyError(_not_fetched(pdb_id, url, exc), code="environment.service.unreachable",
                         url=url, **_step_of(exc)) from exc
    return dest


def _write_mmcif_as_pdb(cif: Path, target: Path) -> Path:
    from fastmdxplora.setup.mmcif import to_pdb_lines

    target.write_text("\n".join(to_pdb_lines(cif)) + "\n", encoding="utf-8")
    logger.info("Read %s as mmCIF and wrote its records as PDB to %s", cif.name, target.name)
    return target


#: Where each record type carries its chain identifiers, by column, from the
#: PDB format specification. Records naming a chain that was dropped describe
#: a structure the file no longer holds.
_CHAIN_COLUMNS = {
    "HELIX": (19, 31),
    "SHEET": (21, 32),
    "SSBOND": (15, 29),
    "LINK": (21, 51),
}

#: How near a heterogen has to come to a kept chain to be kept with it.
#: A ligand in a binding site is within a couple of Angstroms of the residues
#: that hold it; 5 A also catches one sitting in a shallow surface pocket
#: without reaching across to a neighbour that was not selected.
_LIGAND_KEEP_DISTANCE_NM = 0.5


def _the_chains_to_simulate(orchestrator: Any, input_pdb: Path, input_form: str,
                            params: dict[str, Any], *, presenter: Any = None) -> Path:
    """The chains named, or else the biological assembly the file declares.

    Named chains are the person's choice and always win. Otherwise the
    depositors' assembly is used where the file declares one: every chain
    was simulated before, so 1AKE ran as both copies of a monomer and 1HHO
    as half a tetramer. The choice is recorded for the setup record.
    """
    if params.get("chains"):
        return _select_chains(input_pdb, params["chains"], presenter=presenter)
    if input_form not in ("pdb_id", "pdb_file"):
        return input_pdb
    from fastmdxplora.setup.assembly import choose_assembly, say_the_choice

    choice = choose_assembly(input_pdb, select=_select_chains)
    if choice is None:
        return input_pdb
    orchestrator._assembly = choice.record()
    say_the_choice(choice)
    if choice.keep:
        input_pdb = _select_chains(input_pdb, choice.keep, presenter=presenter)
    if choice.chosen.generated:
        # The rest of the molecule, from the operators the depositors gave:
        # 1HHO holds half a haemoglobin and 1STP a quarter of streptavidin.
        from fastmdxplora.setup.assembly import build_assembly

        input_pdb, copies = build_assembly(input_pdb, choice.chosen, _CHAIN_COLUMNS)
        orchestrator._assembly["built_chains"] = copies
        logger.info(
            "Built assembly %d from its %d symmetry operators: %s.",
            choice.chosen.number, choice.chosen.copies,
            "; ".join(f"chain {source} as {', '.join(targets)}"
                      for source, targets in copies.items()))
    return input_pdb


def _with_opm_s_thickness(membrane: dict[str, Any] | None,
                          opm: dict[str, Any] | None) -> dict[str, Any] | None:
    """The bilayer record, with the hydrophobic thickness OPM published."""
    if not membrane or not opm or not opm.get("half_thickness_nm"):
        return membrane
    return {**membrane,
            "opm_hydrophobic_thickness_nm": round(2 * float(opm["half_thickness_nm"]), 2)}


def _take_out_opm_markers(input_pdb: Path) -> dict[str, Any] | None:
    """Remove the `DUM` pseudo-atoms an OPM file marks its membrane with.

    Returns what the file said -- how many markers, and the half-thickness
    from its header -- or None where it is not an OPM file. Only a file
    that has the markers is rewritten.
    """
    path = Path(input_pdb)
    try:
        lines = path.read_text(encoding="utf-8", errors="ignore").splitlines(keepends=True)
    except OSError:
        return None
    markers = [i for i, line in enumerate(lines)
               if line.startswith(("HETATM", "ATOM")) and line[17:20].strip() == "DUM"]
    if not markers:
        return None
    half = None
    for line in lines[:20]:
        if "1/2 of bilayer thickness" in line:
            try:
                half = float(line.split(":")[-1].split()[0]) / 10.0
            except (ValueError, IndexError):
                half = None
    serials = {lines[i][6:11].strip() for i in markers}
    dropped = set(markers)
    kept = [line for i, line in enumerate(lines)
            if i not in dropped
            and not (line.startswith("CONECT")
                     and any(line[j:j + 5].strip() in serials
                             for j in range(6, min(len(line), 31), 5)))]
    path.write_text("".join(kept), encoding="utf-8")
    return {"markers": len(markers), "half_thickness_nm": half}


def _select_chains(
    input_pdb: Path, chains: str | list[str], *, presenter: Any = None,
    quiet: bool = False,
) -> Path:
    """Keep only the named chains, and the heterogens that belong to them.

    A deposited entry is what crystallography or cryo-EM produced, not what
    anyone means to simulate. 5WYZ holds a biological dimer and both copies
    are wanted; 6B73 holds two copies of a receptor-G protein complex whose
    two-fold is not perpendicular to the membrane, so both together cannot be
    embedded and one alone can. Without a way to say which chains, the only
    options were all of them or a hand-edited file.

    Heterogens are kept by proximity rather than by their own chain ID. An
    entry is free to number a ligand into a chain of its own, so matching IDs
    would drop the ligand out of a kept binding site and the run would go on
    without it -- a wrong answer that completes, which is the worst kind.
    """
    import numpy as np

    # Split every element, not just a bare string. The field is declared a
    # list, so `--setup-chains A,C` arrives as ["A,C"] -- one element holding
    # two names -- while a config's `chains: [A, C]` arrives as two. Handling
    # only the outer shape read "A,C" as a single chain and refused a
    # structure that has both.
    given = [chains] if isinstance(chains, str) else list(chains or [])
    wanted = {
        part.strip()
        for element in given
        for part in str(element).replace(" ", ",").split(",")
        if part.strip()
    }
    if not wanted:
        return input_pdb

    lines = input_pdb.read_text(encoding="utf-8").splitlines()

    def chain_of(line: str) -> str:
        return line[21:22].strip()

    def coordinates(line: str) -> tuple[float, float, float]:
        return (float(line[30:38]) / 10.0, float(line[38:46]) / 10.0,
                float(line[46:54]) / 10.0)

    kept_chain_atoms: list[tuple[float, float, float]] = []
    present: set[str] = set()
    for line in lines:
        record = line[:6].strip().upper()
        if record not in {"ATOM", "HETATM"}:
            continue
        present.add(chain_of(line))
        if record == "ATOM" and chain_of(line) in wanted:
            try:
                kept_chain_atoms.append(coordinates(line))
            except ValueError:
                continue

    missing = sorted(wanted - present)
    if missing:
        raise StudyError(
            f"No chain named {', '.join(missing)} in this structure. It has "
            f"{', '.join(sorted(c for c in present if c))}."
        , code="setup.structure.chain_unknown")
    if not kept_chain_atoms:
        raise StudyError(
            f"Chains {', '.join(sorted(wanted))} hold no polymer atoms, so "
            "there would be nothing to simulate."
        , code="setup.structure.chain_unknown")

    anchors = np.asarray(kept_chain_atoms, dtype=float)

    def near_a_kept_chain(point: tuple[float, float, float]) -> bool:
        distances = np.linalg.norm(anchors - np.asarray(point), axis=1)
        return bool(distances.min() <= _LIGAND_KEEP_DISTANCE_NM)

    # One decision per residue, so a ligand is kept or dropped whole.
    verdicts: dict[tuple[str, str, str], bool] = {}
    for line in lines:
        if line[:6].strip().upper() != "HETATM":
            continue
        key = (chain_of(line), line[17:20].strip(), line[22:27].strip())
        if key in verdicts:
            continue
        if key[0] in wanted:
            verdicts[key] = True
            continue
        residue_points = [
            coordinates(other) for other in lines
            if other[:6].strip().upper() == "HETATM"
            and (chain_of(other), other[17:20].strip(), other[22:27].strip()) == key
        ]
        verdicts[key] = any(near_a_kept_chain(point) for point in residue_points)

    out: list[str] = []
    for line in lines:
        record = line[:6].strip().upper()
        if record == "ATOM":
            if chain_of(line) in wanted:
                out.append(line)
        elif record == "HETATM":
            key = (chain_of(line), line[17:20].strip(), line[22:27].strip())
            if verdicts.get(key):
                out.append(line)
        elif record == "SEQRES":
            # The declared sequence, per chain, in column 12. Dropping these
            # left PDBFixer with nothing to compare the model against, so
            # `findMissingResidues` found none: no terminal residues declined
            # -- correct by accident -- and no internal loops built either,
            # which is a chain break left in a structure that then simulated
            # anyway. Kept for the chains that survive; the numbering inside
            # each record is per chain, so a subset needs no renumbering.
            if line[11:12].strip() in wanted:
                out.append(line)
        elif record in {"HELIX", "SHEET", "SSBOND", "LINK"}:
            # Secondary structure and connectivity, also per chain. PDBFixer
            # does not read them, but a record naming a chain that is no
            # longer here describes a structure this file is not.
            if any(line[position:position + 1].strip() in wanted
                   for position in _CHAIN_COLUMNS.get(record, ())):
                out.append(line)
        elif record in {"TER", "END", "CRYST1", "MODEL", "ENDMDL"}:
            out.append(line)

    dropped_chains = sorted(c for c in present if c and c not in wanted)
    carried = sorted({
        f"{name}{seq}" for (chain, name, seq), keep in verdicts.items()
        if keep and chain not in wanted
    })
    # Quiet where the selection is a comparison, not the decision: the
    # assembly choice asks what each candidate would hold.
    (logger.debug if quiet else logger.info)(
        "Keeping chain(s) %s; dropping %s.%s",
        ", ".join(sorted(wanted)),
        ", ".join(dropped_chains) if dropped_chains else "nothing",
        (f" Carried with them: {', '.join(carried)}, which sit within "
         f"{_LIGAND_KEEP_DISTANCE_NM * 10:.0f} A of a kept chain."
         if carried else ""),
    )

    target = input_pdb.with_name("input_selected.pdb")
    target.write_text("\n".join(out) + "\n", encoding="utf-8")
    return target


def _the_model(input_pdb: Path, params: dict[str, Any], notes: list[str]) -> None:
    """Keep only the model `setup.model` names (`setup.ensemble`), in place."""
    from fastmdxplora.setup.ensemble import models_in, one_model

    lines = input_pdb.read_text(encoding="utf-8", errors="replace").splitlines()
    available = models_in(lines)
    wanted = params.get("model")
    if wanted is None:
        if len(available) > 1:
            said = (f"The structure holds {len(available)} models; model {available[0]} "
                    "is prepared. `setup.model` chooses another, and sweeping it gives "
                    "replicas that start from different structures.")
            logger.info(said)
            notes.append(said)
        return
    input_pdb.write_text("\n".join(one_model(lines, wanted)) + "\n", encoding="utf-8")
    said = f"Model {wanted} of the {len(available)} the structure holds is prepared."
    logger.info(said)
    notes.append(said)


def _resolve_input(
    system: str, input_form: str, setup_dir: Path
) -> Path:
    """Place the source PDB at ``setup_dir/input.pdb``. Returns its path."""
    target = setup_dir / "input.pdb"
    if input_form == "pdb_file" and Path(system).suffix.lower() in (".cif", ".pdbx", ".mmcif"):
        # Copied to input.pdb whatever it held, an mmCIF file was read as PDB
        # text and failed at its first number. Written as the PDB records
        # setup reads, the original kept beside it.
        shutil.copy2(system, setup_dir / "input.cif")
        _write_mmcif_as_pdb(setup_dir / "input.cif", target)
    elif input_form == "pdb_file":
        shutil.copy2(system, target)
    elif input_form == "pdb_id":
        _fetch_pdb_from_rcsb(system, target)
    elif input_form == "sequence":
        # Sequence -> PDB generation needs a builder (PyRosetta, Modeller,
        # AlphaFold). Out of scope for v0.2; record and bail.
        raise NotImplementedError(
            "A structure cannot be built from a sequence here: that needs a "
            "structure predictor, which this software does not carry. Predict "
            "the structure first -- with AlphaFold, ESMFold or a homology "
            "model -- and pass the resulting file, or give a 4-character PDB "
            "ID for a deposited structure."
        )
    else:
        raise StudyError(f"Unknown input_form {input_form!r}", code="setup.input.unrecognised")
    return target



def _keep_heterogens(params: dict, input_pdb) -> bool:
    """Resolve the heterogen policy, reporting what it implies.

    ``drop`` and ``keep`` are unconditional and match the historical options.
    ``auto`` inspects the structure and decides per component, refusing to
    proceed when the structure does not determine the answer.
    """

    policy = str(params.get("heterogens", "auto")).strip().lower()
    if params.get("keep_heterogens"):
        policy = "keep"

    if policy == "keep":
        return True

    if policy == "auto":
        # Components worth simulating have already been written as ligand
        # files and routed through the small-molecule path, so the originals
        # are stripped here and re-added with real parameters.
        return False

    if policy != "drop":
        raise StudyError(
            f"heterogens: unknown policy {policy!r}; expected drop, keep, or auto"
        , code="config.option.not_permitted")
    return False




def _poses_from_the_file(names: list[str], divided: list[bool], input_pdb: Any,
                         policy: Any) -> str | None:
    """Say which molecules divided from a ligand file will take their pose
    from the file, where the structure holds a ligand no ligand is named for.

    ``names`` are the residue names preparation gives the ligands, in order;
    ``divided`` marks those divided from a file of several.

    A ligand takes its pose from the structure's residue of its name. A
    molecule named L01 because its title was not a residue name finds none,
    and keeps the file's coordinates; an ideal geometry is then wherever it
    happens to lie, not in the site. That is said, with how to name it.
    """
    if not any(divided) or str(policy or "").strip().lower() == "file":
        return None
    from fastmdxplora.setup.ligand import _polymer_water_and_ion_names, title_can_name

    try:
        lines = Path(input_pdb).read_text(errors="replace").splitlines()
    except (OSError, TypeError):
        return None
    held = {line[17:20].strip().upper() for line in lines
            if line.startswith("HETATM")}
    held -= _polymer_water_and_ion_names()
    unmatched = sorted(held - set(names))
    without = [n for n, cut in zip(names, divided) if cut and n not in held]
    if not unmatched or not without:
        return None
    one = len(without) == 1
    said = (f"The structure holds {', '.join(unmatched)}, and no molecule "
            f"divided from the ligand file is named for "
            f"{'it' if len(unmatched) == 1 else 'them'}: {', '.join(without)} "
            f"{'takes its pose' if one else 'take their poses'} from the file.")
    titled = [n for n in unmatched if title_can_name(n)]
    filed = [n for n in unmatched if not title_can_name(n)]
    where = "it is" if one else "one of them is"
    if titled:
        said += (f" Where {where} the structure's {' or '.join(titled)}, give "
                 "it that residue name as its title in the file (an SDF "
                 "record's first line, a MOL2 molecule's line after "
                 "@<TRIPOS>MOLECULE), so it is placed where the structure has "
                 "it.")
    if filed:
        said += (f" A title cannot name {' or '.join(filed)} (the name starts "
                 "with a digit, or MDTraj selects it as protein); where "
                 f"{where} that molecule, supply it as its own file named for "
                 f"it ({filed[0]}.sdf), as the ligands retrieved for a "
                 "structure are.")
    return said


def _flags(**options: Any) -> str:
    """How setup settings are given on each command: "`--ligand-name BEN`
    (with `fastmdx explore`, `--setup-ligand-name BEN`; in a config,
    `setup: {ligand_name: BEN}`)"."""
    def words(prefix: str) -> str:
        return " ".join(
            f"--{prefix}{name.replace('_', '-')} "
            + (" ".join(value) if isinstance(value, list) else value)
            for name, value in options.items())

    block = ", ".join(
        f"{name}: " + (f"[{', '.join(value)}]" if isinstance(value, list) else value)
        for name, value in options.items())
    return (f"`{words('')}` (with `fastmdx explore`, `{words('setup-')}`; in a config, "
            f"`setup: {{{block}}}`)")


def _heavy_elements(ligand_file: Any) -> Any:
    """How many heavy atoms of each element a ligand file's molecule has, or
    None where it cannot be read here (loading it says why)."""
    from collections import Counter

    path = Path(str(ligand_file)).expanduser()
    try:
        from rdkit import Chem, rdBase

        read = Chem.MolFromMol2File if path.suffix.lower() == ".mol2" else Chem.MolFromMolFile
        with rdBase.BlockLogs():
            molecule = read(str(path), sanitize=False, removeHs=False)
        return Counter(a.GetSymbol().upper() for a in molecule.GetAtoms()
                       if a.GetAtomicNum() > 1) or None
    except Exception:  # noqa: BLE001 - its loading refuses it, with why
        return None


def _refuse_a_ligand_with_no_place(names: list[str], files: list[Any], input_pdb: Any,
                                   policy: Any, *, shown: str,
                                   titles_said: str | None = None) -> str | None:
    """Refuse a supplied ligand the structure holds no residue for, where it
    holds a ligand no supplied one is named for.

    ``auto`` takes the pose from the structure's residue of the ligand's name
    and the file's own coordinates where there is none, as for a pose docked
    into an apo protein. Trypsin given ``BEN_ideal.sdf`` and no name, the
    name was ``LIG``: setup removed the deposited BEN, laid the file's
    benzamidine 2.2 nm from the site, passed the clash check and exited 0.
    The structure's ligand was either this one, under another name, or one
    the person means to replace, and only they can say.

    Counted as a ligand, copy by copy: a component setup would simulate were
    no file given, one whose alternate positions or unknown name leave it
    open, and any other whose heavy atoms are the file's, whatever it is
    taken for. A glycan, a haem or an additive the file does not describe is
    not. ``titles_said`` is how molecules divided from one file are named
    (:func:`_poses_from_the_file`).

    Returns a sentence where every ligand has a place and copies of one are
    left out, else None.
    """
    from collections import Counter

    from fastmdxplora.setup.heterogens import (
        ION_NAMES, SUGARS, UNPARAMETERIZABLE, WATER_NAMES, Action, decide,
    )
    from fastmdxplora.setup.ligand import LigandError

    if str(policy or "auto").strip().lower() != "auto":
        # `file` says the file's coordinates are meant; `structure` refuses
        # a missing residue itself.
        return None
    if not all(Path(str(f)).expanduser().is_file() for f in files):
        return None                    # load_ligand says what is wrong with it
    found = [d for d in decide(input_pdb)
             if d.resname not in WATER_NAMES and d.resname not in ION_NAMES]
    # Every residue: a cofactor may bear a name read as the polymer's (SAH).
    held = {line[17:20].strip().upper()
            for line in Path(input_pdb).read_text(errors="replace").splitlines()
            if line.startswith(("HETATM", "ATOM"))}
    placeless = [(name, file) for name, file in zip(names, files) if name not in held]
    supplied = Counter(names)
    left = [d for d in found if d.count > supplied[d.resname]]
    if not placeless:
        short = [d for d in left if d.resname in supplied]
        if not short:
            return None
        return " ".join(
            f"The structure holds {d.count} copies of {d.resname}, and {supplied[d.resname]} "
            f"{'is' if supplied[d.resname] == 1 else 'are'} supplied: the others are left out. "
            "To simulate them all, give its file once for each copy and leave out "
            "`ligand_name`: the files' first three letters are then the names." for d in short)

    def bonded(decision: Any) -> bool:
        return any(p not in ION_NAMES for h in decision.instances for p in h.covalent_to)

    def elements(decision: Any) -> list[Any]:
        return [Counter(element for _, element in {
            (a.name, a.element.upper()) for a in h.atoms if a.element.upper() not in ("H", "D")})
            for h in decision.instances]

    # By place in the list: two files may give one residue name (hit_1, hit_2).
    wanted = {i: _heavy_elements(file) for i, (_, file) in enumerate(placeless)}
    fits = {i: [d.resname for d in left if atoms is not None and atoms in elements(d)]
            for i, atoms in wanted.items()}
    open_ = [d.resname for d in left
             if d.action is Action.SIMULATE or any(d.resname in of for of in fits.values())
             or (d.action is Action.STOP and d.resname not in SUGARS
                 and d.resname not in UNPARAMETERIZABLE and not bonded(d))]
    if not open_:
        return None
    where = {i: Path(str(file)).name for i, (_, file) in enumerate(placeless)}
    one = len(where) == 1
    first = placeless[0][0]
    said = [f"{' and '.join(f'{where[i]} (residue name {name})' for i, (name, _) in enumerate(placeless))} "
            f"{'has' if one else 'have'} no place in {shown}, which holds no residue of "
            f"{'that name' if one else 'those names'}. It holds {', '.join(open_)}, which no "
            f"supplied ligand is named for: setup would remove {'it' if len(open_) == 1 else 'them'}, "
            f"and start the supplied {'one' if one else 'ones'} wherever "
            f"{'its file has it' if one else 'their files have them'}."]
    alike = {i: of for i, of in fits.items() if of}
    # Known to be another molecule, or a file whose atoms could not be read.
    another = not alike and all(atoms is not None for atoms in wanted.values())
    pose = (f"start where {'its file has it' if one else 'their files have them'} (a docked "
            f"pose, an unbound start), say so: {_flags(ligand_pose='file')}.")
    if len(names) > 1:
        pose += (f" That applies to every ligand of the study; to place the others where the "
                 f"structure has them, take {', '.join(open_)} out of the structure file instead.")
    if another:
        said.append(f"By {'its' if one else 'their'} heavy atoms {'it is' if one else 'they are'} "
                    f"not {' or '.join(open_)}. If {'it is' if one else 'they are'} meant to {pose}")
        said.append(f"If {'it' if one else 'one'} should be {' or '.join(open_)}, supply the file "
                    "of that molecule, with that residue name.")
    else:
        meant, room = {}, {d.resname: d.count - supplied[d.resname] for d in left}
        for i, of in (alike or {0: open_[:1]}).items():
            # No more of the files than the structure has copies.
            resname = next((r for r in of if room[r] > 0), None)
            if resname is not None:
                meant[i] = resname
                room[resname] -= 1
        same = (f", whose heavy atoms {'its' if len(meant) == 1 else 'their'} file"
                f"{' has' if len(meant) == 1 else 's have'}" if alike else "")
        if len(names) == 1:
            how = f"give it that name, {_flags(ligand_name=meant[0])}"
        elif titles_said:
            how = "say so in the file"
        else:
            how = ("name each file for its residue (a file's first three letters are its "
                   "ligand's residue name): " + ", ".join(
                       f"rename {where[n]} to "
                       + (f"{r}_{where[n]}" if len(r) >= 3 else f"{r}{Path(where[n]).suffix}")
                       for n, r in meant.items()))
        theirs = Counter(meant.values())
        meant_said = " and ".join(r if n == 1 else f"{n} copies of {r}"
                                  for r, n in theirs.items())
        whose = ("it is" if one else f"{where[next(iter(meant))]} is" if len(meant) == 1
                 else "they are")
        over = len(alike) - len(meant)
        if over > 0 and len(names) - over == 1:
            # One file is left, and one file alone is not named for itself.
            alone = "leave the others out of the file and give it" if titles_said else (
                "give that file alone,")
            titles_said = None
            how = (f"{alone} with {_flags(ligand_name=next(iter(theirs)))}: the "
                   f"structure has no more copies of {next(iter(theirs))}")
        elif over > 0:
            how += (f". The structure has no more copies of {' or '.join(theirs)}, so leave "
                    "the other files of it out")
        said.append(f"If {whose} the structure's "
                    f"{meant_said}{same}, {how}. "
                    f"{'It is' if len(meant) == 1 else 'They are'} then placed where the "
                    f"structure has {'it' if len(meant) == 1 else 'them'}." + (f" {titles_said}" if titles_said else ""))
        said.append(f"If {'it is' if one else 'they are'} meant to {pose}")
    raise LigandError("\n\n".join(said), code="setup.ligand.place_unsaid", resname=first,
                      structure_ligands=open_,
                      option="setup.ligand_pose" if another else
                      "setup.ligand_name" if len(names) == 1 else "setup.ligand")


def _explicit_ligand_resnames(params: dict) -> tuple[str, ...]:
    """Component codes for chemistry the caller supplied by hand.

    A caller who passes `ligand:` themselves never reaches `_auto_ligands`,
    which is the only thing that records what preparation will re-add. Left
    unset, PDBFixer's report warned that the ligand had been removed one line
    before it was loaded and placed -- the message the kept/discarded split in
    `pdbfix` exists to prevent. The route that got the wrong sentence was the
    offline one: no network, so the SDF is handed over by hand.

    Returns empty where the resname is not stated, which is the honest answer:
    the file's own residue name is not read until parameterisation, and
    guessing here would risk vouching for a component that was genuinely
    dropped.
    """
    # Accepted under either spelling. The collective-variable blocks call
    # this `ligand_resname`, and one concept answering to two words
    # depending on which block it sits in is a thing to remember for no
    # reason.
    named = params.get("ligand_name") or params.get("ligand_resname")
    if not named:
        return ()
    names = [named] if isinstance(named, str) else list(named)
    return tuple(sorted({str(n).upper() for n in names if n}))


def _validate_ligand_forcefield(params: dict) -> None:
    """Ligand parameterization needs a force field that can do it.

    Checked before any OpenMM or OpenFF import, so the message is the same
    whichever backends happen to be installed.
    """
    from fastmdxplora.setup.forcefields import (
        available_forcefields,
        resolve_forcefield,
    )

    if params["force_field"]:
        raise StudyError(
            "A ligand was supplied with a raw `force_field` XML list. "
            "Protein-ligand parameterization needs the named `forcefield` "
            "selector (use forcefield='amber-openff'), which wires the OpenFF "
            "small-molecule generator."
        , code="config.option.conflicting")
    choice = resolve_forcefield(params["forcefield"])
    if not choice.supports_ligand:
        valid = ", ".join(
            n for n in available_forcefields() if resolve_forcefield(n).supports_ligand
        )
        raise StudyError(
            f"Force field {choice.name!r} does not support ligands. For "
            f"protein-ligand systems use a ligand-capable force field: {valid}."
        , code="setup.forcefield.incompatible")


#: What gives a ligand its AM1-BCC charges, as one command.
CHARGES_INSTALL_COMMAND = "conda install -c conda-forge ambertools"


def _refuse_without_a_charge_provider(params: dict) -> None:
    """A ligand needs AM1-BCC charges, so the environment has to supply them.

    Checked once the ligands are known and before PDBFixer, because the
    OpenFF toolkit only finds out when it is asked for the charges, after
    the system has been repaired and solvated, and then says "No registered
    toolkits can provide the capability assign_partial_charges" -- which
    names neither the charge model nor the package that computes it.

    Where the toolkit itself is absent this is silent: loading the ligand
    refuses for that, with the install line that brings both.
    """
    from fastmdxplora.setup import ligand as ligand_module
    from fastmdxplora.setup.forcefields import resolve_forcefield

    small_molecule = (params.get("ligand_forcefield")
                      or resolve_forcefield(params.get("forcefield"))
                      .small_molecule_forcefield)
    if not ligand_module.takes_am1bcc_charges(small_molecule):
        return
    try:
        provider = ligand_module.am1bcc_provider()
    except ImportError:
        return
    if provider:
        logger.debug("setup: AM1-BCC charges from %s", provider)
        return
    raise StudyError(
        "The ligand cannot be given charges in this environment. "
        f"{small_molecule} gives a ligand AM1-BCC partial charges, which the "
        "OpenFF toolkit computes with AmberTools (its `sqm` program) or with "
        "OpenEye, and neither is available here. Install AmberTools into "
        "this environment:\n\n"
        f"    {CHARGES_INSTALL_COMMAND}\n\n"
        "The conda-forge FastMDXplora package brings it; it is not on PyPI. "
        "Setup stopped before repairing or solvating the structure.",
        code="setup.environment.charges_unavailable",
        forcefield=small_molecule, packages=["ambertools"],
        install_command=CHARGES_INSTALL_COMMAND,
    )



def _repair_arguments(params: dict, input_pdb) -> dict[str, Any]:
    """What the repair is given, from the setup settings: the same for the
    ligand's pKa as for `prepared.pdb`, since they are now one repair."""
    retained = params.get("_retained_pdb")
    return {
        "input_pdb": str(retained or input_pdb),
        "ph": float(params["ph"]),
        "keep_heterogens": True if retained else _keep_heterogens(params, input_pdb),
        "keep_water": bool(params["keep_water"]),
        "reinstated": tuple(params.get("_reinstated_heterogens", ())),
        "explained": tuple(params.get("_explained_heterogens", ())),
        "replace_nonstandard": bool(params["replace_nonstandard_residues"]),
        # Whether the study decided it, or a default did: what a modified
        # residue carries is not a default's to drop.
        "replace_stated": bool(params.get("_replace_nonstandard_stated")),
        "build_missing_termini": bool(params.get("build_missing_termini", False)),
        "mutations": tuple(params.get("mutations") or ()),
        "mutation_chain": params.get("mutation_chain"),
        "residue_states": params.get("residue_states"),
        "seed": params.get("_random_seed"),
    }


def protonation_margin(params: dict[str, Any]) -> float:
    """The pKa margin a ligand's state is refused within: the one asked for,
    0 included, else :data:`POISED_MARGIN` (``or`` took an asked 0 for
    unset, and ran it as 1)."""
    from fastmdxplora.setup.protonation import POISED_MARGIN

    margin = params.get("protonation_margin")
    return POISED_MARGIN if margin is None else float(margin)


def holds_hydrogens(path: str | Path) -> bool:
    """Whether a PDB file's polymer atoms include any hydrogen: PDBFixer
    keeps them (outside residues it mutates, replaces or is told the state
    of), so a residue carrying a proton keeps it whatever the pH."""
    try:
        with open(path, encoding="utf-8", errors="replace") as handle:
            for line in handle:
                if not line.startswith("ATOM"):
                    continue
                element = line[76:78].strip().upper()
                name = line[12:16].strip().upper()
                if element == "H" or (not element and name.lstrip("0123456789").startswith("H")):
                    return True
    except OSError:
        return False
    return False


def _repaired_complex(params: dict, input_pdb, setup_dir):
    """The repaired structure with its ligands in place, for their pKa.

    Crystal structures routinely leave side chains and loops unmodelled where
    the density is poor, and a pKa computed with those gaps is computed in
    the wrong electrostatic environment. The structure is repaired as it will
    be simulated, with the ligands in place while what is missing is built,
    and the same repair gives `prepared.pdb` once the ligands are taken out.

    It was two repairs: one of the deposition with every heterogen kept, for
    the pKa, and one with the ligands stripped, for `prepared.pdb`. Building
    missing residues is most of a repair's time, and on 5WYZ (TLR8, a dimer
    with 79 residues missing in five gaps) each took 475 s on several CPU
    threads and 992 s on the one thread setup runs on, so a structure
    was repaired for half an hour. The second repair also built its loops
    with the ligand's site empty, and one of 5WYZ's ends 7 Angstrom from it.

    Repaired once per setup, whatever the number of ligand copies. A repair
    that fails is remembered too, and the pKa is then computed in the
    deposition as given, since a less accurate pKa is better than none;
    `prepared.pdb` is then repaired on its own, and fails or not there. A
    refusal is an answer and is raised.
    """
    from fastmdxplora.setup.pdbfix import fix_pdb_with_pdbfixer

    done = params.get("_repaired")
    if done is not None:
        return done["complex"]
    arguments = _repair_arguments(params, input_pdb)
    # setup_dir is already the setup directory: appending "setup" again
    # buried this in setup/setup/.
    repaired = Path(setup_dir) / "complex_for_pka.pdb"
    prepared = Path(setup_dir) / "prepared.pdb"
    repaired.parent.mkdir(parents=True, exist_ok=True)
    try:
        settings = dict(arguments)
        built: dict[str, Any] = {}
        set_by_hand = fix_pdb_with_pdbfixer(
            settings.pop("input_pdb"), str(prepared), complex_pdb=str(repaired),
            audit=_RECORDER.get(), built=built,
            **settings)
    except StudyError:
        raise
    except Exception as exc:  # noqa: BLE001 - fall back rather than fail
        logger.warning(
            "Could not repair the structure for the pKa calculation (%s); "
            "using the deposition as given, which may have unmodelled side "
            "chains near the site.", exc,
        )
        params["_repaired"] = {"complex": input_pdb, "arguments": None}
        return input_pdb
    params["_repaired"] = {"complex": repaired, "arguments": arguments,
                           "prepared": str(prepared), "set_by_hand": set_by_hand,
                           "built": built}
    return repaired



def _retain_in_structure(input_pdb, setup_dir, keep_decisions):
    """Write a structure holding the polymer plus the components to retain.

    PDBFixer keeps heterogens all or nothing, so selecting a few means
    filtering the input first. Everything the classifier discarded is dropped
    here; what remains is prepared by the protein force field, in place, under
    its own residue name, at its own coordinates. A ligand to simulate is kept
    too, so the repair builds around it; the repair takes it out again, and
    it is re-added with its own parameters.

    What is kept is the atoms the decisions hold, record by record, not every
    residue carrying a kept name: a zinc written at two alternate locations
    is one ion, and a name would keep both. The polymer is read by the
    classifier's own rule, so a selenomethionine written as HETATM stays in
    its chain.
    """
    from fastmdxplora.setup.heterogens import (
        ION_NAMES, atom_from_record, parse_structure,
    )

    keep = {atom.identity for d in keep_decisions
            for het in d.instances for atom in het.atoms}
    # Read once, by residue: a name can be a chain's or a free molecule's.
    polymer = {atom.key for atom in parse_structure(input_pdb)[0]}
    target = Path(setup_dir) / "retained.pdb"
    target.parent.mkdir(parents=True, exist_ok=True)

    lines: list[str] = []
    dropped: set[str] = set()
    ions: set[str] = set()
    for raw in Path(input_pdb).read_text(
        encoding="utf-8", errors="ignore"
    ).splitlines():
        record = raw[:6].strip()
        if record in ("ATOM", "HETATM"):
            try:
                atom = atom_from_record(raw)
            except ValueError:
                # The classifier skipped this line, so nothing was decided
                # about it: an ATOM record stays as polymer, a HETATM goes.
                atom = None
            if atom is None:
                if record == "HETATM":
                    dropped.add(raw[6:11].strip())
                    continue
            elif atom.key not in polymer and atom.identity not in keep:
                dropped.add(raw[6:11].strip())
                continue
            elif atom.resname in ION_NAMES:
                ions.add(raw[6:11].strip())
        lines.append(raw)

    # CONECT records name atoms by serial number, and OpenMM builds bonds from
    # them. Left pointing at atoms that are no longer here, they bond whatever
    # now holds those serials: a filtered structure produced a bond between
    # two zincs 9.6 A apart, which the force field rightly rejected. Any
    # record naming a removed atom is dropped with it.
    #
    # A record naming a retained ion is dropped too, and for a separate reason.
    # The legacy PDB format writes coordination and covalency with the same
    # record type -- only mmCIF separates them -- so a CONECT tying a metal to
    # the residue holding it asserts a bond that is not there. The classifier
    # above already applies that rule to LINK records; it holds here as well.
    # The force field could not honour the bond in any case: these ions are
    # modelled as Lennard-Jones plus a charge, with no bonded term to apply,
    # and OpenMM's ion templates permit no external bonds, so the bond makes
    # the ion unmatchable. 1ZNI reaches this, with two zincs and three
    # chlorides tied to each other.
    kept: list[str] = []
    coordination = 0
    for raw in lines:
        if raw[:6].strip() != "CONECT":
            kept.append(raw)
            continue
        serials = [raw[i:i + 5].strip() for i in range(6, min(len(raw), 31), 5)]
        present = [serial for serial in serials if serial]
        if any(serial in dropped for serial in present):
            continue
        if any(serial in ions for serial in present):
            coordination += 1
            continue
        kept.append(raw)

    if coordination:
        logger.info(
            "Dropped %d connectivity record(s) naming a retained ion: they "
            "describe coordination rather than a covalent bond, which the "
            "non-bonded ion parameters already represent.",
            coordination,
        )

    target.write_text("\n".join(kept) + "\n", encoding="utf-8")
    return target


def _keep_in_place(params: dict, input_pdb, setup_dir, decisions) -> list:
    """Keep the ions the classifier kept, and water asked for, where they are.

    Returns the decisions whose copies the filtered structure holds, or
    nothing when there is no ion to keep, and PDBFixer then strips the
    heterogens itself.
    """
    from fastmdxplora.setup.heterogens import WATER_NAMES, Action

    simulate = [d for d in decisions if d.action is Action.SIMULATE]

    # A lone ion is kept and needs nothing fetched. Bond orders, formal
    # charges and aromaticity are what an SDF supplies and what a PDB cannot
    # express; a monatomic component has none of them, and the protein force
    # field carries its parameters directly. Asking for `ZN_ideal.sdf` asks
    # for a file describing bonds that do not exist -- and 4INS, which is
    # insulin with two structural zincs, could not be prepared at all.
    ions = [d for d in simulate if d.is_monatomic]
    if ions:
        logger.info(
            "Keeping %s as %s: a lone ion has no chemistry to retrieve, and "
            "the force field carries its parameters.",
            ", ".join(f"{d.resname} x{d.count}" if d.count > 1 else d.resname
                      for d in ions),
            "ions" if len(ions) > 1 or ions[0].count > 1 else "an ion")

    # And water, for the same reason with more force behind it. The water
    # model *is* part of the force field -- `amber14/tip3p.xml` carries HOH
    # directly -- so `HOH_ideal.sdf` describes a molecule the solvent is
    # already parameterising. Retained crystallographic water arrives here
    # because `keep_water: true` marks it SIMULATE, and the ion exemption
    # directly above was written for exactly this shape and never extended
    # to it.
    #
    # Both outcomes were wrong and the quieter one was worse. From a local
    # file the run refused, advising the user to `curl` chemistry for water.
    # From a PDB identifier the fetch succeeds, and the retained waters are
    # parameterised by openff as a small molecule -- a different water model
    # from the solvent poured around them, in the same box, with nothing
    # said.
    waters = [d for d in simulate if d.resname in WATER_NAMES]
    if waters:
        logger.info(
            "Keeping %s as water: the water model is part of the force "
            "field, so there is no chemistry to retrieve and no separate "
            "parameterisation to give it.",
            ", ".join(f"{d.resname} x{d.count}" if d.count > 1 else d.resname
                      for d in waters),
        )

    # Monatomic ions are kept in the structure rather than extracted. The
    # protein force field already carries validated ion parameters, and the
    # small-molecule route is both unnecessary and destructive: a zinc pulled
    # out to an SDF and re-added came back renamed, in a different chain, and
    # at coordinates that were not its coordination site. Retained water
    # goes into the same structure, because PDBFixer keeps all it is given
    # from it and does not read its own water option. A copy of an ion's
    # name holding several atoms is not kept: the classifier stops on it.
    in_place = ions
    if not in_place:
        return []
    ligands = [d for d in simulate
               if not d.is_monatomic and d.resname not in WATER_NAMES]
    params["_retained_pdb"] = str(
        _retain_in_structure(input_pdb, setup_dir, in_place + waters + ligands)
    )
    # Which copies, for the setup record: the log says it once, and the
    # record is what is read afterwards.
    params["_retained_ions"] = [
        het.label for d in in_place for het in d.instances
    ]
    return in_place + waters


def _ions_beside_a_supplied_ligand(params: dict, input_pdb, setup_dir):
    """Decide the structure's ions when the ligand's chemistry is supplied.

    A ligand given as a file skips `_auto_ligands`, which is where the
    structure's ions are read; unread, they go with every other heterogen
    PDBFixer strips, and trypsin's structural calcium would be lost beside a
    benzamidine SDF and kept without one. Whether an ion stays is a
    question about the ion, not about where the ligand's chemistry came
    from, so ions, and water asked for, are decided and kept as under
    `_auto_ligands`, and an ion the structure does not determine is refused
    in the same words.

    Everything else is left as it was. The supplied ligand is not kept in
    the structure, since it is re-added from its file, posed from
    `input.pdb`, which is not what is filtered here; other components are
    stripped and reported, and are not refused over.

    Returns what the filtered structure left out, by residue name, for the
    report PDBFixer no longer makes; None where nothing was filtered.
    """
    from fastmdxplora.setup.heterogens import (
        ION_NAMES, WATER_NAMES, decide, refuse_undetermined, summarize,
    )

    decisions = decide(input_pdb, keep_water=bool(params.get("keep_water")))
    # A supplied ligand is the caller's to describe, whatever it is called.
    supplied = set(_explicit_ligand_resnames(params))
    ions = [d for d in decisions
            if d.resname in ION_NAMES and d.resname not in supplied]
    if not ions:
        return None
    refuse_undetermined(ions)
    params["_heterogen_decisions"] = decision_records(ions)
    logger.info("Ion decisions beside the supplied ligand:\n%s",
                summarize(ions))
    waters = [d for d in decisions if d.resname in WATER_NAMES]
    kept = _keep_in_place(params, input_pdb, setup_dir, ions + waters)
    if not kept:
        return None
    return {d.resname: d.count for d in decisions
            if not any(d is k for k in kept)}


def decision_records(decisions: list[Any]) -> list[dict[str, Any]]:
    """Each heterogen decision as the setup record keeps it: the component,
    what was done with it, why, and which copies. The methods section said
    these were recorded, and they were only logged."""
    return [{"component": d.resname, "action": getattr(d.action, "value", str(d.action)),
             "reason": d.reason, "copies": [h.label for h in d.instances]}
            for d in decisions]


def _ideal_file(resname: str) -> str:
    """The name to keep a component's ideal file under: its first three
    letters name the ligand, so a shorter code is a whole name of its own."""
    return f"{resname}_ideal.sdf" if len(resname) >= 3 else f"{resname}.sdf"


def _as_files(wanted: list[Any]) -> str:
    """How the ideal files of these components are given to setup: one with
    its residue name; several, or several copies, one file for each copy,
    whose names give the residue names."""
    files = [_ideal_file(d.resname) for d in wanted for _ in d.instances]
    if len(files) == 1:
        return _flags(ligand=files[0], ligand_name=wanted[0].resname)
    return _flags(ligand=files)


def _auto_ligands(params: dict, input_pdb, setup_dir, entry_id: str | None) -> list[str]:
    """Turn the classifier's SIMULATE decisions into files the ligand path takes.

    The chemistry a structure omits is fetched from RCSB, completed with
    hydrogens, and checked for a determined protonation in the complex. What
    comes back is an ordinary ligand file, so everything downstream is the
    existing protein-ligand route rather than a parallel one.

    Returns the ligand files written, empty when the structure holds nothing
    worth simulating.
    """
    from fastmdxplora.setup.ccd import fetch_chemistry
    from fastmdxplora.setup.forcefields import (
        available_forcefields,
        resolve_forcefield,
    )
    from fastmdxplora.setup.heterogens import (
        WATER_NAMES, Action, resolve, summarize,
    )
    from fastmdxplora.setup.protonation import apply_settled_state, settle

    decisions = resolve(input_pdb, keep_water=bool(params.get("keep_water")))
    logger.info("Heterogen decisions:\n%s", summarize(decisions))
    params["_heterogen_decisions"] = decision_records(decisions)

    # Settled here, before anything below can return: a structure with
    # nothing else to simulate returns next, and PDBFixer then strips every
    # heterogen, so an ion not already in the filtered structure is lost
    # while the log says it was kept.
    _keep_in_place(params, input_pdb, setup_dir, decisions)

    simulate = [d for d in decisions if d.action is Action.SIMULATE]
    wanted = [d for d in simulate
              if not d.is_monatomic and d.resname not in WATER_NAMES]
    if not wanted:
        return []

    names = ", ".join(
        f"{d.resname} x{d.count}" if d.count > 1 else d.resname for d in wanted
    )

    if entry_id is None:
        ph = params.get("ph")
        said_ph = "the study's pH" if ph is None else f"pH {float(ph):g}"
        raise StudyError(
            f"heterogens: auto identified components to simulate ({names}), but "
            "their chemistry can only be retrieved for a structure given by PDB "
            "identifier: a local file carries no entry to look them up in. "
            "Supply the ligands as SDF or MOL2 files instead. The "
            "dictionary's own entry for each is a file:\n\n"
            + "\n".join(("    curl -O " if len(d.resname) >= 3 else
                         f"    curl -o {_ideal_file(d.resname)} ")
                        + f"https://files.rcsb.org/ligands/download/{d.resname}_ideal.sdf"
                        for d in wanted)
            + f"\n\nThen give {_as_files(wanted)}. The files' coordinates are "
            "idealised and do not matter: under its residue name each ligand is "
            "placed where this structure has it. Their protonation does matter: "
            "it is the one simulated, and an ideal file is usually the neutral "
            "form, which an amidine, an amine or a carboxylate is not at "
            f"{said_ph}. Check it, and use a file of the right "
            "form where it is not."
        , code="setup.ligand.chemistry_needed",
            components=[d.resname for d in wanted], option="setup.ligand",
            copies={d.resname: d.count for d in wanted})

    # A ligand needs a force field that can parameterize small molecules. The
    # protein force field is a scientific choice, so it is not changed here on
    # the user's behalf.
    choice = resolve_forcefield(params.get("forcefield"))
    if not choice.supports_ligand:
        capable = ", ".join(
            n for n in available_forcefields() if resolve_forcefield(n).supports_ligand
        )
        raise StudyError(
            f"heterogens: auto identified components to simulate ({names}), but "
            f"force field {choice.name!r} cannot parameterize small molecules. "
            f"Choose a ligand-capable force field ({capable}), or set the "
            "heterogens policy to 'drop' to exclude them."
        , code="setup.structure.undetermined")

    copies = [(d, het) for d in wanted for het in d.instances]
    # Known before the first copy's pKa, which repairs the structure. The
    # ligands are re-added with their own parameters, so preparation reports
    # them as that rather than as removed, and they stay in the structure
    # while what is missing is built. Every component the classifier judged
    # has been reported with its reason, so preparation does not warn about
    # it again.
    params["_reinstated_heterogens"] = tuple(
        sorted({decision.resname for decision, _ in copies})
    )
    params["_explained_heterogens"] = tuple(sorted({d.resname for d in decisions}))
    # And before that repair: it is most of setup's time, and a ligand that
    # cannot be given charges stops setup whatever the repair gives.
    _refuse_without_a_charge_provider(params)
    # setup_dir is already the setup directory: input.pdb and prepared.pdb
    # sit directly in it. Appending "setup" again buried the ligands in
    # setup/setup/ligands.
    ligand_dir = Path(setup_dir) / "ligands"
    ligand_dir.mkdir(parents=True, exist_ok=True)

    files: list[str] = []
    names: list[str] = []
    charges: list[int] = []
    params["_ligand_protonation"] = []
    for decision, instance in copies:
        chemistry = fetch_chemistry(
            entry_id,
            decision.resname,
            chain=instance.chain,
            resseq=instance.resseq,
            expected_heavy_atoms=sum(
                1 for atom in instance.atoms if atom.element.upper() != "H"
            ),
        )
        # A pKa is a property of the environment, so the environment should be
        # the one that will be simulated: repaired, with the missing side
        # chains and loops rebuilt. The raw deposition has gaps that would
        # bias the answer. Only repaired here when the ligand is titratable;
        # otherwise the repair waits for `prepared.pdb`.
        pka_structure = input_pdb
        if chemistry.titratable_groups:
            pka_structure = _repaired_complex(params, input_pdb, setup_dir)

        state = settle(
            pka_structure,
            decision.resname,
            chain=instance.chain,
            resseq=instance.resseq,
            ph=float(params["ph"]),
            expected_ionizable=bool(chemistry.titratable_groups),
            margin=protonation_margin(params),
            known_groups=tuple(chemistry.titratable_groups),
        )
        logger.info("%s %s%s: %s", decision.resname, instance.chain,
                    instance.resseq, state.reason)
        # How this copy's state was decided, for the Methods to say: a pKa
        # PROPKA computed in the complex, or no ionizable group to decide.
        params["_ligand_protonation"].append({
            "resname": decision.resname,
            "chain": instance.chain,
            "resseq": instance.resseq,
            "ph": float(params["ph"]),
            "margin": protonation_margin(params),
            "computed": bool(state.groups),
            "groups": [{"group": group.group_type, "pka": round(float(group.pka), 2)}
                       for group in state.groups],
            "reason": state.reason,
        })

        # The settled state has to be the one that reaches the force field.
        sdf_text, net_charge = apply_settled_state(
            chemistry.path.read_text(encoding="utf-8"), chemistry, state
        )

        # Files are per copy, because two copies can be determined in different
        # protonation states and each needs its own chemistry on disk.
        suffix = "" if len(copies) == 1 else f"_{instance.chain}{instance.resseq}"
        target = ligand_dir / f"{decision.resname}{suffix}.sdf"
        target.write_text(sdf_text, encoding="utf-8")
        files.append(str(target))
        # Names are per component, because that is what a residue name means.
        # This used to generate one per copy -- `C00`, `C01`, `O02` -- whenever
        # a structure held more than one ligand instance, even where the
        # components were already distinct. 6B73's cholesterol, opioid agonist
        # and oleic acid all lost their codes that way, and 5WYZ's two copies
        # of 7VF became `700` and `701`. The component code is the identifier
        # the entry uses, that the analyses select on, and that the page
        # displays; a generated one leaves the built system unable to say what
        # is in it. Two copies of one component share a name in a PDB and are
        # told apart by chain and residue number, as they are here.
        names.append(decision.resname)
        charges.append(net_charge)

    params["ligand_name"] = names[0] if len(names) == 1 else names
    if params.get("ligand_net_charge") is None:
        params["ligand_net_charge"] = charges[0] if len(charges) == 1 else charges
    return files


def run(
    *,
    orchestrator: "FastMDXplora",
    output_dir: Path,
    **options: Any,
) -> list[str]:
    """Run the setup phase, with its random choices seeded.

    OpenMM's Modeller places the hydrogens it adds at random before
    minimising them, and picks at random which waters become ions, both
    from Python's `random`. Unseeded, preparing one structure twice gave
    two systems: a decapeptide came out at 4,265 to 4,556 atoms in boxes
    2.855 to 2.916 nm wide, because the hydrogens' positions set the
    solute's extent and the box is sized from it. The seed is the one
    asked for (`setup.random_seed`) or one drawn here and recorded, so any
    preparation can be repeated; Python's own random state is put back
    afterwards, since it is not this phase's to keep.
    """
    import random
    import secrets

    params: dict[str, Any] = {**DEFAULTS, **options}
    given = params.get("random_seed")
    seed = int(given) if given is not None else secrets.randbelow(2**31 - 1) + 1
    kept = random.getstate()
    random.seed(seed)
    threads = _one_cpu_thread()
    audit = None
    if params.get("preparation_audit"):
        from fastmdxplora.setup.audit import PreparationRecorder

        audit = PreparationRecorder(Path(output_dir))
    # This preparation's recorder, or none, and never another's afterwards.
    recording = _RECORDER.set(audit)
    try:
        return _run(orchestrator=orchestrator, output_dir=output_dir,
                    **{**options, "_random_seed": seed,
                       "_random_seed_drawn": given is None})
    except BaseException as exc:
        if audit is not None:
            audit.stopped(exc)
        raise
    finally:
        _RECORDER.reset(recording)
        random.setstate(kept)
        threads()


def _one_cpu_thread():
    """The CPU platform on one thread while setup runs, and a function that
    puts it back.

    The hydrogens are minimised after they are placed, and on the CPU
    platform several threads add up the forces in whatever order they
    finish: seeded alike, two preparations of one decapeptide placed a
    hydrogen 0.03 Angstrom apart, the box came out 0.0006 nm wider, and one
    of four held nine more atoms of water. On one thread they were the same
    to the last digit. The GPU platforms add forces in fixed point, which
    does not depend on the order, and are left alone.
    """
    try:
        from openmm import Platform

        cpu = Platform.getPlatformByName("CPU")
        before = cpu.getPropertyDefaultValue("Threads")
        cpu.setPropertyDefaultValue("Threads", "1")
    except Exception:  # noqa: BLE001 - no OpenMM, or no CPU platform
        return lambda: None

    def restore() -> None:
        try:
            cpu.setPropertyDefaultValue("Threads", before)
        except Exception:  # noqa: BLE001 - nothing to put back
            pass
    return restore


def _run(
    *,
    orchestrator: "FastMDXplora",
    output_dir: Path,
    **options: Any,
) -> list[str]:
    """Run the setup phase.

    Parameters
    ----------
    orchestrator : FastMDXplora
        The parent orchestrator instance.
    setup_dir : pathlib.Path
        Where to write setup artifacts.
    **options
        Per-call overrides of the module-level :data:`DEFAULTS`.

    Returns
    -------
    list of str
        Paths (relative to ``setup_dir``) of artifacts produced.
    """
    # The orchestrator hands each phase its own directory, under the name every
    # phase uses. Here it is the setup directory, and calling it output_dir
    # invited "setup" being appended to it -- which happened to the ligand
    # files, to the structure built for the pKa calculation, and would have
    # happened again.
    setup_dir = output_dir

    params: dict[str, Any] = {**DEFAULTS, **options}
    # Whether the study decided what to do with a modified residue, or a
    # default did. Set here, before `_auto_ligands` repairs the structure for
    # a ligand's pKa: that repair asks the same question, and reading it
    # later made the two repairs differ, so the second did not reuse the
    # first.
    params["_replace_nonstandard_stated"] = "replace_nonstandard_residues" in options
    audit = _RECORDER.get()

    # One ligand, either spelling. The collective-variable blocks call this
    # `ligand_resname` and setup has always called it `ligand_name`, and a
    # user who named the ligand once should not have to learn the other
    # word to bias the thing they named. Read from `options` rather than
    # `params`, because `ligand_name` carries a default and a default must
    # not outrank something the user actually wrote.
    if options.get("ligand_resname") and not options.get("ligand_name"):
        params["ligand_name"] = options["ligand_resname"]

    # Force-field selection is either the named selector OR a raw XML list,
    # not both. Check the user-supplied options (not merged defaults), since
    # `forcefield` always has a default.
    #
    # Except where the list is what the name resolves to. A study's
    # resolved_config.yml records both, the name as asked and the files it
    # became, and says it can be fed back to reproduce the study; fed back,
    # it was refused here, and a resume that had to start a run again failed
    # on it. The name decides then, as it did the first time: it also
    # decides the cutoff and whether a ligand can be parameterized, which a
    # bare list cannot.
    # `forcefield: auto` is the default, and every record of a study that
    # gave a list writes it beside the list: it names no force field, so the
    # list is the study's and the record replays.
    named = options.get("forcefield")
    if (named is not None and options.get("force_field")
            and _the_list_is_the_name(named, options["force_field"])):
        params["force_field"] = None
    elif named is not None and str(named).strip().lower() == "auto":
        pass  # the default beside a list of other files: the list is the study's
    elif (named is not None and options.get("force_field")
          and _the_list_was_the_name(named, options["force_field"])):
        # What the name resolved to when the study was prepared: kept, so a
        # study carried on is the system it was (`amber-fb15` with plain
        # TIP3P before its own TIP3P-FB). The name still gives the cutoff
        # scheme where the record does not state it, as it did then.
        from fastmdxplora.setup.forcefields import nonbonded_scheme

        cutoff, switching, distance, _said = nonbonded_scheme(
            str(options["forcefield"]), cutoff_nm=params.get("nonbonded_cutoff_nm"),
            use_switching_function=params.get("use_switching_function"),
            switch_distance_nm=params.get("switch_distance_nm"))
        params["nonbonded_cutoff_nm"] = cutoff
        params["use_switching_function"] = switching
        params["switch_distance_nm"] = distance
        logger.info(
            "The study was prepared with %s for `forcefield: %s`, which now "
            "resolves to %s; it keeps the files it was prepared with.",
            ", ".join(map(str, options["force_field"])), options["forcefield"],
            ", ".join(_files_of(options["forcefield"])))
    elif named is not None and options.get("force_field"):
        raise StudyError(
            "Specify either `forcefield` (a named force field) or "
            "`force_field` (a raw list of OpenMM XML files), not both. "
            "The named selector is recommended; the raw list is an escape "
            "hatch for combinations the named registry does not cover."
        , code="config.option.conflicting")
    # Surface an unknown named force field early with a clear message
    # (only when a raw list is not overriding it).
    if not params["force_field"]:
        from fastmdxplora.setup.forcefields import resolve_forcefield

        resolve_forcefield(params["forcefield"])  # raises ValueError if unknown

    # Ligand / force-field coherence (pure logic — validate here, before any
    # OpenMM/OpenFF dependency, so the user gets a clear error regardless of
    # which backends are installed).
    if params.get("ligand"):
        _validate_ligand_forcefield(params)

    # `~/x.pdb`, as the file picker of a hosted GUI writes it, is read from the
    # home folder, as a ligand's file is and as the check before a run reads it.
    system = orchestrator.system
    if str(system or "").startswith("~"):
        system = os.path.expanduser(str(system))
    input_form = _classify_input(system)
    logger.debug("setup: input form detected as %s", input_form)

    presenter = getattr(orchestrator, "_presenter", None)
    artifacts: list[str] = []
    notes: list[str] = []
    # Set before anything can fail, so the manifest records "no structure"
    # rather than whatever the attribute happens not to be. A sequence input
    # and a fetch that never landed both end here, and both are honest.
    orchestrator._structure_provenance = None
    orchestrator._assembly = None
    opm: dict[str, Any] | None = None

    # ---- Stage 1: resolve input ----------------------------------------
    try:
        if audit and input_form == "pdb_file":
            audit.capture_file(
                system,
                "original_supplied_source",
                details={"input_form": input_form},
                reason="Supplied structure before existing conversion or selection operations.",
            )
        input_pdb = _resolve_input(system, input_form, setup_dir)

        # Recorded here rather than at the manifest, because this is the last
        # moment the file is the one that arrived: chain selection rewrites
        # it, and the question being answered is where the structure came
        # from, not what this run then did to it.
        orchestrator._structure_provenance = structure_provenance(
            system, input_form, input_pdb)
        if audit:
            audit.capture_file(
                input_pdb,
                "resolved_input",
                details={"provenance": orchestrator._structure_provenance},
                reason="Input delivered by the existing resolver.",
            )

        # An OPM file marks its membrane with pseudo-atoms, which are not a
        # molecule: read as one they were a component to parameterise. Taken
        # out, and the file's frame -- oriented, centred at z = 0 -- kept for
        # a bilayer.
        opm = _take_out_opm_markers(input_pdb)
        if opm is not None:
            if audit:
                audit.capture_file(
                    input_pdb,
                    "remove_opm_markers",
                    details=opm,
                    reason="Existing OPM marker removal and membrane frame retention.",
                )
            params["_membrane_frame"] = "opm"
            logger.info(
                "OPM file: %d membrane marker pseudo-atoms taken out; its frame "
                "(membrane normal along z, centre at z = 0%s) is kept.",
                opm["markers"],
                (f", hydrophobic thickness {opm['half_thickness_nm'] * 2:.1f} nm"
                 if opm.get("half_thickness_nm") else ""))

        # One model of an ensemble, where the study names one; where it does
        # not and the file holds several, which one is prepared is said.
        _the_model(input_pdb, params, notes)
        if audit:
            audit.capture_file(
                input_pdb,
                "model_selection",
                details={"requested_model": params.get("model"), "notes": list(notes)},
                reason="Existing model selection result.",
            )

        input_pdb = _the_chains_to_simulate(
            orchestrator, input_pdb, input_form, params, presenter=presenter)
        if audit:
            audit.capture_file(
                input_pdb,
                "assembly_chain_selection",
                details={"assembly": orchestrator._assembly},
                reason="Existing assembly and chain selection result.",
            )

        artifacts.append("input.pdb")
        if presenter:
            label = (
                orchestrator.system if input_form == "pdb_id"
                else Path(orchestrator.system).name
            )
            presenter.step(f"Loaded input: {label}")
    except NotImplementedError as exc:
        # Sequence input: the sequence and the manifest are kept, and setup
        # fails. It returned here as a success with nothing prepared, so the
        # study was recorded "ok" and exited 0 with no structure in it.
        (setup_dir / "input.sequence").write_text(f"{orchestrator.system}\n", encoding="utf-8")
        artifacts.append("input.sequence")
        notes.append(str(exc))
        _write_manifest(setup_dir, orchestrator, input_form, params, artifacts, notes)
        raise StudyError(str(exc), code="environment.backend.missing",
                         given=str(orchestrator.system)) from exc
    except Exception as exc:  # noqa: BLE001 -- network, IO, refusals
        # The manifest is written first, so whatever was learned before the
        # failure survives for diagnosis. Then the failure is raised.
        #
        # It used to be swallowed, on the reasoning that the manifest was the
        # source of truth. In practice that meant a mistyped PDB identifier
        # produced an empty output directory and exit code 0, and any refusal
        # raised here was reported as a successful run. A phase that could not
        # do its job must say so through the channel callers actually read.
        #
        # Note that this is a different situation from an absent optional
        # dependency, which is handled below and does degrade gracefully by
        # design: not having OpenMM installed is a choice, whereas failing to
        # fetch a structure is a failure.
        notes.append(f"Failed to resolve input ({input_form}): {exc}")
        _write_manifest(setup_dir, orchestrator, input_form, params, artifacts, notes)
        raise

    # A file holding several molecules is several ligands. It is divided here,
    # once, so everything after sees one molecule per file.
    if params.get("ligand"):
        from fastmdxplora.setup.ligand import _as_name, expand_ligand_files

        # `ligand_name` carries a default, and a default counted as a name
        # given for every ligand, so two files with no names were refused for
        # having one. The default is in the resolved config a study writes,
        # so the default read back is not a name given either: one name for
        # several ligands is refused in any case.
        given = options.get("ligand_name") or options.get("ligand_resname")
        if isinstance(given, str) and given.strip().upper() == DEFAULTS["ligand_name"]:
            given = None
        told: list[str] = []
        ligands_dir = Path(setup_dir) / "ligands"
        expanded = expand_ligand_files(params["ligand"], ligands_dir, told=told,
                                       named=isinstance(given, (list, tuple)))
        if expanded is not params["ligand"]:
            charge = params.get("ligand_net_charge")
            if charge is not None and not isinstance(charge, (list, tuple)):
                # One number cannot be right for several different molecules,
                # and applying it to each would be a guess.
                raise StudyError(
                    f"`ligand_net_charge` is {charge}, a single number, but "
                    f"the ligand files hold {len(expanded)} molecules. Leave "
                    "`ligand_net_charge` out, and each molecule's own formal "
                    "charges decide its charge."
                , code="config.option.conflicting",
                    options=["ligand_net_charge", "ligand"], context="setup")
            params["ligand"] = expanded
        # Unless the caller named them, several ligands are named by their
        # files (the molecules' own names), as `_auto_ligands` names those
        # it retrieves, so the setup record and the steps after it read them.
        if (isinstance(params["ligand"], (list, tuple)) and len(params["ligand"]) > 1
                and not given):
            params["ligand_name"] = [_as_name(Path(str(f)).stem)
                                     for f in params["ligand"]]
            if params.get("ligand_resname"):
                params["ligand_resname"] = None
        unplaced = None
        if told:
            # The names preparation will give them: the caller's, or the files'.
            names = params.get("ligand_name")
            if not isinstance(names, (list, tuple)) or len(names) != len(expanded):
                names = [_as_name(Path(str(f)).stem) for f in expanded]
            unplaced = _poses_from_the_file(
                [str(n).strip().upper() for n in names],
                [Path(f).parent == ligands_dir for f in expanded],
                input_pdb, params.get("ligand_pose"))
        if not _keep_heterogens(params, input_pdb):
            from fastmdxplora.setup.prepare import _resolve_ligand_names

            supplied = params["ligand"]
            supplied = [supplied] if isinstance(supplied, (str, Path)) else list(supplied)
            left_out = _refuse_a_ligand_with_no_place(
                _resolve_ligand_names(supplied, params.get("ligand_name")), supplied, input_pdb,
                params.get("ligand_pose"), shown=Path(str(orchestrator.system)).name,
                titles_said=unplaced)
            if left_out:
                notes.append(left_out)
                logger.warning("%s", left_out)
        if told:
            if unplaced:
                notes.append(unplaced)
            if presenter:
                for sentence in told:
                    presenter.step(sentence)
                if unplaced:
                    presenter.step(unplaced, status="warning")

    # With the auto policy, the structure decides what to simulate and the
    # chemistry it omits is retrieved before preparation runs, so the rest of
    # the phase sees an ordinary protein-ligand job. With the ligand's
    # chemistry supplied as a file the structure still decides its ions.
    #
    # Deliberately outside the input-resolution try above: that handler
    # downgrades failures to a warning and carries on, which would turn a
    # refusal into a run that reports success while having simulated nothing
    # of the kind.
    auto = str(params.get("heterogens", "auto")).strip().lower() == "auto" \
        and not params.get("keep_heterogens")
    filtered_out = None
    if auto and not params.get("ligand"):
        discovered = _auto_ligands(
            params,
            input_pdb,
            setup_dir,
            orchestrator.system if input_form == "pdb_id" else None,
        )
        # Said beneath the decisions just listed, which are what it explains;
        # a structure with nothing beside the polymer has nothing to explain.
        if presenter and params.get("_heterogen_decisions"):
            presenter.explanation("heterogens")
        if discovered:
            params["ligand"] = discovered
            _validate_ligand_forcefield(params)
            logger.info(
                "Prepared %d ligand file(s) from the structure: %s",
                len(discovered), ", ".join(Path(d).name for d in discovered),
            )
            if presenter:
                presenter.step(
                    "Ligand chemistry from the Chemical Component Dictionary: "
                    + ", ".join(Path(d).stem for d in discovered),
                    explain="ligand_chemistry")
    elif params.get("ligand"):
        params["_reinstated_heterogens"] = _explicit_ligand_resnames(params)
        if auto:
            filtered_out = _ions_beside_a_supplied_ligand(
                params, input_pdb, setup_dir)

    # Every ligand is now known, whether found in the structure or supplied,
    # and nothing has been repaired or solvated yet.
    if params.get("ligand"):
        _refuse_without_a_charge_provider(params)

    # ---- Stage 2: PDBFixer (or skip via fixed_pdb) ---------------------
    if audit:
        audit.decision(
            "heterogen_policy",
            {
                "requested": params.get("heterogens"),
                "decisions": params.get("_heterogen_decisions"),
                "reinstated": params.get("_reinstated_heterogens"),
                "explained": params.get("_explained_heterogens"),
            },
            reason="Existing heterogen classifier outputs. No unavailable reason is inferred.",
        )
    prepared_pdb = setup_dir / "prepared.pdb"
    fixed_pdb = params.get("fixed_pdb")
    params["_input_hydrogens"] = holds_hydrogens(input_pdb)
    if fixed_pdb:
        # User supplied an already-fixed PDB — skip PDBFixer entirely.
        fixed_src = Path(fixed_pdb)
        if not fixed_src.exists():
            notes.append(f"fixed_pdb not found: {fixed_src}")
            if presenter:
                presenter.step(f"fixed_pdb not found: {fixed_src}", status="warning")
            _write_manifest(setup_dir, orchestrator, input_form, params, artifacts, notes)
            artifacts.append("setup_parameters.json")
            return artifacts
        shutil.copy2(fixed_src, prepared_pdb)
        artifacts.append("prepared.pdb")
        if presenter:
            presenter.step(f"Using supplied fixed PDB: {fixed_src.name} (PDBFixer skipped)")
    else:
        try:
            from fastmdxplora.setup.pdbfix import (
                fix_pdb_with_pdbfixer, report_removed_heterogens,
            )

            # When ions are being kept, PDBFixer runs on a structure already
            # filtered to the polymer plus those ions, so "keep heterogens"
            # retains exactly them and nothing else.
            if filtered_out is not None:
                # PDBFixer keeps all of a filtered structure and so reports
                # no removal; beside a supplied ligand nothing else names
                # what the filter left out.
                report_removed_heterogens(
                    filtered_out,
                    reinstated=tuple(params.get("_reinstated_heterogens", ())),
                )
            arguments = _repair_arguments(params, input_pdb)
            done = params.get("_repaired") or {}
            if (done.get("arguments") == arguments
                    and Path(done.get("prepared", "")).is_file()):
                # Repaired already, for a ligand's pKa, with these settings.
                set_by_hand = done["set_by_hand"]
                built = done.get("built") or {}
                logger.info("prepared.pdb is the repair made for the ligands' "
                            "pKa, with the ligands taken out.")
            else:
                settings = dict(arguments)
                built = {}
                set_by_hand = fix_pdb_with_pdbfixer(
                    settings.pop("input_pdb"), str(prepared_pdb), audit=audit,
                    built=built, **settings)
            if built:
                params["_repair_built"] = dict(built)
            artifacts.append("prepared.pdb")
            if set_by_hand:
                # In the record's notes and on screen: a state chosen by hand
                # is a decision a reader of the methods needs to see.
                notes.append("Protonation states set by hand (setup.residue_states): "
                             + "; ".join(set_by_hand) + ".")
            if presenter:
                presenter.step(f"Fixed PDB with PDBFixer (pH={params['ph']})",
                                  explain="protonation")
                if set_by_hand:
                    presenter.step("Protonation states set by hand: "
                                   + "; ".join(set_by_hand))
        except ImportError as exc:
            missing = missing_dependencies()
            notes.append(
                dependency_error_message(missing)
                if missing
                else f"PDBFixer unavailable: {exc}"
            )
            if presenter:
                presenter.step(
                    notes[-1],
                    status="warning",
                )
            _write_manifest(setup_dir, orchestrator, input_form, params, artifacts, notes)
            artifacts.append("setup_parameters.json")
            return artifacts

    # ---- Stage 3: Solvate, ionize, parameterize, serialize -------------
    if audit:
        audit.capture_file(
            prepared_pdb,
            "prepared_solute",
            details={"provided_fixed_pdb": bool(params.get("fixed_pdb"))},
            reason="Prepared solute passed to the existing system builder.",
        )
    try:
        from fastmdxplora.setup.prepare import prepare_system

        produced = prepare_system(
            prepared_pdb,
            setup_dir,
            forcefield=params["forcefield"],
            force_field=params["force_field"],
            water_model=params["water_model"],
            ligand=params["ligand"],
            ligand_forcefield=params["ligand_forcefield"],
            # A list of names, one per ligand, must not be stringified: doing
            # so produced a single "name" of "['Z00', 'Z01', 'Z02']" and
            # defeated multi-ligand support one line after it was added.
            ligand_name=(
                params["ligand_name"]
                if isinstance(params["ligand_name"], (list, tuple))
                or params["ligand_name"] is None
                else str(params["ligand_name"])
            ),
            ligand_net_charge=params["ligand_net_charge"],
            ligand_pose=str(params.get("ligand_pose", "auto")),
            check_ligand_clashes=bool(params["check_ligand_clashes"]),
            ligand_clash_threshold_nm=float(params["ligand_clash_threshold_nm"]),
            solvent_padding_nm=float(params["solvent_padding_nm"]),
            membrane=params.get("membrane"),
            membrane_orient=bool(params.get("membrane_orient", False)),
            membrane_orientation_checked=bool(
                params.get("membrane_orientation_checked", False)),
            membrane_frame=params.get("_membrane_frame"),
            membrane_center_z_nm=(None if params.get("membrane_center_z_nm") is None
                                  else float(params["membrane_center_z_nm"])),
            box_shape=str(params["box_shape"]),
            ion_positive=str(params["ion_positive"]),
            ion_negative=str(params["ion_negative"]),
            ion_concentration_M=float(params["ion_concentration_M"]),
            neutralize=bool(params["neutralize"]),
            nonbonded_method=str(params["nonbonded_method"]),
            nonbonded_cutoff_nm=(None if params.get("nonbonded_cutoff_nm") is None
                                 else float(params["nonbonded_cutoff_nm"])),
            ewald_error_tolerance=float(params["ewald_error_tolerance"]),
            use_switching_function=(None if params.get("use_switching_function") is None
                                    else bool(params["use_switching_function"])),
            switch_distance_nm=params["switch_distance_nm"],
            dispersion_correction=(None if params.get("dispersion_correction") is None
                                   else bool(params["dispersion_correction"])),
            remove_cm_motion=bool(params["remove_cm_motion"]),
            constraints=str(params["constraints"]),
            rigid_water=bool(params["rigid_water"]),
            hydrogen_mass_amu=params["hydrogen_mass_amu"],
            temperature_K=_starting_temperature(params, orchestrator),
        )

        # Only the files. What preparation returns now includes the system
        # size, which the manifest wants and this loop does not: it lists
        # artifacts, and a number is not one.
        for _key, path in produced.items():
            if isinstance(path, (str, Path)):
                artifacts.append(Path(path).relative_to(setup_dir).as_posix())
        if audit and produced.get("topology_pdb"):
            audit.capture_file(
                produced["topology_pdb"],
                "prepared_system",
                details={
                    "n_atoms_solvated": produced.get("n_atoms_solvated"),
                    "resolved_forcefield": produced.get("resolved_forcefield"),
                    "box": produced.get("box"),
                    "membrane": produced.get("membrane"),
                },
                reason="System saved by the existing preparation path.",
            )
        if presenter:
            # What it resolved to, not what was asked for: "auto" tells a
            # reader nothing, and the run recorded the answer.
            resolved = (produced.get("resolved_forcefield") or {}).get("name")
            if params["force_field"]:
                ff_label = ", ".join(params["force_field"])
            elif resolved:
                ff_label = str(resolved)
            elif str(params["forcefield"]) == "auto":
                # Bare, because the step wraps it in parentheses. The banner
                # above already says it was chosen automatically, and
                # "(amber-openff (auto))" was the same nesting this replaced.
                from fastmdxplora.setup.forcefields import AUTO_FORCEFIELD

                ff_label = str(AUTO_FORCEFIELD)
            else:
                ff_label = str(params["forcefield"])
            presenter.step(f"Solvated and parameterized ({ff_label})",
                           explain=("membrane" if params.get("membrane")
                                    else "solvation"))
            if params.get("ligand"):
                small = (((produced.get("resolved_forcefield") or {}).get("ligand")
                          or {}).get("forcefield")
                         or params.get("ligand_forcefield"))
                presenter.step(
                    "Ligand parameters generated" + (f" ({small})" if small else ""),
                    explain="ligand_parameters")
            presenter.step("Wrote system.xml, state.xml, topology.pdb")
    except ImportError as exc:
        missing = missing_dependencies()
        notes.append(
            dependency_error_message(missing)
            if missing
            else f"OpenMM unavailable for parameterization: {exc}"
        )
        if presenter:
            presenter.step(
                notes[-1],
                status="warning",
            )
        _write_manifest(setup_dir, orchestrator, input_form, params, artifacts, notes)
        artifacts.append("setup_parameters.json")
        return artifacts
    except Exception as exc:  # noqa: BLE001 -- template mismatches, box guards
        # The same rule stage 1 states: the manifest is written first, so
        # whatever was learned before the failure survives for diagnosis,
        # and then the failure is raised.
        #
        # Only the ImportError branch above did this, so a run that resolved
        # its structure and then failed in preparation -- a residue no
        # template matches, a cutoff too big for its box -- left an output
        # directory with no manifest at all. The record lost is exactly the
        # one diagnosis wants: which structure arrived, by digest and entry,
        # for the failures where "which structure was this" is the first
        # question. The two machines differed on this for a week -- one had
        # OpenMM and lost the manifest, one lacked it and kept it -- which is
        # what it looks like when only the graceful branch writes the record.
        notes.append(f"preparation failed: {exc}")
        _write_manifest(setup_dir, orchestrator, input_form, params, artifacts, notes)
        raise

    # ---- Stage 4: Manifest --------------------------------------------
    _write_manifest(setup_dir, orchestrator, input_form, params, artifacts, notes,
                    n_atoms_solvated=(produced or {}).get("n_atoms_solvated"),
                    box=(produced or {}).get("box"),
                    resolved=(produced or {}).get("resolved"),
                    membrane=_with_opm_s_thickness(
                        (produced or {}).get("membrane"), opm),
                    ligand_poses=(produced or {}).get("ligand_poses"),
                    metal_sites=(produced or {}).get("metal_sites"))
    artifacts.append("setup_parameters.json")

    if presenter:
        presenter.step("Wrote setup_parameters.json")

    logger.debug("setup: wrote %d artifact(s) to %s", len(artifacts), setup_dir)
    return artifacts


def _resolved_settings(
    params: dict[str, Any],
    resolved_ff: dict[str, Any],
    from_preparation: dict[str, Any] | None,
) -> dict[str, Any]:
    """The settings setup decided, under the names a config uses.

    Only settings that were *worked out*. A value the caller gave is
    already in the config that asked for it, and repeating it here would
    say the phase had chosen something it merely accepted.

    ``ligand_name`` is deliberately absent even though the pipeline
    resolves it: where several ligands are found it becomes a list, and
    the field is declared ``str``, so writing it back produces a config
    that fails its own validation on replay. What was prepared is in
    ``resolved_forcefield.ligand`` instead, which is the shape that
    question already had.
    """
    settings: dict[str, Any] = dict(from_preparation or {})

    # A seed drawn for the random choices setup made, so the preparation
    # can be repeated from the resolved config. One asked for is already in
    # the config that asked.
    if params.get("_random_seed_drawn") and params.get("_random_seed") is not None:
        settings["random_seed"] = int(params["_random_seed"])

    # The force field, as a list of XMLs, is what `force_field` means --
    # and it is the resolution of `forcefield: auto`, which names a family
    # whose membership can change between releases.
    xmls = resolved_ff.get("xmls")
    if xmls and not params.get("force_field"):
        settings["force_field"] = list(xmls)

    # The water model follows the force field where it was not asked for.
    water = resolved_ff.get("water_model")
    if water and not params.get("water_model"):
        settings["water_model"] = str(water)

    # And the small-molecule force field follows it the same way.
    ligand = resolved_ff.get("ligand") or {}
    small_molecule = (ligand.get("forcefield")
                      or resolved_ff.get("small_molecule_forcefield"))
    if small_molecule and not params.get("ligand_forcefield"):
        settings["ligand_forcefield"] = str(small_molecule)

    return {name: value for name, value in settings.items()
            if value is not None}


def _write_manifest(
    setup_dir: Path,
    orchestrator: "FastMDXplora",
    input_form: str,
    params: dict[str, Any],
    artifacts: list[str],
    notes: list[str],
    n_atoms_solvated: int | None = None,
    box: dict[str, Any] | None = None,
    resolved: dict[str, Any] | None = None,
    membrane: dict[str, Any] | None = None,
    ligand_poses: list[dict[str, Any]] | None = None,
    metal_sites: dict[str, Any] | None = None,
) -> None:
    """Write ``setup_parameters.json`` with the full provenance record.

    ``parameters`` is what the phase was handed; ``resolved`` is what it
    decided from that, under the same config names. They are kept apart
    deliberately: ``parameters`` carries private keys this pipeline injects
    (``_retained_pdb`` and its neighbours) and a ``ligand_name`` that
    becomes a list where several ligands were found, neither of which is a
    config setting. ``resolved`` is built from named values, so neither can
    reach the file that has to replay.
    """
    # Record what the force-field selection actually resolved to, so the
    # manifest is reproducible regardless of whether the user picked a named
    # force field or passed a raw XML list.
    resolved_ff: dict[str, Any]
    if params.get("force_field"):
        resolved_ff = {
            "source": "explicit_xml_list",
            "xmls": list(params["force_field"]),
            "water_model": params.get("water_model"),
            # A study carried on with the files its name gave when it was
            # prepared keeps the name it was recorded under.
            **({"name": str(params["forcefield"])}
               if params.get("forcefield") and _the_list_was_the_name(
                   params["forcefield"], params["force_field"]) else {}),
        }
    else:
        from fastmdxplora.setup.forcefields import resolve_forcefield

        try:
            choice = resolve_forcefield(params.get("forcefield"))
            resolved_ff = {
                "source": "named",
                "name": choice.name,
                "xmls": list(choice.xmls),
                "water_model": params.get("water_model") or choice.water_model,
                # The water by its own name, where the box it was built from
                # has another (TIP3P-FB from a `tip3p` box). Only while the
                # box is the force field's own: a resolved_config.yml states
                # it as `water_model: tip3p`, and that is the same water.
                **({"water_name": choice.water_name}
                   if choice.water_name and str(
                       params.get("water_model") or choice.water_model).lower()
                   == str(choice.water_model).lower() else {}),
                "supports_ligand": choice.supports_ligand,
                "small_molecule_forcefield": choice.small_molecule_forcefield,
            }
        except ValueError:
            resolved_ff = {"source": "named", "name": params.get("forcefield")}

    # Record ligand parameterization when a ligand was supplied.
    if params.get("ligand"):
        ligand_files = (
            params["ligand"] if isinstance(params["ligand"], list)
            else [params["ligand"]]
        )
        # The names the ligands were built with, as preparation resolved them.
        try:
            from fastmdxplora.setup.prepare import _resolve_ligand_names

            names = _resolve_ligand_names(ligand_files, params.get("ligand_name"))
            ligand_names: Any = names[0] if len(names) == 1 else names
        except (StudyError, ValueError):
            ligand_names = params.get("ligand_name") or (
                "LIG" if len(ligand_files) == 1
                else [Path(str(f)).stem.upper()[:3] for f in ligand_files])
        resolved_ff["ligand"] = {
            "files": [str(f) for f in ligand_files],
            "name": ligand_names,
            "small_molecule_forcefield": (
                params.get("ligand_forcefield")
                or resolved_ff.get("small_molecule_forcefield")
            ),
            "net_charge": params.get("ligand_net_charge"),
        }
    canonical = {
        "input_pdb": "input.pdb",
        "prepared_pdb": "prepared.pdb",
        "solvated_pdb": "solvated.pdb",
        "topology_pdb": "topology.pdb",
        "system_xml": "system.xml",
        "state_xml": "state.xml",
    }
    manifest = {
        "phase": "setup",
        "input": {
            "system": orchestrator.system,
            "form": input_form,
            # Which structure, past the point the string above still says.
            # Absent for a sequence, and for a fetch that never landed.
            "structure": getattr(orchestrator, "_structure_provenance", None),
            # Which biological assembly was simulated, and why; None where no
            # chains were chosen for the run or the file declares none.
            "assembly": getattr(orchestrator, "_assembly", None),
        },
        "parameters": params,
        # How big the system ended up. A methods section has to state it, and
        # it was only ever logged -- so the report had to say it was not
        # recorded, of a number the run had printed to the terminal.
        "n_atoms_solvated": n_atoms_solvated,
        # The seed the hydrogens and ions were placed with, and whether it
        # was asked for or drawn: the same seed, structure and settings
        # give the same system again.
        "random_seed": ({"seed": int(params["_random_seed"]),
                         "drawn": bool(params.get("_random_seed_drawn"))}
                        if params.get("_random_seed") is not None else None),
        # The periodic cell, in the terms the cutoff is judged against: the
        # vectors, their perpendicular widths, the smallest of them and the
        # volume. Computed on every setup and, until now, read by nothing,
        # so a methods section had to take it from CRYST1 by hand.
        "box": box,
        # For a bilayer: how the protein was placed for it (OPM's frame, the
        # fitted orientation, or its own), the fitted hydrophobic thickness,
        # and what was built -- the lipid, how many, per leaflet. Absent for
        # a box of water.
        # Under its own name: `membrane` in `parameters` is the lipid asked for.
        **({"bilayer": membrane} if membrane else {}),
        "resolved_forcefield": resolved_ff,
        # What was decided about each heterogen, and why: kept, discarded,
        # or re-added with its own chemistry. Empty where no decision was
        # taken per component (the `drop` and `keep` policies).
        "heterogen_decisions": list(params.get("_heterogen_decisions") or []),
        # Each ligand as placed: its file by path and SHA-256, where its pose
        # came from, and from a structure the residue, which of the file's
        # heavy atoms went on which of the structure's, and the
        # stereochemistry checked ("stereochemistry not stated in the file"
        # where there was none). `validation.ligand_mapping` checks a study
        # against it. Absent without ligands.
        **({"ligand_poses": list(ligand_poses)} if ligand_poses else {}),
        # Metals held in a protein site by non-bonded terms alone: what the
        # log advised, and the crystal waters at each that preparation
        # removed. Absent without such a metal.
        **({"metal_sites": dict(metal_sites)} if metal_sites else {}),
        # Settings this phase decided, under their config names, for
        # `resolved_config.yml` to carry. The force field resolution above
        # answers the same question in its own shape and stays where it is;
        # this is the part that has to go back into a config.
        "resolved": _resolved_settings(params, resolved_ff, resolved),
        "artifacts_planned": canonical,
        "artifacts_written": list(artifacts),
        "notes": notes,
    }
    with (setup_dir / "setup_parameters.json").open("w", encoding="utf-8") as fh:
        json.dump(manifest, fh, indent=2, default=str)
    audit = _RECORDER.get()
    if audit is not None:
        audit.manifest(manifest)
