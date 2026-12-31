# Scripts

Helper scripts for development, benchmarking, and release engineering.

- `check_261.py` looks through a folder of studies made by 2.6.1 for what
  2.6.2 corrects (`docs/upgrading.md`). It needs PyYAML and nothing else.
- `make_mark.py` makes FastMDXplora's mark, a three-atom molecule going
  right with each atom's trail behind it, from its atoms, bonds and trails.
  It writes the tab's icon (`src/fastmdxplora/gui/static/fastmdx-mark.svg`),
  prints its shapes for `ICONS["mark"]` in
  `src/fastmdxplora/gui/sidebar_icons.py`, checks that both match it with
  `--check`, and writes a page of the mark at each size in both schemes
  with `--preview FILE`.
- `make_demo.py` packages a finished study made from
  `src/fastmdxplora/demo/3ptb.yml` (run on a GPU) as the demo study in
  `src/fastmdxplora/demo/3ptb/`: what the GUI shows, without what only a
  run needs, and `demo.json` recording the release and the folder it was
  made in. `fastmdx gui --demo DIR` copies it into DIR and opens it.
