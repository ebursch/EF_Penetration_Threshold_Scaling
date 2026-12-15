"use strict";

// ─────────────────── Pages ───────────────────────────────

function showPage(name) {
  document.getElementById("page-landing").style.display = name === "landing" ? "" : "none";
  document.getElementById("page-app").style.display     = name === "app"     ? "" : "none";
}

// ─────────────────── Dark mode ───────────────────────────

function toggleDark() {
  const on = document.getElementById("dark-toggle").checked;
  document.body.classList.toggle("dark", on);
  localStorage.setItem("efp_dark", on ? "1" : "0");
  // Page chrome toggles; matplotlib bg is independent (user picks in Plot Settings).
}

// Rerender whichever plot the user last saw. Used by the overlap controls
// and other live-update triggers.
function rerenderLast() {
  if (lastPlotKind === "delta_vs_time") return plotDeltaVsTime();
  if (overplotTraces.length) return renderOverplot();
}

// ─────────────────── Inline plot view controls ───────────

function _currentYPanel() {
  const el = $("pc_yPanel");
  return (el && el.value) || "delta";
}

// Pull the inline x limit + figure size inputs into plotSettings.
// The y inputs + y tick format are stored *per-subplot* keyed by the panel dropdown.
function _readInlinePlotControls() {
  plotSettings.xMin   = _vS("pc_xMin");
  plotSettings.xMax   = _vS("pc_xMax");
  plotSettings.xTickFormat = _vS("pc_xTickFormat") || "auto";
  const panel = _currentYPanel();
  if (!plotSettings.yLimits) plotSettings.yLimits = {};
  if (!plotSettings.yTickFormats) plotSettings.yTickFormats = {};
  plotSettings.yLimits[panel] = {
    min: _vS("pc_yMin"),
    max: _vS("pc_yMax"),
  };
  const tick = _vS("pc_yTickFormat") || "auto";
  if (tick === "auto") delete plotSettings.yTickFormats[panel];
  else plotSettings.yTickFormats[panel] = tick;
  const w = parseFloat(_vS("pc_width"));
  const h = parseFloat(_vS("pc_height"));
  if (Number.isFinite(w) && w > 0) plotSettings.width  = w;
  if (Number.isFinite(h) && h > 0) plotSettings.height = h;
  plotSettings.limitsKind = lastPlotKind;
}

function _writeInlinePlotControls() {
  _setV("pc_xMin",   plotSettings.xMin);
  _setV("pc_xMax",   plotSettings.xMax);
  _setV("pc_xTickFormat", plotSettings.xTickFormat || "auto");
  const panel = _currentYPanel();
  const yl = (plotSettings.yLimits && plotSettings.yLimits[panel]) || {};
  _setV("pc_yMin",   yl.min || "");
  _setV("pc_yMax",   yl.max || "");
  const tick = (plotSettings.yTickFormats && plotSettings.yTickFormats[panel]) || "auto";
  _setV("pc_yTickFormat", tick);
  _setV("pc_width",  plotSettings.width);
  _setV("pc_height", plotSettings.height);
}

// Rebuild the "Y axis for" dropdown to reflect the panels in the current view.
function _updateYPanelDropdown() {
  const sel = $("pc_yPanel");
  if (!sel) return;
  let panels;
  if (lastPlotKind === "delta_vs_time") {
    const stacked = Array.from(document.querySelectorAll(".stack-quant:checked"))
      .map(cb => cb.dataset.key);
    panels = [{ key: "delta", label: "δ" }, ...stacked.map(k => ({ key: k, label: k }))];
  } else {
    panels = [{ key: "delta", label: "δ" }];
  }
  const prev = sel.value;
  sel.innerHTML = "";
  for (const p of panels) {
    const opt = document.createElement("option");
    opt.value = p.key;
    opt.textContent = p.label;
    sel.appendChild(opt);
  }
  // Preserve current selection if still present, else fall back to first panel.
  if (panels.some(p => p.key === prev)) sel.value = prev;
  else sel.value = panels[0].key;
  // Sync the y min/max inputs to whatever's now selected.
  _writeInlinePlotControls();
}

function _onYPanelChange() {
  // Just refresh the min/max inputs to show the selected panel's saved limits.
  _writeInlinePlotControls();
}

function toggleCdfSubplot() {
  plotSettings.showCdf = !plotSettings.showCdf;
  const btn = $("btn_toggle_cdf");
  if (btn) btn.textContent = plotSettings.showCdf ? "− CDF subplot" : "+ CDF subplot";
  rerenderLast();
}

function applyPlotControls() {
  _readInlinePlotControls();
  rerenderLast();
}

function autoscalePlotControls() {
  plotSettings.xMin = "";
  plotSettings.xMax = "";
  plotSettings.yLimits = {};
  plotSettings.limitsKind = null;
  _writeInlinePlotControls();
  rerenderLast();
}

// Drop any previously-set limits when the active plot kind changes — they
// were entered for the *other* view and would mis-frame the new one.
function _maybeClearStaleLimits(forKind) {
  const lk = plotSettings.limitsKind;
  if (lk && lk !== forKind) {
    plotSettings.xMin = "";
    plotSettings.xMax = "";
    plotSettings.yLimits = {};
    plotSettings.limitsKind = null;
    _writeInlinePlotControls();
  }
}

// ─────────────────── Inline legend editor ────────────────
function _renderLegendEditor() {
  const wrap = $("plot-legend-editor");
  const rows = $("ple-rows");
  if (!wrap || !rows) return;
  if (lastPlotKind !== "overplot" || !overplotTraces.length) {
    wrap.style.display = "none";
    rows.innerHTML = "";
    return;
  }
  wrap.style.display = "";
  rows.innerHTML = "";
  for (let i = 0; i < overplotTraces.length; i++) {
    const defaultLabel = overplotTraces[i].label;
    const hidden = !!overplotTraces[i].hidden;
    const row = document.createElement("div");
    row.className = "ple-row" + (hidden ? " hidden-trace" : "");

    // Show / hide toggle — temporarily drops the run from the plot + stats
    // without deleting its data.
    const showLabel = document.createElement("label");
    showLabel.className = "ple-show";
    showLabel.title = "Show / hide this run";
    const showCb = document.createElement("input");
    showCb.type = "checkbox";
    showCb.checked = !hidden;
    showCb.dataset.idx = i;
    showCb.addEventListener("change", () => toggleTraceHidden(i, !showCb.checked));
    showLabel.appendChild(showCb);

    const colorInput = document.createElement("input");
    colorInput.type = "color";
    colorInput.className = "ple-color";
    colorInput.value = _colorToHex(plotSettings.colorOverrides[i] || DEFAULT_HEX_PALETTE[i % DEFAULT_HEX_PALETTE.length]);
    colorInput.dataset.idx = i;
    colorInput.addEventListener("input", () => {
      plotSettings.colorOverrides[i] = colorInput.value;
      renderOverplot();
    });

    const labelInput = document.createElement("input");
    labelInput.type = "text";
    labelInput.value = plotSettings.labelOverrides[i] || defaultLabel;
    labelInput.placeholder = defaultLabel;
    labelInput.dataset.idx = i;
    labelInput.addEventListener("change", () => {
      const v = labelInput.value;
      if (v && v.trim() && v !== defaultLabel) plotSettings.labelOverrides[i] = v;
      else delete plotSettings.labelOverrides[i];
      renderOverplot();
    });

    // Remove — deletes this run entirely.
    const removeBtn = document.createElement("button");
    removeBtn.type = "button";
    removeBtn.className = "ple-remove";
    removeBtn.textContent = "✕";
    removeBtn.title = "Remove this run";
    removeBtn.dataset.idx = i;
    removeBtn.addEventListener("click", () => removeTrace(i));

    row.appendChild(showLabel);
    row.appendChild(colorInput);
    row.appendChild(labelInput);
    row.appendChild(removeBtn);
    rows.appendChild(row);
  }
}

// Temporarily drop / restore a single run from the plot and stats without
// deleting its data. State lives on the trace so re-renders preserve it.
function toggleTraceHidden(i, on) {
  if (!overplotTraces[i]) return;
  overplotTraces[i].hidden = !!on;
  renderOverplot();
}

// Delete a single run. The per-index override maps (colorOverrides /
// labelOverrides) must be reindexed so entries stay aligned with the shifted
// overplotTraces array.
function removeTrace(i) {
  if (i < 0 || i >= overplotTraces.length) return;
  overplotTraces.splice(i, 1);
  for (const map of [plotSettings.colorOverrides, plotSettings.labelOverrides]) {
    if (!map) continue;
    delete map[i];
    const keys = Object.keys(map)
      .map(k => parseInt(k, 10))
      .filter(k => Number.isFinite(k) && k > i)
      .sort((a, b) => a - b);
    for (const k of keys) { map[k - 1] = map[k]; delete map[k]; }
  }
  renderOverplot();
}

// Default matplotlib-ish palette so we can prefill the inline color pickers.
const DEFAULT_HEX_PALETTE = [
  "#4C72B0", "#DD8452", "#55A467", "#C44E52", "#8172B2",
  "#937860", "#DA8BC3", "#8C8C8C", "#CCB974", "#64B5CD",
];

// Cumulative-distribution-percent at value `x`, via trapezoidal integration
// of the (bin centers, pdf) pair coming back from monteCarloThreshold().
function _cdfPercentAt(centers, pdf, x) {
  const n = centers.length;
  if (n < 2) return NaN;
  let total = 0;
  for (let i = 0; i < n - 1; i++) {
    total += 0.5 * (pdf[i] + pdf[i + 1]) * (centers[i + 1] - centers[i]);
  }
  if (total <= 0) return 0;
  if (x <= centers[0]) return 0;
  if (x >= centers[n - 1]) return 100;
  let acc = 0;
  for (let i = 0; i < n - 1; i++) {
    const c0 = centers[i], c1 = centers[i + 1];
    const p0 = pdf[i],     p1 = pdf[i + 1];
    if (x >= c1) {
      acc += 0.5 * (p0 + p1) * (c1 - c0);
      continue;
    }
    const frac = (x - c0) / (c1 - c0);
    const px = p0 + frac * (p1 - p0);
    acc += 0.5 * (p0 + px) * (x - c0);
    return (acc / total) * 100;
  }
  return 100;
}

function _renderStatsPanel() {
  const wrap = $("plot-stats");
  const body = $("ps-stats-rows");
  if (!wrap || !body) return;

  if (lastPlotKind !== "overplot" || !overplotTraces.some(t => !t.hidden)) {
    wrap.style.display = "none";
    body.innerHTML = "";
    return;
  }
  wrap.style.display = "";

  const ov = getOverlapInfo();
  const hdrCfg = (overplotTraces[overplotTraces.length - 1] || {}).boundCfg
                 || currentBoundConfig();
  const header = ["Trace", "Nominal δ<sub>crit</sub>", escHtml(hdrCfg.negCol), escHtml(hdrCfg.posCol)];
  if (ov) header.push("δ<sub>applied</sub> / δ<sub>nom</sub>", "P(penetration)");

  let html = `<table><thead><tr>${header.map(h => `<th>${h}</th>`).join("")}</tr></thead><tbody>`;
  for (let i = 0; i < overplotTraces.length; i++) {
    const t = overplotTraces[i];
    if (t.hidden) continue;   // keep the stats table in sync with the plot
    const labelText = plotSettings.labelOverrides[i] || t.label;
    const color = _colorToHex(
      plotSettings.colorOverrides[i] ||
      DEFAULT_HEX_PALETTE[i % DEFAULT_HEX_PALETTE.length]
    );
    const labelHtml =
      `<span class="ps-trace-color" style="background:${color}"></span>${escHtml(labelText)}`;
    let row = `<td>${labelHtml}</td>`
            + `<td>${fmtE(t.deltaNom, 3)}</td>`
            + `<td>${fmtE(t.psigL, 3)}</td>`
            + `<td>${fmtE(t.psigU, 3)}</td>`;
    if (ov) {
      const ratio = (ov.value / t.deltaNom) * 100;
      const centers = Array.from(t.centers);
      const pdf = Array.from(t.pdf);
      const ppen = _cdfPercentAt(centers, pdf, ov.value);
      row += `<td>${ratio.toFixed(1)}%</td>`
           + `<td>${ppen.toFixed(2)}%</td>`;
    }
    html += `<tr>${row}</tr>`;
  }
  html += `</tbody></table>`;
  body.innerHTML = html;
}

