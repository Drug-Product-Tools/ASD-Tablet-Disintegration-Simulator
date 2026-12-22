"""Quality-control figures and an interactive 3D view of the pore network.

Figures use matplotlib's object API (no pyplot), so they work headless and do not
change the backend of an interactive session. Colours are from the Okabe-Ito
palette (colour-vision safe); orange always means 'connected to the outside'
(open / surface pores), sky blue 'internal' (closed / interior pores).
"""

from __future__ import annotations

from contextlib import contextmanager
from pathlib import Path

import numpy as np
import pandas as pd

OPEN_COLOR = "#E69F00"      # open pores, surface-connected network pores
CLOSED_COLOR = "#56B4E9"    # closed pores, internal network pores
ENVELOPE_COLOR = "#009E73"  # tablet outline
LINE_COLOR = "#0072B2"      # profiles, pore sizes
THROAT_COLOR = "#CC79A7"    # throat sizes
GREY = "#6B6B6B"

_RC = {
    "font.size": 9, "axes.titlesize": 9, "axes.labelsize": 9, "legend.fontsize": 8,
    "xtick.labelsize": 7, "ytick.labelsize": 7,
    "axes.spines.top": False, "axes.spines.right": False, "axes.linewidth": 0.8,
    "xtick.direction": "out", "ytick.direction": "out",
    "axes.titlelocation": "left", "axes.titleweight": "normal",
    "legend.frameon": False, "lines.linewidth": 1.2,
    "savefig.dpi": 200, "savefig.bbox": "tight", "savefig.pad_inches": 0.04, "pdf.fonttype": 42,
    "image.interpolation": "nearest",
}


@contextmanager
def _style():
    import matplotlib

    with matplotlib.rc_context(_RC):
        yield


def _figure(w, h):
    from matplotlib.figure import Figure

    return Figure(figsize=(w, h), layout="constrained")


def _save(fig, path) -> Path:
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    fig.savefig(path)
    return path


def _plain_log_x(ax) -> None:
    """Log x-axis with plain tick labels (20, 50, 100) instead of 2x10^1."""
    from matplotlib.ticker import FuncFormatter, LogLocator, NullFormatter

    ax.set_xscale("log")
    ax.xaxis.set_major_locator(LogLocator(base=10, subs=(1.0, 2.0, 5.0)))
    ax.xaxis.set_major_formatter(FuncFormatter(lambda v, _: f"{v:g}"))
    ax.xaxis.set_minor_formatter(NullFormatter())


def _grey_value(v: float) -> str:
    return f"{v:.0f}" if abs(v) >= 100 else f"{v:.4g}"


def _nice_length(target: float) -> float:
    """1, 2 or 5 x 10^k closest to (and not above) target."""
    if target <= 0:
        return 1.0
    k = np.floor(np.log10(target))
    for m in (5, 2, 1):
        if m * 10**k <= target:
            return float(m * 10**k)
    return float(10**k)


# ----------------------------------------------------------------------------- histogram

