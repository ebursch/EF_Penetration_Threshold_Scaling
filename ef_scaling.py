#!/usr/bin/env python3
"""Standalone error-field penetration threshold calculator for omega.

A terminal port of the web calculator (docs/app.js + docs/plot_engine.py).
Run it with no arguments and it walks you through everything:

    python3 ef_scaling.py

    1. pick a scaling relation
    2. enter one shot number, or several ("184927, 176857")
    3. for several shots, pick compare (overlaid) or batch (one run each)
    4. pick times (all EFIT slices / one time / a time range)
    5. it pulls EFIT01 + density from MDSplus, runs the Monte Carlo, writes a
       CSV and publication-style plots

Every prompt has a matching flag, so it also runs unattended:

    python3 ef_scaling.py --shot 184927 --scaling "2026 O,L WLS" --times all

Several shots at once, either overlaid on shared axes (a colour per shot) or as
independent back-to-back runs:

    python3 ef_scaling.py --shots 184927,176857 --multi compare --times all
    python3 ef_scaling.py --shots 184927-184930 --multi batch  --times all

Compare writes one CSV plus one delta-vs-time figure with a differently
coloured line per shot; batch writes the usual per-shot CSV and figures for
each. 'all' follows each shot's own EFIT time base, so shots with different
time bases still plot together. A shot that fails to fetch is reported and
skipped, and the remaining shots still run.

To put two scalings side by side on the same shot, add --compare-scaling
(repeat it for more than one; it is also offered as a prompt when the scaling
is picked interactively):

    python3 ef_scaling.py --shot 184927 --scaling "2026 O,L WLS" \
        --compare-scaling "2020 O,L WLS" --times all

Each scaling still gets its own CSV and figures, plus a combined CSV and a
scaling-comparison figure: nominal delta with its band, a colour per scaling,
the ratio to the first scaling underneath, and the plasma parameter traces the
scalings were evaluated on down the right (--no-param-traces drops them).

The threshold is the empirical power law

    delta = 10^C (beta_n/l_i)^a beta_n^f |I_p|^b R_0^c n_e^d |B_T|^e

with n_e in 10^19 m^-3, B_T in T, R_0 in m, I_p in MA. The uncertainty band
comes from Monte Carlo sampling of the *fitted exponents* (the plasma inputs
are treated as exact), reported by default as the 25/75 CDF percentiles of the
resulting delta distribution -- the web app's default bound mode.

Scalings (please cite both when using this tool):
  2026 O,L OLS / WLS -- E.M. Bursch et al 2026, "Improved n = 1 empirical error
      field penetration threshold scaling with Ohmic and L-mode conventional
      tokamak plasma discharges", Plasma Phys. Control. Fusion 68 105004,
      doi:10.1088/1361-6587/aea7d6 (arXiv:2604.27317), Eqs. 7 and 8.
  2020 O,L,H WLS / O,L WLS -- N.C. Logan et al 2020, "Robustness of the tokamak
      error field correction tolerance scaling", Plasma Phys. Control. Fusion
      62 084001, doi:10.1088/1361-6587/ab9a12.
  2017 / 2010 ITER basis (n = 1; beta_N, not beta_N/l_i) -- ITER EF physics
      bases of J.-K. Park et al (ITER IDM 3VUEES, UMLSUW) as published in
      I. Bandyopadhyay et al 2025, "MHD, disruptions and control physics:
      Chapter 4 ...", Nucl. Fusion 65 103001, Sec. 2.4.4.2,
      doi:10.1088/1741-4326/ade7a0.
  2020 n=2 O,L WLS / O,L,-C WLS (n = 2) -- N.C. Logan et al 2020, "Empirical
      scaling of the n = 2 error field penetration threshold in tokamaks",
      Nucl. Fusion 60 086010, Table 1, doi:10.1088/1741-4326/ab94f8.
"""

from __future__ import annotations

import argparse
import csv
import json
import sys
from contextlib import contextmanager
from pathlib import Path

import numpy as np


# ═══════════════════════ Scaling relations ═══════════════════════
# Key names follow BUILTIN_SCALINGS / EXP_ORDER in docs/app.js; the menu order
# here lists 2026 O,L WLS first.

_Z = (0.0, 0.0)  # a term the fit does not use

BUILTIN_SCALINGS = {
    # n = 1: Bursch et al 2026 PPCF 68 105004, Eqs. 8 (WLS) and 7 (OLS)
    "2026 O,L WLS": {
        "C": (-4.26, 0.09), "bnli": (0.13, 0.06), "bn": _Z, "ip": (-1.01, 0.07),
        "R": (1.57, 0.15),  "ne": (0.56, 0.08),   "BT": (0.30, 0.10),
    },
    "2026 O,L OLS": {
        "C": (-4.31, 0.09), "bnli": (0.25, 0.08), "bn": _Z, "ip": (-0.97, 0.08),
        "R": (1.88, 0.16),  "ne": (0.77, 0.08),   "BT": (0.19, 0.09),
    },
    # n = 1: Logan et al 2020 PPCF 62 084001
    "2020 O,L,H WLS": {
        "C": (-3.62, 0.04), "bnli": (-0.19, 0.05), "bn": _Z, "ip": _Z,
        "R": (0.14, 0.08),  "ne": (0.53, 0.06),    "BT": (-0.95, 0.07),
    },
    "2020 O,L WLS": {
        "C": (-3.46, 0.05), "bnli": (0.15, 0.07), "bn": _Z, "ip": _Z,
        "R": (0.20, 0.07),  "ne": (0.64, 0.06),   "BT": (-1.14, 0.08),
    },
    # n = 1: ITER EF physics bases quoted in Bandyopadhyay et al 2025 NF 65
    # 103001 Sec. 2.4.4.2, delta = A x 1e-4 n_e^a B_T^b R_0^c beta_N^d. A has no
    # quoted uncertainty, so C = log10(A x 1e-4) is held fixed.
    "2017 ITER basis": {
        "C": (-4.3468, 0.0), "bnli": _Z, "bn": (-0.86, 0.14), "ip": _Z,
        "R": (0.81, 0.24),   "ne": (1.4, 0.13), "BT": (-1.8, 0.16),
    },
    "2010 ITER basis": {
        "C": (-4.1487, 0.0), "bnli": _Z, "bn": (-0.69, 0.18), "ip": _Z,
        "R": (0.93, 0.31),   "ne": (1.3, 0.10), "BT": (-2.0, 0.11),
    },
    # n = 2: Logan et al 2020 NF 60 086010 Table 1 (weighted least squares);
    # "-C" excludes the COMPASS data and has no size term.
    "2020 n=2 O,L WLS": {
        "C": (-3.36, 0.06), "bnli": (0.36, 0.11), "bn": _Z, "ip": _Z,
        "R": (1.46, 0.09),  "ne": (1.07, 0.09),   "BT": (-1.52, 0.20),
    },
    "2020 n=2 O,L,-C WLS": {
        "C": (-2.98, 0.05), "bnli": (0.41, 0.08), "bn": _Z, "ip": _Z,
        "R": _Z,            "ne": (0.93, 0.08),   "BT": (-1.28, 0.15),
    },
}

EXP_ORDER = ["C", "bnli", "bn", "ip", "R", "ne", "BT"]

# Plain-text term for each exponent, for the terminal menu.
TERM_TEXT = {
    "bnli": "(beta_n/l_i)", "bn": "beta_n", "ip": "|I_p|", "R": "R_0",
    "ne": "n_e", "BT": "|B_T|",
}

# Accepts the desktop app's key spelling too, so an older saved_scalings.json
# still loads.
_KEY_ALIASES = {
    "bnli_exp": "bnli", "ip_exp": "ip", "R_exp": "R",
    "ne_exp": "ne", "BT_exp": "BT",
}

REQUIRED_COLS = ["n_e", "B_T", "beta_n", "l_i", "R_0", "I_p"]
EXTRA_DATA_COLS = ["q_95", "q_0"]


