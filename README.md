# tabpore

**Porosity and 3D pore channel networks of pharmaceutical tablets from X-ray micro-CT.**

`tabpore` takes a reconstructed micro-CT scan of a tablet (a folder of slices or a volume file), finds the tablet and the pores inside it, and reports:

1. **Porosity (%)**: total, core, open and closed porosity, how much it depends on the threshold, porosity profiles through the tablet, pore-size distribution and whether pores percolate from one face to the other.
2. **A 3D pore network for water ingress**: the pores as channels along their centrelines, like streams joining into rivers, each with its path, length, width and tortuosity, split into open (reached from the surface) and closed. A simple capillary (Lucas–Washburn) model on the network illustrates how water would reach each channel and how much pore volume each channel would supply, under stated assumptions: it runs on the resolved, rigid pores only and is not a prediction of wetting or disintegration ([what it leaves out](#the-water-model-is-an-illustration-not-a-prediction)). Open it in ParaView or a browser, or load it into OpenPNM.

Whole tablets run at full resolution in **low-memory mode**, which processes the scan in slabs: the results are identical to the in-memory pipeline, and a 0.9-billion-voxel tablet runs in under 5 GB of memory instead of about 30.

Every run writes QC figures so that you can check the segmentation by eye, a `summary.json` with every number and the settings that produced it, and a short `report.md`.

**The app.** `tabpore app` opens tabpore in your web browser: drop a scan, check the settings, run it and explore the results in 2D and 3D, then download every output file. It runs on your computer only; your scans stay there.

![The results page of the app for a laser-sintered tablet](docs/images/app_results.png)

---

## Quick Installation Guide (No Coding Required)

> **Never coded before? You're in the right place.**
> You do **not** need Git, a code editor, or any programming experience. `tabpore` runs as a regular point-and-click app in your web browser, and your scans never leave your computer.

### Step 1 — Install Python (one time only)

`tabpore` runs on Python (version 3.10 or newer). If you aren't sure whether you have it, just install the latest version:

1. Go to **[python.org/downloads](https://www.python.org/downloads/)** and click the yellow **Download Python** button.
2. Open the file you just downloaded:
   - **On Windows:** **Check the box "Add python.exe to PATH"** at the bottom of the installer window, then click **Install Now**.
   - **On Mac:** Open the `.pkg` file and click **Continue** through the steps until it finishes.

### Step 2 — Install & open `tabpore`

#### On Windows
1. Press the **Windows key** on your keyboard, type `cmd`, and press **Enter** (a black window called *Command Prompt* will open).
2. Copy the two lines below, right-click inside the black window to paste them, and press **Enter**:
   ```powershell
   py -m pip install "https://github.com/Drug-Product-Tools/Tablet_uCT_scan/archive/refs/heads/main.zip"
   py -m tabpore app
   ```

#### On Mac
1. Press **`⌘ Command + Space`**, type `Terminal`, and press **Enter** (a small text window will open).
2. Copy the three lines below, press **`⌘ Command + V`** inside the Terminal window to paste them, and press **Enter**:
   ```bash
   python3 -m venv ~/tabpore-env
   ~/tabpore-env/bin/pip install "https://github.com/Drug-Product-Tools/Tablet_uCT_scan/archive/refs/heads/main.zip"
   ~/tabpore-env/bin/tabpore app
   ```

> **What to expect the first time:** A lot of text will scroll by for 1–2 minutes while `tabpore` downloads its scientific tools—this is completely normal. When it finishes, your web browser will automatically open the `tabpore` app!

### Step 3 — Opening `tabpore` next time (1 line)

Once installed, you never need to repeat Steps 1–2. Whenever you want to launch `tabpore`, just open Command Prompt (Windows) or Terminal (Mac) and run one line:

- **Windows:** `py -m tabpore app`
- **Mac:** `~/tabpore-env/bin/tabpore app`

**Important:** Keep that Command Prompt / Terminal window open while you use `tabpore` in your browser (it is the engine running the app on your computer). When you are finished, simply close the browser tab and close that window.

<details>
<summary><strong>Updating later &amp; common troubleshooting</strong></summary>

- **Update `tabpore` to the newest version:**
  - **Windows:** `py -m pip install --upgrade --force-reinstall --no-deps "https://github.com/Drug-Product-Tools/Tablet_uCT_scan/archive/refs/heads/main.zip"`
  - **Mac:** `~/tabpore-env/bin/pip install --upgrade --force-reinstall --no-deps "https://github.com/Drug-Product-Tools/Tablet_uCT_scan/archive/refs/heads/main.zip"`
- **Windows says `'py' is not recognized`:** Try replacing `py` with `python` in the commands above. If that still says not recognized, re-run the installer from [python.org/downloads](https://www.python.org/downloads/), choose **Modify**, and make sure **"Add Python to environment variables"** (or **"Add python.exe to PATH"**) is checked.
- **Mac asks to install "Command Line Developer Tools":** Click **Install**, wait a couple of minutes for it to finish, then paste the Step 2 commands again.
- **My web browser didn't open automatically:** Look at the last lines printed in Command Prompt / Terminal for a web address starting with `http://127.0.0.1:8765/?key=...`, copy that entire address, and paste it into Chrome, Edge, Safari, or Firefox.
- **Want to test `tabpore` without your own micro-CT scan?** Run `py -m tabpore demo` (Windows) or `~/tabpore-env/bin/tabpore demo` (Mac) to analyse a built-in synthetic tablet in under a minute.

</details>

---

**For command-line / Python users:**
```bash
pip install -e ".[viz]"
tabpore app                                    # the app, in your browser
tabpore demo                                   # synthetic tablet with known porosity (under a minute)
tabpore run path/to/reconstruction -o results/tablet01 --voxel-size 5
tabpore run big_scan.tif -o results/big --voxel-size 10 --low-memory on   # whole tablet, full resolution
```

---

## Contents

- [Quick Installation Guide (No Coding Required)](#quick-installation-guide-no-coding-required)
- [What it measures](#what-it-measures)
- [Install (Developers & Command Line)](#install-developers--command-line)
- [The app](#the-app)
- [Usage](#usage)
- [Inputs](#inputs)
- [Outputs](#outputs)
- [How it works](#how-it-works)
- [Validation](#validation)
- [Good practice and limitations](#good-practice-and-limitations)
- [The water model is an illustration, not a prediction](#the-water-model-is-an-illustration-not-a-prediction)
- [Permeability with OpenPNM](#permeability-with-openpnm)
- [Viewing results](#viewing-results)
- [Development](#development)
- [References](#references)

## What it measures

| Output | Definition |
|---|---|
| Total porosity | pore voxels / tablet envelope voxels. The *envelope* is the tablet's bulk volume: solid plus all pores inside it. |
| Core porosity | the same, leaving out an outer shell (default 100 µm). Insensitive to surface roughness and to how the outline is fitted. |
| Open / closed porosity | open pores connect through pore space (face-connected voxels by default) to the air around the tablet; closed pores are enclosed. Also: number and size of closed pores. |
| Threshold sensitivity | porosity with the grey-level threshold shifted by ±5 % and ±10 % of the gap between the air and solid peaks. CT porosity depends on the threshold; report this range. |
| Porosity profiles | along the compression axis, from the central axis to the edge, and with depth below the surface (density distribution in the compact). |
| Pore size | local thickness (Hildebrand & Rüegsegger): volume-weighted mean pore thickness and D10/D50/D90. |
| Through-thickness percolation | whether a connected pore path joins the top and bottom faces, and the share of pore volume in such paths. |
| Tablet size | CT envelope volume (mm³), thickness and diameter: a check against calipers. |
| Total porosity from density *(optional)* | 1 − mass / (true density × envelope volume). The difference to the CT porosity is porosity below the CT resolution. |
| Image quality | contrast-to-noise ratio (CNR) between air and solid. |
| Channel network | the pores as channels along their centrelines: each channel's path, length, straight-line length and tortuosity, inscribed radius along it (narrowest, mean, widest), pore volume, open or closed, and whether it opens to the surface; junctions with their degree. Summary: channel length per tablet volume, width distribution, number of separate open and closed channel systems. |
| Water ingress *(illustrative model)* | when water would reach each channel by capillary flow from the surface through the resolved pores, the uptake curve (share of resolved open pore volume reached against model time) and the pore volume each channel supplies. An illustration under stated assumptions, not a wetting or disintegration time: see [The water model is an illustration, not a prediction](#the-water-model-is-an-illustration-not-a-prediction). |
| Pore-body network *(optional)* | `--network-method snow`: PoreSpy's SNOW pore bodies and throats, for ball-and-stick flow models. |

The compression axis is found from the tablet's shape (axis of smallest extent for a disc, of largest extent for a rod), whatever the tablet's orientation in the scanner; set it explicitly if needed.

## Install (Developers & Command Line)

Python 3.10 or later.

```bash
git clone https://github.com/Drug-Product-Tools/Tablet_uCT_scan.git tabpore
cd tabpore
pip install -e ".[viz]"        # viz adds plotly for the interactive 3D network view
pip install -e ".[dev]"        # + pytest and OpenPNM, to run the tests and examples
```

Dependencies: numpy, scipy, scikit-image, tifffile, Pillow, pandas, matplotlib, PyYAML, numba (compiled kernels), [PoreSpy](https://porespy.org) and edt (fast distance transforms). Tested with Python 3.13, numpy 2.5, scipy 1.18, scikit-image 0.26, numba 0.68, PoreSpy 3.3.1 and OpenPNM 3.6.6.

Without cloning, from GitHub: `pip install "tabpore[viz] @ git+https://github.com/Drug-Product-Tools/Tablet_uCT_scan.git"`; from a downloaded copy: `pip install "./tabpore[viz]"`. Once the package is on PyPI, `pip install "tabpore[viz]"` is enough. A wheel built with `python -m build` holds everything the app needs, the 3D library and fonts included.

## The app

```bash
tabpore app            # or tabpore-app, or python -m tabpore app
```

This starts tabpore on your computer and opens it in your default browser at `http://127.0.0.1:8765`. Keep the terminal window open while you use it; Ctrl+C there stops it.

![Choosing a scan and checking the settings](docs/images/app_setup.png)

1. **Choose a scan.** Drop a folder of slices or a volume file on the page, or choose them. *Analyse it where it is* picks a file or folder on this computer and reads it in place instead of copying it, which is quicker for large scans. The formats are those of the command line ([Inputs](#inputs)); a `.raw` volume asks for its size and data type.
2. **Check the settings.** The page shows the scan's size, the voxel size found in its metadata, a side view and the middle slice. Drag the pink lines on the side view to leave out a sample holder or empty slices. *More settings* holds every other choice (noise filter, threshold, tablet outline, water model, memory, extra outputs) with the command line's defaults, and the page estimates the run time and whether the scan will be worked through in slabs.
3. **Run it.** The progress page ticks off the steps. Analyses run one at a time in a separate process and queue behind each other; you can stop one, or close the page and come back later.
4. **Explore the results.** The headline numbers; three orthogonal slices with the open and closed pores coloured and the porosity of every slice; the water channels in 3D, coloured by open or closed, water arrival (with a play button), water carried or width, and the pore space and the cut-open tablet as volume renderings; what the water model assumes and leaves out, from the literature; the porosity profiles, pore sizes and the model's uptake curve; how the pores were found (threshold, its sensitivity, QC figures); every output file to download, singly or as one .zip; and the settings and methods. *Run again* reopens the scan with the same settings to change.

![The water channels in 3D, coloured by when water reaches them in the illustrative water model, under the box that says what the model leaves out](docs/images/app_channels.png)

**Where results go.** Each analysis is a folder in `~/tabpore-app/runs/`, named by date and sample, with the same files as `tabpore run` plus `job.json` (the scan and settings), `log.txt` and `viewer/` (the viewer's data). Chosen or dropped scans are copied to `~/tabpore-app/uploads/`, and deleting an analysis in the app deletes its copy; a scan analysed where it is is never changed. Use another folder with `--workspace` or the `TABPORE_WORKSPACE` environment variable.

**Results from the command line** open in the app too: `tabpore run scan.tif -o results/t1 --voxel-size 10 --viewer-data`, then `tabpore app --open results/t1` adds that folder to the app without copying it.

**Privacy.** The app answers only on 127.0.0.1, so other computers cannot reach it, and it sends nothing anywhere: the fonts and the 3D library are part of the package. The address it opens carries a random key, kept in the workspace, that sets a session cookie; other web pages, and other users of the computer, cannot use the app without it.

| `tabpore app` option | |
|---|---|
| `--port 8765` | first port to try on 127.0.0.1; the next free one is used |
| `--workspace DIR` | folder for uploads and results (default `~/tabpore-app`) |
| `--no-browser` | do not open a browser window; open the printed address yourself |
| `--open RESULTS` | add a results folder made with `--viewer-data` |

The 3D views need a browser with WebGL, and *Pore space* and *Cut tablet* need WebGL 2: any current Chrome, Edge, Firefox or Safari. The stand-alone network page (`network_3d.html`) needs plotly (`pip install plotly`); the app's own viewer does not.

## Usage

### Command line

```bash
# one scan
tabpore run scans/tablet01/ -o results/tablet01 --voxel-size 5

# several scans into one table; optional masses and true densities for total porosity
tabpore batch scans/*/ -o results/ --samples samples.csv

# settings file: write the defaults, edit, use
tabpore config -o my_settings.yaml
tabpore run scans/tablet01/ -o results/tablet01 -c my_settings.yaml
```

`samples.csv` for density-based porosity has the columns `sample,tablet_mass_mg,true_density_g_cm3`, where `sample` is the folder name or file stem. For a single scan use `--mass-mg 251.3 --true-density 1.52`.

Useful options (all are also settings in the YAML file):

| Option | Use |
|---|---|
| `--voxel-size UM` | voxel size in µm (required unless found in metadata) |
| `--crop Z0 Z1 Y0 Y1 X0 X1` | analyse part of the volume, e.g. to leave out a sample holder |
| `--bin 2` | average 2×2×2 voxels while loading: 8× less memory, 2× larger voxels |
| `--threshold {otsu,multiotsu,iso50,manual}` | threshold method (see below); `--threshold-value` for manual |
| `--envelope full` | the whole volume is sample, e.g. a region of interest cut from inside a tablet |
| `--denoise {auto,none,gaussian,median}` | noise filter; `auto` chooses from the measured CNR |
| `--ignore-value 0` | grey value to ignore, e.g. written outside the reconstruction circle (normally detected automatically) |
| `--low-memory {auto,on,off}` | process the scan in slabs: identical results, a few GB of memory. `auto` (default) switches it on when the scan would need more than 70 % of the installed memory |
| `--memory-limit GB` | working memory for the slabs in low-memory mode (default 2) |
| `--workdir DIR`, `--keep-work` | where low-memory mode keeps its intermediate volumes (default `<out>/_work`), and keep them, e.g. the label volume `labels.npy` |
| `--closing-radius-um 100` | radius of the ball that closes the tablet outline, in µm (`--closing-radius` in voxels) |
| `--network-method {streams,snow}` | channels along the pore centrelines (default) or PoreSpy's pore bodies and throats |
| `--contact-angle DEG` | contact angle of the liquid for the ingress times (default 0, perfect wetting) |
| `--no-network`, `--no-psd` | skip the slower steps |
| `--export-masks` | write envelope, pore and open-pore masks as calibrated TIFF stacks |
| `--viewer-data` | also write `viewer/`, so that `tabpore app --open OUT` shows the results |

`tabpore run` prints a summary like this one (from `tabpore demo --size medium`):

```
  Denoising             : none (auto: contrast-to-noise ratio 12.1)
  Threshold (otsu     ): 21575.8  (contrast-to-noise 12.1)
  Tablet                : 2.26 mm³, thickness 0.860 mm, diameter 2.027 mm
  Porosity, total       : 8.95 %
  Porosity, core        : 9.19 %  (outer 100 µm excluded)
  Open / closed         : 2.41 % / 6.54 %  (728 closed pores)
  Threshold sensitivity : 7.64 - 10.69 %
  Through-thickness     : does not percolate (0 % of core pore volume in spanning clusters)
  Pore thickness        : mean 55.3, D10/D50/D90 34.4/59.1/70.8 µm
  Channel network       : 550 channels, 45.8 mm (37 % open), 93 junctions
  Water model           : half the resolved open pore volume after 5.84e-08 s, 90 % after 4.83e-05 s (illustration, not a wetting time: see report.md)
```

### Python

```python
import tabpore as tp

vol, meta = tp.load_volume("scans/tablet01/", voxel_size_um=5.0)
res = tp.analyze(vol, tp.Config(threshold_method="otsu"), meta=meta)

res.porosity["total_percent"], res.porosity["open_percent"]
res.sensitivity            # porosity at shifted thresholds
res.profiles               # pandas DataFrame
res.network.channels       # one row per channel: path length, width, tortuosity, open, arrival time, ...
res.network.nodes          # junctions, dead ends and openings to the surface
res.network.uptake         # share of the open pore volume reached against time (model)

tp.save_results(res, "results/tablet01", sample="tablet01")

# a whole scan at full resolution, without loading it: slab by slab, a few GB of memory
res = tp.run("scans/big.tif", "results/big", tp.Config(voxel_size_um=10, low_memory=True))
```

See [`examples/quickstart.py`](examples/quickstart.py).

## Inputs

| Input | Notes |
|---|---|
| Folder of 2D slices (TIFF, PNG, BMP, JPEG) | e.g. Bruker SkyScan / NRecon output. Slices are sorted naturally (`rec2` before `rec10`), and previews or thumbnails in the same folder are skipped. `--pattern '*_rec*.bmp'` selects files explicitly. |
| Multi-page TIFF | including ImageJ/Fiji stacks; the voxel size is read from ImageJ metadata |
| MetaImage `.mhd` + `.raw`, or `.mha` | voxel size from `ElementSpacing`: values below 0.5 are read as mm (ITK convention), larger values as µm (Fiji); check the log |
| Raw `.raw` / `.vol` | `--raw-shape Z Y X --raw-dtype uint16` (`--raw-big-endian`, `--raw-header-bytes`) |
| NumPy `.npy` | |

**Voxel size**, in this order: `--voxel-size`, then the SkyScan `.log` (`Pixel Size (um)` of the reconstruction, not the camera pixel), ImageJ TIFF metadata or the MetaImage header. If none is found, `tabpore run` stops and asks for it. Binning multiplies it automatically.

Zeiss `.txm` files are not read directly: export the reconstruction as a TIFF stack first.

## Outputs

```
results/tablet01/
├── summary.json                  every number, the settings, input metadata and package versions
├── report.md                     summary and QC figures in one page
├── profiles.csv                  porosity profiles: axial, radial, depth
├── threshold_sensitivity.csv
├── pore_size_distribution.csv    local-thickness distribution (volume-weighted)
├── figures/
│   ├── qc_histogram.png          grey-level histogram with threshold; porosity vs threshold shift
│   ├── qc_slices.png             three orthogonal planes with open/closed pores and the outline
│   ├── qc_profiles.png
│   ├── qc_psd.png
│   └── network_overview.png      channel widths, water uptake curve, 3D view
├── network/
│   ├── channels.csv              one row per channel (µm, µm³, s; x = column, y = row, z = slice)
│   ├── nodes.csv                 junctions, dead ends, openings to the surface, isolated pockets
│   ├── channel_paths.npz         every channel's voxel path with radius and arrival time along it
│   ├── ingress_uptake.csv        share of the open pore volume reached against time (model)
│   ├── network_summary.json
│   ├── channels.vtk              polylines for ParaView (radius, arrival time, open per point)
│   ├── network_openpnm.npz       nodes as pores, channels as throats, SI units
│   └── network_3d.html           interactive 3D view (open in any browser)
├── masks/                        with --export-masks: envelope.tif, pores.tif, open_pores.tif
└── viewer/                       with --viewer-data (always in the app): data for the app's results page
```

`tabpore batch` writes one such folder per sample plus `batch_summary.csv`, one row per sample.

## How it works

```mermaid
flowchart LR
    A[Load slices<br/>crop / bin] --> B[Denoise<br/>auto from CNR]
    B --> C[Threshold<br/>Otsu on whole field of view]
    C --> D[Tablet envelope<br/>largest solid body, closing, fill]
    D --> E[Pores = envelope − solid<br/>drop specks < 8 voxels]
    E --> F[Porosity, open/closed,<br/>profiles, percolation, PSD]
    E --> G[Centrelines → channels<br/>open / closed, openings]
    G --> I[Capillary ingress<br/>arrival, uptake, supply]
    F --> H[summary.json, CSVs,<br/>QC figures, report]
    I --> H
```

1. **Denoise.** `auto` measures the noise from the outer flank of the air peak and picks a filter from the contrast-to-noise ratio: none if CNR ≥ 8, Gaussian σ = 0.5 voxel if 2–8, 3×3×3 median below 2 (see [Validation](#validation)). In `tabpore batch`, the filter chosen for the first sample is used for all samples, so that samples are processed alike.
2. **Threshold** from a random sample of the whole field of view, so that the air around the tablet gives a clear reference peak. `otsu` (default); `multiotsu` when dense API and light excipient form separate peaks (the lowest threshold separates air from solid); `iso50`, half-way between the air and solid peaks; or `manual`. A constant fill value outside the reconstruction circle is detected and left out.
3. **Envelope.** The largest connected solid body is closed with a ball (default radius 100 µm, done exactly with distance transforms) and internal cavities are filled. The radius is a length, not a number of voxels, so the envelope does not change with the scan resolution. A warning is given if the envelope touches the edge of the volume (tablet cut off, or a holder attached).
4. **Pores** = envelope minus solid; pore clusters under 8 voxels are treated as noise.
5. **Metrics.** Open pores are labelled through pore space to the exterior. Percolation is tested in the core (deeper than the excluded shell, so that roughness at the outline cannot link the faces around the outside) between core-boundary voxels whose outward normal is within 45° of the compression axis. Local thickness: largest inscribed ball at 25 log-spaced radii, computed by painting each maximal ball once (exactly equal to one distance transform per radius, and about 10 times faster).
6. **Channel network.** Open and closed pores are thinned separately to their centrelines (3D medial-axis thinning, Lee et al. 1994), so a channel never joins pore space counted as open to pore space counted as closed. The centrelines are split into channels at junctions and dead ends (the medial-axis network of Lindquist et al. 1996). Each centreline voxel carries the inscribed radius, the distance-map value of the pore space there; on digitised tubes this is 0.2 voxel below the true radius on average (±0.3). Dead-end spurs no longer than the radius of the junction they leave are bumps of the pore wall and are removed, unless they reach the surface. A centreline voxel whose inscribed ball comes within one voxel of the outside is an opening for liquid.
7. **Water ingress (an illustrative model).** Water enters at every opening at time zero. Each step along a centreline is a cylinder of the local radius *r* and length *l*; a front that has come through tubes of hydraulic resistance *R* crosses it in *t* = π*r*³*Rl*/(2γ cos θ) + 2μ*l*²/(γ*r* cos θ), which adds 8μ*l*/(π*r*⁴) to *R*. Along one tube this is exactly the Lucas–Washburn result *x*² = γ*r* cos θ *t*/(2μ). Across the network, each point takes the fastest path (Dijkstra's algorithm), ignoring how flow divides between branches. The pore volume nearest each centreline voxel gives the uptake curve, and summing it down the arrival tree gives the volume each channel supplies (as drainage area does for rivers). Defaults: water at 37 °C (γ = 0.0700 N/m, μ = 0.692 mPa·s), contact angle 0°. Within the model, which channels fill first depends only on the pore geometry and the liquid sets the time scale (times scale with μ/(γ cos θ)). The model is an illustration under these assumptions; [what it leaves out](#the-water-model-is-an-illustration-not-a-prediction) is set out below with the literature.

### Low-memory mode

The in-memory pipeline holds several whole-volume arrays (grey values, label images, distance maps) and peaks at about 25 bytes per voxel: about 22 GB for a 0.9-billion-voxel scan. With `--low-memory on`, each step reads a slab of z-planes plus the margin it needs and writes its result to a `.npy` file in the work folder, so memory is set by the slab size (`--memory-limit`, default 2 GB), not by the scan:

- **Local steps** (filters, the ball closing, the small-cluster filter, local thickness) use a margin wide enough that nothing outside it can change the result inside the slab.
- **Global connectivity** (which solid piece is the tablet, which cavities are enclosed, which pores reach the outside, which clusters percolate) labels each slab and joins labels that touch across slab boundaries (union-find).
- **Depth below the surface** uses an exact separable distance transform (Felzenszwalb & Huttenlocher 2012): in-plane per slice, then along z for blocks of rows.
- **The channel network** thins the whole pore mask at once, which takes about 3 bytes per voxel of the analysed volume, so this step sets the peak (4.0–4.6 GB for the 0.9-billion-voxel scans under [Literature validation](#literature-validation)); the rest of the network step works on the centrelines only.

The tests check every building block and whole analyses against the in-memory pipeline voxel for voxel (labels, porosity, profiles, percolation, threshold sensitivity, pore sizes and network). `auto` (the default) switches the mode on when the in-memory pipeline would need more than 70 % of the installed memory. The log gives each step's run time and peak memory, and `summary.json` keeps them.

## Validation

`tabpore demo` builds a synthetic scan with known ground truth and compares. The tests (`pytest`) check each step against exact geometric cases and SciPy references.

**Synthetic minitablet.** Biconvex, 2.0 mm × 0.86 mm, at 10 µm voxels (128 × 232 × 232). It has 10.0 % porosity as spherical pores of 15–45 µm radius (1.5–4.5 voxels), and dense API particles making up 25 % of the solid. The scan is blurred with a Gaussian point-spread of σ = 0.8 voxel, darkened by 6 % towards the centre (beam-hardening cupping), and given Gaussian noise. Default settings, three seeds per noise level. The true values use the same definitions on the noise-free masks; errors are in percentage points (pp).

| Noise (CNR measured) | Filter chosen | Total porosity | Core | Open | Closed | Tablet volume | Truth within ±10 % threshold range |
|---|---|---|---|---|---|---|---|
| low (13) | none | −1.10 pp (worst −1.15) | −1.02 | +0.28 | −1.37 | −0.2 % | 3 of 3 |
| medium (4.9) | Gaussian 0.5 | −1.30 pp (worst −1.36) | −1.37 | +0.45 | −1.75 | −0.0 % | 3 of 3 |
| high (1.5) | median 3 | −2.43 pp (worst −2.53) | −2.61 | +0.27 | −2.70 | −0.1 % | 3 of 3 |

What the numbers mean:

- **Open porosity and tablet volume are recovered closely.** The porosity deficit is almost all in small closed pores: pores of 1.5–2.5 voxels radius are only partly resolved once blurred. This is the resolution limit of the scan, not something a threshold can fix. Expect real CT porosity to be a lower bound.
- **The ±10 % threshold range contained the true porosity in every run.** Report that range alongside the nominal value.
- **Noise filters trade false pores for pore shrinkage.** The `auto` rule was calibrated on these phantoms (one seed per noise level; core porosity error in pp, and the share of detected core pore voxels that are not pores):

| Measured CNR | No filter | Gaussian σ 0.5 | Gaussian σ 0.8 | Median 3 |
|---|---|---|---|---|
| 18.8 | **−0.97 / 1.9 %** | −1.45 / 1.5 % | −2.55 / 1.7 % | −2.69 / 1.8 % |
| 11.3 | **−0.98 / 3.6 %** | −1.47 / 2.0 % | −2.56 / 1.7 % | −2.70 / 1.9 % |
| 7.2 | −0.84 / 6.3 % | **−1.47 / 2.7 %** | −2.51 / 1.9 % | −2.71 / 2.0 % |
| 5.5 | −0.53 / 11.5 % | **−1.42 / 4.2 %** | −2.51 / 2.0 % | −2.67 / 2.3 % |
| 4.3 | +0.25 / 20.1 % | **−1.28 / 6.3 %** | −2.44 / 2.4 % | −2.65 / 2.7 % |
| 3.8 | +0.57 / 23.1 % | **−1.24 / 6.9 %** | −2.43 / 2.5 % | −2.66 / 2.8 % |
| 3.4 | +1.47 / 30.0 % | **−1.10 / 8.5 %** | −2.40 / 2.8 % | −2.65 / 3.1 % |
| 3.1 | +2.63 / 37.4 % | **−0.97 / 10.0 %** | −2.30 / 3.2 % | −2.61 / 3.5 % |
| 1.7 | +3.25 / 40.8 % | −0.90 / 10.9 % | −2.28 / 3.4 % | **−2.61 / 3.7 %** |
| 1.4 | +8.09 / 59.0 % | +0.07 / 20.6 % | −2.08 / 5.1 % | **−2.53 / 5.4 %** |

Bold: the filter that `auto` picks. (This calibration ran with the envelope closed by a 50 µm ball, before the default became 100 µm; the comparison between filters is not affected.) Without a filter, noise turns into false pores as the CNR falls, and the errors partly cancel. The Gaussian keeps the porosity error smallest down to a measured CNR of about 2, at the cost of false pores reaching about 10 % of the pore volume; below that the median takes over. The Gaussian/median cut-off was first set at 4, where these phantoms had no data; the comparison with published results on real scans ([Literature validation](#literature-validation)) showed the median erasing real pores at a measured CNR of 3.6–3.7, so it moved to 2. These phantoms have white noise; real CT noise is spatially correlated, so the per-voxel CNR understates how clearly pores of a few voxels stand out (binning the real scans 2 × 2 × 2 raised their CNR 2.0-fold, against 2.8-fold for white noise). At very high noise the measured CNR reads low, which errs towards stronger filtering.

**Region of interest.** A 96³ blob structure with 35.0 % porosity at 5 µm voxels, imaged the same way and analysed with `--envelope full`, gave 35.5 %. Its permeability from the SNOW pore-body network (see below) was 1.42 darcy, against 1.31 darcy from the noise-free mask.

Runtime and memory: the 6.9 M-voxel phantom takes about 8 s on 2 cores with all steps, in 0.3 GB. In memory, the pipeline peaks at about 25 bytes per voxel, plus about 8 for the channel network (80 for the SNOW network): roughly 30 GB for a 0.9-billion-voxel scan. In low-memory mode the real scans below (0.9 billion voxels each) ran end to end in 15–16 minutes on 2 cores, with a peak of 4.0–4.6 GB in the channel-network step and at most 3.3 GB in the others.

**Channel network and ingress model.** The tests build shapes with known answers:

- A straight tube of radius 4 voxels gives one channel, with a mean radius within half a voxel of 4 and a tortuosity of 1.00. Open at both ends, the two water fronts meet in the middle.
- A Y gives three channels meeting at one junction of degree 3. A ring gives a loop, and a closed ball gives an isolated pocket that water never reaches.
- A closed pore that touches an open channel only along an edge stays a separate system.
- A one-voxel bump on a channel wall is pruned. A short side pocket that reaches the tablet surface is kept as an opening.
- With a single opening, the channel at the opening supplies all the open pore volume except what sits at the opening itself.
- The arrival-time kernel reproduces the Lucas–Washburn law *x*² = γ*r* cos θ *t*/(2μ) along a uniform tube to 12 digits, and scales with 1/cos θ.
- Along a narrow tube followed by a wide one, it matches direct integration of the meniscus motion to within 1 %.

### Literature validation

tabpore was checked against the published analysis of the scans it was tried on: selective-laser-sintered carvedilol
tablets in Kollidon VA64, scanned at 10 µm on a Nikon XTH225ST-based system at the University of Southampton's μ-VIS
centre (Ghanizadeh Tabriz et al., *Pharmaceutics* 15, 2230 (2023), [doi:10.3390/pharmaceutics15092230](https://doi.org/10.3390/pharmaceutics15092230);
data [doi:10.5281/zenodo.8284414](https://doi.org/10.5281/zenodo.8284414), CC BY 4.0). The authors segmented in
Dragonfly by thresholding with manual refinement and define porosity as tabpore does: pore volume over the volume of
the object mask after morphological closing and hole filling. Their spreadsheet in the record gives exact values,
including every isolated ("micro") pore; "macro" porosity is the interconnected pore space. These map onto tabpore's
closed and open porosity.

The record holds two distinct scans. Its 40 % and 55 % laser files contain identical voxel data (all 1.07 × 10⁹
voxels; only the file name in the header differs), so scan B below is compared with both of the authors' rows,
which differ from each other by 0.1 points, about the reproducibility of a hand-refined analysis.

tabpore ran with default settings at the scans' native 10 µm, end to end in low-memory mode, after cropping the
sample holder below each tablet (7 slices above the holder gap). Script: `examples/validate_literature.py`.

| | Scan A, 25 % laser | | Scan B, 40 % and 55 % files | |
|---|---|---|---|---|
| | authors | tabpore 10 µm | authors (40 % / 55 %) | tabpore 10 µm |
| Filled tablet volume, mm³ | 466.05 | 468.92 (+0.6 %) | 449.76 / 449.25 | 452.60 (+0.6 / +0.7 %) |
| Total porosity | 28.37 % | 28.05 % | 21.98 / 22.08 % | 22.22 % |
| Open ↔ macro porosity | 21.82 % | 21.95 % | 15.07 / 15.11 % | 15.79 % |
| Closed ↔ micro porosity | 6.56 % | 6.10 % | 6.91 / 6.97 % | 6.44 % |
| Isolated pores ≥ 9 voxels | 594,035 | 493,016 | 537,212 / 544,661 | 464,444 |
| Run time and peak memory (2 cores) | | 15 min, 4.6 GB | | 16 min, 4.0 GB |

What it shows:

- **Total, open and closed porosity agree within 0.75 points on both scans**, total porosity within 0.32 and the
  tablet volume within 0.7 %; the 6.3-point difference between the scans (authors) comes out as 5.8 points.
  tabpore finds 13–17 % fewer isolated pores of 9 voxels or more, with a similar median size (22–23 voxels
  against the authors' 20): the Gaussian filter merges or erases the smallest ones, so pore counts are less robust
  than volume fractions.
- **The closing radius has to be a length.** With the earlier default of 5 voxels, the native 10 µm run closed the
  outline with a 50 µm ball: scan A's envelope came out at 457.3 mm³, 1.9 % below the authors', and total porosity
  at 26.2 %, because wider surface pits fell outside the tablet. A 100 µm ball, which is what 5 voxels meant at
  20 µm, matches their mask to 0.6 %. The default is now 100 µm at any voxel size (the same 5 voxels at 20 µm).
- **At this noise level the filter moves porosity by up to 4.3 points.** Total porosity at 10 µm, scan A /
  scan B: no filter 28.79 / 23.15 %, Gaussian σ 0.5 (the default) 28.05 / 22.22 %, 3×3×3 median
  24.53 / 19.11 %. The median was the old `auto` choice at these scans' measured CNR (3.6–3.7); it reads
  2.9–3.8 points below the authors' values, which is why the cut-off moved (see the calibration table above).
- **Resolution: binning to 20 µm costs 4.0 and 3.8 points** (24.05 % and 18.39 % total), almost all of it in pores
  of one or two voxels. Bin only when memory forces it (or use low-memory mode), and compare samples only at the
  same voxel size.
- **Connectivity changes the open/closed split.** Counting pores that touch only at an edge or a corner as connected
  (26-connectivity) moved 1.1–2.0 points from closed to open in an earlier check, and matched the authors' split
  less well than tabpore's default face connectivity.
- **The ±10 % threshold range** at 10 µm is 26.1–30.1 % (scan A) and 20.4–24.1 % (scan B).
- **The water channels.** Scan A has 70.9 m of centreline in 1.18 million channels, 151 mm per mm³ of tablet, with
  70 % of the length in open pores. The open channels form 1,441 separate systems, each reaching the surface, and the
  closed ones 422,027. The illustrative water model reaches half of the resolved open pore volume after 1.5 ms
  and 90 % after 41 ms of model time. Those are not wetting or disintegration times: the model has water that
  wets perfectly and flows only through the pores the scan resolves, which stay rigid, with no swelling,
  dissolving or cracking and no inertia, so even the order in which the widest channels fill is not reliable at
  the earliest times (see [the water model's limits](#the-water-model-is-an-illustration-not-a-prediction)).

## Good practice and limitations

- **Resolution.** Pores smaller than about 2–3 voxels are not resolved, and blur shrinks the ones near that size. CT porosity is the *resolved* porosity. Give `--mass-mg` and `--true-density` (helium pycnometry) to get total porosity and the sub-resolution part.
- **Threshold.** Absolute CT porosity depends on the threshold and the filter. For comparisons (compression force, formulation, storage), process all samples with the same settings (`batch` does this) and compare differences. Report the threshold-sensitivity range.
- **Check the QC figures.** `qc_histogram.png` should show the threshold in the valley between the air and solid peaks. `qc_slices.png` should show the outline hugging the tablet, and pores where you can see them in the grey image.
- **Beam hardening and rings** are not corrected. Cupping shows up as a radial trend in `qc_profiles.png`; correct it in the reconstruction (e.g. NRecon's beam-hardening correction), or analyse a region of interest. A global threshold cannot remove it.
- **Multi-phase tablets.** If API and excipient form separate peaks and the default Otsu threshold falls between them (porosity implausibly high, outline wrong), use `--threshold multiotsu` or `iso50`.
- **The tablet outline** is a closing with a ball of `closing_radius_um` (100 µm). Surface-open pores are included only where the ball cannot reach. It sags into a surface pit of radius *a* by about *a*²/2*r*, so the mouth of each open pore counts as outside. Raise the radius for rough surfaces, but keep it below the size of debossing or score lines, which would otherwise be filled. Core porosity is not affected.
- **Holders and cut-off tablets.** The largest solid body is taken as the tablet, so a holder touching it becomes part of it. Crop it away with `--crop`, or analyse a region of interest with `--envelope full`. Tablet volume and density-based porosity need the whole tablet in the field of view.
- **Networks of dense tablets** are mostly isolated pores at CT resolution. The connectivity that controls water uptake is often below the resolution, so judge percolation, ingress and permeability with that in mind. Channel widths at one or two voxels are at the resolution limit, and flow scales with the fourth power of width, so compare networks between samples scanned alike rather than as absolute values.
- **The water model** is an illustration of capillary flow through the resolved, rigid pores, not a prediction of wetting, disintegration or dissolution. It leaves out pores below the scan resolution and the swelling, dissolution, gelling and cracking that depend on the materials; see [the next section](#the-water-model-is-an-illustration-not-a-prediction). Use it to compare tablets scanned and analysed alike and to see which regions fill late. Times scale with μ/(γ cos θ): set `contact_angle_deg` from a measurement on a compact of the formulation, or compare only ratios.

<!-- ingress-notes:start (generated from src/tabpore/ingress_notes.py; the tests check it) -->
## The water model is an illustration, not a prediction

tabpore's water model is a simple illustration of how water would travel through the pores the scan resolves, under the assumptions below. Real tablets also take up water through pores far smaller than micro-CT can see, and they swell, dissolve, gel, crack or break apart as the water arrives, in ways that depend on what they are made of. Use the paths and times to compare tablets scanned and analysed alike, not as wetting, disintegration or dissolution times.

**What it assumes**

- Water reaches every surface opening of the resolved open pores at time zero, as if the tablet were dropped into water.
- It flows only through pores the scan resolves, along their centre lines; each step is a round tube as wide as the largest sphere that fits there.
- The flow is Lucas–Washburn capillary flow ([Washburn 1921](https://doi.org/10.1103/PhysRev.17.273)) of a liquid with fixed surface tension, viscosity and contact angle; the default contact angle of 0° means perfect wetting.
- The pores stay as they were scanned: nothing swells, dissolves, gels, softens or cracks.
- Each point is reached by its fastest single path. Branches do not share flow, the air that water displaces is ignored, and so is the liquid's inertia.

**What the literature says it leaves out**

### Pores the scan cannot see

Micro-CT resolves pores wider than about two to three voxels, so about 20–30 µm at 10 µm voxels and 40–60 µm at 20 µm. Tablets also contain pores far smaller than that, between fine particles and inside particles, and in compacted tablets these can hold most of the pore volume. In MCC and ibuprofen tablets scanned at 5 µm, CT found about half of the porosity calculated from the tablets' size and mass at low compaction stress and about a fifth at 200 MPa, and mercury intrusion put 80–96% of their pore volume in pores smaller than one voxel ([Schomberg et al. 2021](https://doi.org/10.1016/j.ijpx.2021.100090)).

These small pores matter for disintegration. Capillary suction is stronger the narrower the pore, and fine pores carry water into and between particles, to the disintegrants, binders and bonds whose swelling, dissolution or failure breaks a tablet apart ([Ferdoush et al. 2023](https://doi.org/10.1016/j.ijpharm.2023.123565)). Fast-disintegrating tablets depend on water wicking through fine capillary networks formed by superdisintegrants; in model crospovidone tablets these channels were about 2–5 µm wide ([Noji et al. 2026](https://doi.org/10.3390/pharmaceutics18111440)), below the voxel size of laboratory micro-CT. Water uptake measured in MCC tablets fits effective capillary radii of only 5–10 nm ([Markl et al. 2017](https://doi.org/10.1016/j.ijpharm.2017.04.015); [Ferdoush et al. 2023](https://doi.org/10.1016/j.ijpharm.2023.123565)), and Ferdoush and co-workers concluded that the water travelled mainly through pores inside the particles.

The model has none of these pathways. Regions that the resolved channels do not reach, including pores marked closed, may still be wetted through pores the scan cannot see. And the effective radius that sets real uptake can be a thousand or more times smaller than the channels drawn here; since the model's times scale with 1/radius, real uptake can be correspondingly slower.

### Mechanisms that depend on the materials

Water does not meet a fixed pore space. As it enters, the solid responds, and how it responds depends on what the tablet is made of. Disintegration combines capillary uptake, transport of water into and between particles, swelling, relaxation of stresses stored during compaction, softening, and the breaking of bonds between particles ([Ferdoush et al. 2023](https://doi.org/10.1016/j.ijpharm.2023.123565)); for disintegrants, wicking, swelling and strain recovery are the mechanisms usually proposed, and others are still debated ([Waldner et al. 2024](https://doi.org/10.1016/j.heliyon.2024.e26025)). Recent imaging and modelling show how much the balance changes with the materials:

- **Swelling.** MCC and superdisintegrants swell as they take up water and can narrow the pores both behind and ahead of the water front: in simulations of tablets with 8% croscarmellose, pores behind the front shrank by more than 30%, slowing uptake ([Soundaranathan et al. 2023](https://doi.org/10.3390/pharmaceutics15020489)). A Darcy model whose pore radius shrinks as MCC swells fitted measured uptake better than a rigid model ([Markl et al. 2017](https://doi.org/10.1016/j.ijpharm.2017.04.015)).
- **Fracture and fragmentation.** Compacts with 5% croscarmellose broke up within 3 s of meeting water. Dicalcium phosphate compacts stayed rigid; with MCC added they swelled and fractured, and their pore volume peaked about 45 s after contact before falling by a third or more ([Kalugin et al. 2026](https://doi.org/10.1016/j.xphs.2026.104226)). In MCC-based tablets, cracks formed 90–200 s after first contact ([Ferdoush et al. 2023](https://doi.org/10.1016/j.ijpharm.2023.123565)).
- **Dissolution and erosion.** Soluble excipients dissolve as the water arrives. Copovidone (Kollidon VA64) printlets made by selective laser sintering let water wick in and fell apart in one step within 111–199 s, whereas polyvinyl alcohol (Parteck MXP) printlets eroded from the outside in, and the largest was still 42% intact after 45 min in 20 mL of water, which the authors attributed to the polymer saturating the medium ([Funk et al. 2024](https://doi.org/10.1016/j.ijpharm.2024.124299)). Mannitol tablets without a disintegrant eroded as the mannitol dissolved and took 739 s to disintegrate, against about 10 s with crospovidone or sodium starch glycolate ([Noji et al. 2026](https://doi.org/10.3390/pharmaceutics18111440)).
- **Viscosity and gelling.** Dissolved polymer makes the liquid in the pores more viscous, and gel-forming polymers such as HPMC or PEO swell as they hydrate ([Waldner et al. 2024](https://doi.org/10.1016/j.heliyon.2024.e26025)). A viscous medium entered the fine wicking channels of crospovidone tablets and delayed their disintegration, consistent with the channels clogging ([Noji et al. 2026](https://doi.org/10.3390/pharmaceutics18111440)).
- **Wettability.** Hydrophobic lubricants and drugs slow water entry: 1% magnesium stearate impeded penetration more than 0.25% ([Kalugin et al. 2026](https://doi.org/10.1016/j.xphs.2026.104226)). Studies of MCC tablets used a contact angle of 64.3°, not 0° ([Markl et al. 2017](https://doi.org/10.1016/j.ijpharm.2017.04.015); [Ferdoush et al. 2023](https://doi.org/10.1016/j.ijpharm.2023.123565)).

The model includes none of these. It is closest to a rigid, insoluble, well-wetted tablet whose water travels mainly through coarse open pores, and furthest from tablets whose disintegration is driven by swelling, dissolution or gelling, or whose fine pores carry most of the water.

### Simplified flow

- **Fastest path only.** Each point is reached by its own fastest path, and branches never share the flow coming through a common channel, so the times are lower bounds. Dynamic network models instead solve the pressure over the whole network, which shares flow between branches, and also carry water films along pore corners ([Li et al. 2017](https://doi.org/10.1016/j.advwatres.2017.06.017)).
- **No air.** The air that water has to push out is not modelled, so it neither slows the front nor gets trapped.
- **No inertia.** For water, the liquid's inertia rather than its viscosity limits flow for roughly the first ρr²/8μ: about 0.07 ms in a channel 20 µm in radius and 0.3 ms at 40 µm. Over that time the finest pores fill fastest and wider ones lag ([Ridgway & Gane 2002](https://doi.org/10.1016/S0927-7757%2802%2900078-X)), and early uptake into MCC tablets is closer to linear in time than to the square root ([Markl et al. 2017](https://doi.org/10.1016/j.ijpharm.2017.04.015)). Model times in this range, and the order in which the widest channels fill, are not reliable.
- **Fixed liquid.** Surface tension, viscosity and contact angle stay constant, and every time scales with viscosity / (surface tension × cos θ): a contact angle of 64.3° instead of 0° makes every time 2.3 times longer.
- **Round tubes.** Each channel is a round tube as wide as the largest sphere that fits; real pores have irregular cross-sections, and the front is assumed to pass widenings and narrowings smoothly.
- **All surfaces at once.** Water enters at every surface opening at time zero. Experiments often wet one face or apply a single droplet ([Ferdoush et al. 2023](https://doi.org/10.1016/j.ijpharm.2023.123565); [Kalugin et al. 2026](https://doi.org/10.1016/j.xphs.2026.104226)), so compare like with like.

### How to read the results

Use the model to compare tablets scanned and analysed with the same settings, and to see which parts of the resolved open pore space connect to the surface through wide channels and which are reached late or not at all. Do not read its times as wetting, disintegration or dissolution times: they come from the resolved pores alone under the assumptions above, and real uptake can be orders of magnitude slower. To put the times on a real scale, measure the formulation's contact angle and calibrate against a measured uptake curve, for example from terahertz imaging, from weighing the water taken up, or from time-resolved CT ([Markl et al. 2017](https://doi.org/10.1016/j.ijpharm.2017.04.015); [Ferdoush et al. 2023](https://doi.org/10.1016/j.ijpharm.2023.123565)).

### References for this section

- Washburn EW (1921). The dynamics of capillary flow. Physical Review 17, 273–283. [doi:10.1103/PhysRev.17.273](https://doi.org/10.1103/PhysRev.17.273)
- Schomberg AK, Diener A, Wünsch I, Finke JH, Kwade A (2021). The use of X-ray microtomography to investigate the microstructure of pharmaceutical tablets: potentials and comparison to common physical methods. International Journal of Pharmaceutics: X 3, 100090. [doi:10.1016/j.ijpx.2021.100090](https://doi.org/10.1016/j.ijpx.2021.100090)
- Ferdoush S, Kzam SB, Martins PHC, Dewanckele J, Gonzalez M (2023). Fast time-resolved micro-CT imaging of pharmaceutical tablets: insights into water uptake and disintegration. International Journal of Pharmaceutics 648, 123565. [doi:10.1016/j.ijpharm.2023.123565](https://doi.org/10.1016/j.ijpharm.2023.123565)
- Noji M, Fujita Y, Watarai H, Matsukawa S, Hida N, Harada T (2026). Visualizing disintegration pathways of orally disintegrating tablets in water and thickened media using cryo-FIB-SEM and X-ray CT. Pharmaceutics 18, 1440. [doi:10.3390/pharmaceutics18111440](https://doi.org/10.3390/pharmaceutics18111440)
- Markl D, Yassin S, Wilson DI, Goodwin DJ, Anderson A, Zeitler JA (2017). Mathematical modelling of liquid transport in swelling pharmaceutical immediate release tablets. International Journal of Pharmaceutics 526, 1–10. [doi:10.1016/j.ijpharm.2017.04.015](https://doi.org/10.1016/j.ijpharm.2017.04.015)
- Waldner S, Wendelspiess E, Detampel P, Schlepütz CM, Huwyler J, Puchkov M (2024). Advanced analysis of disintegrating pharmaceutical compacts using deep learning-based segmentation of time-resolved micro-tomography images. Heliyon 10, e26025. [doi:10.1016/j.heliyon.2024.e26025](https://doi.org/10.1016/j.heliyon.2024.e26025)
- Soundaranathan M, Al-Sharabi M, Sweijen T, Bawuah P, Zeitler JA, Hassanizadeh SM, Pitt K, Johnston BF, Markl D (2023). Modelling the evolution of pore structure during the disintegration of pharmaceutical tablets. Pharmaceutics 15, 489. [doi:10.3390/pharmaceutics15020489](https://doi.org/10.3390/pharmaceutics15020489)
- Kalugin D, Thool P, Blocka C, Zhu N, Mao C, Zhang L (2026). Understanding real-time water penetration dynamics in tablets using synchrotron X-ray micro-computed tomography. Journal of Pharmaceutical Sciences 115, 104226. [doi:10.1016/j.xphs.2026.104226](https://doi.org/10.1016/j.xphs.2026.104226)
- Funk NL, Januskaite P, Beck RCR, Basit AW, Goyanes A (2024). 3D printed dispersible efavirenz tablets: a strategy for nasogastric administration in children. International Journal of Pharmaceutics 660, 124299. [doi:10.1016/j.ijpharm.2024.124299](https://doi.org/10.1016/j.ijpharm.2024.124299)
- Li J, McDougall SR, Sorbie KS (2017). Dynamic pore-scale network model (PNM) of water imbibition in porous media. Advances in Water Resources 107, 191–211. [doi:10.1016/j.advwatres.2017.06.017](https://doi.org/10.1016/j.advwatres.2017.06.017)
- Ridgway CJ, Gane PAC (2002). Dynamic absorption into simulated porous structures. Colloids and Surfaces A: Physicochemical and Engineering Aspects 206, 217–239. [doi:10.1016/S0927-7757(02)00078-X](https://doi.org/10.1016/S0927-7757%2802%2900078-X)
<!-- ingress-notes:end -->

## Permeability with OpenPNM

[`examples/openpnm_permeability.py`](examples/openpnm_permeability.py) loads the SNOW network (`--network-method snow`) from `network_openpnm.npz` into OpenPNM, keeps the pore clusters that join the two faces along the compression axis, and solves Stokes flow for the absolute permeability:

```bash
pip install openpnm
python examples/openpnm_permeability.py results/tablet01
```

For a whole tablet, water enters through the surface pores in the top 10 % of the thickness and leaves through those in the bottom 10 %, over the face area of a round tablet. For a region of interest it uses the two volume faces. If no resolved path joins the faces, it reports zero and says so.

## Viewing results

- **The app:** `tabpore app --open results/tablet01` for a folder written with `--viewer-data` (see [The app](#the-app)).
- **Browser:** `network/network_3d.html`. Rotate and zoom; orange channels are open, blue closed, line width by channel width; a large network shows its biggest channels. `html_plotlyjs: cdn` gives a much smaller file that needs internet to display.
- **ParaView:** open `network/channels.vtk`. Apply *Tube* with *Vary Radius* set to *By Absolute Scalar* on `radius_um` (radius factor 1) to draw each channel at its width, and colour by `open` or `arrival_s` (−1 where water never arrives). For the SNOW network (`network.vtk`), apply *Glyph* (sphere, scale array `inscribed_diameter_um`, scale factor 1) to the points and *Tube* to the lines. Network coordinates are in µm with x = image column, y = row, z = slice. To overlay the pore surfaces, load `masks/pores.tif` (written with `--export-masks`), set its spacing to the voxel size if the reader does not pick it up, and apply *Contour*; depending on the reader, the image may need flipping in y to line up.
- **Fiji / ImageJ, Dragonfly, Avizo:** the masks are calibrated multi-page TIFFs (µm).

## Development

```bash
pip install -e ".[dev]"
pytest                         # 82 tests, about 2 minutes on 2 cores
tabpore demo --size medium     # end-to-end check against ground truth
```

The section [The water model is an illustration, not a prediction](#the-water-model-is-an-illustration-not-a-prediction) is generated from `src/tabpore/ingress_notes.py`: after editing that file, run `python tools/regen_readme_notes.py`, and a test checks that the two still match.

GitHub Actions runs the tests on Linux (Python 3.10–3.13), Windows and macOS (`.github/workflows/tests.yml`).

Code layout (`src/tabpore/`): `io.py` loading and writing (including slab reads), `segment.py` thresholds and segmentation, `porosity.py` metrics, `lowmem.py` the low-memory pipeline (disk-backed volumes, slab labelling, the out-of-core distance map), `streams.py` the channel network, ingress model and exports, `ingress_notes.py` what the water model assumes and leaves out, with its references (the one source of that text for the app, `report.md`, `summary.json` and this README), `_kernels.py` compiled kernels (distance map, local thickness, skeleton graph, arrival times), `network.py` the SNOW network, `visualize.py` figures, `pipeline.py` the end-to-end run, `cli.py` the command line, `synthetic.py` phantoms with ground truth, `config.py` settings, `viewer_data.py` the data of the app's results page. `app/`: `server.py` the local web server and job queue, `worker.py` one analysis in its own process with its progress, `scan.py` finding and previewing a scan, `static/` the pages (`index.html` and `app.js` for choosing and running scans, `view.html` and `view.js` the results viewer) with three.js and the fonts.

## References

- Felzenszwalb PF, Huttenlocher DP (2012). Distance transforms of sampled functions. *Theory of Computing.* [doi:10.4086/toc.2012.v008a019](https://doi.org/10.4086/toc.2012.v008a019) (out-of-core distance map)
- Gostick JT (2017). Versatile and efficient pore network extraction method using marker-based watershed segmentation. *Physical Review E.* [doi:10.1103/PhysRevE.96.023307](https://doi.org/10.1103/PhysRevE.96.023307) (SNOW)
- Gostick JT, Khan ZA, Tranter TG, et al. (2019). PoreSpy: A Python toolkit for quantitative analysis of porous media images. *Journal of Open Source Software.* [doi:10.21105/joss.01296](https://doi.org/10.21105/joss.01296)
- Gostick J, Aghighi M, Hinebaugh J, et al. (2016). OpenPNM: A pore network modeling package. *Computing in Science & Engineering.* [doi:10.1109/MCSE.2016.49](https://doi.org/10.1109/MCSE.2016.49)
- Huber ML, Perkins RA, Laesecke A, et al. (2009). New international formulation for the viscosity of H₂O. *Journal of Physical and Chemical Reference Data.* [doi:10.1063/1.3088050](https://doi.org/10.1063/1.3088050) (water viscosity at 37 °C)
- Hildebrand T, Rüegsegger P (1997). A new method for the model-independent assessment of thickness in three-dimensional images. *Journal of Microscopy.* [doi:10.1046/j.1365-2818.1997.1340694.x](https://doi.org/10.1046/j.1365-2818.1997.1340694.x) (local thickness)
- Lee TC, Kashyap RL, Chu CN (1994). Building skeleton models via 3-D medial surface/axis thinning algorithms. *CVGIP: Graphical Models and Image Processing.* [doi:10.1006/cgip.1994.1042](https://doi.org/10.1006/cgip.1994.1042) (centrelines)
- Lindquist WB, Lee SM, Coker DA, Jones KW, Spanne P (1996). Medial axis analysis of void structure in three-dimensional tomographic images of porous media. *Journal of Geophysical Research: Solid Earth.* [doi:10.1029/95JB03039](https://doi.org/10.1029/95JB03039) (channel networks from centrelines)
- Lucas R (1918). Ueber das Zeitgesetz des kapillaren Aufstiegs von Flüssigkeiten. *Kolloid-Zeitschrift.* [doi:10.1007/BF01461107](https://doi.org/10.1007/BF01461107)
- Otsu N (1979). A threshold selection method from gray-level histograms. *IEEE Transactions on Systems, Man, and Cybernetics.* [doi:10.1109/TSMC.1979.4310076](https://doi.org/10.1109/TSMC.1979.4310076)
- Vargaftik NB, Volkov BN, Voljak LD (1983). International tables of the surface tension of water. *Journal of Physical and Chemical Reference Data.* [doi:10.1063/1.555688](https://doi.org/10.1063/1.555688) (water surface tension at 37 °C)
- Washburn EW (1921). The dynamics of capillary flow. *Physical Review.* [doi:10.1103/PhysRev.17.273](https://doi.org/10.1103/PhysRev.17.273)

If you publish results from this package, please cite PoreSpy as well, and the SNOW paper if you use that network.

## License

No license file is included yet. Without one, others may view the code on GitHub but not reuse it. Choose a license, and check with your employer if the work was done there, before making the repository public.

Bundled third-party files keep their own licenses: three.js r147 and its OrbitControls (MIT, `src/tabpore/app/static/vendor/three-LICENSE.txt`) and the Inter and Space Grotesk fonts (SIL Open Font License 1.1, `src/tabpore/app/static/fonts/`).