def plot_histogram(thr, sensitivity: list[dict] | None, path) -> Path:
    """Grey-level histogram with the threshold, and porosity versus threshold shift."""
    with _style():
        two = bool(sensitivity)
        fig = _figure(7.2 if two else 3.5, 2.6)
        axs = fig.subplots(1, 2 if two else 1)
        ax = axs[0] if two else axs
        c, h = thr.hist_centers, thr.hist_counts.astype(float)
        frac = h / h.sum()
        pos = frac > 0
        ax.plot(c[pos], frac[pos], drawstyle="steps-mid", color="#4D4D4D", lw=0.8)
        ax.set_yscale("log")
        for t in thr.thresholds:
            if t != thr.value:
                ax.axvline(t, color=GREY, lw=0.8, ls="--")
        ax.axvline(thr.value, color="black", lw=1.1)
        ax.text(thr.value, frac[pos].max() * 2.6, "threshold", ha="center", va="bottom", fontsize=8)
        for name, p in (("air", thr.air_peak), ("solid", thr.solid_peak)):
            if p is not None:
                k = int(np.argmin(np.abs(c - p)))
                ax.text(p, max(frac[k], frac[pos].min()) * 1.6, name, ha="center", va="bottom", fontsize=8,
                        color=GREY)
        ax.set_ylim(frac[pos].min() / 2, frac[pos].max() * 8)
        ax.set_xlabel("Grey value")
        ax.set_ylabel("Fraction of voxels")
        ax.set_title(f"Air/solid threshold {_grey_value(thr.value)} ({thr.method})")
        ax.margins(x=0.02)
        if two:
            ax2 = axs[1]
            s = pd.DataFrame(sensitivity)
            x = 100 * s["step_fraction_of_peak_separation"].to_numpy()
            y = s["porosity_percent"].to_numpy()
            ax2.plot(x, y, color=LINE_COLOR, lw=1.0, zorder=1)
            nominal = np.isclose(x, 0)
            ax2.scatter(x[~nominal], y[~nominal], s=18, facecolor="white", edgecolor=LINE_COLOR, zorder=2)
            ax2.scatter(x[nominal], y[nominal], s=22, color=LINE_COLOR, zorder=3)
            ax2.set_xlabel("Threshold shift towards solid (% of peak gap)")
            ax2.set_ylabel("Porosity (%)")
            ax2.set_title(f"Porosity {y.min():.1f}\u2013{y.max():.1f} % across shifts")
            ax2.margins(0.08)
        return _save(fig, path)


# ----------------------------------------------------------------------------- slices

def _any_along(mask, k: int) -> np.ndarray:
    """Which indices along axis k hold any True voxel (arrays or slab-readable masks)."""
    if isinstance(mask, np.ndarray):
        return mask.any(axis=tuple(j for j in range(3) if j != k))
    out = np.zeros(mask.shape[k], bool)
    for z0 in range(0, mask.shape[0], 32):
        z1 = min(mask.shape[0], z0 + 32)
        m = mask.read(z0, z1)
        if k == 0:
            out[z0:z1] = m.any(axis=(1, 2))
        else:
            out |= m.any(axis=(0, 2) if k == 1 else (0, 1))
    return out


def _crop_box(envelope, margin_frac=0.04):
    idx = [np.flatnonzero(_any_along(envelope, k)) for k in range(3)]
    box = []
    for k, ix in enumerate(idx):
        n = envelope.shape[k]
        if ix.size == 0:
            box.append((0, n))
            continue
        m = int(margin_frac * (ix[-1] - ix[0] + 1)) + 2
        box.append((max(0, ix[0] - m), min(n, ix[-1] + 1 + m)))
    return box


def _overlay(open_s, closed_s):
    rgba = np.zeros(open_s.shape + (4,), float)
    for mask, hexcol in ((open_s, OPEN_COLOR), (closed_s, CLOSED_COLOR)):
        col = [int(hexcol[i:i + 2], 16) / 255 for i in (1, 3, 5)]
        rgba[mask, :3] = col
        rgba[mask, 3] = 0.85
    return rgba