def load_saved_scalings(path: Path) -> dict:
    """Merge user scalings from a JSON file next to the script.

    Same shape as the web app's localStorage["efp_scalings"] and the repo's
    saved_scalings.json: {name: {C: [val, unc], ..., extras: [...]}}.
    """
    if not path.is_file():
        return {}
    try:
        with path.open() as fh:
            raw = json.load(fh)
    except (OSError, ValueError) as exc:
        print(f"warn: could not read {path}: {exc}", file=sys.stderr)
        return {}

    out = {}
    for name, params in raw.items():
        try:
            scaling = {}
            for key, val in params.items():
                if key == "extras":
                    scaling["extras"] = [
                        {"name": str(e["name"]), "exp": float(e["exp"]),
                         "unc": float(e["unc"])}
                        for e in (val or [])
                    ]
                    continue
                scaling[_KEY_ALIASES.get(key, key)] = (float(val[0]), float(val[1]))
            scaling.setdefault("bn", _Z)   # saved before the beta_N term existed
            missing = [k for k in EXP_ORDER if k not in scaling]
            if missing:
                raise KeyError(", ".join(missing))
            out[str(name)] = scaling
        except (TypeError, ValueError, KeyError, IndexError) as exc:
            print(f"warn: skipping malformed saved scaling {name!r} ({exc})",
                  file=sys.stderr)
    return out


def formula_text(name: str, params: dict) -> str:
    """Plain-text form of formulaLatex() in docs/app.js, for the menu."""
    c_val, c_unc = params["C"]
    # A coefficient quoted without an uncertainty prints as published (A x 1e-4).
    parts = [f"{10.0 ** c_val:.3g}" if c_unc == 0 else f"10^({c_val:g}+-{c_unc:g})"]
    for key in EXP_ORDER:
        if key == "C":
            continue
        val, unc = params[key]
        if val == 0 and unc == 0:
            continue   # term not in this fit
        parts.append(f"{TERM_TEXT[key]}^({val:g}+-{unc:g})")
    for extra in params.get("extras", []):
        parts.append(f"{extra['name']}^({extra['exp']:g}+-{extra['unc']:g})")
    return "delta = " + " ".join(parts)


# ═══════════════════════ Monte Carlo core ════════════════════════
# Port of monteCarloThreshold() in docs/app.js. numpy's default percentile
# interpolation and np.histogram(density=True) match the JS percentile() and
# manual 1000-bin histogram there.

def _mc_rand(dist, nsample, rng):
    """One random draw per exponent, matching _mcRandArray() in docs/app.js."""
    if dist == "flat":
        # Uniform within one standard error, [-1, 1), as in docs/app.js and
        # GPEC ErrorFields/Risk.jl.
        return 2.0 * rng.random(nsample) - 1.0
    r = rng.standard_normal(nsample)
    if dist == "normal truncated":
        while True:
            bad = np.abs(r) > 1.5
            n_bad = int(bad.sum())
            if n_bad == 0:
                break
            r[bad] = rng.standard_normal(n_bad)
    elif dist != "normal":
        raise ValueError(f"Unknown distribution: {dist}")
    return r


def monte_carlo_threshold(inputs, params, dist="normal", nsample=int(1e6),
                          percentiles=(25.0, 75.0), extra_vars=None,
                          bins=1000, rng=None):
    """Propagate the fitted-exponent uncertainties through the power law.

    The uncertainty lives on the *exponents*, not on the plasma inputs, so each
    fitted coefficient gets its own independent random vector. `delta_nom` is
    the deterministic product of the central values -- not the sample mean.

    Returns (delta_nom, pdf, centers, psigL, psigU).
    """
    nsample = int(nsample)
    rng = rng if rng is not None else np.random.default_rng()

    if inputs["l_i"] == 0:
        raise ValueError("l_i = 0")
    x_for = {
        "bnli": inputs["beta_n"] / inputs["l_i"],
        "bn":   inputs["beta_n"],
        "ip":   abs(inputs["I_p"]),
        "R":    inputs["R_0"],
        "ne":   inputs["n_e"],
        "BT":   abs(inputs["B_T"]),
    }

    for key in EXP_ORDER[1:]:
        if params[key] != (0.0, 0.0) and tuple(params[key]) != (0, 0) and not x_for[key] > 0:
            raise ValueError(f"{TERM_TEXT[key]} must be positive for this scaling "
                             f"(got {x_for[key]})")

    delta_nom = 1.0
    delta = np.ones(nsample, dtype=np.float64)

    for key in EXP_ORDER:
        nom, unc = params[key]
        r = _mc_rand(dist, nsample, rng)
        if key == "C":
            delta_nom *= 10.0 ** nom
            delta *= 10.0 ** (nom + unc * r)
        else:
            x = x_for[key]
            delta_nom *= x ** nom
            delta *= x ** (nom + unc * r)

    # User-added variables: each folds an extra x^(alpha±sigma) factor into delta.
    for ev in (extra_vars or []):
        x, nom, unc = ev["value"], ev["exp"], ev["unc"]
        if not (x > 0) or not np.isfinite(nom) or not np.isfinite(unc):
            continue
        r = _mc_rand(dist, nsample, rng)
        delta_nom *= x ** nom
        delta *= x ** (nom + unc * r)

    psig_l, psig_u = np.percentile(delta, list(percentiles))
    pdf, edges = np.histogram(delta, bins=bins, density=True)
    centers = 0.5 * (edges[:-1] + edges[1:])

    return float(delta_nom), pdf, centers, float(psig_l), float(psig_u)


# ═══════════════════════ Bound modes ═════════════════════════════
# Port of _QUARTILE_BOUND_CFG / _SIGMA_BOUND_CFG / currentBoundConfig().

_QUARTILE_BOUND_CFG = {
    "mode": "quartile",
    "percentiles": (25.0, 75.0),
    "neg_col": "25th %", "pos_col": "75th %", "sym_col": "1/2 IQR",
    "neg_csv": "lower_25cdf", "pos_csv": "upper_75cdf", "sym_csv": "half_iqr",
    "summary": "25 / 75 % (IQR)",
    "band_label": "25–75% band",
}

_SIGMA_BOUND_CFG = {
    "mode": "sigma",
    "percentiles": (15.87, 84.13),
    "neg_col": "-1sigma", "pos_col": "+1sigma", "sym_col": "~sigma",
    "neg_csv": "lower_1sigma", "pos_csv": "upper_1sigma",
    "sym_csv": "approx_sigma",
    "summary": "≈±1σ (CDF 15.87 / 84.13 %)",
    "band_label": "≈±1σ band",
}


def bound_config(spec: str) -> dict:
    """Resolve --bounds into a config dict, mirroring currentBoundConfig()."""
    spec = (spec or "quartile").strip().lower()
    if spec in ("quartile", "iqr", "25,75"):
        return dict(_QUARTILE_BOUND_CFG)
    if spec in ("sigma", "1sigma"):
        return dict(_SIGMA_BOUND_CFG)

    try:
        lo, hi = (float(x) for x in spec.split(","))
    except ValueError:
        raise ValueError("--bounds must be 'quartile', 'sigma', or 'lo,hi'")
    lo = max(0.0, min(100.0, lo))
    hi = max(0.0, min(100.0, hi))
    if lo > hi:
        lo, hi = hi, lo
    if (lo, hi) == (25.0, 75.0):
        return dict(_QUARTILE_BOUND_CFG)
    if (lo, hi) == (15.87, 84.13):
        return dict(_SIGMA_BOUND_CFG)

    tag = lambda n: f"{n:g}".replace(".", "p")  # noqa: E731
    return {
        "mode": "cdf",
        "percentiles": (lo, hi),
        "neg_col": f"@{lo:g}%", "pos_col": f"@{hi:g}%", "sym_col": "delta_half",
        "neg_csv": f"lower_{tag(lo)}cdf", "pos_csv": f"upper_{tag(hi)}cdf",
        "sym_csv": "half_width",
        "summary": f"CDF {lo:g}% / {hi:g}%",
        "band_label": f"CDF [{lo:g}%, {hi:g}%] band",
    }


# ═══════════════════════ MDSplus access ══════════════════════════

MDS_DEFAULT_SERVER = "atlas.gat.com"
EFIT_TREE = "efit01"
D3D_TREE = "d3d"

NODE_IP = r"\EFIT01::IPMHD"
NODE_BT = r"\EFIT01::BT0"
NODE_R0 = r"\EFIT01::RMAXIS"
NODE_LI = r"\EFIT01::LI"
NODE_BETAN = r"\EFIT01::BETAN"
NODE_Q95 = r"\EFIT01::Q95"
NODE_Q0 = r"\EFIT01::Q0"

