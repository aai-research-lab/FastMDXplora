"""Typed protein-ligand interactions, frame by frame.

Counting contacts says how much of the protein a ligand touches. This says
what is holding it: a salt bridge a charge change would destroy, a hydrophobic
packing that tolerates one, a hydrogen bond to a backbone that a substitution
cannot reach. That difference is what a medicinal chemist is asking.

Eight interaction types, each implemented against a published criterion named
in the rule's own docstring, in ``interactions``. What can take part is
chemistry, and that is settled first: see ``ligand_chemistry``, which records
how confidently it knew.

The occupancy of each interaction is reported with the observation behind it.
A contact present in three frames of five hundred and one present in four
hundred and fifty are both "present"; only one means anything, and a fraction
alone does not say which is which.
"""

from __future__ import annotations

from pathlib import Path
from typing import Any

import mdtraj as md
import numpy as np
import pandas as pd

from fastmdxplora.analysis.plotting import colour
from fastmdxplora.analysis.base import a_setting_that_is, Analysis
from fastmdxplora.analysis.orchestrator import register_analysis
from fastmdxplora.ligand_detection import resname_selection
from fastmdxplora.refusals import CodedError, StudyError

__all__ = ["ProteinLigandInteractions", "ALL_KINDS"]

#: Every rule, in the order a reader would want them: what holds the ligand
#: most often first. At module level so it can be the declared default of the
#: ``kinds`` option rather than something filled in from None afterwards.
ALL_KINDS = (
    "hydrophobic", "hydrogen_bond", "salt_bridge", "pi_stacking",
    "pi_cation", "halogen_bond", "metal_coordination", "water_bridge",
)


def _row_label(row: Any) -> str:
    """One row of the figure, named so that no other row shares the name.

    A row is an atom pair, and the residue alone does not identify one. On a
    trypsin-benzamidine run the twenty rows drawn included four hydrogen
    bonds to ASP189, five hydrophobic contacts to TRP215 and four to GLN192:
    fourteen of twenty carried a label identical to another row's. A reader
    could not say which pair any of them was, could not cite one, and had
    nothing to warn them that the rows sharing a residue are not independent
    and must not be added up.

    The atoms are what separate them, so the atoms are in the label. Falls
    back to the residue alone where the names are absent, which is what a
    table written before they were recorded looks like.
    """
    kind = getattr(row, "kind", "")
    residue = getattr(row, "residue", "")
    protein_atom = getattr(row, "protein_atom_name", None)
    ligand_atom = getattr(row, "ligand_atom_name", None)
    if not protein_atom or not ligand_atom:
        return f"{kind}  {residue}"
    if isinstance(protein_atom, float) or isinstance(ligand_atom, float):
        return f"{kind}  {residue}"  # NaN from an older table
    return f"{kind}  {residue} {protein_atom}–{ligand_atom}"