def plot_slices(vol, envelope, pores, open_mask, centroid_vox, voxel_size_um, path) -> Path:
    """Three orthogonal planes through the tablet centre with open/closed pores overlaid."""
    from matplotlib.lines import Line2D
    from matplotlib.patches import Patch
    import matplotlib.patheffects as pe

    (z0, z1), (y0, y1), (x0, x1) = _crop_box(envelope)
    cz = int(np.clip(round(centroid_vox[0]), z0, z1 - 1))
    cy = int(np.clip(round(centroid_vox[1]), y0, y1 - 1))
    cx = int(np.clip(round(centroid_vox[2]), x0, x1 - 1))
    planes = [
        (f"XY plane, z = {cz}", (cz, slice(y0, y1), slice(x0, x1)), "upper"),
        (f"XZ plane, y = {cy}", (slice(z0, z1), cy, slice(x0, x1)), "lower"),
        (f"YZ plane, x = {cx}", (slice(z0, z1), slice(y0, y1), cx), "lower"),
    ]
    grey = np.concatenate([np.asarray(vol[p[1]], np.float32).ravel() for p in planes])
    vmin, vmax = np.percentile(grey[np.isfinite(grey)], [0.5, 99.5])
    nz, ny, nx = z1 - z0, y1 - y0, x1 - x0

    # XY on the left at full height, XZ above YZ on the right at half height each
    k = max(nx, ny) / max(nz, 1)
    H = (7.0 - 0.15) / (nx / ny + k / 2)
    H = float(np.clip(H, 1.5, 4.5))
    with _style():
        fig = _figure(7.2, H + 0.75)
        gs = fig.add_gridspec(2, 2, width_ratios=[nx / ny, k / 2])
        axes = [fig.add_subplot(gs[:, 0]), fig.add_subplot(gs[0, 1]), fig.add_subplot(gs[1, 1])]
        for ax, (title, sl, origin) in zip(axes, planes):
            ax.imshow(np.asarray(vol[sl], np.float32), cmap="gray", vmin=vmin, vmax=vmax, origin=origin)
            open_s = np.asarray(open_mask[sl], bool)
            ax.imshow(_overlay(open_s, np.asarray(pores[sl], bool) & ~open_s), origin=origin)
            ax.contour(envelope[sl].astype(np.float32), levels=[0.5], colors=ENVELOPE_COLOR,
                       linewidths=0.8, origin=origin)
            ax.set_title(title, fontsize=8)
            ax.set_xticks([])
            ax.set_yticks([])
            for s in ax.spines.values():
                s.set_visible(False)
        # scale bar on the XY panel
        bar_um = _nice_length(0.25 * nx * voxel_size_um)
        bar_px = bar_um / voxel_size_um
        xs, ys = 0.05 * nx, 0.94 * ny
        axes[0].plot([xs, xs + bar_px], [ys, ys], color="white", lw=2.5, solid_capstyle="butt",
                     path_effects=[pe.withStroke(linewidth=4, foreground="black")])
        label = f"{bar_um / 1000:g} mm" if bar_um >= 1000 else f"{bar_um:g} µm"
        axes[0].text(xs + bar_px / 2, ys - 0.025 * ny, label, color="white", ha="center", va="bottom",
                     fontsize=8, path_effects=[pe.withStroke(linewidth=2, foreground="black")])
        handles = [Patch(color=OPEN_COLOR, label="Open pores (connected to outside)"),
                   Patch(color=CLOSED_COLOR, label="Closed pores"),
                   Line2D([], [], color=ENVELOPE_COLOR, lw=1.2, label="Tablet envelope")]
        fig.legend(handles=handles, loc="outside lower center", ncol=3, handlelength=1.4)
        return _save(fig, path)


# ----------------------------------------------------------------------------- profiles

_PROFILE_LABELS = {
    "axial": ("Along compression axis", "Position along axis (µm)"),
    "radial": ("Centre to edge", "Distance from central axis (µm)"),
    "depth": ("Surface to core", "Depth below surface (µm)"),
}


def plot_profiles(profiles: pd.DataFrame, total_percent: float, path) -> Path:
    names = [n for n in ("axial", "radial", "depth") if n in set(profiles["profile"])]
    with _style():
        fig = _figure(7.2, 2.5)
        axs = np.atleast_1d(fig.subplots(1, len(names), sharey=True))
        for i, (ax, name) in enumerate(zip(axs, names)):
            d = profiles[profiles["profile"] == name]
            n = d["envelope_voxels"].to_numpy()
            keep = n >= max(50, 0.02 * np.median(n[n > 0])) if (n > 0).any() else n > 0
            x, y = d["position_um"].to_numpy()[keep], d["porosity_percent"].to_numpy()[keep]
            ax.axhline(total_percent, color=GREY, lw=0.8, ls="--", zorder=1)
            ax.plot(x, y, color=LINE_COLOR, marker="o", ms=2.5, lw=1.0, zorder=2)
            title, xlabel = _PROFILE_LABELS[name]
            ax.set_title(title)
            ax.set_xlabel(xlabel)
            ax.margins(x=0.03, y=0.12)
            if i == 0:
                ax.set_ylabel("Porosity (%)")
        from matplotlib.lines import Line2D

        fig.legend(handles=[Line2D([], [], color=LINE_COLOR, marker="o", ms=2.5, lw=1.0, label="porosity in bin"),
                            Line2D([], [], color=GREY, lw=0.8, ls="--",
                                   label=f"whole tablet ({total_percent:.1f} %)")],
                   loc="outside lower center", ncol=2)
        return _save(fig, path)