# (label, node, unit conversion)
EFIT_NODES = [
    ("I_p",    NODE_IP,    lambda v: abs(v) / 1e6),   # A -> MA
    ("B_T",    NODE_BT,    lambda v: abs(v)),
    ("R_0",    NODE_R0,    lambda v: v),
    ("l_i",    NODE_LI,    lambda v: v),
    ("beta_n", NODE_BETAN, lambda v: v),
    ("q_95",   NODE_Q95,   lambda v: v),
    ("q_0",    NODE_Q0,    lambda v: v),
]

# Density candidates in priority order. Each carries the factor that converts
# it to 10^19 m^-3:
#   EFIT01::DENSITY reports cm^-3                    -> x 1e-13
#   BCI / PTDATA report 10^13 cm^-3 = 10^19 m^-3     -> x 1.0
DENSITY_CANDIDATES = [
    ("tree", "efit01", r"\EFIT01::DENSITY",         1e-13),
    ("tree", "d3d",    r"\DENSITY",                 1.0),
    ("tree", "d3d",    r"\BCI::DENSITY",            1.0),
    ("tree", "d3d",    r"\BCI::DENV2",              1.0),
    ("tree", "d3d",    r"\BCI::DENV1",              1.0),
    ("tree", "d3d",    r"\BCI::DENR0",              1.0),
    ("pt",   None,     'ptdata("DENSITY", $SHOT)',  1.0),
    ("pt",   None,     'ptdata("DENSV2", $SHOT)',   1.0),
    ("pt",   None,     'ptdata("DENSV1", $SHOT)',   1.0),
]


def import_mdsplus():
    """Prefer the pure-Python thin client, fall back to the full package."""
    try:
        import mdsthin as MDSplus  # type: ignore
        return MDSplus
    except ImportError:
        pass
    try:
        import MDSplus  # type: ignore
        return MDSplus
    except ImportError:
        sys.stderr.write(
            "No MDSplus client found. On omega try `module load mdsplus`, or\n"
            "install the pure-Python thin client with:  pip install mdsthin\n"
        )
        raise


def fetch_trace(conn, node):
    """Return (time_ms, value) for an MDSplus node.

    EFIT dimensions are already in ms; D3D analog signals are usually in
    seconds -- detected by magnitude.
    """
    y = np.asarray(conn.get(node).data(), dtype=float)
    t = np.asarray(conn.get(f"dim_of({node})").data(), dtype=float)
    if t.size and np.nanmax(np.abs(t)) < 100:
        t = t * 1000.0
    return t, y


def sample(t, y, time_ms, half_window=None):
    """Interpolate at time_ms, or average over [t-w, t+w] if a window is given."""
    if t.size == 0 or y.size == 0:
        return float("nan")
    if half_window is None:
        return float(np.interp(time_ms, t, y))
    t0, t1 = time_ms - half_window, time_ms + half_window
    if t0 < t[0] or t1 > t[-1]:
        print(f"  warn: window [{t0:.1f}, {t1:.1f}] ms clipped to signal range "
              f"[{t[0]:.1f}, {t[-1]:.1f}] ms", file=sys.stderr)
    mask = (t >= t0) & (t <= t1)
    if not mask.any():
        return float(np.interp(time_ms, t, y))
    return float(np.nanmean(y[mask]))


def fetch_shot_traces(conn, shot):
    """Pull every signal for a shot once. Returns {label: (t_ms, y)}."""
    traces = {}

    conn.openTree(EFIT_TREE, shot)
    print(f"  opened {EFIT_TREE} for shot {shot}")
    for label, node, _conv in EFIT_NODES:
        try:
            t, y = fetch_trace(conn, node)
            traces[label] = (t, y)
            print(f"  ok  {label:7s} {node:22s} n={y.size:5d}  "
                  f"t in [{t.min():.1f}, {t.max():.1f}] ms")
        except Exception as exc:
            traces[label] = None
            print(f"  --  {label:7s} {node:22s} failed: {exc}", file=sys.stderr)
    try:
        conn.closeTree(EFIT_TREE, shot)
    except Exception:
        pass

    # Density -- walk the candidate chain until one works.
    traces["n_e"] = None
    n_e_factor = 1.0
    opened = set()
    for kind, tree, expr, factor in DENSITY_CANDIDATES:
        try:
            if kind == "tree":
                if tree not in opened:
                    conn.openTree(tree, shot)
                    opened.add(tree)
                target = expr
            else:
                target = expr.replace("$SHOT", str(shot))
            y = np.asarray(conn.get(target).data(), dtype=float)
            t = np.asarray(conn.get(f"dim_of({target})").data(), dtype=float)
            if t.size and np.nanmax(np.abs(t)) < 100:
                t = t * 1000.0
            if y.size == 0:
                raise RuntimeError("empty data")
            traces["n_e"] = (t, y)
            n_e_factor = factor
            print(f"  ok  {'n_e':7s} {target:22s} n={y.size:5d}  "
                  f"t in [{t.min():.1f}, {t.max():.1f}] ms  x{factor:g}")
            break
        except Exception as exc:
            print(f"  --  {'n_e':7s} {expr:22s} failed: {exc}", file=sys.stderr)
    for tree in opened:
        try:
            conn.closeTree(tree, shot)
        except Exception:
            pass

    if traces["n_e"] is None:
        raise RuntimeError(f"no density signal found for shot {shot}")

    traces["_n_e_factor"] = n_e_factor
    return traces


def rows_from_traces(traces, shot, times, half_window=None):
    """Sample every trace at each requested time. Returns a list of row dicts."""
    n_e_factor = traces["_n_e_factor"]
    rows = []
    for time_ms in times:
        row = {"shot": shot, "time_ms": float(time_ms)}
        for label, _node, conv in EFIT_NODES:
            tr = traces.get(label)
            row[label] = (float("nan") if tr is None
                          else conv(sample(tr[0], tr[1], time_ms, half_window)))
        t_ne, y_ne = traces["n_e"]
        row["n_e"] = sample(t_ne, y_ne, time_ms, half_window) * n_e_factor
        rows.append(row)
    return rows


# ═══════════════════════ Row filtering ═══════════════════════════

def filter_rows(rows, ip_min_ma):
    """Drop slices where the power law is undefined. Returns (kept, reasons).

    The first two checks mirror the web app's batch validation (non-numeric
    input, l_i = 0); the |I_p| gate additionally removes the pre-breakdown and
    post-rampdown slices that come with an all-times run.
    """
    kept = []
    reasons = {"low Ip": 0, "l_i = 0": 0, "non-positive or NaN input": 0}
    for row in rows:
        vals = [row.get(c, float("nan")) for c in REQUIRED_COLS]
        if any(not np.isfinite(v) or v <= 0 for v in vals):
            reasons["non-positive or NaN input"] += 1
            continue
        if row["l_i"] == 0:
            reasons["l_i = 0"] += 1
            continue
        if abs(row["I_p"]) < ip_min_ma:
            reasons["low Ip"] += 1
            continue
        kept.append(row)
    return kept, {k: v for k, v in reasons.items() if v}


def resolve_extras(params, row, manual):
    """Resolve a scaling's custom variables against a data row.

    Mirrors the web app's batch mode: each custom variable matches a data
    column by name (case-insensitive), falling back to a manual value from
    --extra. The value must be positive.
    """
    specs = params.get("extras") or []
    if not specs:
        return []
    lower = {k.lower(): v for k, v in row.items()}
    out = []
    for spec in specs:
        name = spec["name"]
        x = lower.get(name.lower(), manual.get(name.lower()))
        if x is None or not np.isfinite(x) or x <= 0:
            raise ValueError(
                f'custom variable "{name}" needs a positive value; no matching '
                f'data column and no --extra {name}=<value> given'
            )
        out.append({"name": name, "value": float(x),
                    "exp": spec["exp"], "unc": spec["unc"]})
    return out


# ═══════════════════════ Terminal prompts ════════════════════════

def _read(prompt):
    try:
        return input(prompt).strip()
    except (EOFError, KeyboardInterrupt):
        print("\naborted.")
        sys.exit(1)


def ask(prompt, default=None):
    suffix = f" [{default}]" if default is not None else ""
    while True:
        raw = _read(f"{prompt}{suffix}: ")
        if raw:
            return raw
        if default is not None:
            return str(default)
        print("  please enter a value.")


def ask_float(prompt, default=None, minimum=None):
    while True:
        raw = ask(prompt, default)
        try:
            val = float(raw)
        except ValueError:
            print(f"  '{raw}' is not a number.")
            continue
        if minimum is not None and val < minimum:
            print(f"  must be >= {minimum}.")
            continue
        return val


