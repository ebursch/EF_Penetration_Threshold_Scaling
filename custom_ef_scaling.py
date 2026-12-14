"""
This python script launches a GUI which users can input the parameters:
density (n_e), toroidal field (B_T), normalized beta (beta_n), internal
inductance (l_i), major radius (R_0), and plasma current (I_p) and the
empirical error field penetration threshold is calculated using Monte Carlo
uncertainty propagation.

Users can either enter single values manually or upload a CSV file with
columns: n_e, B_T, beta_n, l_i, R_0, I_p. Results are displayed in a
table and can be exported to CSV.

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
import tkinter as tk
from tkinter import messagebox, ttk, filedialog, simpledialog
import math
import csv
import os
import json
import numpy as np

from matplotlib.backends.backend_tkagg import FigureCanvasTkAgg
from matplotlib.figure import Figure
import matplotlib as mpl

formula_canvas_widget = None
result_canvas_widget = None
batch_results = []
batch_bound_config = None
batch_input_fieldnames = []
_updating_exponents = False

# ── Saved-scalings file (next to this script) ────────────
SAVED_SCALINGS_FILE = os.path.join(
    os.path.dirname(os.path.abspath(__file__)), "saved_scalings.json"
)

# ── Exponent editor constants ────────────────────────────
EXP_KEYS = ["C", "bnli_exp", "bn_exp", "ip_exp", "R_exp", "ne_exp", "BT_exp"]
EXP_LABELS = {
    "C":        "C (log₁₀)",
    "bnli_exp": "β_n/l_i exp",
    "bn_exp":   "β_n exp",
    "ip_exp":   "|I_p| exp",
    "R_exp":    "R₀ exp",
    "ne_exp":   "n_e exp",
    "BT_exp":   "|B_T| exp",
}

# Built-in scaling names that may never be overwritten or deleted
BUILTIN_SCALING_NAMES = {
    "2026 O,L WLS", "2026 O,L OLS",
    "2020 O,L,H WLS", "2020 O,L WLS",
    "2017 ITER basis", "2010 ITER basis",
    "2020 n=2 O,L WLS", "2020 n=2 O,L,-C WLS", "Custom",
}


_TERM_LATEX = {
    "bnli_exp": r"\left(\frac{\beta_n}{l_i}\right)",
    "bn_exp":   r"\beta_n",
    "ip_exp":   r"|I_p|",
    "R_exp":    r"R_0",
    "ne_exp":   r"n_e",
    "BT_exp":   r"|B_T|",
}


def get_formula_latex(name: str) -> str:
    """Formula built from SCALINGS, so it always shows the exponents in use.

    Terms fixed at 0 +- 0 are left out; a coefficient quoted without an
    uncertainty is shown as A x 10^k, as published.
    """
    p = SCALINGS.get(name)
    if not p:
        return r"\delta"
    num = lambda v: f"{v:.2f}" if round(v, 2) == v else f"{v:g}"  # noqa: E731
    c_v, c_u = p["C"]
    if c_u == 0:
        mant, exp = f"{10.0 ** c_v:.2e}".split("e")
        out = rf"{mant}\times10^{{{int(exp)}}}"
    else:
        out = rf"10^{{{num(c_v)}\pm{num(c_u)}}}"
    for key in ("bnli_exp", "bn_exp", "ip_exp", "R_exp", "ne_exp", "BT_exp"):
        v, u = p.get(key, (0.0, 0.0))
        if v == 0 and u == 0:
            continue
        out += rf"\,{_TERM_LATEX[key]}^{{{num(v)}\pm{num(u)}}}"
    # \mathrm (not \text, which older matplotlib mathtext lacks); escape
    # underscores and keep spaces.
    safe = name.replace("_", r"\_").replace(" ", r"\ ")
    return rf"\delta_{{\mathrm{{{safe}}}}} = " + out


SCALINGS = {
    "2026 O,L WLS": {
        "C":        (-4.26, 0.09),
        "bnli_exp": ( 0.13, 0.06),
        "ip_exp":   (-1.01, 0.07),
        "bn_exp":   ( 0.00, 0.00),
        "R_exp":    ( 1.57, 0.15),
        "ne_exp":   ( 0.56, 0.08),
        "BT_exp":   ( 0.30, 0.10),
    },
    "2026 O,L OLS": {
        "C":        (-4.31, 0.09),
        "bnli_exp": ( 0.25, 0.08),
        "ip_exp":   (-0.97, 0.08),
        "bn_exp":   ( 0.00, 0.00),
        "R_exp":    ( 1.88, 0.16),
        "ne_exp":   ( 0.77, 0.08),
        "BT_exp":   ( 0.19, 0.09),
    },
    "2020 O,L,H WLS": {
        "C":        (-3.62, 0.04),
        "ne_exp":   ( 0.53, 0.06),
        "BT_exp":   (-.95, 0.07),
        "R_exp":    ( 0.14, 0.08),
        "bnli_exp": (-0.19, 0.05),
        "ip_exp":   ( 0.00, 0.00),
        "bn_exp":   ( 0.00, 0.00),
    },
    "2020 O,L WLS": {
        "C":        (-3.46, 0.05),
        "ne_exp":   ( 0.64, 0.06),
        "BT_exp":   (-1.14, 0.08),
        "R_exp":    ( 0.20, 0.07),
        "bnli_exp": ( 0.15, 0.07),
        "ip_exp":   ( 0.00, 0.00),
        "bn_exp":   ( 0.00, 0.00),
    },
    # ITER EF physics bases quoted in Bandyopadhyay et al 2025 NF 65 103001
    # Sec. 2.4.4.2: delta = A x 1e-4 n_e^a B_T^b R_0^c beta_N^d (beta_N, not
    # beta_N/l_i). A has no quoted uncertainty, so C = log10(A x 1e-4) is fixed.
    "2017 ITER basis": {
        "C":        (-4.3468, 0.0),
        "ne_exp":   ( 1.40, 0.13),
        "BT_exp":   (-1.80, 0.16),
        "R_exp":    ( 0.81, 0.24),
        "bn_exp":   (-0.86, 0.14),
        "bnli_exp": ( 0.00, 0.00),
        "ip_exp":   ( 0.00, 0.00),
    },
    "2010 ITER basis": {
        "C":        (-4.1487, 0.0),
        "ne_exp":   ( 1.30, 0.10),
        "BT_exp":   (-2.00, 0.11),
        "R_exp":    ( 0.93, 0.31),
        "bn_exp":   (-0.69, 0.18),
        "bnli_exp": ( 0.00, 0.00),
        "ip_exp":   ( 0.00, 0.00),
    },
    # n = 2: Logan et al 2020 Nucl. Fusion 60 086010, Table 1 (weighted least
    # squares). "-C" excludes the COMPASS data and has no size term.
    "2020 n=2 O,L WLS": {
        "C":        (-3.36, 0.06),
        "ne_exp":   ( 1.07, 0.09),
        "BT_exp":   (-1.52, 0.20),
        "R_exp":    ( 1.46, 0.09),
        "bnli_exp": ( 0.36, 0.11),
        "ip_exp":   ( 0.00, 0.00),
        "bn_exp":   ( 0.00, 0.00),
    },
    "2020 n=2 O,L,-C WLS": {
        "C":        (-2.98, 0.05),
        "ne_exp":   ( 0.93, 0.08),
        "BT_exp":   (-1.28, 0.15),
        "R_exp":    ( 0.00, 0.00),
        "bnli_exp": ( 0.41, 0.08),
        "ip_exp":   ( 0.00, 0.00),
        "bn_exp":   ( 0.00, 0.00),
    },
}

# Initialize Custom scaling as a copy of the default
SCALINGS["Custom"] = dict(SCALINGS["2026 O,L OLS"])

PARAM_KEY_MAP = {
    "bnli_exp": "beta_n_l_i",
    "bn_exp":   "beta_n",
    "ip_exp":   "I_p",
    "R_exp":    "R_0",
    "ne_exp":   "n_e",
    "BT_exp":   "B_T",
}

# Required CSV columns (case-insensitive matching performed at load time)
REQUIRED_COLUMNS = {"n_e", "B_T", "beta_n", "l_i", "R_0", "I_p"}


# ─────────────────── Saved-scaling I/O ───────────────────

def _read_saved_scalings_file():
    """Return the dict stored in the JSON file, or {} if missing/corrupt."""
    if not os.path.isfile(SAVED_SCALINGS_FILE):
        return {}
    try:
        with open(SAVED_SCALINGS_FILE, "r") as f:
            data = json.load(f)
        if not isinstance(data, dict):
            return {}
        return data
    except Exception:
        return {}


def _write_saved_scalings_file(data: dict):
    with open(SAVED_SCALINGS_FILE, "w") as f:
        json.dump(data, f, indent=2)


def _scaling_to_serialisable(params: dict) -> dict:
    """Convert {key: (val, unc), …} → {key: [val, unc], …} for JSON."""
    return {k: list(v) for k, v in params.items()}


def _scaling_from_serialisable(raw: dict) -> dict:
    """Convert {key: [val, unc], …} → {key: (val, unc), …}."""
    params = {k: tuple(v) for k, v in raw.items()}
    params.setdefault("bn_exp", (0.0, 0.0))   # saved before the beta_N term existed
    return params


def load_saved_scalings_into_app():
    """Called once at startup: pull every saved scaling into SCALINGS."""
    saved = _read_saved_scalings_file()
    for name, raw in saved.items():
        if name in BUILTIN_SCALING_NAMES:
            continue
        try:
            params = _scaling_from_serialisable(raw)
            # Validate it has all required keys
            if all(k in params for k in EXP_KEYS):
                SCALINGS[name] = params
        except Exception:
            pass  # silently skip corrupt entries


def refresh_scaling_dropdown():
    """Rebuild the dropdown values list to include any user-saved scalings."""
    builtin = [k for k in SCALINGS if k in BUILTIN_SCALING_NAMES and k != "Custom"]
    user = sorted(k for k in SCALINGS if k not in BUILTIN_SCALING_NAMES)
    scaling_dropdown["values"] = builtin + user + ["Custom"]


def save_custom_scaling():
    """Prompt for a name, then persist the current exponent values."""
    # Read current exponent entries
    try:
        params = {}
        for key in EXP_KEYS:
            v = float(exp_val_vars[key].get())
            u = float(exp_unc_vars[key].get())
            params[key] = (v, u)
    except ValueError:
        messagebox.showerror("Save Error",
                             "All exponent Value / Uncertainty fields must "
                             "contain valid numbers before saving.")
        return

    name = simpledialog.askstring(
        "Save Custom Scaling",
        "Enter a name for this scaling:",
        parent=root,
    )
    if not name:
        return
    name = name.strip()
    if not name:
        return

    if name in BUILTIN_SCALING_NAMES:
        messagebox.showerror("Save Error",
                             f'"{name}" is a reserved name. '
                             "Please choose a different name.")
        return

    # Confirm overwrite if the name already exists on disk
    saved = _read_saved_scalings_file()
    if name in saved:
        ok = messagebox.askyesno(
            "Overwrite?",
            f'A saved scaling named "{name}" already exists.\n'
            "Do you want to overwrite it?")
        if not ok:
            return

    # Persist
    saved[name] = _scaling_to_serialisable(params)
    _write_saved_scalings_file(saved)

    # Register in runtime dict & dropdown
    SCALINGS[name] = params
    refresh_scaling_dropdown()
    scaling_var.set(name)
    populate_exponent_entries(name)
    update_formula()
    messagebox.showinfo("Saved", f'Scaling "{name}" saved successfully.')


def load_saved_scaling():
    """Show a list of saved scalings and load the chosen one."""
    saved = _read_saved_scalings_file()
    if not saved:
        messagebox.showinfo("Load", "No saved custom scalings found.")
        return

    # Pop up a selection dialog
    win = tk.Toplevel(root)
    win.title("Load Saved Scaling")
    win.geometry("350x300")
    win.transient(root)
    win.grab_set()

    tk.Label(win, text="Select a scaling to load:",
             font=("TkDefaultFont", 10, "bold")).pack(pady=(10, 4))

    listbox = tk.Listbox(win, selectmode="browse")
    names = sorted(saved.keys())
    for n in names:
        listbox.insert("end", n)
    listbox.pack(fill="both", expand=True, padx=10, pady=4)

    btn_row = tk.Frame(win)
    btn_row.pack(fill="x", pady=6)

    def do_load():
        sel = listbox.curselection()
        if not sel:
            messagebox.showwarning("Load", "No scaling selected.", parent=win)
            return
        chosen = names[sel[0]]
        try:
            params = _scaling_from_serialisable(saved[chosen])
            if not all(k in params for k in EXP_KEYS):
                raise ValueError("Missing exponent keys.")
        except Exception as e:
            messagebox.showerror("Load Error", str(e), parent=win)
            return
        SCALINGS[chosen] = params
        refresh_scaling_dropdown()
        scaling_var.set(chosen)
        populate_exponent_entries(chosen)
        update_formula()
        win.destroy()

    def do_delete():
        sel = listbox.curselection()
        if not sel:
            messagebox.showwarning("Delete", "No scaling selected.", parent=win)
            return
        chosen = names[sel[0]]
        ok = messagebox.askyesno(
            "Delete?",
            f'Permanently delete saved scaling "{chosen}"?',
            parent=win)
        if not ok:
            return
        del saved[chosen]
        _write_saved_scalings_file(saved)
        if chosen in SCALINGS and chosen not in BUILTIN_SCALING_NAMES:
            del SCALINGS[chosen]
        refresh_scaling_dropdown()
        # If that was the active scaling, fall back to default
        if scaling_var.get() == chosen:
            scaling_var.set("2026 O,L OLS")
            populate_exponent_entries("2026 O,L OLS")
            update_formula()
        listbox.delete(sel[0])
        names.pop(sel[0])

    tk.Button(btn_row, text="Load", width=10, command=do_load).pack(
        side="left", padx=10)
    tk.Button(btn_row, text="Delete", width=10, command=do_delete).pack(
        side="left", padx=10)
    tk.Button(btn_row, text="Cancel", width=10, command=win.destroy).pack(
        side="right", padx=10)


# ─────────────────── Bound-mode helpers ──────────────────

_SIGMA_BOUND_CONFIG = {
    "percentiles": (15.87, 84.13),
    "cdf_levels":  (15.87, 84.13),
    "neg_latex":   r"$-1\sigma$",
    "pos_latex":   r"$+1\sigma$",
    "neg_col":     "−1σ",
    "pos_col":     "+1σ",
    "sym_col":     "≈σ",
    "neg_csv":     "minus_1sigma",
    "pos_csv":     "plus_1sigma",
    "sym_csv":     "approx_sigma",
    "summary":     "±1σ (CDF 15.87 / 84.13 %)",
}


def _bound_config():
    """Return the bound-mode config used to label and compute MC bounds.

    Inputs are interpreted as CDF percentiles (cumulative probability at or
    below the lower / upper bound). ±1σ is the canonical 15.87 / 84.13 case.
    """
    try:
        mode = bound_mode_var.get()
    except (NameError, AttributeError):
        return dict(_SIGMA_BOUND_CONFIG)

    if mode == "cdf":
        try:
            lo_cdf = float(lower_pct_var.get())
            hi_cdf = float(upper_pct_var.get())
        except (ValueError, TypeError):
            lo_cdf, hi_cdf = 15.87, 84.13
        lo_cdf = max(0.0, min(lo_cdf, 100.0))
        hi_cdf = max(0.0, min(hi_cdf, 100.0))
        if lo_cdf > hi_cdf:
            lo_cdf, hi_cdf = hi_cdf, lo_cdf
        return {
            "percentiles": (lo_cdf, hi_cdf),
            "cdf_levels":  (lo_cdf, hi_cdf),
            "neg_latex":   rf"$\mathrm{{CDF}}={lo_cdf:g}\%$",
            "pos_latex":   rf"$\mathrm{{CDF}}={hi_cdf:g}\%$",
            "neg_col":     f"@{lo_cdf:g}%",
            "pos_col":     f"@{hi_cdf:g}%",
            "sym_col":     "Δ½",
            "neg_csv":     f"lower_{lo_cdf:g}cdf".replace(".", "p"),
            "pos_csv":     f"upper_{hi_cdf:g}cdf".replace(".", "p"),
            "sym_csv":     "half_width",
            "summary":     f"CDF {lo_cdf:g}% / {hi_cdf:g}%",
        }
    return dict(_SIGMA_BOUND_CONFIG)


# ─────────────────── Monte Carlo core ────────────────────

def monte_carlo_threshold(test_dict, scaling_title,
                          dist="normal", nsample=int(1e6), bins=1000,
                          percentiles=(15.87, 84.13)):
    nsample = int(nsample)
    params = SCALINGS[scaling_title]
    length = len(params)

    work = dict(test_dict)
    if "bnli_exp" in params:
        if work["l_i"] == 0:
            raise ValueError("l_i must be non-zero.")
        work["beta_n_l_i"] = work["beta_n"] / work["l_i"]

    if dist == "flat":
        rands = 2.0 * np.random.rand(length, nsample) - 1.0   # uniform within ±1σ
    elif dist == "normal":
        rands = np.random.randn(length, nsample)
    elif dist == "normal truncated":
        rands = np.random.randn(length, nsample)
        while True:
            bad = np.where(np.abs(rands) > 1.5)
            if bad[0].size == 0:
                break
            rands[bad[0], bad[1]] = np.random.randn(bad[0].size)
    else:
        raise ValueError(f"Unknown distribution: {dist}")

    alpha_nom = {}
    alpha_mc  = {}
    for idx, (key, (val, unc)) in enumerate(params.items()):
        alpha_nom[key] = val
        alpha_mc[key]  = val + unc * rands[idx]

    delta_nominal = np.float64(1.0)
    delta_distrib = np.ones(nsample, dtype=np.float64)

    for key in params:
        if key == "C":
            delta_nominal = delta_nominal * 10.0 ** alpha_nom[key]
            delta_distrib = delta_distrib * 10.0 ** alpha_mc[key]
        else:
            x = work[PARAM_KEY_MAP[key]]
            delta_nominal = delta_nominal * x ** alpha_nom[key]
            delta_distrib = delta_distrib * x ** alpha_mc[key]

    pdf, bin_edges = np.histogram(delta_distrib, bins=bins, density=True)
    psigL, psigU = np.percentile(delta_distrib, list(percentiles))

    return delta_nominal, delta_distrib, pdf, bin_edges, psigL, psigU


# ─────────────────── Exponent editor helpers ─────────────

def populate_exponent_entries(name):
    """Fill exponent entry fields from the named scaling."""
    global _updating_exponents
    _updating_exponents = True
    params = SCALINGS[name]
    for key in EXP_KEYS:
        val, unc = params[key]
        exp_val_vars[key].set(f"{val:g}")
        exp_unc_vars[key].set(f"{unc:g}")
    _updating_exponents = False


def on_exponent_changed(*args):
    """Called when any exponent entry is edited by the user."""
    if _updating_exponents:
        return
    try:
        custom = {}
        for key in EXP_KEYS:
            v = float(exp_val_vars[key].get())
            u = float(exp_unc_vars[key].get())
            custom[key] = (v, u)
    except ValueError:
        return  # incomplete input; wait for valid numbers
    SCALINGS["Custom"] = custom
    scaling_var.set("Custom")
    update_formula()


def on_scaling_selected(event=None):
    """Called when the user picks a scaling from the dropdown."""
    name = scaling_var.get()
    if name != "Custom":
        populate_exponent_entries(name)
    update_formula()


# ─────────────────── Single-point calc ───────────────────

def calculate_threshold_single():
    global result_canvas_widget

    try:
        n_e    = float(entry_density.get())
        B_T    = float(entry_toroidal_field.get())
        beta_n = float(entry_beta_n.get())
        l_i    = float(entry_l_i.get())
        R_0    = float(entry_major_radius.get())
        I_p    = float(entry_plasma_current.get())
    except ValueError:
        messagebox.showerror("Input Error", "Invalid numerical input.")
        return

    if l_i == 0:
        messagebox.showerror("Input Error", "l_i must be non-zero.")
        return

    test_dict = {
        "n_e": n_e, "B_T": abs(B_T), "beta_n": beta_n,
        "l_i": l_i, "R_0": R_0, "I_p": abs(I_p),
    }

    s       = scaling_var.get()
    dist    = dist_var.get()
    nsample = int(float(nsample_var.get()))
    bc      = _bound_config()

    try:
        (delta_nominal, delta_distrib,
         pdf, bin_edges, psigL, psigU) = monte_carlo_threshold(
            test_dict, s, dist=dist, nsample=nsample,
            percentiles=bc["percentiles"])
    except Exception as e:
        messagebox.showerror("Calculation Error", str(e))
        return

    sigma_approx = (psigU - psigL) / 2.0

    if result_canvas_widget is not None:
        result_canvas_widget.destroy()
        result_canvas_widget = None

    mpl.rcParams['mathtext.fontset'] = 'dejavuserif'
    fig = Figure(figsize=(7, 3.5), dpi=120)
    ax = fig.add_subplot(111)
    bc = 0.5 * (bin_edges[:-1] + bin_edges[1:])
    ax.fill_between(bc, pdf, alpha=0.35, color="steelblue")
    ax.plot(bc, pdf, color="steelblue", lw=1.2)
    ax.axvline(delta_nominal, color="k", ls="-",  lw=1.5, label="Nominal")
    ax.axvline(psigL, color="r", ls="--", lw=1.2,
               label=f"{bc['neg_latex']} ({psigL:.2e})")
    ax.axvline(psigU, color="r", ls="--", lw=1.2,
               label=f"{bc['pos_latex']} ({psigU:.2e})")
    ax.set_xlabel(r"$\delta$  (Error-field penetration threshold)")
    ax.set_ylabel("Probability density")
    ax.set_title(
        rf"$\delta = {delta_nominal:.3e}$"
        rf"$\;(-{delta_nominal - psigL:.2e}\;/\;+{psigU - delta_nominal:.2e})$"
        f"\n{s}  |  MC: {nsample:,}  |  dist: {dist}  |  bounds: {bc['summary']}",
        #f"  |  $\\beta_n/l_i$ = {beta_n / l_i:.3f}",
        fontsize=10)
    ax.legend(fontsize=8)
    fig.tight_layout()

    canvas = FigureCanvasTkAgg(fig, master=result_frame)
    canvas.draw()
    result_canvas_widget = canvas.get_tk_widget()
    result_canvas_widget.pack(fill="both", expand=True)


# ─────────────────── CSV / batch calc ────────────────────

def load_csv_and_calculate():
    global batch_results, batch_bound_config, batch_input_fieldnames, result_canvas_widget

    filepath = filedialog.askopenfilename(
        title="Select CSV File",
        filetypes=[("CSV files", "*.csv"), ("All files", "*.*")],
    )
    if not filepath:
        return

    # ── Read & validate CSV ──────────────────────────────────────
    try:
        with open(filepath, newline="") as f:
            reader = csv.DictReader(f)
            raw_fieldnames = reader.fieldnames
            if raw_fieldnames is None:
                raise ValueError("CSV file appears to be empty.")

            # Build case-insensitive column mapping
            col_map = {}
            for raw in raw_fieldnames:
                stripped = raw.strip()
                for req in REQUIRED_COLUMNS:
                    if stripped.lower() == req.lower():
                        col_map[req] = raw  # map required name → actual header
            missing = REQUIRED_COLUMNS - col_map.keys()
            if missing:
                raise ValueError(
                    f"CSV is missing required columns: {', '.join(sorted(missing))}\n"
                    f"Found columns: {', '.join(raw_fieldnames)}\n"
                    f"Required: {', '.join(sorted(REQUIRED_COLUMNS))}"
                )
            rows = list(reader)
            batch_input_fieldnames = [f for f in (raw_fieldnames or []) if f]
    except Exception as e:
        messagebox.showerror("CSV Error", str(e))
        return

    if len(rows) == 0:
        messagebox.showerror("CSV Error", "CSV file contains no data rows.")
        return

    s       = scaling_var.get()
    dist    = dist_var.get()
    nsample = int(float(nsample_var.get()))
    bc      = _bound_config()
    batch_bound_config = bc

    batch_results = []
    errors = []

    for i, row in enumerate(rows, start=1):
        try:
            n_e    = float(row[col_map["n_e"]])
            B_T    = float(row[col_map["B_T"]])
            beta_n = float(row[col_map["beta_n"]])
            l_i    = float(row[col_map["l_i"]])
            R_0    = float(row[col_map["R_0"]])
            I_p    = float(row[col_map["I_p"]])

            if l_i == 0:
                raise ValueError("l_i = 0")

            test_dict = {
                "n_e": n_e, "B_T": abs(B_T), "beta_n": beta_n,
                "l_i": l_i, "R_0": R_0, "I_p": abs(I_p),
            }

            (delta_nom, _, _, _, psigL, psigU) = monte_carlo_threshold(
                test_dict, s, dist=dist, nsample=nsample,
                percentiles=bc["percentiles"])

            minus = delta_nom - psigL
            plus  = psigU - delta_nom
            sigma = (plus + minus) / 2.0

            batch_results.append({
                "row":       i,
                "n_e":       n_e,
                "B_T":       B_T,
                "beta_n":    beta_n,
                "l_i":       l_i,
                "beta_n_l_i": beta_n / l_i,
                "R_0":       R_0,
                "I_p":       I_p,
                "delta_nom": delta_nom,
                "minus":     minus,
                "plus":      plus,
                "sigma":     sigma,
                "raw_row":   dict(row),
            })

        except Exception as e:
            errors.append(f"Row {i}: {e}")

    if errors:
        messagebox.showwarning(
            "Batch Warnings",
            f"{len(errors)} row(s) had errors:\n" + "\n".join(errors[:20]))

    if not batch_results:
        messagebox.showerror("Batch Error", "No valid results were produced.")
        return

    # ── Display results in a Treeview table ──────────────────────
    if result_canvas_widget is not None:
        result_canvas_widget.destroy()
        result_canvas_widget = None

    # Clear anything in result_frame
    for w in result_frame.winfo_children():
        w.destroy()

    columns = ("row", "n_e", "B_T", "β_n", "l_i", "β_n/l_i",
               "R_0", "I_p", "δ_nom",
               bc["neg_col"], bc["pos_col"], bc["sym_col"])

    container = tk.Frame(result_frame)
    container.pack(fill="both", expand=True)

    tree_scroll_y = ttk.Scrollbar(container, orient="vertical")
    tree_scroll_x = ttk.Scrollbar(container, orient="horizontal")
    tree = ttk.Treeview(
        container, columns=columns, show="headings",
        yscrollcommand=tree_scroll_y.set,
        xscrollcommand=tree_scroll_x.set,
        height=min(len(batch_results), 20),
    )
    tree_scroll_y.config(command=tree.yview)
    tree_scroll_x.config(command=tree.xview)

    for col in columns:
        tree.heading(col, text=col)
        tree.column(col, width=90, anchor="center")

    for r in batch_results:
        tree.insert("", "end", values=(
            r["row"],
            f"{r['n_e']:.4g}",
            f"{r['B_T']:.4g}",
            f"{r['beta_n']:.4g}",
            f"{r['l_i']:.4g}",
            f"{r['beta_n_l_i']:.4g}",
            f"{r['R_0']:.4g}",
            f"{r['I_p']:.4g}",
            f"{r['delta_nom']:.3e}",
            f"{r['minus']:.3e}",
            f"{r['plus']:.3e}",
            f"{r['sigma']:.3e}",
        ))

    tree_scroll_y.pack(side="right", fill="y")
    tree_scroll_x.pack(side="bottom", fill="x")
    tree.pack(side="left", fill="both", expand=True)

    # Summary label
    summary_frame = tk.Frame(result_frame)
    summary_frame.pack(fill="x", pady=4)
    tk.Label(
        summary_frame,
        text=f"Processed {len(batch_results)} row(s)  |  Scaling: {s}  |  "
             f"MC samples: {nsample:,}  |  dist: {dist}  |  bounds: {bc['summary']}",
        font=("TkDefaultFont", 9, "italic"),
    ).pack(side="left", padx=8)

    tk.Button(
        summary_frame, text="Export Results to CSV",
        command=export_batch_results,
    ).pack(side="right", padx=8)

    # Update the stored widget ref so single-mode can clear it later
    result_canvas_widget = container


def export_batch_results():
    if not batch_results:
        messagebox.showwarning("Export", "No results to export.")
        return

    filepath = filedialog.asksaveasfilename(
        title="Save Results CSV",
        defaultextension=".csv",
        filetypes=[("CSV files", "*.csv")],
    )
    if not filepath:
        return

    bc = batch_bound_config or _bound_config()

    # Computed columns the export always populates. When an input column has
    # the same name, the computed value wins.
    computed = [
        ("beta_n_l_i",   lambda r: r["beta_n_l_i"]),
        ("delta_nominal", lambda r: r["delta_nom"]),
        (bc["neg_csv"],  lambda r: r["minus"]),
        (bc["pos_csv"],  lambda r: r["plus"]),
        (bc["sym_csv"],  lambda r: r["sigma"]),
    ]

    # Preserve every input column in its original order, then append any
    # computed columns that weren't already present.
    input_cols = list(batch_input_fieldnames or [])
    appended   = [name for name, _ in computed if name not in input_cols]
    fieldnames = ["row"] + input_cols + appended

    try:
        with open(filepath, "w", newline="") as f:
            writer = csv.DictWriter(f, fieldnames=fieldnames, extrasaction="ignore")
            writer.writeheader()
            for r in batch_results:
                raw = r.get("raw_row") or {}
                out = {"row": r["row"]}
                for c in input_cols:
                    out[c] = raw.get(c, "")
                for name, getter in computed:
                    out[name] = getter(r)
                writer.writerow(out)
        messagebox.showinfo("Export", f"Results saved to:\n{filepath}")
    except Exception as e:
        messagebox.showerror("Export Error", str(e))


# ─────────────────── Formula display ─────────────────────

def update_formula(event=None):
    global formula_canvas_widget

    if formula_canvas_widget is not None:
        formula_canvas_widget.destroy()
        formula_canvas_widget = None

    mpl.rcParams['mathtext.fontset'] = 'dejavuserif'
    latex = get_formula_latex(scaling_var.get())
    fig = Figure(figsize=(7, .7), dpi=120)
    ax = fig.add_subplot(111)
    ax.axis('off')
    ax.text(0.5, 0.5, f"${latex}$", ha='center', va='center', fontsize=10)
    canvas = FigureCanvasTkAgg(fig, master=formula_frame)
    canvas.draw()
    formula_canvas_widget = canvas.get_tk_widget()
    formula_canvas_widget.pack(fill="both", expand=True)


# ────────────────────── GUI layout ───────────────────────

root = tk.Tk()
root.title("Error Field Penetration Threshold Calculator (Monte Carlo)")
try:
    root.state("zoomed")              # Windows / macOS
except tk.TclError:
    root.attributes("-zoomed", True)  # X11
# ── Mode selection ───────────────────────────────────────
mode_frame = tk.LabelFrame(root, text="Input Mode", padx=8, pady=4)
mode_frame.grid(row=0, column=0, columnspan=3, sticky="ew", padx=6, pady=4)

mode_var = tk.StringVar(value="single")

def toggle_mode():
    is_single = mode_var.get() == "single"
    state_single = "normal" if is_single else "disabled"
    for w in (entry_density, entry_toroidal_field, entry_beta_n,
              entry_l_i, entry_major_radius, entry_plasma_current):
        w.config(state=state_single)
    btn_calc_single.config(state=state_single)
    btn_load_csv.config(state="disabled" if is_single else "normal")
    # Disable preset buttons in batch mode
    for b in preset_buttons:
        b.config(state=state_single)

tk.Radiobutton(
    mode_frame, text="Single Point", variable=mode_var,
    value="single", command=toggle_mode,
).pack(side="left", padx=10)
tk.Radiobutton(
    mode_frame, text="Batch (CSV Upload)", variable=mode_var,
    value="batch", command=toggle_mode,
).pack(side="left", padx=10)

# ── Top-level container for inputs + exponent editor side-by-side ──
top_container = tk.Frame(root)
top_container.grid(row=1, column=0, columnspan=3, sticky="ew", padx=6, pady=4)

# ── Input fields (left side) ────────────────────────────
input_frame = tk.LabelFrame(top_container, text="Single-Point Inputs", padx=8, pady=4)
input_frame.pack(side="left", fill="both", expand=False, padx=(0, 4))

r = 0
tk.Label(input_frame, text="n_e [10¹⁹ m⁻³]").grid(row=r, column=0, sticky="e", padx=4, pady=2)
entry_density = tk.Entry(input_frame)
entry_density.grid(row=r, column=1, padx=4, pady=2)

r += 1
tk.Label(input_frame, text="|B_T| [T]").grid(row=r, column=0, sticky="e", padx=4, pady=2)
entry_toroidal_field = tk.Entry(input_frame)
entry_toroidal_field.grid(row=r, column=1, padx=4, pady=2)

r += 1
tk.Label(input_frame, text="beta_n").grid(row=r, column=0, sticky="e", padx=4, pady=2)
entry_beta_n = tk.Entry(input_frame)
entry_beta_n.grid(row=r, column=1, padx=4, pady=2)

r += 1
tk.Label(input_frame, text="l_i").grid(row=r, column=0, sticky="e", padx=4, pady=2)
entry_l_i = tk.Entry(input_frame)
entry_l_i.grid(row=r, column=1, padx=4, pady=2)

r += 1
tk.Label(input_frame, text="R_0 [m]").grid(row=r, column=0, sticky="e", padx=4, pady=2)
entry_major_radius = tk.Entry(input_frame)
entry_major_radius.grid(row=r, column=1, padx=4, pady=2)

r += 1
tk.Label(input_frame, text="|I_p| [MA]").grid(row=r, column=0, sticky="e", padx=4, pady=2)
entry_plasma_current = tk.Entry(input_frame)
entry_plasma_current.grid(row=r, column=1, padx=4, pady=2)

# ── Exponent editor (right side) ─────────────────────────
exp_frame = tk.LabelFrame(top_container, text="Scaling Exponents (edit → Custom)", padx=8, pady=4)
exp_frame.pack(side="left", fill="both", expand=True, padx=(4, 0))

tk.Label(exp_frame, text="Parameter", font=("TkDefaultFont", 9, "bold")).grid(
    row=0, column=0, padx=4, pady=2)
tk.Label(exp_frame, text="Value", font=("TkDefaultFont", 9, "bold")).grid(
    row=0, column=1, padx=4, pady=2)
tk.Label(exp_frame, text="± Uncert.", font=("TkDefaultFont", 9, "bold")).grid(
    row=0, column=2, padx=4, pady=2)

exp_val_vars = {}
exp_unc_vars = {}

for i, key in enumerate(EXP_KEYS):
    row_idx = i + 1
    tk.Label(exp_frame, text=EXP_LABELS[key]).grid(row=row_idx, column=0, sticky="e", padx=4, pady=2)

    v = tk.StringVar()
    u = tk.StringVar()
    exp_val_vars[key] = v
    exp_unc_vars[key] = u

    e_val = tk.Entry(exp_frame, textvariable=v, width=10)
    e_val.grid(row=row_idx, column=1, padx=4, pady=2)

    e_unc = tk.Entry(exp_frame, textvariable=u, width=10)
    e_unc.grid(row=row_idx, column=2, padx=4, pady=2)

    v.trace_add("write", on_exponent_changed)
    u.trace_add("write", on_exponent_changed)

# ── Save / Load buttons beneath exponent entries ─────────
exp_btn_row = tk.Frame(exp_frame)
exp_btn_row.grid(row=len(EXP_KEYS) + 1, column=0, columnspan=3, pady=(6, 2))

tk.Button(exp_btn_row, text="Save Scaling…",
          command=save_custom_scaling).pack(side="left", padx=6)
tk.Button(exp_btn_row, text="Load / Delete Saved…",
          command=load_saved_scaling).pack(side="left", padx=6)

# ── Settings ─────────────────────────────────────────────
settings_frame = tk.LabelFrame(root, text="Settings", padx=8, pady=4)
settings_frame.grid(row=2, column=0, columnspan=3, sticky="ew", padx=6, pady=4)

tk.Label(settings_frame, text="Scaling").grid(row=0, column=0, sticky="e", padx=4, pady=2)
scaling_var = tk.StringVar(value="2026 O,L OLS")
scaling_dropdown = ttk.Combobox(
    settings_frame, textvariable=scaling_var,
    values=[k for k in SCALINGS if k in BUILTIN_SCALING_NAMES and k != "Custom"] + ["Custom"],
    state="readonly", width=20)
scaling_dropdown.grid(row=0, column=1, padx=4, pady=2)
scaling_dropdown.bind("<<ComboboxSelected>>", on_scaling_selected)

tk.Label(settings_frame, text="MC Distribution").grid(row=1, column=0, sticky="e", padx=4, pady=2)
dist_var = tk.StringVar(value="normal")
ttk.Combobox(
    settings_frame, textvariable=dist_var,
    values=["normal", "flat", "normal truncated"],
    state="readonly", width=20,
).grid(row=1, column=1, padx=4, pady=2)

tk.Label(settings_frame, text="MC Samples").grid(row=2, column=0, sticky="e", padx=4, pady=2)
nsample_var = tk.StringVar(value="1000000")
tk.Entry(settings_frame, textvariable=nsample_var, width=22).grid(row=2, column=1, padx=4, pady=2)

# Bound-type selector (±1σ vs custom CDF lower / upper percentile)
bound_mode_var = tk.StringVar(value="sigma")
lower_pct_var  = tk.StringVar(value="15.87")
upper_pct_var  = tk.StringVar(value="84.13")


def _populate_sigma_pcts():
    """Sigma mode → CDF 15.87 / 84.13 (the percentile equivalent of ±1σ)."""
    lower_pct_var.set("15.87")
    upper_pct_var.set("84.13")


tk.Label(settings_frame, text="Bound type").grid(row=3, column=0, sticky="e", padx=4, pady=2)
_bound_row = tk.Frame(settings_frame)
_bound_row.grid(row=3, column=1, sticky="w", padx=4, pady=2)
tk.Radiobutton(
    _bound_row, text="±1σ", variable=bound_mode_var, value="sigma",
    command=_populate_sigma_pcts,
).pack(side="left")
tk.Radiobutton(
    _bound_row, text="Custom CDF:", variable=bound_mode_var, value="cdf",
).pack(side="left", padx=(10, 4))
tk.Label(_bound_row, text="lower").pack(side="left")
tk.Entry(_bound_row, textvariable=lower_pct_var, width=6).pack(side="left")
tk.Label(_bound_row, text="%   upper").pack(side="left")
tk.Entry(_bound_row, textvariable=upper_pct_var, width=6).pack(side="left")
tk.Label(_bound_row, text="%").pack(side="left")

# ── Action buttons ───────────────────────────────────────
btn_frame = tk.Frame(root)
btn_frame.grid(row=3, column=0, columnspan=3, pady=6)

btn_calc_single = tk.Button(
    btn_frame, text="Calculate (Single Point)",
    command=calculate_threshold_single)
btn_calc_single.pack(side="left", padx=10)

btn_load_csv = tk.Button(
    btn_frame, text="Load CSV & Calculate Batch",
    command=load_csv_and_calculate, state="disabled")
btn_load_csv.pack(side="left", padx=10)
def populate_defaults(defaults):
    """Fill single-point entries with the given default values."""
    mode_var.set("single")
    toggle_mode()
    for entry, val in defaults.items():
        entry.delete(0, tk.END)
        entry.insert(0, val)


ITER_DEFAULTS = {
    entry_density:        "9.8",    # n_e [10¹⁹ m⁻³]
    entry_toroidal_field: "5.3",    # |B_T| [T]
    entry_beta_n:         "1.8",    # β_n
    entry_l_i:            "1.0",    # l_i
    entry_major_radius:   "6.2",    # R₀ [m]
    entry_plasma_current: "14.9",   # |I_p| [MA]
}

SPARC_L_DEFAULTS = {
    entry_density:        "17.3",   # n_e [10¹⁹ m⁻³]
    entry_toroidal_field: "12.16",  # |B_T| [T]
    entry_beta_n:         "0.17",   # β_n
    entry_l_i:            "0.74",   # l_i
    entry_major_radius:   "1.85",   # R₀ [m]
    entry_plasma_current: "8.7",    # |I_p| [MA]
}

SPARC_H_DEFAULTS = {
    entry_density:        "28.8",   # n_e [10¹⁹ m⁻³]
    entry_toroidal_field: "12.16",  # |B_T| [T]
    entry_beta_n:         "0.98",   # β_n
    entry_l_i:            "0.72",   # l_i
    entry_major_radius:   "1.85",   # R₀ [m]
    entry_plasma_current: "8.7",    # |I_p| [MA]
}
preset_buttons = []

preset_buttons.append(tk.Button(
    btn_frame, text="ITER Defaults",
    command=lambda: populate_defaults(ITER_DEFAULTS),
))
preset_buttons[-1].pack(side="left", padx=10)

preset_buttons.append(tk.Button(
    btn_frame, text="SPARC L-mode Defaults",
    command=lambda: populate_defaults(SPARC_L_DEFAULTS),
))
preset_buttons[-1].pack(side="left", padx=10)

preset_buttons.append(tk.Button(
    btn_frame, text="SPARC H-mode Defaults",
    command=lambda: populate_defaults(SPARC_H_DEFAULTS),
))
preset_buttons[-1].pack(side="left", padx=10)

# ── Formula display ──────────────────────────────────────
formula_frame = tk.Frame(root)
formula_frame.grid(row=4, column=0, columnspan=3, sticky="nsew")

# ── Results area ─────────────────────────────────────────
result_frame = tk.Frame(root)
result_frame.grid(row=5, column=0, columnspan=3, sticky="nsew")

root.grid_rowconfigure(5, weight=1)
root.grid_columnconfigure(1, weight=1)

# ── Load any previously saved scalings & initialize ──────
load_saved_scalings_into_app()
refresh_scaling_dropdown()
populate_exponent_entries(scaling_var.get())

toggle_mode()
update_formula()
root.mainloop()