# ----------------------------------------------------------------------------- pore size

def plot_psd(psd: pd.DataFrame, summary: dict, path) -> Path:
    with _style():
        fig = _figure(3.5, 2.6)
        ax = fig.subplots()
        d, f = psd["diameter_um"].to_numpy(), 100 * psd["volume_fraction"].to_numpy()
        ax.vlines(d, 0, f, color=LINE_COLOR, lw=1.4)
        ax.plot(d, f, "o", color=LINE_COLOR, ms=3)
        _plain_log_x(ax)
        d50 = summary.get("d50_um")
        if d50:
            ax.axvline(d50, color=GREY, ls="--", lw=0.8)
            ax.text(d50, f.max() * 1.05, f" D50 {d50:.3g} µm", fontsize=8, color=GREY, va="bottom")
        ax.set_ylim(0, f.max() * 1.25)
        ax.set_xlabel("Local pore diameter (µm)")
        ax.set_ylabel("Share of pore volume (%)")
        ax.set_title(f"Mean pore thickness {summary.get('mean_thickness_um', float('nan')):.3g} µm")
        return _save(fig, path)


# ----------------------------------------------------------------------------- network

def plot_network(network, path, max_pores: int = 4000, seed: int = 0) -> Path:
    """Coordination numbers, pore/throat sizes and a 3D view of the network."""
    from mpl_toolkits.mplot3d.art3d import Line3DCollection

    P, T, st = network.pores, network.throats, network.stats
    with _style():
        fig = _figure(7.2, 2.7)
        gs = fig.add_gridspec(1, 3, width_ratios=[1, 1, 1.15])
        ax1, ax2 = fig.add_subplot(gs[0]), fig.add_subplot(gs[1])
        ax3 = fig.add_subplot(gs[2], projection="3d")

        cn = P["coordination"].to_numpy()
        cap = 15
        counts = np.bincount(np.minimum(cn, cap), minlength=cap + 1)
        ax1.bar(np.arange(cap + 1), counts, color=LINE_COLOR, width=0.8)
        ax1.set_xticks([0, 5, 10, 15], ["0", "5", "10", "\u226515"])
        ax1.set_xlabel("Coordination number")
        ax1.set_ylabel("Pores")
        ax1.set_title(f"Mean coordination {st['mean_coordination']:.2f}", fontsize=8)

        dp = P["inscribed_diameter_um"].to_numpy()
        dt = T["inscribed_diameter_um"].to_numpy() if len(T) else np.array([])
        for vals, col, ls, lab in ((dp, LINE_COLOR, "-", "pores"), (dt, THROAT_COLOR, "--", "throats")):
            vals = np.sort(vals[np.isfinite(vals) & (vals > 0)])
            if len(vals):
                cum = np.arange(1, len(vals) + 1) / len(vals)
                ax2.step(vals, cum, where="post", color=col, ls=ls, lw=1.2, label=f"{lab} ({len(vals)})")
        ax2.legend(loc="best", handlelength=1.8)
        _plain_log_x(ax2)
        ax2.set_ylim(0, 1.04)
        ax2.set_xlabel("Inscribed diameter (µm)")
        ax2.set_ylabel("Cumulative fraction")
        med_t = np.nanmedian(dt) if len(dt) else float("nan")
        ax2.set_title(f"Median: pore {np.median(dp):.3g}, throat {med_t:.3g} µm", fontsize=8)

        rng = np.random.default_rng(seed)
        show = np.arange(len(P)) if len(P) <= max_pores else np.sort(rng.choice(len(P), max_pores, replace=False))
        keep = np.zeros(len(P), bool)
        keep[show] = True
        xyz = P[["x_um", "y_um", "z_um"]].to_numpy()
        if len(T):
            c = T[["pore1", "pore2"]].to_numpy()
            c = c[keep[c[:, 0]] & keep[c[:, 1]]]
            segs = np.stack([xyz[c[:, 0]], xyz[c[:, 1]]], axis=1)
            ax3.add_collection3d(Line3DCollection(segs, colors="#9E9E9E", linewidths=0.3, alpha=0.6))
        surf = P["surface_pore"].to_numpy()
        size = 2 + 18 * (dp / dp.max()) ** 1.5 if dp.max() > 0 else 4
        for m, col, lab in ((keep & ~surf, CLOSED_COLOR, "internal"), (keep & surf, OPEN_COLOR, "at surface")):
            ax3.scatter(*xyz[m].T, s=np.broadcast_to(size, len(P))[m], color=col, depthshade=False,
                        edgecolors="none", label=lab)
        ax3.set_box_aspect(np.ptp(xyz, axis=0) + 1e-9)
        for axis in (ax3.xaxis, ax3.yaxis, ax3.zaxis):
            axis.set_ticklabels([])
            axis.pane.set_visible(False)
        ax3.set_xlabel("x", labelpad=-12)
        ax3.set_ylabel("y", labelpad=-12)
        ax3.set_zlabel("z", labelpad=-12)
        shown = f"{keep.sum()} of {len(P)}" if keep.sum() < len(P) else f"{len(P)}"
        ax3.set_title(f"3D network ({shown} pores)", fontsize=8)
        ax3.legend(loc="upper left", bbox_to_anchor=(0.0, 0.95), markerscale=1.5, handletextpad=0.2)
        return _save(fig, path)