def ask_int(prompt, default=None):
    while True:
        raw = ask(prompt, default)
        try:
            return int(float(raw))
        except ValueError:
            print(f"  '{raw}' is not an integer.")


def ask_choice(prompt, options, default_idx=0):
    """Numbered menu. `options` is a list of (key, description) pairs."""
    print()
    for i, (key, desc) in enumerate(options, start=1):
        print(f"  {i}. {key}")
        if desc:
            print(f"       {desc}")
    while True:
        raw = ask(f"\n{prompt}", default_idx + 1)
        try:
            idx = int(raw)
        except ValueError:
            # Allow typing the name directly.
            match = [k for k, _ in options if k.lower() == raw.lower()]
            if match:
                return match[0]
            print(f"  '{raw}' is not one of the options.")
            continue
        if 1 <= idx <= len(options):
            return options[idx - 1][0]
        print(f"  pick a number between 1 and {len(options)}.")


def parse_shots_arg(spec):
    """Parse a shot list: '184927,176857', spaces, or an inclusive 'a-b' range.

    Order is preserved (it sets the plot colours) and duplicates are dropped.
    """
    shots = []
    for token in str(spec).replace(",", " ").split():
        if "-" in token[1:]:
            first, _, last = token.partition("-")
            try:
                lo, hi = int(first), int(last)
            except ValueError:
                raise ValueError(f"'{token}' is not a shot number or a-b range")
            if hi < lo:
                lo, hi = hi, lo
            candidates = range(lo, hi + 1)
        else:
            try:
                candidates = [int(token)]
            except ValueError:
                raise ValueError(f"'{token}' is not a shot number")
        for shot in candidates:
            if shot not in shots:
                shots.append(shot)
    if not shots:
        raise ValueError("no shot numbers given")
    return shots


def parse_times_arg(spec):
    """Parse --times: 'all', a single ms value, or 'start:stop:step'."""
    spec = spec.strip()
    if spec.lower() == "all":
        return ("all", None)
    if ":" in spec:
        parts = spec.split(":")
        if len(parts) != 3:
            raise ValueError("time range must be start:stop:step")
        start, stop, step = (float(p) for p in parts)
        if step <= 0:
            raise ValueError("step must be positive")
        return ("range", (start, stop, step))
    return ("single", (float(spec), None))


# ═══════════════════════ Plot style ══════════════════════════════
# rcParams, palette and panel labels lifted from docs/plot_engine.py.

import matplotlib
matplotlib.use("Agg")          # omega is headless
import matplotlib.pyplot as plt  # noqa: E402

DEFAULT_PALETTE = [
    "#4C72B0", "#DD8452", "#55A467", "#C44E52", "#8172B2",
    "#937860", "#DA8BC3", "#8C8C8C", "#CCB974", "#64B5CD",
]

PANEL_LABELS = {
    "delta":  (r"$\delta_\mathrm{nominal}$", None),
    "I_p":    (r"$|I_p|$", "MA"),
    "B_T":    (r"$|B_T|$", "T"),
    "n_e":    (r"$n_e$", r"$10^{19}\,\mathrm{m}^{-3}$"),
    "beta_n": (r"$\beta_n$", None),
    "l_i":    (r"$l_i$", None),
    "R_0":    (r"$R_0$", "m"),
    "bnli":   (r"$\beta_n / l_i$", None),
    "q_95":   (r"$q_{95}$", None),
    "q_0":    (r"$q_0$", None),
}

# Input traces drawn beside the scaling-comparison panel, top to bottom.
COMPARE_PARAM_PANELS = ["I_p", "B_T", "n_e", "bnli", "q_95", "R_0"]

# The inputs are the same whatever scaling is applied to them, so the parameter
# column is neutral-coloured rather than taking a palette slot.
PARAM_TRACE_COLOR = "#37474F"

# In the comparison figure colour distinguishes scalings, so shots -- if there
# is more than one -- are distinguished by line style instead.
SHOT_LINESTYLES = ["-", "--", ":", "-."]

DELTA_LABEL = r"$\delta$ (Dominant EF / $B_T$)"

# Title offset, in points: enough to clear the "x10^-N" scientific-notation
# offset text matplotlib draws just above the top-left of the axes.
TITLE_PAD = 18


@contextmanager
def styled():
    """Serif publication style, matching _styled() in docs/plot_engine.py."""
    rc = {
        "font.family":       "serif",
        "font.size":         11,
        "axes.titlesize":    13,
        "axes.labelsize":    12,
        "xtick.labelsize":   10,
        "ytick.labelsize":   10,
        "legend.fontsize":   10,
        "axes.grid":         False,
        "grid.color":        "#dddddd",
        "grid.alpha":        0.5,
        "grid.linestyle":    "-",
        "axes.spines.top":   True,
        "axes.spines.right": True,
        "axes.edgecolor":    "#000000",
        "xtick.direction":   "out",
        "ytick.direction":   "out",
        "figure.facecolor":  "#ffffff",
        "axes.facecolor":    "#ffffff",
        "savefig.facecolor": "#ffffff",
        "mathtext.fontset":  "dejavuserif",
    }
    with matplotlib.rc_context(rc):
        yield


def _sci_y(ax):
    try:
        ax.ticklabel_format(axis="y", style="sci", useMathText=True,
                            scilimits=(0, 0))
    except Exception:
        pass


def _legend(ax, outside=True):
    """Legend parked outside the axes on the right, so it never covers data.

    bbox_inches="tight" in _save() grows the canvas to fit it.
    """
    if outside:
        leg = ax.legend(loc="upper left", bbox_to_anchor=(1.02, 1.0),
                        frameon=True, fontsize=10, borderaxespad=0.0)
    else:
        leg = ax.legend(loc="best", frameon=True, fontsize=10)
    if leg:
        leg.get_frame().set_edgecolor("#888888")
        leg.get_frame().set_alpha(0.9)
    return leg


def _save(fig, base: Path, written: list):
    for ext in ("png", "pdf"):
        path = base.with_suffix(f".{ext}")
        fig.savefig(path, dpi=120, bbox_inches="tight",
                    facecolor=fig.get_facecolor())
        written.append(path)
    plt.close(fig)


# Every plot takes `series`: a list of (shot, results) pairs, one entry per
# shot, drawn in a different palette colour. A single-shot run is just the
# one-entry case, so the figures are identical to the pre-multi-shot ones.

def _series_color(i):
    return DEFAULT_PALETTE[i % len(DEFAULT_PALETTE)]


def _time_plot_title(series, scaling_name, cfg, show_band):
    band = f" ({cfg['band_label']})" if show_band else ""
    return (f"Nominal $\\delta$ vs time{band}"
            f" — {_shots_phrase(series)}, {scaling_name}")


def _shots_phrase(series):
    shots = [s for s, _ in series]
    if len(shots) == 1:
        return f"shot {shots[0]}"
    if len(shots) <= 4:
        return "shots " + ", ".join(str(s) for s in shots)
    return f"{len(shots)} shots"


def plot_delta_vs_time(series, scaling_name, cfg, base: Path, written,
                       show_band=True):
    """Single panel: nominal delta with the shaded percentile band, per shot."""
    with styled():
        fig, ax = plt.subplots(figsize=(7.5, 4.2), dpi=120)
        for i, (shot, results) in enumerate(series):
            t = np.array([r["time_ms"] for r in results], dtype=float)
            nom = np.array([r["delta_nominal"] for r in results], dtype=float)
            color = _series_color(i)
            if show_band:
                lo = np.array([r["psigL"] for r in results], dtype=float)
                hi = np.array([r["psigU"] for r in results], dtype=float)
                ax.fill_between(t, lo, hi, color=color, alpha=0.20,
                                label=cfg["band_label"] if i == 0 else None)
            ax.plot(t, nom, color=color, lw=1.4, marker="o", markersize=5.5,
                    label=f"shot {shot}")
        ax.set_xlabel("time (ms)")
        ax.set_ylabel(r"$\delta_\mathrm{nominal}$")
        # pad clears the "x10^-4" offset text matplotlib puts above the axes.
        ax.set_title(_time_plot_title(series, scaling_name, cfg, show_band),
                     pad=TITLE_PAD)
        _sci_y(ax)
        _legend(ax)
        _save(fig, base, written)