function _colorToHex(c) {
  if (!c) return "#4c72b0";
  if (c.startsWith("#") && (c.length === 7 || c.length === 4)) return c;
  // Try to render through a temporary element to normalise CSS names.
  try {
    const tmp = document.createElement("span");
    tmp.style.color = c;
    document.body.appendChild(tmp);
    const rgb = getComputedStyle(tmp).color;
    document.body.removeChild(tmp);
    const m = rgb.match(/rgba?\((\d+),\s*(\d+),\s*(\d+)/);
    if (m) {
      const h = n => parseInt(n).toString(16).padStart(2, "0");
      return `#${h(m[1])}${h(m[2])}${h(m[3])}`;
    }
  } catch (_) { /* fallthrough */ }
  return "#4c72b0";
}
(function initDark() {
  if (localStorage.getItem("efp_dark") === "1") {
    document.body.classList.add("dark");
    document.getElementById("dark-toggle").checked = true;
  }
})();

// ─────────────────── Plot settings state ─────────────────

// All settings are passed verbatim to plot_engine.py (matplotlib backend).
// Sizes are matplotlib-style (inches for width/height, fontSize in points).
const DEFAULT_PS = {
  // Title & labels (empty string → engine picks a default)
  title: "", xLabel: "", yLabel: "",
  // Fonts
  fontFamily: "serif", mathFontset: "dejavuserif",
  baseFontSize: 11, titleSize: 13, axisLabelSize: 12,
  tickSize: 10, legendSize: 10,
  // Axes
  xScale: "linear", yScale: "linear",
  xMin: "", xMax: "", yMin: "", yMax: "",
  xTickFormat: "auto", yTickFormat: "auto",
  tickDir: "out", axisColor: "#000000",
  spineTop: true, spineRight: true,
  // Grid
  grid: false, gridColor: "#dddddd", gridAlpha: 0.5, gridStyle: "-",
  // Lines & markers
  showNomLine: true, showSigmaLines: true,
  // Nominal / bound reference lines on the δ-distribution plot: vertical
  // lines on the PDF and CDF panels and horizontal CDF-level lines.
  showRefLines: false,
  lineWidth: 1.4, nomLineWidth: 2.0, nomLineStyle: "-",
  sigLineWidth: 1.2, sigLineStyle: "--",
  fillOpacity: 0.20,
  marker: "o", markerSize: 5.5,
  // Legend
  legendShow: true, legendLoc: "best", legendNCol: 1,
  legendFrame: true, legendEdge: "#888888", legendAlpha: 0.9,
  // Figure & output
  width: 7.0, height: 4.2, dpi: 120, format: "png",
  bgColor: "#ffffff", axesBgColor: "#ffffff",
  tightLayout: true, normalizePdf: true, stackHspace: 0.12,
  // Show a cumulative-distribution-function subplot below the PDF plot.
  showCdf: false,
  // Overlap (default: solid red, lw=2)
  overlapColor: "#cc0000", overlapWidth: 2.0, overlapStyle: "-",
  // Per-trace
  colorOverrides: {},
  labelOverrides: {},
  // Which plot kind the current xMin/xMax/yLimits apply to. When the user
  // switches plot kinds we auto-clear the limits so the new view auto-scales.
  limitsKind: null,
  // Per-subplot y-limits keyed by panel key ("delta", "I_p", "q_95", …).
  // Shape: { delta: { min: "...", max: "..." }, ... }
  yLimits: {},
  // Per-subplot y-axis tick format ("auto" | "sci" | "plain").
  // Empty / missing → falls back to the global yTickFormat from the popup.
  yTickFormats: {},
};
let plotSettings = JSON.parse(JSON.stringify(DEFAULT_PS));

function _vS(id) { const el = $(id); return el ? el.value : ""; }
function _vI(id, def) { const v = parseInt(_vS(id)); return Number.isFinite(v) ? v : def; }
function _vF(id, def) { const v = parseFloat(_vS(id)); return Number.isFinite(v) ? v : def; }
function _vB(id, def) { const el = $(id); return el ? !!el.checked : def; }

function readPlotSettings() {
  return {
    title:         _vS("ps_title"),
    xLabel:        _vS("ps_xLabel"),
    yLabel:        _vS("ps_yLabel"),
    fontFamily:    _vS("ps_fontFamily") || "serif",
    mathFontset:   _vS("ps_mathFontset") || "dejavuserif",
    baseFontSize:  _vI("ps_baseFontSize", 11),
    titleSize:     _vI("ps_titleSize", 13),
    axisLabelSize: _vI("ps_axisLabelSize", 12),
    tickSize:      _vI("ps_tickSize", 10),
    legendSize:    _vI("ps_legendSize", 10),
    xScale:        _vS("ps_xScale") || "linear",
    yScale:        _vS("ps_yScale") || "linear",
    // X limit + per-panel Y limits live in the inline #plot-controls panel.
    xMin: plotSettings.xMin || "",
    xMax: plotSettings.xMax || "",
    yLimits: { ...(plotSettings.yLimits || {}) },
    yTickFormats: { ...(plotSettings.yTickFormats || {}) },
    limitsKind: plotSettings.limitsKind || null,
    // X tick format lives only in the inline panel now; preserve it.
    xTickFormat:   plotSettings.xTickFormat || "auto",
    yTickFormat:   _vS("ps_yTickFormat") || "auto",
    tickDir:       _vS("ps_tickDir") || "out",
    axisColor:     _vS("ps_axisColor") || "#000000",
    spineTop:      _vB("ps_spineTop", true),
    spineRight:    _vB("ps_spineRight", true),
    grid:          _vB("ps_grid", false),
    gridColor:     _vS("ps_gridColor") || "#dddddd",
    gridAlpha:     _vF("ps_gridAlpha", 0.5),
    gridStyle:     _vS("ps_gridStyle") || "-",
    lineWidth:     _vF("ps_lineWidth", 1.4),
    nomLineWidth:  _vF("ps_nomLineWidth", 2.0),
    nomLineStyle:  _vS("ps_nomLineStyle") || "-",
    sigLineWidth:  _vF("ps_sigLineWidth", 1.2),
    sigLineStyle:  _vS("ps_sigLineStyle") || "--",
    showNomLine:   _vB("ps_showNomLine", true),
    showSigmaLines:_vB("ps_showSigmaLines", true),
    showRefLines:    _vB("ps_showRefLines", false),
    fillOpacity:   _vF("ps_fillOpacity", 0.20),
    marker:        _vS("ps_marker") || "o",
    markerSize:    _vF("ps_markerSize", 5.5),
    legendShow:    _vB("ps_legendShow", true),
    legendLoc:     _vS("ps_legendLoc") || "best",
    legendNCol:    _vI("ps_legendNCol", 1),
    legendFrame:   _vB("ps_legendFrame", true),
    legendEdge:    _vS("ps_legendEdge") || "#888888",
    legendAlpha:   _vF("ps_legendAlpha", 0.9),
    // Width / height live in the inline panel; preserve current values.
    width:         plotSettings.width || 7.0,
    height:        plotSettings.height || 4.2,
    dpi:           _vI("ps_dpi", 120),
    format:        _vS("ps_format") || "png",
    bgColor:       _vS("ps_bgColor") || "#ffffff",
    axesBgColor:   _vS("ps_axesBgColor") || "#ffffff",
    tightLayout:   _vB("ps_tightLayout", true),
    normalizePdf:  _vB("ps_normalizePdf", true),
    stackHspace:   _vF("ps_stackHspace", 0.12),
    showCdf:       !!plotSettings.showCdf,
    overlapColor:  _vS("ps_overlapColor") || DEFAULT_PS.overlapColor,
    overlapWidth:  _vF("ps_overlapWidth", DEFAULT_PS.overlapWidth),
    overlapStyle:  _vS("ps_overlapStyle") || DEFAULT_PS.overlapStyle,
    // Per-trace overrides are managed by the inline editor — preserve them.
    colorOverrides: { ...(plotSettings.colorOverrides || {}) },
    labelOverrides: { ...(plotSettings.labelOverrides || {}) },
  };
}

function _setV(id, v) { const el = $(id); if (el) el.value = (v ?? ""); }
function _setC(id, v) { const el = $(id); if (el) el.checked = !!v; }

function writePlotSettings(ps) {
  _setV("ps_title",         ps.title);
  _setV("ps_xLabel",        ps.xLabel);
  _setV("ps_yLabel",        ps.yLabel);
  _setV("ps_fontFamily",    ps.fontFamily);
  _setV("ps_mathFontset",   ps.mathFontset);
  _setV("ps_baseFontSize",  ps.baseFontSize);
  _setV("ps_titleSize",     ps.titleSize);
  _setV("ps_axisLabelSize", ps.axisLabelSize);
  _setV("ps_tickSize",      ps.tickSize);
  _setV("ps_legendSize",    ps.legendSize);
  _setV("ps_xScale",        ps.xScale);
  _setV("ps_yScale",        ps.yScale);
  _setV("ps_yTickFormat",   ps.yTickFormat);
  _setV("ps_tickDir",       ps.tickDir);
  _setV("ps_axisColor",     ps.axisColor);
  _setC("ps_spineTop",      ps.spineTop);
  _setC("ps_spineRight",    ps.spineRight);
  _setC("ps_grid",          ps.grid);
  _setV("ps_gridColor",     ps.gridColor);
  _setV("ps_gridAlpha",     ps.gridAlpha);
  _setV("ps_gridStyle",     ps.gridStyle);
  _setV("ps_lineWidth",     ps.lineWidth);
  _setV("ps_nomLineWidth",  ps.nomLineWidth);
  _setV("ps_nomLineStyle",  ps.nomLineStyle);
  _setV("ps_sigLineWidth",  ps.sigLineWidth);
  _setV("ps_sigLineStyle",  ps.sigLineStyle);
  _setC("ps_showNomLine",   ps.showNomLine);
  _setC("ps_showSigmaLines",ps.showSigmaLines);
  _setC("ps_showRefLines",    ps.showRefLines);
  _setV("ps_fillOpacity",   ps.fillOpacity);
  _setV("ps_marker",        ps.marker);
  _setV("ps_markerSize",    ps.markerSize);
  _setC("ps_legendShow",    ps.legendShow);
  _setV("ps_legendLoc",     ps.legendLoc);
  _setV("ps_legendNCol",    ps.legendNCol);
  _setC("ps_legendFrame",   ps.legendFrame);
  _setV("ps_legendEdge",    ps.legendEdge);
  _setV("ps_legendAlpha",   ps.legendAlpha);
  _setV("ps_dpi",           ps.dpi);
  _setV("ps_format",        ps.format);
  _setV("ps_bgColor",       ps.bgColor);
  _setV("ps_axesBgColor",   ps.axesBgColor);
  _setC("ps_tightLayout",   ps.tightLayout);
  _setC("ps_normalizePdf",  ps.normalizePdf);
  _setV("ps_stackHspace",   ps.stackHspace);
  _setV("ps_overlapColor",  ps.overlapColor);
  _setV("ps_overlapWidth",  ps.overlapWidth);
  _setV("ps_overlapStyle",  ps.overlapStyle);
}

function openPlotSettings() {
  writePlotSettings(plotSettings);
  $("plot-settings-dialog").showModal();
}

function applyPlotSettings() {
  plotSettings = readPlotSettings();
  $("plot-settings-dialog").close();
  rerenderLast();
}

function resetPlotSettings() {
  // Preserve per-trace overrides and the inline view (width/height/limits) —
  // resetting Plot Settings shouldn't blow away the user's labels or framing.
  const keep = {
    colorOverrides: plotSettings.colorOverrides,
    labelOverrides: plotSettings.labelOverrides,
    width: plotSettings.width,
    height: plotSettings.height,
    xMin: plotSettings.xMin, xMax: plotSettings.xMax,
    xTickFormat: plotSettings.xTickFormat,
    yLimits: plotSettings.yLimits, yTickFormats: plotSettings.yTickFormats,
    limitsKind: plotSettings.limitsKind,
    showCdf: plotSettings.showCdf,
  };
  plotSettings = { ...JSON.parse(JSON.stringify(DEFAULT_PS)), ...keep };
  writePlotSettings(plotSettings);
}

// ─────────────────── Pyodide bootstrap (matplotlib) ──────

let _pyodide = null;
let _pyodideReady = null;       // Promise that resolves when ready
let _pyodideStatusEl = null;
let lastPlotKind = null;        // "overplot" | "delta_vs_time" | null
let _lastPlotDataUrl = null;    // for "Save Plot (PNG)"

function _setPlotBusy(msg) {
  const box = $("plot-box");
  if (!box) return;
  box.innerHTML = `<div class="plot-status">${msg}</div>`;
}

async function ensurePyodide() {
  if (_pyodide) return _pyodide;
  if (_pyodideReady) return _pyodideReady;
  _pyodideReady = (async () => {
    _setPlotBusy("Loading Python (matplotlib) — first load ~10 MB, cached after.");
    // loadPyodide is provided by the CDN script in index.html.
    const py = await loadPyodide();
    _setPlotBusy("Loading numpy + matplotlib…");
    await py.loadPackage(["numpy", "matplotlib"]);
    _setPlotBusy("Loading plot engine…");
    const src = await (await fetch("plot_engine.py?v=7")).text();
    py.FS.writeFile("/tmp/plot_engine.py", src);
    py.runPython("import sys; sys.path.insert(0, '/tmp'); import plot_engine");
    _pyodide = py;
    _setPlotBusy("");
    return py;
  })();
  return _pyodideReady;
}

async function _runPythonRender(funcName, payload) {
  const py = await ensurePyodide();
  // Marshal payload via JSON so we don't hit pyodide's proxy quirks.
  py.globals.set("_efp_payload_json", JSON.stringify(payload));
  const dataUrl = py.runPython(`
import json, plot_engine
_p = json.loads(_efp_payload_json)
plot_engine.${funcName}(_p['data'], _p['settings'])
`);
  return dataUrl;
}

function _showPlotImage(dataUrl) {
  _lastPlotDataUrl = dataUrl;
  const box = $("plot-box");
  if (!dataUrl) { box.innerHTML = ""; return; }
  if (dataUrl.startsWith("data:image/svg+xml")) {
    // Decode and inline SVG so it scales responsively.
    try {
      const b64 = dataUrl.split(",", 2)[1];
      const svg = atob(b64);
      box.innerHTML = `<div class="plot-img-wrap">${svg}</div>`;
      return;
    } catch (_) { /* fall through */ }
  }
  box.innerHTML = `<div class="plot-img-wrap"><img alt="δ plot" src="${dataUrl}"></div>`;
}

// ─────────────────── Scalings ────────────────────────────

// Published fits. Each exponent is [value, standard error]; a term the fit
// does not use is [0, 0]. `n` is the toroidal mode number the fit applies to
// and `ref` keys into REFERENCES. Terms (EXP_ORDER):
//   C = log10 coefficient, bnli = β_n/l_i (ITPA overlap fits),
//   bn = β_N alone (ITER bases), ip = |I_p|, R = R_0, ne = n_e, BT = |B_T|.
const Z = [0, 0];
const BUILTIN_SCALINGS = {
  // Bursch et al 2026 PPCF 68 105004, Eqs. 8 (WLS) and 7 (OLS)
  "2026 O,L WLS": {
    n: 1, ref: "bursch2026",
    C:[-4.26,0.09], bnli:[0.13,0.06], bn:Z, ip:[-1.01,0.07],
    R:[1.57,0.15],  ne:[0.56,0.08],   BT:[0.30,0.10],
  },
  "2026 O,L OLS": {
    n: 1, ref: "bursch2026",
    C:[-4.31,0.09], bnli:[0.25,0.08], bn:Z, ip:[-0.97,0.08],
    R:[1.88,0.16],  ne:[0.77,0.08],   BT:[0.19,0.09],
  },
  // Logan et al 2020 PPCF 62 084001
  "2020 O,L,H WLS": {
    n: 1, ref: "logan2020",
    C:[-3.62,0.04], bnli:[-0.19,0.05], bn:Z, ip:Z,
    R:[0.14,0.08],  ne:[0.53,0.06],    BT:[-0.95,0.07],
  },
  "2020 O,L WLS": {
    n: 1, ref: "logan2020",
    C:[-3.46,0.05], bnli:[0.15,0.07], bn:Z, ip:Z,
    R:[0.20,0.07],  ne:[0.64,0.06],   BT:[-1.14,0.08],
  },
  // ITER EF physics bases as quoted in Bandyopadhyay et al 2025 NF 65 103001,
  // Sec. 2.4.4.2: δ = A×10⁻⁴ n_e^αn B_T^αB R_0^αR β_N^αβ (n_e in 10¹⁹ m⁻³).
  // A is quoted without an uncertainty, so C = log10(A×10⁻⁴) is held fixed.
  "2017 ITER basis": {
    n: 1, ref: "iter2025",
    C:[-4.3468,0], bnli:Z, bn:[-0.86,0.14], ip:Z,
    R:[0.81,0.24],  ne:[1.4,0.13],  BT:[-1.8,0.16],
  },
  "2010 ITER basis": {
    n: 1, ref: "iter2025",
    C:[-4.1487,0], bnli:Z, bn:[-0.69,0.18], ip:Z,
    R:[0.93,0.31],  ne:[1.3,0.10],  BT:[-2.0,0.11],
  },
  // n = 2: Logan et al 2020 NF 60 086010, Table 1 (weighted least squares).
  // "-C" excludes the COMPASS data; that fit has no size term (α_R = 0).
  "2020 n=2 O,L WLS": {
    n: 2, ref: "logan2020n2",
    C:[-3.36,0.06], bnli:[0.36,0.11], bn:Z, ip:Z,
    R:[1.46,0.09],  ne:[1.07,0.09],   BT:[-1.52,0.20],
  },
  "2020 n=2 O,L,-C WLS": {
    n: 2, ref: "logan2020n2",
    C:[-2.98,0.05], bnli:[0.41,0.08], bn:Z, ip:Z,
    R:Z,            ne:[0.93,0.08],   BT:[-1.28,0.15],
  },
};
const BUILTIN_ORDER = Object.keys(BUILTIN_SCALINGS);

const REFERENCES = {
  bursch2026: {
    text: "E.M. Bursch et al 2026 Plasma Phys. Control. Fusion 68 105004",
    doi: "10.1088/1361-6587/aea7d6",
  },
  logan2020: {
    text: "N.C. Logan et al 2020 Plasma Phys. Control. Fusion 62 084001",
    doi: "10.1088/1361-6587/ab9a12",
  },
  logan2020n2: {
    text: "N.C. Logan et al 2020 Nucl. Fusion 60 086010, Table 1",
    doi: "10.1088/1741-4326/ab94f8",
  },
  iter2025: {
    text: "J.-K. Park et al ITER EF physics basis, as published in "
        + "I. Bandyopadhyay et al 2025 Nucl. Fusion 65 103001, Sec. 2.4.4.2",
    doi: "10.1088/1741-4326/ade7a0",
  },
};

// ─────────────────── Operating points ────────────────────
// n_e [10¹⁹ m⁻³], B_T [T], R_0 [m], I_p [MA]. The first entry is the default.
// SPARC n_e is line averaged; the ARC n_e is the q = 2 value that Leuthold et al
// put into the threshold scaling.
const OPERATING_POINTS = {
  "ITER Baseline": {
    label: "ITER", n_e:9.8, B_T:5.3, beta_n:1.8, l_i:1.0, R_0:6.2, I_p:14.9,
    sources: [["E.M. Bursch et al 2026 Plasma Phys. Control. Fusion 68 105004", "10.1088/1361-6587/aea7d6"]],
  },
  "SPARC L-mode": {
    label: "SPARC-L", n_e:17.3, B_T:12.16, beta_n:0.17, l_i:0.74, R_0:1.85, I_p:8.7,
    sources: [["N.C. Logan et al 2026 Nucl. Fusion 66 066003, Table 1", "10.1088/1741-4326/ae6086"],
              ["I_p: J.C. Hillesheim et al 2026 J. Plasma Phys. 92 E69, Table 2", "10.1017/S0022377826101706"]],
  },
  "SPARC H-mode": {
    label: "SPARC-H", n_e:28.8, B_T:12.16, beta_n:0.98, l_i:0.72, R_0:1.85, I_p:8.7,
    sources: [["N.C. Logan et al 2026 Nucl. Fusion 66 066003, Table 1", "10.1088/1741-4326/ae6086"],
              ["I_p: J.C. Hillesheim et al 2026 J. Plasma Phys. 92 E69, Table 2", "10.1017/S0022377826101706"]],
  },
  "ARC V3A": {
    label: "ARC", n_e:23, B_T:11.4, beta_n:1.65, l_i:1.19, R_0:4.62, I_p:12.0,
    sources: [["n_e (at q = 2), β_N, l_i: N. Leuthold et al 2026 J. Plasma Phys. 92 E49, Sec. 5.1", "10.1017/S0022377826101421"],
              ["R_0, B_T, I_p: J.C. Hillesheim et al 2026 J. Plasma Phys. 92 E69, Table 2", "10.1017/S0022377826101706"]],
  },
};

const EXP_ORDER = ["C","bnli","bn","ip","R","ne","BT"];
const EXP_IDS   = {
  C:["ex_C_v","ex_C_u"], bnli:["ex_bnli_v","ex_bnli_u"], bn:["ex_bn_v","ex_bn_u"],
  ip:["ex_ip_v","ex_ip_u"], R:["ex_R_v","ex_R_u"],
  ne:["ex_ne_v","ex_ne_u"], BT:["ex_BT_v","ex_BT_u"],
};

// Fill any term a scaling lacks (e.g. "bn" in scalings saved before it
// existed) with [0, 0] so older saved scalings keep loading.
function normalizeScaling(p) {
  const out = { ...p };
  for (const k of EXP_ORDER) {
    const v = out[k];
    out[k] = (Array.isArray(v) && v.length === 2) ? [Number(v[0]), Number(v[1])] : [0, 0];
  }
  return out;
}

let SCALINGS = JSON.parse(JSON.stringify(BUILTIN_SCALINGS));
for (const k of Object.keys(SCALINGS)) SCALINGS[k] = normalizeScaling(SCALINGS[k]);
SCALINGS["Custom"] = JSON.parse(JSON.stringify(SCALINGS["2026 O,L WLS"]));
delete SCALINGS["Custom"].ref;

// ─────────────────── Custom scaling variables ────────────
// User-added factors x^(α±σ) that multiply into δ on top of the fixed 6-term
// power law. Values are strings (mirrors the raw <input> contents). The
// exponent (α, σ) is part of the scaling definition; the value (x) is an
// operating-point quantity read per-run.
let extraVarState = [];   // [{name, value, exp, unc}] as strings

function renderExtraVarRows() {
  const body = $("extra-vars-body");
  if (!body) return;
  body.innerHTML = "";
  const thead = document.querySelector("#extra-vars-table thead");
  if (thead) thead.style.display = extraVarState.length ? "" : "none";
  extraVarState.forEach((v, i) => {
    const tr = document.createElement("tr");
    const mkCell = (key, ph, type) => {
      const td = document.createElement("td");
      const inp = document.createElement("input");
      inp.type = type;
      if (type === "number") inp.step = "any";
      inp.value = v[key] ?? "";
      inp.placeholder = ph;
      inp.addEventListener("input", () => {
        if (extraVarState[i]) extraVarState[i][key] = inp.value;
        onExpChanged();
      });
      td.appendChild(inp);
      return td;
    };
    tr.appendChild(mkCell("name",  "e.g. q_95", "text"));
    tr.appendChild(mkCell("value", "x",         "number"));
    tr.appendChild(mkCell("exp",   "α",         "number"));
    tr.appendChild(mkCell("unc",   "±",         "number"));
    const tdBtn = document.createElement("td");
    const btn = document.createElement("button");
    btn.type = "button";
    btn.className = "ple-remove";
    btn.textContent = "✕";
    btn.title = "Remove variable";
    btn.addEventListener("click", () => {
      extraVarState.splice(i, 1);
      renderExtraVarRows();
      onExpChanged();
    });
    tdBtn.appendChild(btn);
    tr.appendChild(tdBtn);
    body.appendChild(tr);
  });
}

function addExtraVar(spec) {
  extraVarState.push({
    name:  (spec && spec.name  != null) ? String(spec.name)  : "",
    value: (spec && spec.value != null) ? String(spec.value) : "",
    exp:   (spec && spec.exp   != null) ? String(spec.exp)   : "",
    unc:   (spec && spec.unc   != null) ? String(spec.unc)   : "",
  });
  renderExtraVarRows();
  onExpChanged();
}

// Reset the custom-variable rows to match a scaling's stored specs. The
// operating value (x) is not part of a scaling, so it starts blank.
function setExtraVarsFromScaling(scaling) {
  const extras = (scaling && scaling.extras) || [];
  extraVarState = extras.map(e => ({
    name: e.name != null ? String(e.name) : "",
    value: "",
    exp: e.exp != null ? String(e.exp) : "",
    unc: e.unc != null ? String(e.unc) : "",
  }));
  renderExtraVarRows();
}

// Scaling-level specs (name + exponent + uncertainty), skipping incomplete rows.
function readExtraSpecs() {
  const out = [];
  for (const v of extraVarState) {
    const name = (v.name || "").trim();
    if (!name) continue;
    const exp = parseFloat(v.exp), unc = parseFloat(v.unc);
    if (!Number.isFinite(exp) || !Number.isFinite(unc)) continue;
    out.push({ name, exp, unc });
  }
  return out;
}

// Fully-resolved variables for a single-point calc; value (x) must be present.
// Returns {vars} or {error}.
function readExtraVarsForCalc() {
  const vars = [];
  for (const v of extraVarState) {
    const name = (v.name || "").trim();
    if (!name) continue;
    const exp = parseFloat(v.exp), unc = parseFloat(v.unc), value = parseFloat(v.value);
    if (!Number.isFinite(exp) || !Number.isFinite(unc))
      return { error: `Custom variable "${name}": exponent and ± uncertainty must be numbers.` };
    if (!Number.isFinite(value) || value <= 0)
      return { error: `Custom variable "${name}": value (x) must be a positive number.` };
    vars.push({ name, value, exp, unc });
  }
  return { vars };
}

// ─────────────────── Overplot state ──────────────────────
const PLOT_COLORS = [
  "steelblue","#e05050","#2ca02c","#d4a017","#9467bd",
  "#8c564b","#17becf","#e377c2","#7f7f7f","#bcbd22",
];
let overplotTraces = [];
let overplotCounter = 0;

// ─────────────────── Helpers ─────────────────────────────

const $ = id => document.getElementById(id);
// Escape user / CSV text before it goes into innerHTML.
function escHtml(v) {
  return String(v ?? "").replace(/[&<>"']/g,
    c => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));
}
const mode = () => document.querySelector('input[name="mode"]:checked').value;
function fmtE(x, d=3) { return x.toExponential(d); }
// MC sample count from the input box, clamped to what a browser tab can hold.
const NSAMPLE_MIN = 1000, NSAMPLE_MAX = 5000000;
function readNSample() {
  let n = parseInt($("in_nsample").value, 10);
  if (!Number.isFinite(n)) n = 1000000;
  n = Math.min(NSAMPLE_MAX, Math.max(NSAMPLE_MIN, n));
  $("in_nsample").value = n;
  return n;
}

// Bound-mode config. Inputs are CDF percentiles (the cumulative probability
// at or below each bound). Mirrors the desktop Python `_bound_config()`.
const _SIGMA_BOUND_CFG = {
  mode: "sigma",
  percentiles: [15.87, 84.13],
  cdfLevels:   [15.87, 84.13],
  negLatex:  "−1σ",
  posLatex:  "+1σ",
  negCol:    "−1σ",
  posCol:    "+1σ",
  symCol:    "≈σ",
  negCsv:    "lower_1sigma",
  posCsv:    "upper_1sigma",
  symCsv:    "approx_sigma",
  summary:   "≈±1σ (CDF 15.87 / 84.13 %)",
  bandLabel: "≈±1σ band",
};

// Default bound mode: 25th / 75th CDF percentiles (interquartile range).
const _QUARTILE_BOUND_CFG = {
  mode: "quartile",
  percentiles: [25, 75],
  cdfLevels:   [25, 75],
  negLatex:  "Q25",
  posLatex:  "Q75",
  negCol:    "25th %",
  posCol:    "75th %",
  symCol:    "½ IQR",
  negCsv:    "lower_25cdf",
  posCsv:    "upper_75cdf",
  symCsv:    "half_iqr",
  summary:   "25 / 75 % (IQR)",
  bandLabel: "25–75% band",
};

// When the user switches to a preset bound mode, write its canonical CDF
// percentiles into the lower/upper boxes (25 / 75 for the quartile default,
// 15.87 / 84.13 for ≈±1σ). Custom CDF values typed by the user are preserved
// when switching back.
function onBoundModeChange() {
  const radio = document.querySelector('input[name="bound_mode"]:checked');
  if (!radio) return;
  if (radio.value === "quartile") {
    const lo = $("in_lower_pct"); if (lo) lo.value = "25";
    const hi = $("in_upper_pct"); if (hi) hi.value = "75";
  } else if (radio.value === "sigma") {
    const lo = $("in_lower_pct"); if (lo) lo.value = "15.87";
    const hi = $("in_upper_pct"); if (hi) hi.value = "84.13";
  }
}

function currentBoundConfig() {
  const radio = document.querySelector('input[name="bound_mode"]:checked');
  const m = radio ? radio.value : "quartile";
  if (m === "sigma")    return { ..._SIGMA_BOUND_CFG };
  if (m === "quartile") return { ..._QUARTILE_BOUND_CFG };
  if (m !== "cdf")      return { ..._QUARTILE_BOUND_CFG };
  let lo = parseFloat(($("in_lower_pct") || {}).value);
  let hi = parseFloat(($("in_upper_pct") || {}).value);
  if (!Number.isFinite(lo)) lo = 15.87;
  if (!Number.isFinite(hi)) hi = 84.13;
  lo = Math.max(0, Math.min(100, lo));
  hi = Math.max(0, Math.min(100, hi));
  if (lo > hi) [lo, hi] = [hi, lo];
  const tag = n => String(n).replace(".", "p");
  return {
    mode: "cdf",
    lo, hi,
    percentiles: [lo, hi],
    cdfLevels:   [lo, hi],
    negLatex:  `CDF=${lo}%`,
    posLatex:  `CDF=${hi}%`,
    negCol:    `@${lo}%`,
    posCol:    `@${hi}%`,
    symCol:    "Δ½",
    negCsv:    `lower_${tag(lo)}cdf`,
    posCsv:    `upper_${tag(hi)}cdf`,
    symCsv:    "half_width",
    summary:   `CDF ${lo}% / ${hi}%`,
    bandLabel: `CDF [${lo}%, ${hi}%] band`,
  };
}

function randn() {
  let u, v, s;
  do { u = Math.random()*2-1; v = Math.random()*2-1; s = u*u+v*v; }
  while (s >= 1 || s === 0);
  return u * Math.sqrt(-2 * Math.log(s) / s);
}
function randnArray(n) {
  const a = new Float64Array(n);
  for (let i = 0; i < n; i++) a[i] = randn();
  return a;
}
function percentile(sorted, p) {
  const idx = (p / 100) * (sorted.length - 1);
  const lo = Math.floor(idx), hi = Math.ceil(idx);
  if (lo === hi) return sorted[lo];
  return sorted[lo] + (sorted[hi] - sorted[lo]) * (idx - lo);
}
function hexToRGBA(hex, alpha) {
  hex = hex.replace("#","");
  if (hex.length === 3) hex = hex[0]+hex[0]+hex[1]+hex[1]+hex[2]+hex[2];
  const r = parseInt(hex.substring(0,2),16);
  const g = parseInt(hex.substring(2,4),16);
  const b = parseInt(hex.substring(4,6),16);
  return `rgba(${r},${g},${b},${alpha})`;
}
function colorToRGBA(c, alpha) {
  if (c.startsWith("#")) return hexToRGBA(c, alpha);
  if (c.startsWith("rgb")) return c.replace("rgb","rgba").replace(")",`,${alpha})`);
  // named color — wrap in rgba via a temp element
  const d = document.createElement("div"); d.style.color = c;
  document.body.appendChild(d);
  const comp = getComputedStyle(d).color; document.body.removeChild(d);
  return comp.replace("rgb","rgba").replace(")",`,${alpha})`);
}

// ─────────────────── Read GUI ────────────────────────────

function readExponents() {
  const p = {};
  for (const k of EXP_ORDER) {
    const v = parseFloat($(EXP_IDS[k][0]).value);
    const u = parseFloat($(EXP_IDS[k][1]).value);
    if (isNaN(v) || isNaN(u)) return null;
    p[k] = [v, u];
  }
  return p;
}
// Two decimals for published-style values (0.30, not 0.3); others as stored.
function _fmtExp(v) {
  v = Number(v);
  return Math.round(v * 100) / 100 === v ? v.toFixed(2) : String(v);
}
function writeExponents(params) {
  for (const k of EXP_ORDER) {
    $(EXP_IDS[k][0]).value = _fmtExp(params[k][0]);
    $(EXP_IDS[k][1]).value = _fmtExp(params[k][1]);
  }
}
function currentScaling() { return $("sel_scaling").value; }
function currentN() { const el = $("sel_n"); return el ? parseInt(el.value, 10) || 1 : 1; }

// Switching n: show that n's published fits and select the first one.
function onNSelected() {
  refreshDropdown();
  const first = BUILTIN_ORDER.find(k => BUILTIN_SCALINGS[k].n === currentN());
  if (first) $("sel_scaling").value = first;
  onScalingSelected();
}
function getActiveParams() { return SCALINGS[currentScaling()]; }

// ─────────────────── Monte Carlo core ────────────────────

// One MC random draw per exponent, in units of the exponent's standard error:
//   normal            → N(0, 1)
//   flat              → uniform on [-1, 1) (within ±1σ), as in GPEC ErrorFields/Risk.jl
//   normal truncated  → N(0, 1) redrawn beyond ±1.5σ
function _mcRandArray(dist, nsample) {
  let r;
  if (dist === "flat") {
    r = new Float64Array(nsample);
    for (let i = 0; i < nsample; i++) r[i] = 2 * Math.random() - 1;
  } else {
    r = randnArray(nsample);
    if (dist === "normal truncated") {
      for (let i = 0; i < nsample; i++) {
        while (Math.abs(r[i]) > 1.5) r[i] = randn();
      }
    }
  }
  return r;
}

// Plasma quantity multiplying each fitted exponent.
function _xFor(key, inputs, bnli) {
  if (key === "bnli") return bnli;
  if (key === "bn")   return inputs.beta_n;
  if (key === "ip")   return Math.abs(inputs.I_p);
  if (key === "R")    return inputs.R_0;
  if (key === "ne")   return inputs.n_e;
  if (key === "BT")   return Math.abs(inputs.B_T);
  throw new Error(`unknown scaling term "${key}"`);
}

function monteCarloThreshold(inputs, params, dist, nsample, percentiles, extraVars) {
  const pcts = (Array.isArray(percentiles) && percentiles.length === 2)
    ? percentiles
    : [15.87, 84.13];
  const keys = EXP_ORDER;
  const nk = keys.length;
  const bnli = inputs.beta_n / inputs.l_i;

  const alphaV = keys.map(k => params[k][0]);
  const alphaU = keys.map(k => params[k][1]);
  const delta = new Float64Array(nsample);
  delta.fill(1.0);
  let deltaNom = 1.0;

  // A power of a non-positive quantity is undefined (or infinite).
  for (let ki = 0; ki < nk; ki++) {
    const key = keys[ki];
    if (key === "C" || (alphaV[ki] === 0 && alphaU[ki] === 0)) continue;
    const x = _xFor(key, inputs, bnli);
    if (!(x > 0)) throw new Error(`${TERM_TEXT[key]} must be positive for this scaling (got ${x})`);
  }

  for (let ki = 0; ki < nk; ki++) {
    const nom = alphaV[ki], unc = alphaU[ki], key = keys[ki];
    if (unc === 0) {
      // Fixed exponent (e.g. the 2020 fits' absent I_p term): no sampling needed.
      const f = key === "C" ? Math.pow(10, nom) : Math.pow(_xFor(key, inputs, bnli), nom);
      deltaNom *= f;
      for (let i = 0; i < nsample; i++) delta[i] *= f;
      continue;
    }
    const r = _mcRandArray(dist, nsample);
    if (key === "C") {
      deltaNom *= Math.pow(10, nom);
      for (let i = 0; i < nsample; i++) delta[i] *= Math.pow(10, nom + unc * r[i]);
    } else {
      const x = _xFor(key, inputs, bnli);
      deltaNom *= Math.pow(x, nom);
      for (let i = 0; i < nsample; i++) delta[i] *= Math.pow(x, nom + unc * r[i]);
    }
  }

  // User-added variables: each folds an extra x^(α±σ) factor into δ.
  for (const ev of (extraVars || [])) {
    const x = ev.value, nom = ev.exp, unc = ev.unc;
    if (!(x > 0) || !Number.isFinite(nom) || !Number.isFinite(unc)) continue;
    const r = _mcRandArray(dist, nsample);
    deltaNom *= Math.pow(x, nom);
    for (let i = 0; i < nsample; i++) delta[i] *= Math.pow(x, nom + unc * r[i]);
  }

  const sorted = Float64Array.from(delta).sort();
  const psigL = percentile(sorted, pcts[0]);
  const psigU = percentile(sorted, pcts[1]);

  const bins = 1000;
  const mn = sorted[0], mx = sorted[sorted.length - 1];
  const bw = (mx - mn) / bins || 1e-300;   // guard a degenerate (zero-width) sample
  const counts = new Float64Array(bins);
  for (let i = 0; i < nsample; i++) {
    let bi = Math.floor((delta[i] - mn) / bw);
    if (bi >= bins) bi = bins - 1; if (bi < 0) bi = 0;
    counts[bi]++;
  }
  const pdf = new Float64Array(bins);
  const centers = new Float64Array(bins);
  for (let b = 0; b < bins; b++) {
    pdf[b] = counts[b] / (nsample * bw);
    centers[b] = mn + (b + 0.5) * bw;
  }
  return { deltaNom, delta, pdf, centers, psigL, psigU };
}

// ─────────────────── LaTeX formula ───────────────────────

// Built from the scaling table so the displayed formula can never drift from
// the exponents actually used. Terms fixed at 0 ± 0 (the 2020 fits have no
// I_p term) are omitted.
const TERM_TEXT = { bnli: "β_n/l_i", bn: "β_n", ip: "|I_p|", R: "R_0", ne: "n_e", BT: "|B_T|" };
const TERM_LATEX = {
  bnli: "(\\beta_n/l_i)",
  bn:   "\\beta_n",
  ip:   "|I_p|",
  R:    "R_0",
  ne:   "n_e",
  BT:   "|B_T|",
};
function _latexEscape(t) {
  return String(t).replace(/([\\{}_^#$%&~])/g, m => (m === "\\" ? "\\backslash " : "\\" + m));
}
function formulaLatex(name) {
  const p = SCALINGS[name];
  if (!p) return "";
  // Published values keep their two decimals (0.30, not 0.3); user values print as typed.
  const num = v => (Math.round(v * 100) / 100 === v ? v.toFixed(2) : String(v));
  const f = (v, u) => `${num(v)}\\pm${num(u)}`;
  // A coefficient quoted without an uncertainty is shown as A×10^k, as published.
  let coef;
  if (p.C[1] === 0) {
    const [m, e] = Math.pow(10, p.C[0]).toExponential(2).split("e");
    coef = `${m}\\times10^{${parseInt(e, 10)}}`;
  } else {
    coef = `10^{${f(p.C[0], p.C[1])}}`;
  }
  let out = `\\delta_{\\text{${_latexEscape(name)}}} = ${coef}`;
  for (const k of EXP_ORDER) {
    if (k === "C") continue;
    const [v, u] = p[k];
    if (v === 0 && u === 0) continue;
    out += `\\,${TERM_LATEX[k]}^{${f(v, u)}}`;
  }
  for (const e of (p.extras || [])) {
    out += `\\,\\text{${_latexEscape(e.name)}}^{${f(e.exp, e.unc)}}`;
  }
  return out;
}

function renderFormula() {
  const el = $("formula-box");
  try { katex.render(formulaLatex(currentScaling()), el, { displayMode:true, throwOnError:false }); }
  catch(e) { el.textContent = "(formula render error)"; }
  renderFormulaRef();
}

// Source line under the formula for the selected built-in fit.
function renderFormulaRef() {
  const el = $("formula-ref");
  if (!el) return;
  const b = BUILTIN_SCALINGS[currentScaling()];
  const ref = b && REFERENCES[b.ref];
  if (!ref) { el.innerHTML = ""; return; }
  const notes = [];
  if (b.n === 2) notes.push("n = 2 threshold");
  if (b.C[1] === 0) notes.push("coefficient has no quoted uncertainty and is held fixed");
  el.innerHTML = `Source: ${escHtml(ref.text)}, `
    + `<a href="https://doi.org/${ref.doi}" target="_blank" rel="noopener">doi:${ref.doi}</a>`
    + (notes.length ? ` &middot; ${escHtml(notes.join("; "))}` : "");
}

// ─────────────────── Exponent editor events ──────────────

let _updatingExp = false;
function onExpChanged() {
  if (_updatingExp) return;
  const p = readExponents(); if (!p) return;
  p.extras = readExtraSpecs();
  p.n = currentN();
  SCALINGS["Custom"] = p;
  $("sel_scaling").value = "Custom";
  renderFormula();
}
function onScalingSelected() {
  const name = currentScaling();
  if (name !== "Custom") { _updatingExp = true; writeExponents(SCALINGS[name]); _updatingExp = false; }
  setExtraVarsFromScaling(SCALINGS[name]);
  renderFormula();
}

// ─────────────────── Mode toggle ─────────────────────────

function toggleMode() {
  const single = mode() === "single";
  document.querySelectorAll("#input-box input").forEach(el => el.disabled = !single);
  $("btn_calc").disabled = !single;
  $("btn_csv").disabled  = single;
  $("sel_op").disabled   = !single;
}

// ─────────────────── Operating point menu ────────────────
// Works like the scaling menu: built-in points, then saved input sets, then
// "Custom", which is selected as soon as any plasma parameter is edited.

const INPUT_IDS = { n_e:"in_ne", B_T:"in_BT", beta_n:"in_bn", l_i:"in_li", R_0:"in_R0", I_p:"in_Ip" };

function getOperatingPoint(name) {
  return Object.hasOwn(OPERATING_POINTS, name) ? OPERATING_POINTS[name] : getSavedInputs()[name];
}
function refreshOpDropdown() {
  const sel = $("sel_op"), prev = sel.value;
  const saved = Object.keys(getSavedInputs())
    .filter(n => n !== "Custom" && !Object.hasOwn(OPERATING_POINTS, n)).sort();
  sel.innerHTML = "";
  for (const [label, names] of [["Published", Object.keys(OPERATING_POINTS)], ["Saved", saved], ["Edited", ["Custom"]]]) {
    if (!names.length) continue;
    const g = document.createElement("optgroup");
    g.label = label;
    for (const n of names) g.appendChild(new Option(n, n));
    sel.appendChild(g);
  }
  if (prev) sel.value = [...sel.options].some(o => o.value === prev) ? prev : "Custom";
}
function fillInputs(p) {
  $("in_label").value = p.label ?? "";
  for (const [key, id] of Object.entries(INPUT_IDS)) $(id).value = p[key] ?? "";
}
function onOpSelected() {
  const p = getOperatingPoint($("sel_op").value);
  if (p) fillInputs(p);
  renderOpRef();
}
function onInputEdited() {
  const p = getOperatingPoint($("sel_op").value);
  // Do not leave e.g. "ITER" on a point that is no longer ITER.
  if (p && $("in_label").value === (p.label ?? "")) $("in_label").value = "";
  $("sel_op").value = "Custom";
  renderOpRef();
}
// Source line under the inputs for the selected built-in point.
function renderOpRef() {
  const name = $("sel_op").value;
  const p = Object.hasOwn(OPERATING_POINTS, name) ? OPERATING_POINTS[name] : null;
  $("op-ref").innerHTML = !p ? "" : "Source: " + p.sources.map(([text, doi]) =>
    `${escHtml(text)}, <a href="https://doi.org/${doi}" target="_blank" rel="noopener">doi:${doi}</a>`).join("; ");
}

// ─────────────────── Overplot rendering ──────────────────

function getTraceColor(idx) {
  if (plotSettings.colorOverrides[idx]) return plotSettings.colorOverrides[idx];
  return PLOT_COLORS[idx % PLOT_COLORS.length];
}

// Returns {value, label} when the overlap reference line is enabled and numeric,
// else null. Pulls from the new Settings inputs.
function getOverlapInfo() {
  const en = $("in_overlap_enabled");
  if (!en || !en.checked) return null;
  const v = parseFloat($("in_overlap_value").value);
  if (!isFinite(v)) return null;
  const lbl = ($("in_overlap_label").value || "").trim() || "Dominant mode overlap";
  return { value: v, label: lbl };
}

// Serializable settings + overlap payload for the Python backend.
// `forSave` swaps in the user-chosen save format; on-screen render is always PNG
// (PDF can't be inlined in an <img>, SVG ok but PNG keeps things simple).
function _renderPayloadSettings(forSave = false) {
  const out = JSON.parse(JSON.stringify(plotSettings));
  const ov = getOverlapInfo();
  out.overlap = ov ? { value: ov.value, label: ov.label } : null;
  out.colorOverrides = Object.fromEntries(
    Object.entries(out.colorOverrides || {}).map(([k, v]) => [String(k), v])
  );
  out.labelOverrides = Object.fromEntries(
    Object.entries(out.labelOverrides || {}).map(([k, v]) => [String(k), v])
  );
  // Bound-mode label + CDF levels (used by plot_engine for the band title
  // and to draw horizontal reference lines on the CDF subplot).
  const rows = window._batchResults;
  const refCfg = (rows && rows.length && rows[0].boundCfg)
              || (overplotTraces[0] && overplotTraces[0].boundCfg)
              || currentBoundConfig();
  out.boundLabel = refCfg.bandLabel;
  out.cdfLevels  = refCfg.cdfLevels;
  if (!forSave) out.format = "png";
  return out;
}

let _renderSeq = 0;
async function renderOverplot() {
  _maybeClearStaleLimits("overplot");
  lastPlotKind = "overplot";
  if (!overplotTraces.length) {
    _showPlotImage(null);
    _renderLegendEditor();
    _renderStatsPanel();
    return;
  }
  // Marshal traces (Float64Array → plain arrays), skipping hidden runs.
  const traces = overplotTraces.map((t, i) => ({
    label:   plotSettings.labelOverrides[i] || t.label,
    centers: Array.from(t.centers),
    pdf:     Array.from(t.pdf),
    deltaNom: t.deltaNom,
    psigL:   t.psigL,
    psigU:   t.psigU,
    color:   plotSettings.colorOverrides[i] || null,
    hidden:  !!t.hidden,
  })).filter(t => !t.hidden);
  // All runs hidden → clear the figure but keep the editor/stats so the user
  // can toggle runs back on.
  if (!traces.length) {
    _showPlotImage(null);
    _renderLegendEditor();
    _renderStatsPanel();
    return;
  }
  const seq = ++_renderSeq;
  _setPlotBusy("Rendering…");
  try {
    const dataUrl = await _runPythonRender("render_overplot", {
      data: traces,
      settings: _renderPayloadSettings(),
    });
    if (seq !== _renderSeq) return; // stale
    _showPlotImage(dataUrl);
    _renderLegendEditor();
    _renderStatsPanel();
    _updateYPanelDropdown();
  } catch (e) {
    console.error(e);
    _setPlotBusy(`<pre style="color:#c33">Plot error: ${e.message || e}</pre>`);
  }
}

// ─────────────────── Single-point calc ───────────────────

function readSingleInputs() {
  const ne = parseFloat($("in_ne").value);
  const BT = parseFloat($("in_BT").value);
  const bn = parseFloat($("in_bn").value);
  const li = parseFloat($("in_li").value);
  const R0 = parseFloat($("in_R0").value);
  const Ip = parseFloat($("in_Ip").value);
  if ([ne,BT,bn,li,R0,Ip].some(isNaN)) { alert("Invalid numerical input."); return null; }
  if (li === 0) { alert("l_i must be non-zero."); return null; }
  return { n_e:ne, B_T:Math.abs(BT), beta_n:bn, l_i:li, R_0:R0, I_p:Math.abs(Ip) };
}

function calcSingle() {
  const inputs = readSingleInputs(); if (!inputs) return;
  const params  = getActiveParams();
  const dist    = $("sel_dist").value;
  const nsample = readNSample();
  const sName   = currentScaling();
  const userLabel = $("in_label").value.trim();
  const boundCfg  = currentBoundConfig();

  const extraRead = readExtraVarsForCalc();
  if (extraRead.error) { alert(extraRead.error); return; }
  const extraVars = extraRead.vars;

  let res;
  try { res = monteCarloThreshold(inputs, params, dist, nsample, boundCfg.percentiles, extraVars); }
  catch(e) { alert("Calculation error: " + e.message); return; }

  overplotCounter++;
  const label = userLabel ? `${userLabel} (${sName})` : `${sName}`;

  overplotTraces.push({
    label, centers:res.centers, pdf:res.pdf,
    deltaNom:res.deltaNom, psigL:res.psigL, psigU:res.psigU,
    inputs:{...inputs}, scaling:sName, dist, nsample, userLabel,
    boundCfg, extras: extraVars,
  });
  renderOverplot();
  $("table-box").innerHTML = "";
}

function clearOverplots() {
  overplotTraces = []; overplotCounter = 0;
  plotSettings.colorOverrides = {};
  plotSettings.labelOverrides = {};
  _renderSeq++;                 // drop any render still in flight
  _lastPlotDataUrl = null;
  lastPlotKind = null;
  $("plot-box").innerHTML = "";
  _renderLegendEditor();
  _renderStatsPanel();
}

// ─────────────────── Save plot ───────────────────────────

function savePlotImage() {
  if (lastPlotKind === null) { alert("No plot to save. Render one first."); return; }
  // Default the radio to whatever the user last chose (from popup or last save).
  const fmt = (plotSettings.format || "png").toLowerCase();
  const radio = document.querySelector(`#save-format-dialog input[name="save_fmt"][value="${fmt}"]`);
  if (radio) radio.checked = true;
  $("save-format-dialog").showModal();
}

async function _doSavePlotImage() {
  const sel = document.querySelector('#save-format-dialog input[name="save_fmt"]:checked');
  const fmt = (sel && sel.value) || "png";
  plotSettings.format = fmt;     // remember choice for next time
  $("save-format-dialog").close();
  // PNG was already rendered for the screen — reuse it instead of re-running Python.
  if (fmt === "png" && _lastPlotDataUrl && _lastPlotDataUrl.startsWith("data:image/png")) {
    _downloadDataUrl(_lastPlotDataUrl, `efp_threshold_plot.png`);
    return;
  }
  // Otherwise do a one-shot Python render in the chosen format.
  try {
    let dataUrl;
    if (lastPlotKind === "overplot") {
      if (!overplotTraces.length) { alert("No plot to save."); return; }
      const traces = overplotTraces.map((t, i) => ({
        label:   plotSettings.labelOverrides[i] || t.label,
        centers: Array.from(t.centers),
        pdf:     Array.from(t.pdf),
        deltaNom: t.deltaNom, psigL: t.psigL, psigU: t.psigU,
        color:   plotSettings.colorOverrides[i] || null,
        hidden:  !!t.hidden,
      })).filter(t => !t.hidden);
      if (!traces.length) { alert("All runs are hidden — nothing to save."); return; }
      _setPlotBusy(`Rendering ${fmt.toUpperCase()}…`);
      dataUrl = await _runPythonRender("render_overplot", {
        data: traces,
        settings: _renderPayloadSettings(true),
      });
      _showPlotImage(_lastPlotDataUrl);    // restore the PNG view
    } else if (lastPlotKind === "delta_vs_time") {
      const rows = window._batchResults;
      if (!rows || !rows.length) { alert("No plot to save."); return; }
      const extras = Array.from(document.querySelectorAll(".stack-quant:checked"))
        .map(cb => cb.dataset.key);
      _setPlotBusy(`Rendering ${fmt.toUpperCase()}…`);
      dataUrl = await _runPythonRender("render_delta_vs_time", {
        data: rows.map(r => ({
          shot: r.shot, time_ms: r.time_ms,
          deltaNom: r.deltaNom, psigL: r.psigL, psigU: r.psigU,
          I_p: r.I_p, B_T: r.B_T, n_e: r.n_e,
          beta_n: r.beta_n, l_i: r.l_i, R_0: r.R_0, bnli: r.bnli,
          ...(r.extras || {}),
        })),
        settings: { ..._renderPayloadSettings(true), stack: extras },
      });
      _showPlotImage(_lastPlotDataUrl);    // restore the PNG view
    } else {
      alert("Nothing to save.");
      return;
    }
    _downloadDataUrl(dataUrl, `efp_threshold_plot.${fmt}`);
  } catch (e) {
    console.error(e);
    alert(`Save error: ${e.message || e}`);
    _showPlotImage(_lastPlotDataUrl);
  }
}

function _downloadDataUrl(dataUrl, filename) {
  const a = document.createElement("a");
  a.href = dataUrl;
  a.download = filename;
  document.body.appendChild(a);
  a.click();
  document.body.removeChild(a);
}

function savePlotData() {
  // Only export visible (non-hidden) runs so the CSV matches what's plotted.
  const traces = overplotTraces.filter(t => !t.hidden);
  if (!traces.length) { alert("No plot data to save."); return; }
  const cfg = (traces[0] && traces[0].boundCfg) || currentBoundConfig();
  const maxBins = Math.max(...traces.map(t => t.centers.length));
  // Union of custom-variable names across the exported runs → one value column each.
  const extraNames = [];
  for (const t of traces) for (const e of (t.extras || [])) {
    if (e && e.name && !extraNames.includes(e.name)) extraNames.push(e.name);
  }
  const hdrParts = ["bin_index"];
  for (const t of traces) {
    const s = t.label.replace(/,/g, ";");
    hdrParts.push(`${s}_delta`, `${s}_pdf`);
  }
  hdrParts.push("");
  hdrParts.push("trace","label","scaling","dist","nsample",
                 "n_e","B_T","beta_n","l_i","R_0","I_p",
                 "delta_nominal", cfg.negCsv, cfg.posCsv, cfg.symCsv,
                 ...extraNames);
  const lines = [hdrParts.join(",")];
  const nMeta = traces.length;
  for (let i = 0; i < Math.max(maxBins, nMeta); i++) {
    const parts = [];
    parts.push(i < maxBins ? i : "");
    for (const t of traces) {
      if (i < t.centers.length) { parts.push(t.centers[i], t.pdf[i]); }
      else { parts.push("",""); }
    }
    parts.push("");
    if (i < nMeta) {
      const t = traces[i]; const inp = t.inputs;
      const halfWidth = (t.psigU - t.psigL) / 2;
      const extraVals = (t.extras || []).reduce((m, e) => {
        if (e && e.name) m[e.name] = e.value; return m;
      }, {});
      parts.push(t.label.replace(/,/g,";"), t.userLabel||"", t.scaling, t.dist, t.nsample,
        inp.n_e, inp.B_T, inp.beta_n, inp.l_i, inp.R_0, inp.I_p,
        t.deltaNom, t.psigL, t.psigU, halfWidth,
        ...extraNames.map(n => (n in extraVals ? extraVals[n] : "")));
    } else {
      parts.push(...Array(15 + extraNames.length).fill(""));
    }
    lines.push(parts.join(","));
  }
  const blob = new Blob([lines.join("\n")], {type:"text/csv"});
  const a = document.createElement("a"); a.href = URL.createObjectURL(blob);
  a.download = "efp_plot_data.csv"; a.click();
}

// ─────────────────── CSV / batch ─────────────────────────

function loadCSV(fileInput) {
  const file = fileInput.files[0]; if (!file) return;
  fileInput.value = "";
  Papa.parse(file, {
    header:true, skipEmptyLines:true,
    complete: function(results) {
      const rows = results.data;
      if (!rows.length) { alert("CSV has no data rows."); return; }
      const required = ["n_e","B_T","beta_n","l_i","R_0","I_p"];
      const fields = results.meta.fields;
      const colMap = {};
      for (const req of required) {
        const found = fields.find(f => f.trim().toLowerCase() === req.toLowerCase());
        if (!found) { alert(`CSV missing column: ${req}\nFound: ${fields.join(", ")}`); return; }
        colMap[req] = found;
      }
      // Find label column (first column, or column named "label"/"shot")
      let labelCol = null;
      for (const f of fields) {
        const fl = f.trim().toLowerCase();
        if (fl === "label" || fl === "shot" || fl === "shot_number" || fl === "name") {
          labelCol = f; break;
        }
      }
      if (!labelCol) labelCol = fields[0]; // default to first column

      // Optional: time_ms column (enables the δ-vs-time plot). Also pick up
      // shot separately so groups can split by shot even when labelCol == shot.
      const timeCol = fields.find(f => f.trim().toLowerCase() === "time_ms") || null;
      const shotCol = fields.find(f => f.trim().toLowerCase() === "shot") || null;

      // Detect "extra" CSV columns (anything beyond the required/known set).
      // Any column with at least one finite numeric value becomes available
      // as a stack-subplot in the δ-vs-time view.
      const KNOWN_COLS = new Set([
        "n_e","b_t","beta_n","l_i","r_0","i_p",
        "time_ms","shot","shot_number","name","label",
        "delta","delta_nom","delta_nominal","minus","minus_1sigma",
        "plus","plus_1sigma","lower_1sigma","upper_1sigma",
        "sigma","approx_sigma","half_iqr","row","bnli","beta_n_l_i",
        "half_width",
      ]);
      // Custom scaling variables: resolve each to a matching CSV column
      // (case-insensitive by name) or fall back to its manual value. Matched
      // columns are marked known so they aren't also offered as stack subplots.
      const scaleExtraSpecs = extraVarState.map(v => ({
        name: (v.name || "").trim(),
        exp: parseFloat(v.exp), unc: parseFloat(v.unc), manual: parseFloat(v.value),
      })).filter(s => s.name && Number.isFinite(s.exp) && Number.isFinite(s.unc));
      const scaleExtraColMap = {};
      for (const s of scaleExtraSpecs) {
        const found = fields.find(f => f.trim().toLowerCase() === s.name.toLowerCase());
        if (found) { scaleExtraColMap[s.name] = found; KNOWN_COLS.add(found.trim().toLowerCase()); }
      }
      // Also skip the dynamic bound columns produced by either bound mode:
      // legacy tail-style ("minus_5pct", "plus_2p5pct") and CDF-style
      // ("lower_5cdf", "upper_84p13cdf").
      const BOUND_COL_RE = /^(minus|plus|lower|upper)_[0-9]+(p[0-9]+)?(pct|cdf)$/;
      const extraCols = fields.filter(f => {
        const fl = (f || "").trim().toLowerCase();
        if (!fl) return false;
        if (KNOWN_COLS.has(fl)) return false;
        if (BOUND_COL_RE.test(fl)) return false;
        if (f === labelCol) return false;
        // Must have at least one parseable value across the rows.
        return rows.some(r => Number.isFinite(parseFloat(r[f])));
      });

      const params  = getActiveParams();
      const dist    = $("sel_dist").value;
      const nsample = readNSample();
      const sName   = currentScaling();
      const boundCfg = currentBoundConfig();
      const results2 = []; const errors = [];

      for (let i = 0; i < rows.length; i++) {
        try {
          const r = rows[i];
          const lbl = r[labelCol] || `Row ${i+1}`;
          const ne = parseFloat(r[colMap["n_e"]]);
          const BT = parseFloat(r[colMap["B_T"]]);
          const bn = parseFloat(r[colMap["beta_n"]]);
          const li = parseFloat(r[colMap["l_i"]]);
          const R0 = parseFloat(r[colMap["R_0"]]);
          const Ip = parseFloat(r[colMap["I_p"]]);
          if ([ne,BT,bn,li,R0,Ip].some(isNaN)) throw new Error("non-numeric value");
          if (li === 0) throw new Error("l_i = 0");
          const inp = {n_e:ne, B_T:Math.abs(BT), beta_n:bn, l_i:li, R_0:R0, I_p:Math.abs(Ip)};
          const rowScaleExtras = [];
          for (const s of scaleExtraSpecs) {
            const col = scaleExtraColMap[s.name];
            const x = col ? parseFloat(r[col]) : s.manual;
            if (!Number.isFinite(x) || x <= 0)
              throw new Error(`custom variable "${s.name}" needs a positive value`);
            rowScaleExtras.push({ name: s.name, value: x, exp: s.exp, unc: s.unc });
          }
          const mc = monteCarloThreshold(inp, params, dist, nsample, boundCfg.percentiles, rowScaleExtras);
          const minus = mc.deltaNom - mc.psigL, plus = mc.psigU - mc.deltaNom;
          let tms = null;
          if (timeCol) {
            const tv = parseFloat(r[timeCol]);
            if (isFinite(tv)) tms = tv;
          }
          const shotVal = shotCol ? (r[shotCol] || "").toString().trim() || null : null;
          const extras = {};
          for (const c of extraCols) {
            const v = parseFloat(r[c]);
            if (Number.isFinite(v)) extras[c] = v;
          }
          results2.push({
            row: i+1, label: lbl, n_e: ne, B_T: Math.abs(BT), beta_n: bn, l_i: li,
            bnli: bn/li, R_0: R0, I_p: Math.abs(Ip),
            delta: mc.deltaNom, minus, plus, sigma: (minus+plus)/2,
            // Keep MC data so we can re-plot selected rows without redoing MC.
            centers: mc.centers, pdf: mc.pdf,
            deltaNom: mc.deltaNom, psigL: mc.psigL, psigU: mc.psigU,
            // Preserve the raw input row verbatim so exportCSV can emit
            // every column that was present in the input CSV.
            raw: { ...r },
            boundCfg,
            inputs: {...inp},
            scaling: sName, dist, nsample,
            time_ms: tms, shot: shotVal,
            extras,
            scaleExtras: rowScaleExtras,   // resolved custom scaling variables
          });
        } catch(e) { errors.push(`Row ${i+1}: ${e.message}`); }
      }

      if (errors.length) alert(`${errors.length} row(s) had errors:\n` + errors.slice(0,20).join("\n"));
      if (!results2.length) { alert("No valid results."); return; }

      const haveTimes = results2.every(r => r.time_ms !== null);
      // Remember dynamic stack keys so plotDeltaVsTime payload includes them.
      window._extraStackKeys = extraCols.slice();

      // Build the per-batch action bar + stack-quant checkboxes (placed
      // ABOVE the table so the user doesn't have to scroll past all the rows).
      const customQuants = extraCols.map(c => ({ key: c, label: c }));
      const allStackQuants = [...STACK_QUANTS, ...customQuants];
      const stackChecks = allStackQuants.map(q =>
        `<label style="margin:0 6px;font-style:normal;font-size:0.78rem;white-space:nowrap;">`
        + `<input type="checkbox" class="stack-quant" data-key="${escHtml(q.key)}"`
        + `${haveTimes ? "" : " disabled"}> ${escHtml(q.label)}</label>`
      ).join("");
      const summaryHtml =
          `<p class="summary">Processed ${results2.length} row(s) | Scaling: ${escHtml(sName)} | `
        + `MC: ${nsample.toLocaleString()} | dist: ${dist} | bounds: ${boundCfg.summary} &nbsp;`
        + `<button onclick="plotSelectedRows()">Plot Selected Rows</button> `
        + `<button onclick="plotDeltaVsTime()"${haveTimes ? "" : " disabled"} `
        + `title="${haveTimes ? "" : "CSV needs a time_ms column on every row"}">`
        + `Plot δ vs time</button> `
        + `<button onclick="exportCSV()">Export Results to CSV</button></p>`
        + `<p class="summary" style="margin-top:0">`
        + `<span style="font-style:normal">Stack with δ vs time:</span> ${stackChecks}</p>`;

      const cols = ["sel","row","label","n_e","B_T","β_n","l_i","β_n/l_i","R_0","I_p","δ_nom",
                    boundCfg.negCol, boundCfg.posCol, boundCfg.symCol];
      let tableHtml = `<table id="batch-table"><tr>`
              + `<th><input type="checkbox" id="row-select-all" onchange="toggleAllRowSelect(this)"></th>`
              + cols.slice(1).map(c=>`<th>${c}</th>`).join("")
              + `</tr>`;
      results2.forEach((r, idx) => {
        tableHtml += `<tr>
          <td><input type="checkbox" class="row-select" data-idx="${idx}"></td>
          <td>${r.row}</td><td>${escHtml(r.label)}</td>
          <td>${r.n_e.toPrecision(4)}</td><td>${r.B_T.toPrecision(4)}</td>
          <td>${r.beta_n.toPrecision(4)}</td><td>${r.l_i.toPrecision(4)}</td>
          <td>${r.bnli.toPrecision(4)}</td><td>${r.R_0.toPrecision(4)}</td>
          <td>${r.I_p.toPrecision(4)}</td><td>${fmtE(r.delta)}</td>
          <td>${fmtE(r.psigL)}</td><td>${fmtE(r.psigU)}</td><td>${fmtE(r.sigma)}</td>
        </tr>`;
      });
      tableHtml += `</table>`;

      $("table-box").innerHTML = summaryHtml + tableHtml;
      $("plot-box").innerHTML = "";
      overplotTraces = [];

      window._batchResults = results2;
      window._batchInputFields = (fields || []).filter(Boolean);
    }
  });
}

// Quantities the user can stack as extra subplots under δ vs time.
const STACK_QUANTS = [
  { key: "I_p",    label: "|I_p|",    units: "MA"        },
  { key: "B_T",    label: "|B_T|",    units: "T"         },
  { key: "n_e",    label: "n_e",      units: "10¹⁹ m⁻³" },
  { key: "beta_n", label: "β_n",      units: ""          },
  { key: "l_i",    label: "l_i",      units: ""          },
  { key: "R_0",    label: "R_0",      units: "m"         },
  { key: "bnli",   label: "β_n / l_i", units: ""         },
];

function toggleAllRowSelect(master) {
  document.querySelectorAll(".row-select").forEach(cb => cb.checked = master.checked);
}

function _selectedBatchIndices() {
  return Array.from(document.querySelectorAll(".row-select:checked"))
    .map(cb => parseInt(cb.dataset.idx, 10))
    .filter(i => !isNaN(i));
}

function plotSelectedRows() {
  const rows = window._batchResults;
  if (!rows || !rows.length) { alert("Load a CSV first."); return; }
  const idxs = _selectedBatchIndices();
  if (!idxs.length) { alert("Tick the checkbox in one or more table rows first."); return; }

  overplotTraces = [];
  overplotCounter = 0;
  for (const i of idxs) {
    const r = rows[i];
    overplotCounter++;
    const tag = r.time_ms !== null ? ` t=${r.time_ms.toFixed(0)}ms` : "";
    const label = `${r.label}${tag} (${r.scaling})`;
    overplotTraces.push({
      label,
      centers: r.centers, pdf: r.pdf,
      deltaNom: r.deltaNom, psigL: r.psigL, psigU: r.psigU,
      inputs: {...r.inputs}, scaling: r.scaling, dist: r.dist,
      nsample: r.nsample, userLabel: r.label,
      boundCfg: r.boundCfg, extras: r.scaleExtras || [],
    });
  }
  return renderOverplot();
}

async function plotDeltaVsTime() {
  const rows = window._batchResults;
  if (!rows || !rows.length) { alert("Load a CSV first."); return; }
  if (!rows.every(r => r.time_ms !== null)) {
    alert("Plot δ vs time requires a `time_ms` column on every row of the CSV.");
    return;
  }

  // Read extra quantities to stack as subplots beneath δ.
  const extras = Array.from(document.querySelectorAll(".stack-quant:checked"))
    .map(cb => cb.dataset.key);

  _maybeClearStaleLimits("delta_vs_time");
  lastPlotKind = "delta_vs_time";
  _renderLegendEditor();
  _renderStatsPanel();
  _updateYPanelDropdown();
  _setPlotBusy("Rendering δ vs time…");

  const payload = {
    data: rows.map(r => ({
      shot: r.shot,
      time_ms: r.time_ms,
      deltaNom: r.deltaNom,
      psigL: r.psigL,
      psigU: r.psigU,
      I_p: r.I_p, B_T: r.B_T, n_e: r.n_e,
      beta_n: r.beta_n, l_i: r.l_i, R_0: r.R_0,
      bnli: r.bnli,
      ...(r.extras || {}),   // q0, q95, anything else from the CSV
    })),
    settings: { ..._renderPayloadSettings(), stack: extras },
  };
  try {
    const dataUrl = await _runPythonRender("render_delta_vs_time", payload);
    _showPlotImage(dataUrl);
  } catch (e) {
    console.error(e);
    _setPlotBusy(`<pre style="color:#c33">Plot error: ${e.message || e}</pre>`);
  }
}

function exportCSV() {
  const rows = window._batchResults;
  if (!rows || !rows.length) { alert("No results to export."); return; }
  const cfg = (rows[0] && rows[0].boundCfg) || currentBoundConfig();

  // CSV-quote any value that contains a comma, quote, or newline. Numbers
  // and bare strings pass through as-is.
  const csvCell = v => {
    if (v === null || v === undefined) return "";
    const s = String(v);
    return /[",\n]/.test(s) ? `"${s.replace(/"/g, '""')}"` : s;
  };

  // Computed columns the export always populates. When an input column has
  // the same name, the computed value wins (preserves input position).
  const computed = [
    ["beta_n_l_i",    r => r.bnli],
    ["delta_nominal", r => r.delta],
    [cfg.negCsv,      r => r.psigL],
    [cfg.posCsv,      r => r.psigU],
    [cfg.symCsv,      r => r.sigma],
  ];
  const computedMap = new Map(computed);

  // Preserve every input column in its original order. Append any computed
  // columns that weren't present in the input header.
  const inputCols = (window._batchInputFields || []).slice();
  const appended  = computed.map(([n]) => n).filter(n => !inputCols.includes(n));
  const fieldnames = inputCols.concat(appended);

  const lines = [fieldnames.map(csvCell).join(",")];
  for (const r of rows) {
    const raw = r.raw || {};
    const out = fieldnames.map(name => {
      if (computedMap.has(name)) return computedMap.get(name)(r);
      return raw[name] !== undefined ? raw[name] : "";
    });
    lines.push(out.map(csvCell).join(","));
  }
  const blob = new Blob([lines.join("\n")], {type:"text/csv"});
  const a = document.createElement("a");
  a.href = URL.createObjectURL(blob);
  a.download = "efp_results.csv";
  a.click();
}

// ─────────────────── Save / Load scalings ────────────────

function getSavedScalings() {
  try { return JSON.parse(localStorage.getItem("efp_scalings") || "{}"); }
  catch(e) { return {}; }
}
function putSavedScalings(obj) {
  localStorage.setItem("efp_scalings", JSON.stringify(obj));
}

const BUILTIN_NAMES = new Set([...BUILTIN_ORDER, "Custom"]);

// Built-in fits for the selected toroidal mode number, then the user's saved
// scalings (any n), then Custom.
function refreshDropdown() {
  const sel = $("sel_scaling");
  const cur = sel.value;
  const nSel = currentN();
  const builtin = BUILTIN_ORDER.filter(k => BUILTIN_SCALINGS[k].n === nSel);
  const user = Object.keys(getSavedScalings()).filter(k => !BUILTIN_NAMES.has(k)).sort();
  sel.innerHTML = "";
  const addGroup = (label, names) => {
    if (!names.length) return;
    const g = document.createElement("optgroup");
    g.label = label;
    for (const name of names) {
      const opt = document.createElement("option");
      opt.value = name; opt.textContent = name;
      g.appendChild(opt);
    }
    sel.appendChild(g);
  };
  addGroup(`Published (n = ${nSel})`, builtin);
  addGroup("Saved", user);
  addGroup("Edited", ["Custom"]);
  const opts = [...sel.options];
  sel.value = opts.some(o => o.value === cur) ? cur : opts[0].value;
}

function saveScaling() {
  const p = readExponents();
  if (!p) { alert("All exponent fields must be valid numbers."); return; }
  p.extras = readExtraSpecs();
  const name = prompt("Enter a name for this scaling:");
  if (!name || !name.trim()) return;
  const n = name.trim();
  if (BUILTIN_NAMES.has(n)) { alert(`"${n}" is a reserved name.`); return; }
  const saved = getSavedScalings();
  if (saved[n] && !confirm(`Overwrite existing "${n}"?`)) return;
  p.n = currentN();
  saved[n] = p;
  putSavedScalings(saved);
  SCALINGS[n] = p;
  refreshDropdown();
  $("sel_scaling").value = n;
  renderFormula();
  alert(`Scaling "${n}" saved.`);
}

function loadScalingDialog() {
  const saved = getSavedScalings();
  const names = Object.keys(saved).sort();
  if (!names.length) { alert("No saved scalings found."); return; }
  const list = $("saved-list");
  list.innerHTML = "";
  for (const n of names) {
    const opt = document.createElement("option");
    opt.value = n; opt.textContent = n;
    list.appendChild(opt);
  }
  $("load-dialog").showModal();
}

function doLoadSaved() {
  const list = $("saved-list");
  const name = list.value;
  if (!name) { alert("Select a scaling first."); return; }
  const saved = getSavedScalings();
  if (!saved[name]) return;
  const p = normalizeScaling(saved[name]);
  SCALINGS[name] = p;
  refreshDropdown();
  $("sel_scaling").value = name;
  _updatingExp = true; writeExponents(p); _updatingExp = false;
  setExtraVarsFromScaling(p);
  renderFormula();
  $("load-dialog").close();
}

function doDeleteSaved() {
  const list = $("saved-list");
  const name = list.value;
  if (!name) { alert("Select a scaling first."); return; }
  if (!confirm(`Delete "${name}"?`)) return;
  const saved = getSavedScalings();
  delete saved[name];
  putSavedScalings(saved);
  if (!BUILTIN_NAMES.has(name)) delete SCALINGS[name];
  refreshDropdown();
  if (currentScaling() === name || !$("sel_scaling").value) {
    $("sel_scaling").value = BUILTIN_ORDER.find(k => BUILTIN_SCALINGS[k].n === currentN());
    onScalingSelected();
  }
  for (const opt of list.options) {
    if (opt.value === name) { opt.remove(); break; }
  }
  if (!list.options.length) $("load-dialog").close();
}

// ─────────────────── Save / Load inputs ──────────────────

function getSavedInputs() {
  try { return JSON.parse(localStorage.getItem("efp_inputs") || "{}"); }
  catch(e) { return {}; }
}
function putSavedInputs(obj) {
  localStorage.setItem("efp_inputs", JSON.stringify(obj));
}

function saveInputs() {
  const label = $("in_label").value.trim();
  const ne = $("in_ne").value.trim();
  const BT = $("in_BT").value.trim();
  const bn = $("in_bn").value.trim();
  const li = $("in_li").value.trim();
  const R0 = $("in_R0").value.trim();
  const Ip = $("in_Ip").value.trim();

  if ([ne,BT,bn,li,R0,Ip].some(v => v === "" || isNaN(parseFloat(v)))) {
    alert("All input fields must contain valid numbers before saving.");
    return;
  }

  const name = prompt("Enter a name for this input set:");
  if (!name || !name.trim()) return;
  const n = name.trim();

  if (n === "Custom" || Object.hasOwn(OPERATING_POINTS, n)) { alert(`"${n}" is a reserved name.`); return; }

  const saved = getSavedInputs();
  if (saved[n] && !confirm(`Overwrite existing "${n}"?`)) return;

  saved[n] = { label, n_e:ne, B_T:BT, beta_n:bn, l_i:li, R_0:R0, I_p:Ip };
  putSavedInputs(saved);
  refreshOpDropdown();
  $("sel_op").value = n;
  renderOpRef();
  alert(`Input set "${n}" saved.`);
}

function loadInputsDialog() {
  const saved = getSavedInputs();
  const names = Object.keys(saved).sort();
  if (!names.length) { alert("No saved input sets found."); return; }
  const list = $("saved-inputs-list");
  list.innerHTML = "";
  for (const n of names) {
    const opt = document.createElement("option");
    opt.value = n; opt.textContent = n;
    list.appendChild(opt);
  }
  $("load-inputs-dialog").showModal();
}

function doLoadSavedInputs() {
  const list = $("saved-inputs-list");
  const name = list.value;
  if (!name) { alert("Select an input set first."); return; }
  const saved = getSavedInputs();
  const p = saved[name];
  if (!p) return;

  // Switch to single mode
  document.querySelector('input[name="mode"][value="single"]').checked = true;
  toggleMode();

  fillInputs(p);
  $("sel_op").value = Object.hasOwn(OPERATING_POINTS, name) ? "Custom" : name;
  renderOpRef();

  $("load-inputs-dialog").close();
}

function doDeleteSavedInputs() {
  const list = $("saved-inputs-list");
  const name = list.value;
  if (!name) { alert("Select an input set first."); return; }
  if (!confirm(`Delete "${name}"?`)) return;
  const saved = getSavedInputs();
  delete saved[name];
  putSavedInputs(saved);
  refreshOpDropdown();
  renderOpRef();
  for (const opt of list.options) {
    if (opt.value === name) { opt.remove(); break; }
  }
  if (!list.options.length) $("load-inputs-dialog").close();
}

// ─────────────────── Startup ─────────────────────────────

(function init() {
  const saved = getSavedScalings();
  for (const [name, p] of Object.entries(saved)) {
    if (!BUILTIN_NAMES.has(name)) SCALINGS[name] = normalizeScaling(p);
  }
  refreshDropdown();
  _updatingExp = true;
  writeExponents(SCALINGS[currentScaling()]);
  _updatingExp = false;
  setExtraVarsFromScaling(SCALINGS[currentScaling()]);
  for (const id of Object.values(INPUT_IDS)) $(id).addEventListener("input", onInputEdited);
  refreshOpDropdown();
  onOpSelected();
  toggleMode();
  _writeInlinePlotControls();
  const waitKatex = setInterval(() => {
    if (typeof katex !== "undefined") {
      clearInterval(waitKatex);
      renderFormula();
    }
  }, 50);
})();