def network_html(network, path, plotlyjs: str = "inline", title: str = "Pore network",
                 max_pores: int = 60000, max_throats: int = 80000, seed: int = 0) -> Path:
    """Interactive 3D view (rotate, zoom, hover) as a self-contained HTML page.

    Marker colour = coordination number, size = inscribed diameter, diamonds =
    pores touching the outside. ``plotlyjs='cdn'`` gives a small file that needs
    internet access to display; 'inline' (default) works offline.
    """
    import plotly.graph_objects as go

    P, T = network.pores, network.throats
    rng = np.random.default_rng(seed)
    idx = np.arange(len(P)) if len(P) <= max_pores else np.sort(rng.choice(len(P), max_pores, replace=False))
    keep = np.zeros(len(P), bool)
    keep[idx] = True
    xyz = P[["x_um", "y_um", "z_um"]].to_numpy()
    traces = []
    if len(T):
        c = T[["pore1", "pore2"]].to_numpy()
        c = c[keep[c[:, 0]] & keep[c[:, 1]]]
        if len(c) > max_throats:
            c = c[rng.choice(len(c), max_throats, replace=False)]
        seg = np.full((len(c) * 3, 3), np.nan)
        seg[0::3], seg[1::3] = xyz[c[:, 0]], xyz[c[:, 1]]
        traces.append(go.Scatter3d(x=seg[:, 0], y=seg[:, 1], z=seg[:, 2], mode="lines",
                                   line=dict(color="rgba(110,110,110,0.45)", width=1.5),
                                   hoverinfo="skip", name=f"throats ({len(c)})"))
    d = P["inscribed_diameter_um"].to_numpy()
    size = 3 + 12 * np.sqrt(d / d.max()) if d.max() > 0 else np.full(len(P), 5.0)
    cn = P["coordination"].to_numpy()
    cmax = max(1, int(np.percentile(cn, 99)))
    surf = P["surface_pore"].to_numpy()
    for m, sym, lab in ((keep & ~surf, "circle", "internal pores"), (keep & surf, "diamond", "surface pores")):
        if not m.any():
            continue
        text = [f"pore {i}<br>diameter {di:.3g} µm<br>volume {v:.3g} µm³<br>coordination {k}"
                for i, di, v, k in zip(P["pore_id"][m], d[m], P["volume_um3"][m], cn[m])]
        traces.append(go.Scatter3d(
            x=xyz[m, 0], y=xyz[m, 1], z=xyz[m, 2], mode="markers", name=f"{lab} ({m.sum()})",
            text=text, hoverinfo="text",
            marker=dict(size=size[m], color=cn[m], colorscale="Viridis", cmin=0, cmax=cmax, symbol=sym,
                        opacity=0.9, line=dict(width=0),
                        colorbar=dict(title="Coordination", x=1.0) if sym == "circle" or not (keep & ~surf).any() else None,
                        showscale=sym == "circle" or not (keep & ~surf).any())))
    fig = go.Figure(traces)
    sub = "" if keep.all() else f" (showing {keep.sum()} of {len(P)} pores)"
    fig.update_layout(
        title=f"{title}{sub}", template="plotly_white", legend=dict(x=0, y=1),
        scene=dict(aspectmode="data", xaxis_title="x (µm)", yaxis_title="y (µm)", zaxis_title="z (µm)"),
        margin=dict(l=0, r=0, t=40, b=0))
    path = Path(path)
    fig.write_html(path, include_plotlyjs=True if plotlyjs == "inline" else "cdn", full_html=True)
    return path