def plot_stacked(series, scaling_name, cfg, base: Path, written,
                 show_band=True):
    """Delta panel on top, input parameters stacked below on a shared x axis."""
    panels = ["delta", "I_p", "B_T", "n_e", "bnli", "R_0"]
    n = len(panels)

    with styled():
        fig, axes = plt.subplots(
            n, 1, sharex=True,
            figsize=(7.5, max(3.4, 2.2 * n)), dpi=120,
            gridspec_kw={"hspace": 0.10},
        )
        for ax, key in zip(axes, panels):
            for i, (shot, results) in enumerate(series):
                t = np.array([r["time_ms"] for r in results], dtype=float)
                color = _series_color(i)
                if key == "delta":
                    nom = np.array([r["delta_nominal"] for r in results])
                    if show_band:
                        lo = np.array([r["psigL"] for r in results])
                        hi = np.array([r["psigU"] for r in results])
                        ax.fill_between(
                            t, lo, hi, color=color, alpha=0.20,
                            label=cfg["band_label"] if i == 0 else None)
                    ax.plot(t, nom, color=color, lw=1.4, marker="o",
                            markersize=5.5, label=f"shot {shot}")
                else:
                    src = "beta_n_l_i" if key == "bnli" else key
                    vals = np.array([r.get(src, np.nan) for r in results],
                                    dtype=float)
                    ax.plot(t, vals, color=color, lw=1.4, marker="o",
                            markersize=5.5)
            label_tex, unit = PANEL_LABELS.get(key, (key, None))
            ax.set_ylabel(label_tex if not unit else f"{label_tex} ({unit})")
            _sci_y(ax)

        axes[-1].set_xlabel("time (ms)")
        # Pull the panels up so the suptitle sits close to the top axes rather
        # than floating in whitespace on a tall stacked figure, but leave room
        # for the top panel's "x10^-N" offset text under the title.
        fig.subplots_adjust(top=0.95)
        # TITLE_PAD plus one line for the offset text itself, in figure units.
        top_pad = ((TITLE_PAD + matplotlib.rcParams["font.size"])
                   / (fig.get_figheight() * 72.0))
        fig.suptitle(_time_plot_title(series, scaling_name, cfg, show_band),
                     fontsize=13, y=0.95 + top_pad)
        _legend(axes[0])
        try:
            fig.align_ylabels(list(axes))
        except Exception:
            pass
        _save(fig, base, written)


def plot_pdf(series, scaling_name, cfg, base: Path, written):
    """Single-time view: the Monte Carlo delta distribution, one curve per shot.

    Mirrors render_overplot() in docs/plot_engine.py -- PDF normalized to its
    max, solid nominal line, dashed bound lines.
    """
    with styled():
        fig, ax = plt.subplots(figsize=(7.0, 4.2), dpi=120)
        for i, (shot, result) in enumerate(series):
            centers = np.asarray(result["centers"], dtype=float)
            pdf = np.asarray(result["pdf"], dtype=float)
            y = pdf / pdf.max() if pdf.max() > 0 else pdf
            color = _series_color(i)
            nom, lo, hi = result["delta_nominal"], result["psigL"], result["psigU"]
            ax.fill_between(centers, y, color=color, alpha=0.20)
            ax.plot(centers, y, color=color, lw=1.4,
                    label=f"shot {shot} @ {result['time_ms']:g} ms")
            ax.axvline(nom, color=color, lw=2.0, ls="-",
                       label=r"$\delta_\mathrm{nominal}$" if i == 0 else None)
            ax.axvline(lo, color=color, lw=1.2, ls="--",
                       label=cfg["band_label"] if i == 0 else None)
            ax.axvline(hi, color=color, lw=1.2, ls="--")
        ax.set_xlabel(DELTA_LABEL)
        ax.set_ylabel("Probability density [a.u.]")
        if len(series) == 1:
            res = series[0][1]
            nom, lo, hi = res["delta_nominal"], res["psigL"], res["psigU"]
            ax.set_title(f"{scaling_name}: δ_nom={nom:.2e} "
                         f"(−{nom - lo:.1e}/+{hi - nom:.1e})", pad=TITLE_PAD)
        else:
            ax.set_title(f"{scaling_name} — {_shots_phrase(series)}",
                         pad=TITLE_PAD)
        _sci_y(ax)
        _legend(ax)
        _save(fig, base, written)


def _shot_linestyle(i):
    return SHOT_LINESTYLES[i % len(SHOT_LINESTYLES)]


def _times(results):
    return np.array([r["time_ms"] for r in results], dtype=float)


def _nominals(results):
    return np.array([r["delta_nominal"] for r in results], dtype=float)


def _panel_values(results, key):
    """Pull one input column out of a shot's results, in time order."""
    src = "beta_n_l_i" if key == "bnli" else key
    return np.array([r.get(src, np.nan) for r in results], dtype=float)


def _compare_marker(t):
    """Markers help read a handful of slices but smear a full time base."""
    return "o" if t.size <= 60 else None


def plot_scaling_compare(runs, cfg, base: Path, written, show_band=True,
                         param_traces=True):
    """The same shot(s) under several scalings, side by side with the inputs.

    `runs` is [(scaling_name, series)], series being the usual
    [(shot, results)] -- every scaling evaluated on the same rows, so the
    curves share a time base.

    Left column: nominal delta vs time with the percentile band, a colour per
    scaling, and underneath each scaling's ratio to the first one (the
    baseline). Right column: the input traces the scalings are evaluated on.
    Those are identical across scalings, so they are drawn once per shot in a
    neutral colour rather than repeated per scaling.
    """
    shots = []
    for _, series in runs:
        for shot, _ in series:
            if shot not in shots:
                shots.append(shot)
    ls_of = {shot: _shot_linestyle(i) for i, shot in enumerate(shots)}
    one_shot = len(shots) == 1

    # A panel whose column is missing from the data -- q_95 from a bare CSV,
    # say -- would draw as an empty box, so leave it out.
    panels = []
    if param_traces:
        for key in COMPARE_PARAM_PANELS:
            if any(np.isfinite(_panel_values(res, key)).any()
                   for _, series in runs for _, res in series):
                panels.append(key)

    baseline_name, baseline_series = runs[0]
    baseline = {shot: (_times(res), _nominals(res))
                for shot, res in baseline_series}
    want_ratio = len(runs) > 1

    with styled():
        fig = plt.figure(figsize=(13.0 if panels else 8.0, 6.4), dpi=120)
        outer = fig.add_gridspec(1, 2 if panels else 1,
                                 width_ratios=[1.35, 1.0] if panels else [1.0],
                                 wspace=0.28)
        if want_ratio:
            left = outer[0].subgridspec(2, 1, height_ratios=[3, 1], hspace=0.10)
            ax = fig.add_subplot(left[0])
            axr = fig.add_subplot(left[1], sharex=ax)
            ax.tick_params(labelbottom=False)
        else:
            ax = fig.add_subplot(outer[0])
            axr = None

        band_labelled = False
        for i, (scaling_name, series) in enumerate(runs):
            color = _series_color(i)
            for shot, results in series:
                t = _times(results)
                if show_band:
                    lo = np.array([r["psigL"] for r in results], dtype=float)
                    hi = np.array([r["psigU"] for r in results], dtype=float)
                    ax.fill_between(
                        t, lo, hi, color=color, alpha=0.20,
                        label=None if band_labelled else cfg["band_label"])
                    band_labelled = True
                ax.plot(t, _nominals(results), color=color, lw=1.4,
                        ls=ls_of[shot], marker=_compare_marker(t),
                        markersize=4.5,
                        label=scaling_name if one_shot
                        else f"{scaling_name} — shot {shot}")

        ax.set_ylabel(r"$\delta_\mathrm{nominal}$")
        band = f" ({cfg['band_label']})" if show_band else ""
        ax.set_title(f"Nominal $\\delta$ vs time{band}", pad=TITLE_PAD)
        _sci_y(ax)
        # With the parameter column on the right there is no room to park the
        # legend outside the axes, so it goes inside.
        _legend(ax, outside=not panels)

        if axr is not None:
            axr.axhline(1.0, color="#8C8C8C", lw=1.0, ls="--")
            drawn = False
            for i, (_, series) in enumerate(runs[1:], start=1):
                color = _series_color(i)
                for shot, results in series:
                    if shot not in baseline:
                        continue
                    t = _times(results)
                    base_t, base_nom = baseline[shot]
                    # Same rows in, same times out -- but a shot that failed
                    # under one scaling can leave the pair mismatched.
                    if t.shape != base_t.shape or not np.allclose(t, base_t):
                        continue
                    with np.errstate(divide="ignore", invalid="ignore"):
                        ratio = _nominals(results) / base_nom
                    axr.plot(t, ratio, color=color, lw=1.4, ls=ls_of[shot],
                             marker=_compare_marker(t), markersize=3.5)
                    drawn = True
            if not drawn:
                axr.text(0.5, 0.5, "no shared time base", ha="center",
                         va="center", transform=axr.transAxes, fontsize=10,
                         color="#8C8C8C")
            axr.set_ylabel(f"ratio to\n{baseline_name}", fontsize=9)
            axr.set_xlabel("time (ms)")
        else:
            ax.set_xlabel("time (ms)")

        if panels:
            right = outer[1].subgridspec(len(panels), 1, hspace=0.12)
            for j, key in enumerate(panels):
                axp = fig.add_subplot(right[j], sharex=ax)
                for shot, results in baseline_series:
                    t = _times(results)
                    # Markers matter here: a single-slice run has no line.
                    axp.plot(t, _panel_values(results, key),
                             color=PARAM_TRACE_COLOR, lw=1.2, ls=ls_of[shot],
                             marker=_compare_marker(t), markersize=3.5,
                             label=f"shot {shot}"
                             if j == 0 and not one_shot else None)
                label_tex, unit = PANEL_LABELS.get(key, (key, None))
                axp.set_ylabel(label_tex if not unit
                               else f"{label_tex}\n({unit})", fontsize=10)
                # Labels on the outer edge, clear of the left column.
                axp.yaxis.set_label_position("right")
                axp.yaxis.tick_right()
                axp.tick_params(labelsize=9)
                axp.margins(y=0.15)
                if j == 0:
                    axp.set_title("Plasma parameters — "
                                  f"{_shots_phrase(baseline_series)}", pad=10)
                    if not one_shot:
                        axp.legend(fontsize=8, frameon=True, loc="best")
                if j < len(panels) - 1:
                    axp.tick_params(labelbottom=False)
                else:
                    axp.set_xlabel("time (ms)")

        fig.suptitle(f"{_shots_phrase([(s, None) for s in shots])} — "
                     + " vs ".join(name for name, _ in runs),
                     fontsize=14, y=1.0)
        _save(fig, base, written)


