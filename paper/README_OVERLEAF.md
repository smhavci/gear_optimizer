# Compiling the IEEE Paper on Overleaf

The `paper/` directory is a complete, self-contained IEEEtran LaTeX bundle:

- `main.tex` — IEEE conference-format research paper (all 7 required sections, Abstract, Index Terms, 5 tables, 5 figures)
- `references.bib` — 18 BibTeX references
- `figures/` — all 5 vector PDF (and 300-DPI PNG) figures generated directly from the repository scripts
- `graphical_abstract.png` / `graphical_abstract.pdf` — standalone 300-DPI graphical abstract deliverable

## Quick Compile on Overleaf

1. Zip the contents of `paper/` (or upload `main.tex`, `references.bib`, and the `figures/` folder to a new Overleaf project).
2. In Overleaf Menu → **Compiler**, choose **pdfLaTeX** (default).
3. Click **Recompile** to generate the final PDF (strictly ≤ 10 pages in IEEEtran 2-column format).

## Reproducing Every Table & Figure from Code

From the repository root:

```bash
uv run pytest
uv run python -m scripts.compare_with_epa
uv run python -m scripts.compare_with_recorded_drive
uv run python -m scripts.benchmark_optimizers
uv run python -m scripts.plot_pareto_and_benchmarks
uv run python -m scripts.check_resolution --fresh
uv run python -m scripts.check_motorway_speed --fresh
uv run python -m scripts.export_ui_data --fresh
uv run python -m scripts.generate_paper_figures
```