# ----------------------------------------------------------------------------- channel network

def _subsample_channels(net, max_points: int, seed: int = 0):
    """Indices of channels to draw, largest volume first, with at most ~max_points path points."""
    ch = net.channels
    lens = np.diff(net.path_ptr)
    if lens.sum() <= max_points:
        return np.arange(len(ch))
    order = np.argsort(-ch["volume_um3"].to_numpy(), kind="stable")
    keep = order[np.cumsum(lens[order]) <= max_points]
    return np.sort(keep)


def plot_streams(net, path, max_points: int = 300_000) -> Path:
    """Channel widths, liquid uptake over time and a 3D view of the channel network."""
    from mpl_toolkits.mplot3d.art3d import Line3DCollection

    ch, st = net.channels, net.stats
    with _style():
        fig = _figure(7.2, 2.7)
        gs = fig.add_gridspec(1, 3, width_ratios=[1, 1, 1.15])
        ax1, ax2 = fig.add_subplot(gs[0]), fig.add_subplot(gs[1])
        ax3 = fig.add_subplot(gs[2], projection="3d")

        L = ch["length_um"].to_numpy()
        for m, col, lab in ((ch["open"].to_numpy(), OPEN_COLOR, "open"), (~ch["open"].to_numpy(), CLOSED_COLOR, "closed")):
            d = 2 * ch.loc[m, "r_mean_um"].to_numpy()
            w = L[m]
            ok = np.isfinite(d) & (d > 0) & (w > 0)
            if ok.sum():
                o = np.argsort(d[ok])
                ax1.step(d[ok][o], np.cumsum(w[ok][o]) / w[ok].sum(), where="post", color=col, lw=1.2,
                         label=f"{lab} ({w[ok].sum() / 1000:.0f} mm)")
        _plain_log_x(ax1)
        ax1.set_ylim(0, 1.04)
        ax1.set_xlabel("Channel width (µm)")
        ax1.set_ylabel("Share of channel length")
        ax1.legend(loc="lower right")
        ax1.set_title("Width along the channels", fontsize=8)

        up = net.uptake
        if up is not None and len(up):
            t, f = up["time_s"].to_numpy(), up["wetted_fraction"].to_numpy()
            ax2.plot(t, f, color=LINE_COLOR, lw=1.4)
            ax2.set_xscale("log")
            ax2.set_ylim(0, 1.04)
            ax2.set_xlabel("Model time (s), resolved pores only")
            ax2.set_ylabel("Open pore volume reached")
            ing = st.get("ingress", {})
            ax2.set_title(f"Illustrative water model: half after {ing.get('t50_s', float('nan')):.2g} s", fontsize=8)
        else:
            ax2.text(0.5, 0.5, "no ingress estimate", ha="center", va="center", transform=ax2.transAxes)
            ax2.set_axis_off()

        keep = _subsample_channels(net, max_points)
        ptr = net.path_ptr
        xyz = net.path_zyx[:, ::-1].astype(float) * net.voxel_size_um
        op = ch["open"].to_numpy()
        for flag, col, lw in ((False, CLOSED_COLOR, 0.5), (True, OPEN_COLOR, 0.6)):
            segs = [xyz[ptr[k]:ptr[k + 1]] for k in keep if op[k] == flag and ptr[k + 1] - ptr[k] > 1]
            if segs:
                ax3.add_collection3d(Line3DCollection(segs, colors=col, linewidths=lw, alpha=0.8))
        lo, hi = xyz.min(axis=0), xyz.max(axis=0)
        ax3.set_xlim(lo[0], hi[0]); ax3.set_ylim(lo[1], hi[1]); ax3.set_zlim(lo[2], hi[2])
        ax3.set_box_aspect(hi - lo + 1e-9)
        for axis in (ax3.xaxis, ax3.yaxis, ax3.zaxis):
            axis.set_ticklabels([])
            axis.pane.set_visible(False)
        shown = f"{len(keep)} of {len(ch)}" if len(keep) < len(ch) else f"{len(ch)}"
        ax3.set_title(f"Channels ({shown}); orange open, blue closed", fontsize=8)
        return _save(fig, path)