# ═══════════════════════ CSV input (offline testing) ═════════════

def rows_from_csv(path: Path, shot=None):
    """Read rows from a fetch_mds_data.py-style CSV instead of MDSplus."""
    rows = []
    with path.open(newline="") as fh:
        for raw in csv.DictReader(fh):
            lower = {(k or "").strip().lower(): v for k, v in raw.items()}
            row = {}
            for col in ["time_ms"] + REQUIRED_COLS + EXTRA_DATA_COLS:
                try:
                    row[col] = float(lower.get(col.lower(), ""))
                except (TypeError, ValueError):
                    row[col] = float("nan")
            try:
                row["shot"] = int(float(lower.get("shot", shot or 0)))
            except (TypeError, ValueError):
                row["shot"] = shot or 0
            if shot is not None and row["shot"] != shot:
                continue
            rows.append(row)
    if not rows:
        raise RuntimeError(f"no usable rows in {path}")
    return rows


# ═══════════════════════ Driver ══════════════════════════════════

def slugify(name):
    return "".join(c if c.isalnum() else "_" for c in name).strip("_")


def shots_tag(shots):
    """Filename fragment for a shot list, kept short when there are many."""
    if len(shots) <= 4:
        return "_".join(str(s) for s in shots)
    return f"{len(shots)}shots_{shots[0]}_{shots[-1]}"


def open_shot(shot, conn=None, csv_path=None):
    """Load one shot from MDSplus (or the CSV) once.

    Returns (traces, csv_rows, base_times); exactly one of traces/csv_rows is
    set, and base_times is that shot's own native time base.
    """
    if csv_path is not None:
        rows = rows_from_csv(csv_path, shot=shot)
        base_times = np.array([r["time_ms"] for r in rows], dtype=float)
        return None, rows, base_times
    traces = fetch_shot_traces(conn, shot)
    base_times = traces["I_p"][0] if traces.get("I_p") else np.array([])
    return traces, None, base_times


def times_for_mode(mode, spec, base_times, half_window):
    """Turn the time selection into an array of ms, plus the half-window to use.

    'all' follows each shot's own time base, so a multi-shot run does not force
    one shot's EFIT slices onto another.
    """
    if mode == "all":
        return np.asarray(base_times, dtype=float), half_window
    if mode == "single":
        return (np.array([spec[0]], dtype=float),
                half_window if half_window is not None else spec[1])
    start, stop, step = spec
    return np.arange(start, stop + 0.5 * step, step, dtype=float), half_window


def rows_for_times(shot, traces, csv_rows, times, half_window):
    """Sample one shot's signals at the requested times."""
    if traces is not None:
        return rows_from_traces(traces, shot, times, half_window)

    # CSV path: interpolate the stored columns onto the requested times.
    src_t = np.array([r["time_ms"] for r in csv_rows], dtype=float)
    order = np.argsort(src_t)
    src_t = src_t[order]
    cols = {col: np.array([csv_rows[i][col] for i in order], dtype=float)
            for col in REQUIRED_COLS + EXTRA_DATA_COLS}
    rows = []
    for time_ms in times:
        row = {"shot": shot, "time_ms": float(time_ms)}
        for col, vals in cols.items():
            row[col] = sample(src_t, vals, time_ms, half_window)
        rows.append(row)
    return rows


def prepare_rows(shot, rows, ip_min):
    """Drop a shot's unusable slices, reporting what went.

    Hoisted out of run_shot so a multi-scaling run can filter once and hand
    every scaling the identical rows -- filtering again is then a silent no-op.
    """
    n_before = len(rows)
    rows, dropped = filter_rows(rows, ip_min)
    if dropped:
        detail = ", ".join(f"{n} {why}" for why, n in dropped.items())
        print(f"\nShot {shot}: dropped {n_before - len(rows)} of {n_before} "
              f"slices ({detail})")
    if not rows:
        raise RuntimeError(f"shot {shot}: no valid time slices left after "
                           f"filtering")
    return rows


def run_shot(shot, rows, params, cfg, args, manual_extras, rng):
    """Filter a shot's rows and Monte Carlo each surviving slice."""
    rows = prepare_rows(shot, rows, args.ip_min)

    print(f"Shot {shot}: running {len(rows)} time slice(s) ...")
    results = []
    keep_pdf = len(rows) == 1
    for i, row in enumerate(rows, start=1):
        extras = resolve_extras(params, row, manual_extras)
        nom, pdf, centers, lo, hi = monte_carlo_threshold(
            row, params, dist=args.dist, nsample=args.nsample,
            percentiles=cfg["percentiles"], extra_vars=extras, rng=rng,
        )
        res = dict(row)
        res["beta_n_l_i"] = row["beta_n"] / row["l_i"]
        res["delta_nominal"] = nom
        res["psigL"] = lo
        res["psigU"] = hi
        if keep_pdf:
            res["pdf"] = pdf
            res["centers"] = centers
        results.append(res)
        if len(rows) > 1 and (i % 10 == 0 or i == len(rows)):
            print(f"  {i}/{len(rows)} slices done", end="\r", flush=True)
    if len(rows) > 1:
        print()
    return results


def write_results_csv(results, out_csv: Path, scaling_name, cfg, args):
    """Write one CSV covering every result row (multi-shot runs share a file).

    Bound columns hold absolute delta percentile values, not offsets -- the
    convention docs/app.js has used since commit 171b19d.
    """
    if out_csv.suffix.lower() != ".csv":
        out_csv = out_csv.with_suffix(".csv")
    if out_csv.parent and not out_csv.parent.exists():
        out_csv.parent.mkdir(parents=True, exist_ok=True)

    fieldnames = (["shot", "time_ms"] + REQUIRED_COLS + EXTRA_DATA_COLS
                  + ["beta_n_l_i", "scaling", "dist", "nsample",
                     "delta_nominal", cfg["neg_csv"], cfg["pos_csv"],
                     cfg["sym_csv"]])
    with out_csv.open("w", newline="") as fh:
        writer = csv.DictWriter(fh, fieldnames=fieldnames, extrasaction="ignore")
        writer.writeheader()
        for res in results:
            out = {k: res.get(k) for k in fieldnames}
            # A scaling-comparison CSV mixes scalings, so each row carries its
            # own name; single-scaling runs fall back to the argument.
            out["scaling"] = res.get("scaling") or scaling_name
            out["dist"] = args.dist
            out["nsample"] = args.nsample
            out[cfg["neg_csv"]] = res["psigL"]
            out[cfg["pos_csv"]] = res["psigU"]
            out[cfg["sym_csv"]] = 0.5 * (res["psigU"] - res["psigL"])
            writer.writerow(out)
    print(f"\nWrote {out_csv}  ({len(results)} rows)")
    return out_csv