class ProteinLigandInteractions(Analysis):
    """What holds the ligand in place, and how well each contact is observed.

    Parameters
    ----------
    ligand_resname : str
        Ligand residue name. Supplied by the orchestrator.
    protein_selection : str, default "protein"
        The other side of the interaction. Usually the whole protein, and
        worth changing in three cases: a complex where only one chain matters
        (``"protein and chainid 0"``), a domain rather than the whole fold
        (``"protein and resid 40 to 180"``), or a receptor that is not a
        protein at all -- ``"nucleic"`` for a ligand bound to DNA or RNA,
        which is a real and common case that the default name does not
        suggest.
    ligand_chemistry : path, optional
        An SDF stating the ligand's chemistry. Where a trajectory came from
        elsewhere and its residue name is not one the Chemical Component
        Dictionary knows, the bond orders otherwise have to be inferred from
        the coordinates -- which is a guess, and a wrong bond order moves a
        hydrogen and invents or destroys a hydrogen bond.
    ligand_net_charge : int, optional
        The ligand's net charge, where you know it. It matters for the
        interactions that are claims about charge: perceiving it from
        coordinates is ambiguous more often than not, and guanidinium comes out
        as an anion if the first balancing charge is taken.
    kinds : sequence of str, default all eight
        Which interactions to look for. Declared as the tuple rather than
        filled in from None, so anything reading the signature -- a form
        drawing a control, the help, a config template -- can say what it
        would do.
    minimum_occupancy : float, default 0.1
        How often an interaction must appear before it counts towards a binding
        mode. Below this, a single fleeting contact splits one arrangement into
        two modes that are really one.
    periodic : bool, default True
        Measure across the periodic boundary where the trajectory carries a
        unit cell.
    **kwargs
        Standard base-class options.

    Outputs
    -------
    ``pl_interactions.dat``
        One row per interaction, with its occupancy, the number of frames it
        was present, and the number of separate times it formed.
    ``pl_interactions.png``
        Occupancy per interaction, drawn so that thinly observed contacts are
        visibly thinly observed.
    """

    name = "pl_interactions"
    description = "Protein-ligand interactions by type"
    requires_ligand = True
    default_selection = None
    #: This works out its own atoms, so a general selection has nothing to
    #: apply to.
    honours_selection = False

    ALL_KINDS = ALL_KINDS

    def __init__(
        self,
        *,
        ligand_resname: str | None = None,
        protein_selection: str = "protein",
        ligand_chemistry: str | None = None,
        ligand_net_charge: int | None = None,
        kinds: Any = ALL_KINDS,
        minimum_occupancy: float = 0.1,
        periodic: bool = True,
        **kwargs: Any,
    ) -> None:
        super().__init__(**kwargs)
        # The numbers first: the ligand's name comes from setup, so a block
        # refused for the name alone hid a value in the wrong unit.
        self.minimum_occupancy = a_setting_that_is(
            minimum_occupancy, analysis="pl_interactions",
            name="minimum_occupancy",
            kind="a fraction of the frames an interaction is seen in",
            usual=0.1, at_least=0.0, at_most=1.0,
            at_most_said="It is a fraction, not a percentage.")
        if not ligand_resname:
            raise StudyError(
                "ProteinLigandInteractions requires `ligand_resname`; it "
                "applies only to protein-ligand complexes."
            , code="analysis.option.missing_companion")
        self.ligand_resname = str(ligand_resname)
        self.protein_selection = str(protein_selection)
        self.ligand_chemistry = ligand_chemistry
        self.ligand_net_charge = (None if ligand_net_charge is None
                                  else int(ligand_net_charge))
        chosen = tuple(kinds) if kinds else ALL_KINDS
        unknown = [k for k in chosen if k not in self.ALL_KINDS]
        if unknown:
            raise StudyError(
                f"Unknown interaction type(s) {unknown}. "
                f"Valid: {', '.join(self.ALL_KINDS)}"
            , code="analysis.option.not_permitted")
        self.kinds = list(chosen)
        self.periodic = bool(periodic)
        from fastmdxplora.analysis.interactions import HBOND_CRITERION

        self.options.update(
            ligand_resname=self.ligand_resname,
            protein_selection=self.protein_selection,
            # Named, because `hbonds` and `pl_hbonds` count hydrogen bonds by
            # other criteria and a reader comparing them should see so.
            hydrogen_bond_criterion=HBOND_CRITERION,
            kinds=self.kinds,
            minimum_occupancy=self.minimum_occupancy,
            periodic=self.periodic,
        )

    def compute(self, traj: md.Trajectory) -> pd.DataFrame:
        from fastmdxplora.analysis import interaction_summary as summary
        from fastmdxplora.analysis import interactions as rules
        from fastmdxplora.analysis.ligand_chemistry import (
    deposit_perceived_chemistry,
    resolve_ligand_chemistry,
)

        ligand = traj.topology.select(resname_selection(self.ligand_resname))
        protein = traj.topology.select(self.protein_selection)
        if len(ligand) == 0:
            raise StudyError(
                f"No atoms match resname {self.ligand_resname!r}."
            , code="analysis.selection.empty")
        if len(protein) == 0:
            raise StudyError(
                f"No atoms match {self.protein_selection!r}."
            , code="analysis.selection.empty")
        water = traj.topology.select("water")

        chemistry = resolve_ligand_chemistry(
            traj, self.ligand_resname, ligand,
            supplied=self.ligand_chemistry,
            # The system simulated first: a run prepared once and then
            # simulated from another study's setup still holds its first.
            run_dir=self._setup_it_simulated() or self._run_directory(),
            net_charge=self.ligand_net_charge,
        )
        # Recorded beside the results, because an interaction computed from
        # perceived bond orders is a different claim from one computed from
        # chemistry that was resolved, and a reader deserves to know which.
        self.findings["ligand_chemistry"] = chemistry.as_record()

        # And deposited where the next reader will find it, when it was
        # inferred rather than read. Otherwise the weakest chemistry in the
        # system is the only kind that leaves no trace of what was used.
        deposited = deposit_perceived_chemistry(
            chemistry, self._run_directory())
        if deposited is not None:
            self.findings["ligand_chemistry"]["deposited"] = str(deposited)

        found: list[Any] = []
        refused: dict[str, str] = {}

        def attempt(kind: str, call) -> None:
            if kind not in self.kinds:
                return
            try:
                found.extend(call())
            except ValueError as refusal:
                # A rule that cannot answer says so, and the run continues:
                # a ligand whose charge is unknown still has hydrogen bonds.
                refused[kind] = str(refusal)

        attempt("hydrogen_bond", lambda: rules.hydrogen_bonds(
            traj, ligand, protein, periodic=self.periodic))
        attempt("hydrophobic", lambda: rules.hydrophobic_contacts(
            traj, ligand, protein, periodic=self.periodic))
        # Every rule takes `periodic`, and every one is given it. Six of the
        # eight did not accept the parameter at all: four passed a hardcoded
        # False to the distance helper and two measured raw Cartesian
        # separation between group centres, while `options.json` recorded
        # that the minimum image had been applied. The option is documented
        # as controlling this, so it has to reach all eight or say less.
        attempt("salt_bridge", lambda: rules.salt_bridges(
            traj, chemistry, ligand, protein, periodic=self.periodic))
        attempt("pi_stacking", lambda: rules.pi_stacking(
            traj, chemistry, ligand, protein, periodic=self.periodic))
        attempt("pi_cation", lambda: rules.pi_cation(
            traj, chemistry, ligand, protein, periodic=self.periodic))
        attempt("halogen_bond", lambda: rules.halogen_bonds(
            traj, chemistry, ligand, protein, periodic=self.periodic))
        # The ions on the protein's side as well: an ion is its own residue
        # and in neither selection, so the rule given the protein alone had
        # no metal to find and never fired.
        ions = rules.metal_ions(traj.topology, exclude=ligand)
        attempt("metal_coordination", lambda: rules.metal_coordination(
            traj, ligand, np.union1d(protein, ions).astype(int),
            periodic=self.periodic))
        attempt("water_bridge", lambda: rules.water_bridges(
            traj, ligand, protein, water, periodic=self.periodic))

        if refused:
            self.findings["not_measured"] = refused

        # Residues the charge and ring tables do not know. Reported rather
        # than refused: one modified residue in a large protein is a footnote,
        # and a selection made entirely of nucleotides is not, and only the
        # person who made the selection can tell which this is.
        unknown = rules.residues_not_covered(traj.topology, protein)
        if unknown:
            self.options["residues_not_examined_for_charge_or_rings"] = unknown

        occupancies = summary.occupancies(found, traj.n_frames)
        modes = summary.binding_modes(
            found, traj.n_frames, minimum_occupancy=self.minimum_occupancy)
        transitions = summary.mode_transitions(modes["per_frame"])

        # Frames with none of the interactions are not in a binding mode.
        bound = [mode for mode in modes["modes"] if mode["interactions"]]
        self.findings["binding_modes"] = bound[:10]
        self.findings["binding_modes_seen"] = len(bound)
        self.findings["interactions_found"] = len(occupancies)
        self.findings["share_in_no_binding_mode"] = round(
            1 - sum(mode["frames"] for mode in bound) / traj.n_frames, 4)
        self.findings["mode_transitions"] = {
            k: v for k, v in transitions.items() if k != "counts"
        }
        self._occupancies = occupancies

        # The exact residue-level table, taken while the per-frame masks are
        # still in hand. Written beside the pair table rather than replacing
        # it: the pairs say which atoms touch, and this says how often the
        # residue does, and neither can be derived from the other.
        # Named by chain and insertion code as well where the structure has
        # them, as `pl_contacts` names its rows: by name and number alone,
        # the same residue of two chains of a dimer was one row, and its
        # frames were added together.
        from fastmdxplora.analysis.residues import named, several_chains

        qualified = several_chains(traj.topology)

        def residue_of(index: int) -> str:
            return named(traj.topology.atom(index).residue, qualified=qualified)

        self._by_residue = summary.residue_occupancies(
            found, traj.n_frames, residue_of)
        # And the frames each pair was present in, for the Viewer to show
        # what holds the ligand in the frame shown, and when each contact
        # formed and broke.
        self._episodes = summary.episodes_of(found, traj.n_frames)
        self._n_frames = int(traj.n_frames)

        if not occupancies:
            return pd.DataFrame(columns=[
                "kind", "ligand_atom", "protein_atom", "residue",
                "ligand_atom_name", "protein_atom_name",
                "frames_present", "frames_total", "occupancy", "episodes",
                "standard_error", "well_sampled",
            ])

        rows = []
        for entry in occupancies:
            record = entry.as_record()
            record["residue"] = residue_of(entry.protein_atom)
            # The atom names, because the indices are the only thing that
            # distinguishes one row from another and an index is not
            # readable. A trypsin run puts four hydrogen bonds to ASP189 and
            # five hydrophobic contacts to TRP215 in the same table: without
            # these, fourteen of twenty rows in the figure carried a label
            # identical to another row's, and no reader could say which pair
            # any of them was, cite one, or know they must not be summed.
            record["ligand_atom_name"] = str(
                traj.topology.atom(entry.ligand_atom).name)
            record["protein_atom_name"] = str(
                traj.topology.atom(entry.protein_atom).name)
            rows.append(record)
        frame = pd.DataFrame(rows)
        return frame.rename(columns={"fraction": "occupancy"})

    def save_data(self, result: "pd.DataFrame", path: Path) -> Path:
        """The pair table, and the exact residue table beside it.

        A residue's occupancy is the union of its pairs' frames, which the
        pair table cannot express: read from it, a residue touched through
        eight atoms is somewhere between the largest single pair and the
        sum of them all. The union is knowable at the point the contacts
        are counted, so it is written rather than left to be estimated.
        """
        written = super().save_data(result, path)

        rows = getattr(self, "_by_residue", None)
        if rows:
            import pandas as _pd

            beside = Path(path).with_name("pl_interactions_by_residue.dat")
            _pd.DataFrame(rows).to_csv(beside, index=False)

        episodes = getattr(self, "_episodes", None)
        if episodes is not None and isinstance(result, pd.DataFrame):
            import json

            pairs = []
            for row in result.itertuples(index=False):
                key = (row.kind, int(row.ligand_atom), int(row.protein_atom))
                pairs.append({
                    "kind": row.kind, "ligand_atom": key[1], "protein_atom": key[2],
                    "residue": row.residue, "ligand_atom_name": row.ligand_atom_name,
                    "protein_atom_name": row.protein_atom_name,
                    "occupancy": float(row.occupancy), "episodes": episodes.get(key, []),
                })
            Path(path).with_name("pl_interactions_frames.json").write_text(json.dumps({
                "about": "Each interaction's runs of analysed frames, [first, last], both "
                         "included; atoms are indices into the topology analysed.",
                "n_frames": getattr(self, "_n_frames", 0), "pairs": pairs,
            }), encoding="utf-8")
        return written

    def _run_directory(self) -> Path | None:
        """The run this analysis belongs to, if FastMDXplora produced it.

        Its setup phase may already have resolved the ligand's chemistry, which
        beats inferring it from coordinates.
        """
        output = getattr(self, "output_dir", None)
        if not output:
            return None
        here = Path(output)
        for candidate in (here, *here.parents):
            if (candidate / "setup" / "ligands").is_dir():
                return candidate
        return None

    def _setup_it_simulated(self) -> Path | None:
        """The setup directory of a system this run took from elsewhere.

        A run given `setup_from` has no ``setup/`` of its own. Its ligand was
        resolved where the named system was prepared, and without looking
        there the chemistry was perceived from the coordinates -- charge
        included, which decides every salt bridge.
        """
        from fastmdxplora.simulation.pipeline import setup_records_of

        output = getattr(self, "output_dir", None)
        if not output:
            return None
        here = Path(output)
        for candidate in (here, *here.parents):
            try:
                records = setup_records_of(candidate)
            except CodedError:
                # The system recorded is not the one there now, so nothing
                # there may be read as this run's.
                return None
            if records is not None and (records / "ligands").is_dir():
                return records
        return None

    def plot(self, result: pd.DataFrame, ax) -> None:
        if result.empty:
            ax.text(0.5, 0.5, "No interactions found", ha="center", va="center",
                    transform=ax.transAxes)
            ax.set_axis_off()
            return

        top = result.head(20).iloc[::-1]
        labels = [_row_label(row) for row in top.itertuples()]
        positions = np.arange(len(top))

        # Thinly observed contacts are drawn hollow. An occupancy resting on
        # one observation should not look like one resting on four hundred,
        # and a footnote is easier to miss than a difference in the bar.
        #
        # A bar with no error bar is plotted paler for the same reason: a
        # missing error bar reads as a small one, and the errors withheld
        # here are not small. A contact seen to form 5 to 9 times is well
        # sampled, so its bar is filled rather than hatched, and pale,
        # because its error is withheld. A hatched bar never has one, so it
        # is pale too, and the notes under the figure count the two apart.
        for position, row in zip(positions, top.itertuples()):
            well = bool(row.well_sampled)
            error = row.standard_error
            given = error is not None and not (isinstance(error, float) and np.isnan(error))
            ax.barh(position, row.occupancy,
                    color=colour("SERIES") if well else "none",
                    edgecolor=colour("SERIES"), hatch=None if well else "///",
                    alpha=1.0 if given else 0.5)
            if given:
                ax.errorbar(row.occupancy, position, xerr=error,
                            color=colour("ACCENT"), capsize=3, fmt="none")

        ax.set_yticks(positions)
        ax.set_yticklabels(labels, fontsize=8)
        ax.set_xlim(0, 1)
        from fastmdxplora.analysis.interaction_summary import bar_notes

        hatched = ~top["well_sampled"].astype(bool)
        bare = top["standard_error"].isna()
        notes = bar_notes(int(hatched.sum()), int(bare.sum()),
                          int((hatched & bare).sum()))
        if notes:
            import textwrap

            # As wide as the figure: 72 characters to 6.4 inches.
            width = max(30, int(11.2 * ax.figure.get_figwidth()))
            # Under the axis and its label: inside, they lay over the lowest
            # bars, which are the least present and so the ones noted.
            ax.annotate("\n".join(textwrap.fill(note, width) for note in notes),
                        xy=(1, 0), xycoords="axes fraction", xytext=(0, -36),
                        textcoords="offset points", ha="right", va="top",
                        fontsize=8, color=colour("ANNOTATION"), annotation_clip=False)

    def default_xlabel(self) -> str | None:
        return "Fraction of frames present"

    def default_ylabel(self) -> str | None:
        return None


register_analysis(ProteinLigandInteractions.name, ProteinLigandInteractions)