def streams_html(net, path, plotlyjs: str = "inline", title: str = "Pore channel network",
                 max_points: int = 400_000) -> Path:
    """Interactive 3D view of the channels (rotate, zoom, hover): line width by channel width,
    orange = open (connected to the outside), blue = closed."""
    import plotly.graph_objects as go

    ch = net.channels
    keep = _subsample_channels(net, max_points)
    ptr = net.path_ptr
    xyz = net.path_zyx[:, ::-1].astype(float) * net.voxel_size_um
    d = 2 * ch["r_mean_um"].to_numpy()
    edges = np.quantile(d[keep], [0.5, 0.8, 0.95]) if len(keep) else np.array([1.0, 2.0, 3.0])
    traces = []
    for flag, col, name in ((True, OPEN_COLOR, "open"), (False, CLOSED_COLOR, "closed")):
        for b in range(4):
            lo = -np.inf if b == 0 else edges[b - 1]
            hi = np.inf if b == 3 else edges[b]
            sel = [k for k in keep if ch["open"].iat[k] == flag and lo <= d[k] < hi]
            if not sel:
                continue
            parts = []
            for k in sel:
                parts.append(xyz[ptr[k]:ptr[k + 1]])
                parts.append(np.full((1, 3), np.nan))
            seg = np.concatenate(parts)
            label = f"{name}, width {'< ' + format(hi, '.0f') if b == 0 else ('≥ ' + format(lo, '.0f') if b == 3 else format(lo, '.0f') + '–' + format(hi, '.0f'))} µm"
            traces.append(go.Scatter3d(x=seg[:, 0], y=seg[:, 1], z=seg[:, 2], mode="lines", name=label,
                                       line=dict(color=col, width=1.5 + 2.2 * b), hoverinfo="name"))
    fig = go.Figure(traces)
    sub = "" if len(keep) == len(ch) else f" (largest {len(keep)} of {len(ch)} channels)"
    fig.update_layout(title=f"{title}{sub}", template="plotly_white", legend=dict(x=0, y=1),
                      scene=dict(aspectmode="data", xaxis_title="x (µm)", yaxis_title="y (µm)",
                                 zaxis_title="z (µm)"), margin=dict(l=0, r=0, t=40, b=0))
    path = Path(path)
    fig.write_html(path, include_plotlyjs=True if plotlyjs == "inline" else "cdn", full_html=True)
    return path