def make_plots(series, scaling_name, cfg, base: Path, show_band=True):
    """Draw the figures appropriate to the run and return the paths written."""
    written = []
    single_time = all(len(res) == 1 for _, res in series)
    if single_time:
        plot_pdf([(shot, res[0]) for shot, res in series], scaling_name, cfg,
                 Path(f"{base}_pdf"), written)
    else:
        plot_delta_vs_time(series, scaling_name, cfg,
                           Path(f"{base}_delta_vs_time"), written,
                           show_band=show_band)
        plot_stacked(series, scaling_name, cfg, Path(f"{base}_stacked"),
                     written, show_band=show_band)
    for path in written:
        print(f"Wrote {path}")
    return written


def make_scaling_compare_plots(runs, cfg, base: Path, show_band=True,
                               param_traces=True):
    """Draw the scaling-comparison figure and return the paths written."""
    written = []
    plot_scaling_compare(runs, cfg, Path(f"{base}_scaling_compare"), written,
                         show_band=show_band, param_traces=param_traces)
    for path in written:
        print(f"Wrote {path}")
    return written


def summarize(shot, results, cfg):
    """Print the per-shot delta summary."""
    lo_p, hi_p = cfg["percentiles"]
    if len(results) == 1:
        r = results[0]
        print(f"  shot {shot}, t = {r['time_ms']:g} ms")
        print(f"    delta_nominal = {r['delta_nominal']:.4e}")
        print(f"    {lo_p:g}% / {hi_p:g}% = {r['psigL']:.4e} / {r['psigU']:.4e}")
    else:
        noms = np.array([r["delta_nominal"] for r in results])
        i_min, i_max = int(np.argmin(noms)), int(np.argmax(noms))
        print(f"  shot {shot}: delta_nominal spans {noms.min():.4e} "
              f"(t={results[i_min]['time_ms']:g} ms) to {noms.max():.4e} "
              f"(t={results[i_max]['time_ms']:g} ms)")


