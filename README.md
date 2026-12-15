# Error Field Penetration Threshold Calculator

Web app: <https://ebursch.github.io/EF_Penetration_Threshold_Scaling/>

This calculator evaluates the empirical n = 1 and n = 2 error-field penetration thresholds

    δ = 10^C (β_n/l_i)^a β_n^f |I_p|^b R_0^c n_e^d |B_T|^e

with n_e in 10^19 m^-3, B_T in T, R_0 in m and I_p in MA. The uncertainty in δ comes from a
Monte Carlo over the fitted exponents. Each exponent is drawn independently from its
published standard error, and the plasma inputs are treated as exact. The result is reported
as the nominal δ plus lower and upper CDF percentiles (25/75 % by default).

## Scalings

| Name | Source |
|---|---|
| 2026 O,L WLS (Eq. 8), 2026 O,L OLS (Eq. 7) | Bursch *et al.* 2026, PPCF **68** 105004 |
| 2020 O,L,H WLS, 2020 O,L WLS | Logan *et al.* 2020, PPCF **62** 084001 |
| 2017 ITER basis, 2010 ITER basis (β_N, fixed coefficient) | Park *et al.* ITER IDM reports, published in Bandyopadhyay *et al.* 2025, NF **65** 103001, Sec. 2.4.4.2 |
| 2020 n=2 O,L WLS, 2020 n=2 O,L,-C WLS (n = 2) | Logan *et al.* 2020, NF **60** 086010, Table 1 |

The web app has an n = 1 / n = 2 selector that filters this list.

## Tools

- `docs/`: the browser app (GitHub Pages). It handles single points, batch CSV, δ-vs-time,
  custom exponents and variables, and matplotlib figures rendered with Pyodide.
- `ef_scaling.py`: a terminal version of the web app. It pulls EFIT01 and density from
  DIII-D MDSplus, or reads a CSV with `--csv`. Run `python3 ef_scaling.py --help`.
- `main_ef_scaling.py`: a Tk desktop GUI with the built-in scalings.
- `custom_ef_scaling.py`: the Tk GUI with an exponent editor. Saved scalings go in
  `saved_scalings.json`.

The MC distributions are `normal` (default), `flat` (uniform within ±1σ) and
`normal truncated` (Gaussian redrawn beyond ±1.5σ).

## Citation

If you use this tool, please cite:

- E. M. Bursch *et al.* 2026, "Improved n = 1 empirical error field penetration threshold
  scaling with Ohmic and L-mode conventional tokamak plasma discharges",
  *Plasma Phys. Control. Fusion* **68** 105004,
  [doi:10.1088/1361-6587/aea7d6](https://doi.org/10.1088/1361-6587/aea7d6)
  ([arXiv:2604.27317](https://arxiv.org/abs/2604.27317)).

If you use another scaling, please also cite its original paper:

- 2020 n = 1 scalings: N. C. Logan *et al.* 2020, "Robustness of the tokamak error field correction tolerance
  scaling", *Plasma Phys. Control. Fusion* **62** 084001,
  [doi:10.1088/1361-6587/ab9a12](https://doi.org/10.1088/1361-6587/ab9a12).
- 2017 / 2010 ITER basis: I. Bandyopadhyay *et al.* 2025, "MHD, disruptions and control physics: Chapter 4 of the special
  issue: on the path to tokamak burning plasma operation", *Nucl. Fusion* **65** 103001,
  [doi:10.1088/1741-4326/ade7a0](https://doi.org/10.1088/1741-4326/ade7a0).
- 2020 n = 2 scalings: N. C. Logan *et al.* 2020, "Empirical scaling of the n = 2 error field penetration threshold
  in tokamaks", *Nucl. Fusion* **60** 086010,
  [doi:10.1088/1741-4326/ab94f8](https://doi.org/10.1088/1741-4326/ab94f8).

The web app's *Info & Docs* page has BibTeX entries for all four papers.

Contact: Evan Bursch, emb2333@columbia.edu