def main(argv=None):
    p = argparse.ArgumentParser(
        description=__doc__,
        formatter_class=argparse.RawDescriptionHelpFormatter,
    )
    p.add_argument("--shot", type=int, help="DIII-D shot number")
    p.add_argument("--shots", action="append", default=[], metavar="LIST",
                   help="several shots: '184927,176857', or an inclusive "
                        "'184927-184930' range; repeatable")
    p.add_argument("--multi", choices=["compare", "batch", "both"],
                   help="what to do with several shots: 'compare' (one CSV and "
                        "one overlaid plot, a colour per shot), 'batch' (an "
                        "independent run, CSV and plots per shot), or 'both'")
    p.add_argument("--no-band", action="store_true",
                   help="omit the shaded percentile bands from the delta vs "
                        "time plots (useful when comparing many shots)")
    p.add_argument("--scaling", help="scaling name, e.g. '2026 O,L WLS'")
    p.add_argument("--compare-scaling", action="append", default=[],
                   metavar="NAME",
                   help="also run the same shots and times under this scaling "
                        "and draw the comparison figure; repeat the flag for "
                        "more than one (scaling names contain commas, so they "
                        "cannot be given as one comma-separated list)")
    p.add_argument("--no-param-traces", action="store_true",
                   help="omit the plasma parameter column from the right of "
                        "the scaling-comparison figure")
    p.add_argument("--times",
                   help="'all', a single time in ms, or start:stop:step in ms")
    p.add_argument("--half-window", type=float, default=None,
                   help="average each sample over +-this many ms instead of interpolating")
    p.add_argument("--server", default=MDS_DEFAULT_SERVER,
                   help=f"MDSplus server (default: {MDS_DEFAULT_SERVER})")
    p.add_argument("--nsample", type=int, default=1000000,
                   help="Monte Carlo samples per time slice (default: 1000000)")
    p.add_argument("--dist", default="normal",
                   choices=["normal", "flat", "normal truncated"],
                   help="exponent sampling distribution (default: normal)")
    p.add_argument("--bounds", default="quartile",
                   help="'quartile' (25/75, default), 'sigma' (15.87/84.13), "
                        "or a custom 'lo,hi' CDF percentile pair")
    p.add_argument("--extra", action="append", default=[], metavar="NAME=VALUE",
                   help="value for a custom scaling variable with no matching "
                        "data column; repeatable")
    p.add_argument("--ip-min", type=float, default=0.1,
                   help="drop slices with |I_p| below this, in MA (default: 0.1)")
    p.add_argument("--out", help="output CSV path (plots reuse its stem)")
    p.add_argument("--no-plot", action="store_true", help="write the CSV only")
    p.add_argument("--seed", type=int, default=None,
                   help="RNG seed, for reproducible runs")
    p.add_argument("--csv", type=Path, default=None,
                   help="read shot data from this CSV instead of MDSplus")
    args = p.parse_args(argv)

    try:
        cfg = bound_config(args.bounds)
    except ValueError as exc:
        p.error(str(exc))

    manual_extras = {}
    for item in args.extra:
        if "=" not in item:
            p.error(f"--extra must look like NAME=VALUE, got {item!r}")
        name, _, val = item.partition("=")
        try:
            manual_extras[name.strip().lower()] = float(val)
        except ValueError:
            p.error(f"--extra {name} value must be a number")

    # Validated before anything is printed or prompted for, so a typo fails fast.
    cli_shots = []
    if args.shot is not None:
        cli_shots.append(args.shot)
    for spec_str in args.shots:
        try:
            for shot in parse_shots_arg(spec_str):
                if shot not in cli_shots:
                    cli_shots.append(shot)
        except ValueError as exc:
            p.error(str(exc))

    print("=" * 66)
    print(" Error-field penetration threshold — scaling + Monte Carlo")
    print("=" * 66)

    # ── 1. scaling ────────────────────────────────────────────────
    all_scalings = dict(BUILTIN_SCALINGS)
    all_scalings.update(load_saved_scalings(Path(__file__).resolve().parent
                                            / "saved_scalings.json"))

    if args.scaling:
        match = [k for k in all_scalings if k.lower() == args.scaling.lower()]
        if not match:
            p.error(f"unknown scaling {args.scaling!r}. "
                    f"Options: {', '.join(all_scalings)}")
        scaling_name = match[0]
        print(f"\nScaling: {scaling_name}")
    else:
        options = [(k, formula_text(k, v)) for k, v in all_scalings.items()]
        scaling_name = ask_choice("Select a scaling", options, default_idx=0)
    params = all_scalings[scaling_name]
    print(f"  {formula_text(scaling_name, params)}")

    # Extra scalings run on exactly the same rows, for the comparison figure.
    compare_names = []
    for want in args.compare_scaling:
        want = want.strip()
        match = [k for k in all_scalings if k.lower() == want.lower()]
        if not match:
            p.error(f"unknown scaling {want!r}. "
                    f"Options: {', '.join(all_scalings)}")
        if match[0] != scaling_name and match[0] not in compare_names:
            compare_names.append(match[0])
    if not args.scaling and not args.compare_scaling:
        others = [k for k in all_scalings if k != scaling_name]
        pick = ask_choice("Compare against a second scaling", [
            ("(none)", "just the scaling selected above"),
        ] + [(k, formula_text(k, all_scalings[k])) for k in others],
            default_idx=0)
        if pick != "(none)":
            compare_names.append(pick)
    for name in compare_names:
        print(f"Comparing against: {name}")
        print(f"  {formula_text(name, all_scalings[name])}")

    scaling_names = [scaling_name] + compare_names

    # ── 2. shots ──────────────────────────────────────────────────
    shots = list(cli_shots)
    if not shots:
        while True:
            try:
                shots = parse_shots_arg(
                    ask("\nShot number(s), comma-separated for several"))
                break
            except ValueError as exc:
                print(f"  {exc}")

    if args.multi:
        multi = args.multi
    elif len(shots) == 1:
        # One shot: the modes coincide, and 'batch' keeps the historical
        # ef_scaling_<shot>_<scaling> output names.
        multi = "batch"
    else:
        multi = ask_choice(f"{len(shots)} shots selected — how to run them", [
            ("compare", "one CSV and one overlaid plot, a colour per shot"),
            ("batch",   "an independent run per shot: its own CSV and plots"),
            ("both",    "the per-shot runs plus the overlaid comparison"),
        ], default_idx=0)
    print(f"\nShots: {', '.join(str(s) for s in shots)}"
          + (f"  (mode: {multi})" if len(shots) > 1 else ""))

    # ── 3. data source ────────────────────────────────────────────
    conn = None
    if args.csv is not None:
        print(f"\nReading shot data from {args.csv}")
    else:
        MDSplus = import_mdsplus()
        print(f"\nConnecting to MDSplus server {args.server!r} ...")
        try:
            conn = MDSplus.Connection(args.server)
        except Exception as exc:
            print(f"error: could not connect to {args.server!r}: {exc}",
                  file=sys.stderr)
            return 1

    def describe_timebase(shot, base_times):
        if base_times.size == 0:
            return
        if args.csv is not None:
            print(f"  shot {shot}: {base_times.size} rows, t in "
                  f"[{base_times.min():.1f}, {base_times.max():.1f}] ms")
        else:
            print(f"\nShot {shot} EFIT01 time base: {base_times.size} slices, "
                  f"{base_times.min():.1f} → {base_times.max():.1f} ms "
                  f"(median spacing {np.median(np.diff(base_times)):.1f} ms)")

    # Load shots up front until one works, so the time prompt can quote a real
    # time base. A shot that fails here is recorded and skipped below rather
    # than sinking the whole run.
    loaded = {}
    failed = []
    for shot in shots:
        try:
            traces, csv_rows, base_times = open_shot(shot, conn, args.csv)
            if base_times.size == 0:
                raise RuntimeError("time base is empty")
        except Exception as exc:
            print(f"error: shot {shot}: {exc}", file=sys.stderr)
            failed.append(shot)
            continue
        loaded[shot] = (traces, csv_rows, base_times)
        describe_timebase(shot, base_times)
        break
    if not loaded:
        print("error: none of the requested shots could be read",
              file=sys.stderr)
        return 1

    # ── 4. times ──────────────────────────────────────────────────
    if args.times:
        try:
            mode, spec = parse_times_arg(args.times)
        except ValueError as exc:
            p.error(str(exc))
    else:
        mode = ask_choice("Select times", [
            ("all",    "every EFIT01 slice, following each shot's own time base"),
            ("single", "one time, in ms"),
            ("range",  "a start:stop:step window, in ms"),
        ], default_idx=0)
        if mode == "single":
            t0 = ask_float("  time (ms)")
            hw = ask("  half-window to average over in ms (blank = interpolate)",
                     default="")
            spec = (t0, float(hw) if hw else None)
        elif mode == "range":
            t0 = ask_float("  start (ms)")
            t1 = ask_float("  stop (ms)")
            dt = ask_float("  step (ms)", default=25.0, minimum=1e-6)
            spec = (t0, t1, dt)
        else:
            spec = None

    # ── 5. rows, then a Monte Carlo pass per scaling ──────────────
    rng = np.random.default_rng(args.seed)
    print(f"\nMonte Carlo: {args.nsample:,} samples, dist='{args.dist}', "
          f"bounds {cfg['summary']}")

    # Sample each shot once. Comparing scalings then re-runs the Monte Carlo on
    # identical rows rather than re-fetching the shot, which also guarantees
    # the compared curves share a time base.
    prepared = []    # [(shot, rows)], in the order the shots were given
    for shot in shots:
        if shot in failed:      # already reported while looking for a time base
            continue
        try:
            if shot in loaded:
                traces, csv_rows, base_times = loaded.pop(shot)
            else:
                traces, csv_rows, base_times = open_shot(shot, conn, args.csv)
                describe_timebase(shot, base_times)
            if base_times.size == 0:
                raise RuntimeError("time base is empty")
            times, half_window = times_for_mode(mode, spec, base_times,
                                                args.half_window)
            if times.size == 0:
                raise RuntimeError("no times selected")
            rows = rows_for_times(shot, traces, csv_rows, times, half_window)
            prepared.append((shot, prepare_rows(shot, rows, args.ip_min)))
        except Exception as exc:
            # One bad shot should not sink the rest of a multi-shot run.
            print(f"error: shot {shot}: {exc}", file=sys.stderr)
            failed.append(shot)

    runs = []        # [(scaling_name, series)], the selected scaling first
    for name in scaling_names:
        if len(scaling_names) > 1:
            print(f"\n── {name} ──")
        series = []
        for shot, rows in prepared:
            try:
                results = run_shot(shot, rows, all_scalings[name], cfg, args,
                                   manual_extras, rng)
            except Exception as exc:
                print(f"error: shot {shot} ({name}): {exc}", file=sys.stderr)
                if shot not in failed:
                    failed.append(shot)
                continue
            for res in results:
                res["scaling"] = name
            series.append((shot, results))
        if series:
            runs.append((name, series))

    if not runs:
        print("error: no shot produced usable results", file=sys.stderr)
        return 1

    # ── 6. CSVs + plots ───────────────────────────────────────────
    out_arg = Path(args.out) if args.out else None
    show_band = not args.no_band

    for scaling_name, series in runs:
        slug = slugify(scaling_name)
        # One --out stem cannot serve several scalings, so each takes its own.
        stem = (None if out_arg is None else out_arg if len(runs) == 1
                else Path(f"{out_arg.with_suffix('')}_{slug}.csv"))

        if multi in ("batch", "both"):
            for shot, results in series:
                if stem is not None:
                    out_csv = (stem if len(series) == 1 and multi == "batch"
                               else Path(f"{stem.with_suffix('')}_{shot}.csv"))
                else:
                    out_csv = Path(f"ef_scaling_{shot}_{slug}.csv")
                out_csv = write_results_csv(results, out_csv, scaling_name,
                                            cfg, args)
                if not args.no_plot:
                    make_plots([(shot, results)], scaling_name, cfg,
                               out_csv.with_suffix(""), show_band=show_band)

        if (multi in ("compare", "both")
                and not (multi == "both" and len(series) == 1)):
            tag = shots_tag([s for s, _ in series])
            if stem is None:
                out_csv = Path(f"ef_scaling_compare_{tag}_{slug}.csv")
            elif multi == "compare":
                out_csv = stem
            else:
                out_csv = Path(f"{stem.with_suffix('')}_compare.csv")
            combined = [res for _, results in series for res in results]
            out_csv = write_results_csv(combined, out_csv, scaling_name,
                                        cfg, args)
            if not args.no_plot:
                make_plots(series, scaling_name, cfg, out_csv.with_suffix(""),
                           show_band=show_band)

    # ── 6b. scaling comparison ────────────────────────────────────
    if len(runs) > 1:
        shots_seen = []
        for _, series in runs:
            for shot, _ in series:
                if shot not in shots_seen:
                    shots_seen.append(shot)
        slugs = "_vs_".join(slugify(name) for name, _ in runs)
        if out_arg is None:
            out_csv = Path(f"ef_scaling_{shots_tag(shots_seen)}_{slugs}.csv")
        else:
            out_csv = Path(f"{out_arg.with_suffix('')}_scaling_compare.csv")
        combined = [res for _, series in runs
                    for _, results in series for res in results]
        out_csv = write_results_csv(combined, out_csv, runs[0][0], cfg, args)
        if not args.no_plot:
            make_scaling_compare_plots(
                runs, cfg, out_csv.with_suffix(""), show_band=show_band,
                param_traces=not args.no_param_traces)

    # ── 7. summary ────────────────────────────────────────────────
    print()
    for scaling_name, series in runs:
        if len(runs) > 1:
            print(f"{scaling_name}:")
        for shot, results in series:
            summarize(shot, results, cfg)
    if failed:
        print(f"\n{len(failed)} shot(s) failed: "
              f"{', '.join(str(s) for s in failed)}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
