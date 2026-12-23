# ASD Tablet Disintegration Simulator

**Interactive 3D mechanistic simulator for visualizing and understanding amorphous solid dispersion (ASD) tablet disintegration directly on top of X-ray micro-CT pore structures — built as an add-on to [`tabpore`](https://github.com/Drug-Product-Tools/Tablet_uCT_scan).**

> [!IMPORTANT]
> **Intended Use — Exploratory Tool for Formulation Scientists (Not a Full-Scale HPC or Regulatory Predictor)**
>
> This simulator is built **for formulation and drug-product scientists to adjust parameters, compare trends, and build physical intuition** for how micro-CT pore architecture, composition, particle-size distribution (PSD), capillary wicking, polymer gel-layer sealing, salting-out, and disintegrant swelling compete in 3D.
>
> **Full-tablet single-particle simulation requires supercomputing / HPC:** A typical 10 mm pharmaceutical tablet contains **tens to hundreds of millions of individual powder particles** (~10–200M particles; ~3.7 trillion voxels at `0.5 µm`). To stay interactive on a standard laptop or workstation, this desktop tool offers two transparent multiscale views — **Full CT Tablet (coarse-grained parcels)** and **True-Scale CT RVE (literal 1:1 spheres in a micro sub-volume)** — rather than a full-tablet HPC particle simulation.
>
> **It is not a validated quantitative or regulatory substitute for experimental USP ⟨701⟩ disintegration testing.** Uncalibrated disintegration times are illustrative order-of-magnitude estimates; the primary outputs are **3D spatial dynamics**, **relative parameter trends**, and **mechanism bottleneck rankings**.

> [!NOTE]
> This repository started from [`tabpore`](https://github.com/Drug-Product-Tools/Tablet_uCT_scan). Its full commit history is preserved and `tabpore` remains intact in [`src/tabpore/`](src/tabpore/). The ASD simulator engine, 3D exporter, literature parameter catalog, and web UI live in [`src/asd_disint/`](src/asd_disint/) and [`docs/asd_literature/`](docs/asd_literature/). To pull upstream `tabpore` updates: `git fetch upstream && git merge upstream/main`.

### Contents

- [1. How to Use](#1-how-to-use)
  - [Install & Update](#install--update)
  - [Try It With an Actual Micro-CT File (Zenodo Example)](#try-it-with-an-actual-micro-ct-file-zenodo-example)
  - [Loading Your Own Micro-CT Scan](#loading-your-own-micro-ct-scan)
  - [4-Step Desktop Workflow](#4-step-desktop-workflow)
  - [Exporting 3D Simulations](#exporting-3d-simulations)
  - [Python API](#python-api)
- [2. Methods & Governing Equations](#2-methods--governing-equations)
- [3. Limitations & Model Assumptions](#3-limitations--model-assumptions)
- [Upstream `tabpore` Documentation](#tabpore)

---

## 1. How to Use

### Install & Update

**Quick install (no Git required):**

```bash
# macOS / Linux
pip install --upgrade --force-reinstall https://github.com/Drug-Product-Tools/ASD-Tablet-Disintegration-Simulator/archive/refs/heads/main.zip

# Windows (PowerShell / Command Prompt)
py -m pip install --upgrade --force-reinstall https://github.com/Drug-Product-Tools/ASD-Tablet-Disintegration-Simulator/archive/refs/heads/main.zip
```

**Developer / editable install (with Git):**

```bash
git clone https://github.com/Drug-Product-Tools/ASD-Tablet-Disintegration-Simulator.git
cd ASD-Tablet-Disintegration-Simulator
pip install -e .
```

To pull future updates in a cloned folder:

```bash
git pull origin main
pip install -e . --no-deps
```

**Launch the local browser app:**

```bash
python -m tabpore app
```

Open the printed local URL (typically `http://127.0.0.1:8765`) and click **Disintegration** in the top navigation bar (or go directly to `/disintegration`).

### Try It With an Actual Micro-CT File (Zenodo Example)

A ready-to-run real pharmaceutical tablet micro-CT scan is included directly in this repository so you can test the full `tabpore` → **ASD Tablet Disintegration Simulator** workflow right away without downloading a multi-gigabyte archive:

- **Included sample CT file:** [`examples/data/zenodo_8284414_ScanA_25pct_40um_bin4.tif`](examples/data/zenodo_8284414_ScanA_25pct_40um_bin4.tif) (7.88 MB, `170 × 283 × 286` voxels, isotropic **`40 µm`** voxel spacing)
- **Quick CLI run (~10 seconds):**
  ```bash
  tabpore run examples/data/zenodo_8284414_ScanA_25pct_40um_bin4.tif -o out_scanA --voxel-size 40 --viewer-data
  ```
  Then launch `python -m tabpore app`, open **Disintegration**, click **`Attach results folder…`**, and select `out_scanA` (or upload `zenodo_8284414_ScanA_25pct_40um_bin4.tif` directly in the `tabpore` web app with voxel size `40 µm` and click **`Disintegration →`** when finished).
- **Full native `10 µm` Zenodo scans:** To run at the original unbinned `10 µm` resolution (Scan A 25% laser `20230206_XRH_3299_OLK_PHAR08616-DOSF_25.zip`, Scan B 40%/55% laser, and Dragonfly reference data), download directly from Zenodo: https://doi.org/10.5281/zenodo.8284414

> [!NOTE]
> **Data Attribution & License (CC BY 4.0)** — Full details in [`examples/data/ATTRIBUTION.md`](examples/data/ATTRIBUTION.md):
> - **Dataset:** Katsamenis, O. L., Ghanizadeh Tabriz, A., Gonot-Munck, Q., Baudoux, A., Garg, V., Farnish, R., Hui, H.-W., Boersen, N., Roberts, S., Jones, J., & Douroumis, D. (2023). *3D Printing of Personalised Carvedilol Tablets Using Selective Laser Sintering - Underlying Data* [Data set]. Zenodo. https://doi.org/10.5281/zenodo.8284414
> - **Accompanying Article:** Ghanizadeh Tabriz, A., Gonot-Munck, Q., Baudoux, A., Garg, V., Farnish, R., Katsamenis, O. L., Hui, H.-W., Boersen, N., Roberts, S., Jones, J., & Douroumis, D. (2023). *3D Printing of Personalised Carvedilol Tablets Using Selective Laser Sintering*. *Pharmaceutics*, 15(9), 2230. https://doi.org/10.3390/pharmaceutics15092230
> - **License:** [Creative Commons Attribution 4.0 International (CC BY 4.0)](https://creativecommons.org/licenses/by/4.0/).
> - **Modifications made to the included sample file:** Derived from `20230206_XRH_3299_OLK_PHAR08616-DOSF_25.zip` (Scan A, 25% laser, native `10 µm`) by (1) removing bottom sample-holder slices `0–107`, (2) 4× isotropic block-averaging to `40 µm` (`170 × 283 × 286` voxels), and (3) lossless `zlib` TIFF compression (978 MB → 7.88 MB). No endorsement by the original authors or institutions is implied.

### Loading Your Own Micro-CT Scan

You can drive the simulator directly from any reconstructed tablet scan processed by `tabpore` (real micro-CT slices or 3D TIFF/NRRD/NIfTI volumes):

1. **From the `tabpore` run queue** — run your micro-CT scan in `tabpore` (with `--viewer-data` or through the web app), then click **`Disintegration →`** next to any completed scan.
2. **From the 3D pore viewer** — open any completed run at `/view?run=...` and click **`Simulate disintegration →`** in the top bar.
3. **Inside Tab 1 of the simulator** — select a scan from **Your Completed Micro-CT Scans**, click **`↻ Refresh`** after a new run finishes, click **`Attach results folder…`** to load a `tabpore` output directory stored elsewhere on disk, or click **`Run sample CT scan`** to generate and segment a synthetic 3D tablet CT on the fly.

### 4-Step Desktop Workflow

1. **`1 · Formulation & Voxels`** — Pick a completed `tabpore` micro-CT scan (or a built-in literature exemplar), choose any simulation voxel size **$\Delta x \in [0.5, 100]\ \mu\text{m}$** (`0.5, 1, 2, 5, 10, 25, 50, 100 µm` presets or custom numeric input), pick **Domain** (**`Full CT Tablet`** or **`True-Scale CT RVE (exact Δx)`** where every voxel literally equals $\Delta x$ down to **`0.5 µm`**) and **Grid Resolution** (**`Standard` / `Fine` / `Ultra-Fine`**), build your formulation ($w\% \to \text{true } v\%$) with per-component **volume PSD** (`D10 / D50 / D90` or empirical laser-diffraction CSV), and inspect the **3D voxelized CT**, **real mid-Z 2D spherical cross-section probe**, and live **3D Spherical PSD & Spatial Homogeneity Check**.
2. **`2 · Component Params & Run`** — Click each added component (or *Tablet Matrix, Medium & Endpoint*) to edit only the physics parameters belonging to that component. Quantified literature ranges appear as shaded green bands; parameters lacking universal literature values are clearly labeled **`User input`**. Click **▶ Run 3D Disintegration Simulation**.
3. **`3 · Results & Top-5 Levers`** — Scrub or play the interactive **3D micro-CT voxel CA tablet/RVE** (defaults to **Full**, with **Cut-away** and **Mid-slice** views and **Disintegration / CT Pores / PSD Blend** color modes), inspect the synced 4-curve kinetics plot, review **What limits disintegration** (knock-out bottleneck ranking, primary output) and the illustrative disintegration time range (secondary output), and interactively test the auto-ranked **Top 5 Highest-Impact Parameters** with one-click re-run.
4. **`4 · Compare & Calibrate`** — Pin runs side by side (including a 1-click *Scan A vs Scan B + Rescued* comparison) and optionally run **Phase 2 USP ⟨701⟩ calibration** to anchor the open gel-growth constant $k_{\text{gel}}$ to a single experimental disintegration time.

### Exporting 3D Simulations

From the **3D Micro-CT Voxel CA** card in Tab 3, you can export the full time-evolving 3D simulation for external visualization, presentations, or further analysis:

- **`↓ Export 3D Bundle (.zip)`** — Downloads a complete archive containing:
  - **ParaView / 3D Slicer time series** (`paraview/simulation.pvd` + `paraview/frame_00.vti` …) with calibrated physical µm voxel spacing and cell-centered `ca_state`, `psd_phase`, and `ct_label` fields.
  - **ImageJ / Fiji / Avizo TIFF stacks** (`imagej/ca_states_4d_tzyx.tif` 4D `T × Z × Y × X` hyperstack, plus 3D `imagej/ct_labels_zyx.tif` and `imagej/psd_phases_zyx.tif`).
  - **Raw NumPy arrays** (`numpy/ca_states_tzyx.npy`, `numpy/psd_phases_zyx.npy`, `numpy/ct_labels_zyx.npy`, `numpy/frame_times_s.npy`).
  - **Tabular summaries & metadata** (`tables/kinetics.csv`, `tables/bottlenecks.csv`, `tables/formulation.csv`, `summary.json`, `README_EXPORT.txt`).
- **`Save 3D PNG`** — Saves a high-resolution snapshot of the current 3D view.
- **`Record 3D Video (.webm)`** — Records an animated 3D time-lapse across all simulation frames directly in the browser.

### Python API

```python
from asd_disint import simulate_disintegration, export_3d_bundle

# Full tablet or True-Scale Micro-CT RVE down to 0.5 µm voxels
payload = {
    "exemplar_id": "exemplar_scan_a",
    "sim_domain": "micro_rve",          # or "full_tablet"
    "grid_preset": "fine",              # "standard" | "fine" | "ultrafine"
    "structure": {"sim_voxel_um": 2.0}, # 0.5 – 100 µm
}
result = simulate_disintegration(payload)

print("Primary bottleneck:", result["bottlenecks"][0]["title"])
print("Illustrative median time (s):", result["predicted_time"]["median_s"])
print("3D verification:", result["voxel_blend"]["verification"]["homogeneity_index_pct"], "% homogeneous")

export_3d_bundle(result, "asd_3d_export.zip", payload=payload)
```

---

## 2. Methods & Governing Equations

All equations implemented in [`src/asd_disint/engine.py`](src/asd_disint/engine.py) and [`src/asd_disint/parameters.py`](src/asd_disint/parameters.py) are synthesized from our ASD disintegration literature review ([`docs/asd_literature/README.md`](docs/asd_literature/README.md), [`docs/asd_literature/parameters.md`](docs/asd_literature/parameters.md)). Parameters without universal literature consensus ($t_{\text{gel}}, k_{\text{gel}}, \alpha_{\text{wet}}, \sigma_{\text{tack}}, \sigma_{\text{eff}}, \Delta\theta_{\text{lub}}, \sigma_{\text{swell,max}}, S_{\text{poly}}, k_{\text{salt}}$) are exposed explicitly as user-adjustable inputs.

### 2.1 Weight-to-True-Volume Fraction & Volume Particle-Size Distribution (PSD)

Micro-CT phase occupancy and percolation depend on **true solid volume fraction** $\phi_i$, not weight fraction $w_i$:

$$\phi_i = \frac{w_i / \rho_{t,i}}{\sum_j (w_j / \rho_{t,j})}$$

where $\rho_{t,i}$ is component true (helium pycnometry) density ($\text{g/cm}^3$). Each component is modeled by a full **volume particle-size distribution** $F_{V,i}(d)$ rather than a single particle size:

- **From $(D_{10}, D_{50}, D_{90})$ quantiles** — a piecewise (split) log-normal volume distribution matching all three quantiles exactly, even for skewed grades:

$$\mu_i = \ln(D_{50,i}), \qquad \sigma_{-,i} = \frac{\ln(D_{50,i}/D_{10,i})}{1.2816}, \qquad \sigma_{+,i} = \frac{\ln(D_{90,i}/D_{50,i})}{1.2816}$$

$$F_{V,i}(d) = \Phi\!\left(\frac{\ln d - \mu_i}{\sigma_{\pm,i}}\right), \qquad \mathcal{A}_{\text{PSD}} = \frac{\ln(D_{90,i}/D_{50,i})}{\ln(D_{50,i}/D_{10,i})}$$

- **From actual measured PSD data** — uploaded or pasted laser-diffraction volume bins $\{(d_k, v_k)\}$ integrated directly on the empirical cumulative volume curve.

### 2.2 Micro-CT Voxel Basis, Volume-Exact 3D Spherical PSD Packing & Random Homogeneous Mixing

Simulations run directly on segmented micro-CT pore/solid volumes (from `tabpore`'s `viewer/labels_*.png` atlas or `labels.npy`) in either **`Full CT Tablet`** mode or **`True-Scale CT RVE`** mode (where every voxel literally has physical edge $\Delta x \in [0.5, 100]\ \mu\text{m}$). Because conventional X-ray micro-CT resolves **pore vs. solid** ($\varepsilon_{\text{open}}, \varepsilon_{\text{closed}}$) without distinguishing organic excipients of similar attenuation, each component's solid volume splits continuously at the voxel Nyquist cutoff $d_{\text{res}} = 1.4\,\Delta x$ (down to $0.7\ \mu\text{m}$ at $\Delta x = 0.5\ \mu\text{m}$):

$$f_{\text{res},i}(\Delta x) = 1 - F_{V,i}(1.4\,\Delta x), \qquad f_{\text{sub},i}(\Delta x) = F_{V,i}(1.4\,\Delta x)$$

$$\phi_{\text{res},i} = \phi_i\,f_{\text{res},i}, \qquad \phi_{\text{sub},i} = \phi_i\,f_{\text{sub},i}$$

- **Volume-PSD-exact discrete 3D spheres** ($\phi_{\text{res},i}$, $d \ge 1.4\,\Delta x$): To prevent $d^3$ large-particle over-representation, each resolved PSD bin $k$ generates discrete spheres of radius $r_k = d_k / (2\Delta x)$ in number count $N_{i,k} \approx (N_{\text{solid}}\,\phi_{\text{res},i}\,w_{V,i,k}) / V_{\text{sphere}}(r_k)$, so the **realized 3D voxel volume distribution matches $F_{V,i}(d)$**.
- **Maximally random homogeneous multi-component mixing**: All components' spheres are **pooled into a single queue**, randomly shuffled across all components within narrow size strata, and placed at uniformly random 3D coordinates inside the CT solid mask (`labels == 1`) with an octant-balance tie-breaker (and unbiased boundary-padded centers in `micro_rve` mode). Residual interstitial solid wedges between touching spheres beyond the sub-voxel reserve grow onto their nearest spherical grain via 3D Euclidean distance transform, avoiding artificial 1-voxel dust while reporting direct **3D octant spatial homogeneity (%)** and **realized vs. target spherical $(D_{10}, D_{50}, D_{90})$**.
- **Sub-voxel fines** ($\phi_{\text{sub},i}$, $d < 1.4\,\Delta x$): reserved at exact volume fraction $\sum_i \phi_{\text{sub},i}$ as the homogeneous fine-matrix effective medium inside the CT solid mask.

### 2.3 Corrected 3D Site Percolation Threshold

Continuous ASD polymer gel locking requires a spanning polymer backbone across the 3D solid network. Rather than using Leuenberger compaction relative density ($\rho_c \approx 0.44\text{--}0.60$), the engine checks **direct 3D 6-connected spanning** on the generated ASD voxel map and references the 3D simple-cubic site percolation threshold $p_c \approx 0.3116$ (overlapping continuum spheres $\approx 0.2895$):

$$f_{\text{perc}} = \begin{cases} 1, & \text{ASD spans 3D lattice or } \phi_{\text{ASD}} \ge p_c \\ \max\!\left(0.12,\ (\phi_{\text{ASD}} / p_c)^2\right), & \text{otherwise} \end{cases}$$

### 2.4 Capillary Water Ingress (Young–Laplace, Kozeny–Carman & Modified Washburn)

Capillary driving pressure across an open pore throat of effective radius $R_e$ and Poiseuille/Darcy permeability follow:

$$\Delta P_c = \frac{2 \gamma \cos\theta_{\text{eff}}}{R_e}, \qquad K(\varepsilon) = \frac{\varepsilon^3}{c\, S_v^2 (1-\varepsilon)^2}$$

where $\theta_{\text{eff}} = \mathrm{clip}\!\left(\theta_0 + \Delta\theta_{\text{lub}}\mathbf{1}_{\phi_{\text{lub}}>0},\ 5^\circ,\ 89^\circ\right)$. Accounting for open porosity $\varepsilon_{\text{open}}$, sub-voxel porosity $\varepsilon_{\text{sub}}$ ($\varepsilon_{\text{eff}} = \varepsilon_{\text{open}} + 0.35\,\varepsilon_{\text{sub}}$), pore tortuosity $\tau$, soluble filler channel opening ($1 + 2.8\,\phi_{\text{sol}}$), and pore connectivity drag $f_{\text{conn}} = (0.22 / \varepsilon_{\text{open}})^{1.45}$, the core wicking timescale is:

$$D_w = \frac{\varepsilon_{\text{eff}}}{\tau^2}\,\frac{\gamma R_e \cos\theta_{\text{eff}}}{2 \eta_w}\,(1 + 2.8\,\phi_{\text{sol}}), \qquad t_{\text{wick,0}} \propto \frac{L_{1/2}^2}{D_w}\,f_{\text{conn}}$$

Gel-induced viscosity drag slows wicking via $t_{\text{wick,eff}} = t_{\text{wick,0}}\left[1 + 1.55\,f_{\text{gel}}\log_{10}(\eta_{\text{gel}}/\eta_w + 1)\right]$, shifting the anomalous wetting front $L(t) = k t^m$ from Darcy ($m \approx 0.50$) toward Case II gel-relaxation control ($m \to 1.0$).

### 2.5 Polymer Gel Layer Growth & Pore Throat Sealing

Upon water arrival ($t > t_{\text{wet}}(\mathbf{x}) + t_{\text{gel}}$), hydrated ASD polymer voxels grow a viscous gel front diffusively:

$$\delta_{\text{gel}}(\mathbf{x}, t) = k_{\text{gel,eff}}\sqrt{\max\!\left(0,\ t - t_{\text{wet}}(\mathbf{x}) - t_{\text{gel}}\right)}, \qquad k_{\text{gel,eff}} = k_{\text{gel}}\,(1 - S_{\text{salt}})\,f_{\text{perc}}$$

An open pore throat of local inscribed radius $R_{\text{throat}}(\mathbf{x})$ transitions to `GEL_BLOCKED_PORE` when $\delta_{\text{gel}} \ge 0.45\,R_{\text{throat}}$. The macroscopic competition between pore sealing and wicking is summarized by the dimensionless **Gel/Wicking ratio**:

$$t_{\text{seal}} = t_{\text{gel}} + \left(\frac{R_e}{1.4\,k_{\text{gel,eff}}}\right)^2, \qquad \frac{G}{W} = \frac{t_{\text{wick,0}}}{t_{\text{seal}}}, \qquad f_{\text{gel}} = f_{\text{perc}}\left(1 - e^{-1.05\,G/W}\right)(1 - 0.85\,S_{\text{salt}})$$

### 2.6 Salt Dissolution & Hofmeister Salting-Out Gel Suppression

Kosmotropic salts (e.g., $\text{KCl}, \text{NaCl}, \text{Na}_2\text{SO}_4$) dissolve rapidly following Nernst–Brunner kinetics ($dC/dt = k_{\text{salt}}(C_s - C)$) and depress the polymer cloud point linearly with Hofmeister slope $\alpha_H = dT_{\text{cp}}/dc_{\text{salt}}$ ($\text{K/M}$, e.g. $-20.6\ \text{K/M}$ for $\text{Cl}^-$, $-72.9\ \text{K/M}$ for $\text{SO}_4^{2-}$):

$$\Delta T_{\text{cp}} = \alpha_H\, c_{\text{salt}}$$

Combined with the user-adjustable polymer salt sensitivity $S_{\text{poly}}$ (`1.0` for HPMC; configurable for PVPVA/HPMCAS/HPC/Soluplus), the resulting salting-out gel suppression factor is:

$$S_{\text{salt}} = \mathrm{clip}\!\left(1 - \exp\!\left[-18\,\phi_{\text{salt}}\,S_{\text{poly}}\left(0.45 + 0.55\,\frac{\max(0,-\alpha_H)}{25}\right)\sqrt{\frac{k_{\text{salt}}}{18}}\right],\ 0,\ 0.92\right)$$

### 2.7 Swelling Stress, Dry-to-Wet Cohesion & Fracture Margin

Dry tablet tensile strength (Fell–Newton / Rumpf scaling $\sigma_t = 2F/(\pi D h)$) degrades upon wetting while hydrated ASD gel adds polymer tack:

$$\sigma_{\text{coh,wet}} = \sigma_{t,\text{dry}}\,\alpha_{\text{wet}}\,(1 - 0.55\,\phi_{\text{sol}}) + \sigma_{\text{tack}}\,\phi_{\text{ASD}}^{1.5}\,(1 - 0.7\,S_{\text{salt}})$$

Disintegrant swelling follows Schott second-order kinetics ($t/Q(t) = A + t/Q_{\max}$) with Weibull disintegration force development $F(t)/F_\infty = 1 - \exp\!\left(-(t/\tau_d)^{\beta}\right)$ ($\beta = 1.35$). Peak swelling stress is dampened by gel locking ($1 - 0.76\,f_{\text{gel}}$) and assisted by acidic bicarbonate effervescence ($\text{pH} < 4.5$):

$$\sigma_{\text{swell}} = \sigma_{\text{swell,max}}\left(\frac{\phi_{\text{dis}}}{0.035}\right)^{0.85}\sqrt{\frac{Q_{\max}}{6}}\,(1 - 0.76\,f_{\text{gel}}), \qquad M_\sigma = \frac{\sigma_{\text{swell}} + \sigma_{\text{eff}}}{\sigma_{\text{coh,wet}}}$$

- **$M_\sigma \ge 1$**: rapid **crack-driven fragmentation** once wicking activates interior disintegrant pockets.
- **$M_\sigma < 1$**: slow **surface erosion / gel-locked** breakdown governed by gel viscosity barrier and solid consolidation.

### 2.8 3D Connected-Fragment Endpoint, Knock-Out Ranking & Calibration

At each CA timestep, 3D 6-connected components of intact solid voxels are sized by equivalent sphere diameter:

$$D_{\max}(t) = \left(\frac{6\,N_{\max}(t)\,V_{\text{vox}}}{\pi}\right)^{1/3}$$

Disintegration completes when $D_{\max}(t) \le D_{\text{mesh}}$ (USP ⟨701⟩ default $2.0\ \text{mm}$) or detached solid mass reaches the user threshold. **Mechanism bottleneck shares** are computed by one-at-a-time knock-out runs (disabling gel sealing, setting instant wicking, zeroing wet cohesion, or applying supercritical swelling):

$$\text{Share}_m = \frac{\max\!\left(0,\ t_{\text{base}} - t_{\text{KO},m}\right)}{\sum_j \max\!\left(0,\ t_{\text{base}} - t_{\text{KO},j}\right)} \times 100\%$$

In **Phase 2 calibration**, a single experimental USP disintegration time $t_{\text{USP}}$ is matched by minimizing $|t_{\text{sim}}(k_{\text{gel}}) - t_{\text{USP}}|$ over $k_{\text{gel}} \in [0.1, 20]\ \mu\text{m/s}^{1/2}$.

---

## 3. Limitations & Model Assumptions

This simulator is designed as an **interactive mechanistic sandbox for formulation scientists** to vary parameters and understand how pore geometry, polymer gelling, salting-out, and disintegrant swelling interact. Keep the following physical, computational, and modeling limitations in mind when interpreting results:

- **Formulation exploration & system understanding — not a quantitative USP predictor:** Uncalibrated disintegration times are order-of-magnitude mechanistic illustrations, not predictions of exact USP ⟨701⟩ pass/fail times. Always treat **relative parameter sensitivities**, **3D wetting/gel-blocking patterns**, and **bottleneck rankings** as the primary insight, and confirm formulation decisions experimentally.
- **Whole-tablet particle scale requires supercomputing / HPC:** A real ~10 mm pharmaceutical tablet (~400–500 mm³ envelope) contains **tens to hundreds of millions of physical powder particles** (for example, the built-in 5-component ASD formulation on Zenodo Scan A corresponds to **~167 million total particles**, including ~15 million particles ≥ 14 µm). Resolving every individual particle simultaneously across the entire tablet would require **~465 million voxels (~9 GB working RAM)** at `10 µm` and **~3.7 trillion voxels (~60+ TB RAM)** at `0.5 µm` — a **supercomputing / HPC cluster** workload. To run interactively on a normal computer, this tool therefore provides two complementary modes (and displays the analytical whole-tablet particle count and HPC estimate live in the UI):
  - **`Full CT Tablet (Coarse-Grained Parcels)`:** Preserves the entire segmented micro-CT tablet silhouette and open/closed pore architecture on an interactive ~24–64³ macro lattice (~150–350 µm grid cells). Each resolved phase sphere is a **coarse-grained parcel** representing tens to hundreds of real particles while preserving exact component volume fractions and percolation behavior.
  - **`True-Scale CT RVE (1:1 Spheres)`:** Crops a representative micro-CT sub-volume where every voxel literally equals the chosen physical $\Delta x$ (down to **`0.5 µm`**) and every sphere is a **1:1 physical particle** drawn from the component volume PSD — representing a small fraction (e.g., `1/4,000` at `10 µm` or `1/20,000,000` at `0.5 µm`) of the full tablet volume.
- **Unquantified & user-specified kinetic parameters:** Several governing terms do not have universal, formulation-independent literature constants — notably gel lag ($t_{\text{gel}}$), diffusive gel growth rate ($k_{\text{gel}}$), wet tensile-strength retention ($\alpha_{\text{wet}}$), hydrated polymer tack ($\sigma_{\text{tack}}$), effervescent stress ($\sigma_{\text{eff}}$), lubricant contact-angle shift ($\Delta\theta_{\text{lub}}$), peak disintegrant swelling stress ($\sigma_{\text{swell,max}}$), and salt dissolution constant ($k_{\text{salt}}$). Default values are plausible starting points for exploring behavior, not measured material constants for a specific lot.
- **Polymer-specific Hofmeister salt data are sparse:** Published quantitative cloud-point depression slopes ($\alpha_H$) exist primarily for **HPMC**. Extending salting-out behavior to other ASD polymers (PVPVA, HPMCAS, HPC, Soluplus) relies on the user-adjustable sensitivity multiplier $S_{\text{poly}}$ rather than direct polymer-salt thermodynamic measurements.
- **Micro-CT chemical blindness & homogeneity assumption:** Conventional X-ray absorption micro-CT separates **pore vs. solid**, not individual organic excipients (ASD, MCC, HPMC, croscarmellose, etc. have nearly identical X-ray attenuation). Solid phases are therefore placed **homogeneously and stochastically** inside the CT solid mask according to their volume PSDs. Real spatial non-uniformities — such as segregated granules, dry-granulation ribbons, film coatings, or punch-face over-lubrication — are not chemically resolved by the scan.
- **Reduced-order cellular-automaton physics:** Liquid ingress uses effective Washburn/Darcy arrival times rather than coupled multiphase CFD, and tablet breakup uses stress-margin/cohesion rules rather than full elastoplastic finite-element fracture mechanics.
- **Idealized wetting & hydrodynamic boundary conditions:** All exterior tablet surfaces are assumed to wet simultaneously at $t = 0$. The model omits USP basket agitation and fluid shear variability, guided disk impacts, local micro-environmental pH gradients, API crystallization/precipitation kinetics, and full dissolution sink hydrodynamics.
- **Calibration scope (Phase 2):** Anchoring $k_{\text{gel}}$ to a single measured USP disintegration time tunes one lumped gel-formation rate for that formulation and compaction state; it does not guarantee quantitative accuracy when extrapolating to different polymer chemistries, drug loadings, or compression regimes.

---

# tabpore

**Porosity and 3D pore channel networks of pharmaceutical tablets from X-ray micro-CT — in a simple, local browser app.**

`tabpore` turns a reconstructed micro-CT scan (a folder of slices or a 3D volume file) into:

- **Porosity metrics:** total, core, open (surface-connected) and closed porosity, threshold sensitivity (±5 % / ±10 %), axial/radial/depth porosity profiles, pore-size distribution, and through-thickness percolation.
- **Interactive 2D & 3D inspection:** calibrated live slice previews, synced 3-plane orthogonal slices, 3D pore volume & cut-tablet views, and a side-by-side multi-sample comparison table.
- **3D pore channel network & illustrative water model:** pore centrelines mapped as open and closed channels with widths, tortuosity, and a capillary (Lucas–Washburn) illustration of how water reaches resolved open pores ([see limitations](#the-water-model-is-an-illustration-not-a-prediction)).
- **Whole tablets on a normal computer:** automatic slab-based **low-memory mode** produces voxel-for-voxel identical results using < 5 GB RAM for 0.9-billion-voxel scans instead of ~30 GB. Everything runs **100 % locally**—your scans never leave your computer.

---

## Quick Installation Guide (No Coding Required)

> **Never coded before? You're in the right place.**
> You do **not** need Git, a code editor, or any programming experience. `tabpore` opens as a regular point-and-click app in your web browser, and your scans stay private on your computer.

### Step 1 — Install Python (one time only)

`tabpore` runs on Python (version 3.10 or newer). If you aren't sure whether you have it, install the latest version:

1. Go to **[python.org/downloads](https://www.python.org/downloads/)** and click **Download Python**.
2. Open the downloaded file:
   - **On Windows:** **Check the box "Add python.exe to PATH"** at the bottom of the installer, then click **Install Now**.
   - **On Mac:** Open the `.pkg` file and click **Continue** until it finishes.

### Step 2 — Install & open `tabpore`

#### On Windows
1. Press the **Windows key**, type `cmd`, and press **Enter** (a black *Command Prompt* window opens).
2. Copy the two lines below, right-click inside the black window to paste them, and press **Enter**:
   ```powershell
   py -m pip install "https://github.com/Drug-Product-Tools/Tablet_uCT_scan/archive/refs/heads/main.zip"
   py -m tabpore app
   ```

#### On Mac
1. Press **`⌘ Command + Space`**, type `Terminal`, and press **Enter**.
2. Copy the three lines below, press **`⌘ Command + V`** inside Terminal to paste them, and press **Enter**:
   ```bash
   python3 -m venv ~/tabpore-env
   ~/tabpore-env/bin/pip install "https://github.com/Drug-Product-Tools/Tablet_uCT_scan/archive/refs/heads/main.zip"
   ~/tabpore-env/bin/tabpore app
   ```

> **What to expect the first time:** Text will scroll by for 1–2 minutes while scientific packages download—this is normal. When it finishes, your web browser will automatically open `tabpore`!

### Step 3 — Opening `tabpore` next time (1 line)

Once installed, you never need to repeat Steps 1–2. Whenever you want to use `tabpore`, open Command Prompt (Windows) or Terminal (Mac) and run one line:

- **Windows:** `py -m tabpore app`
- **Mac:** `~/tabpore-env/bin/tabpore app`

Keep that window open while using `tabpore` in your browser. When finished, close the browser tab and close the terminal window (or press `Ctrl + C`).

<details>
<summary><strong>Updating later &amp; common troubleshooting</strong></summary>

- **Update `tabpore` to the newest version:**
  - **Windows:** `py -m pip install --upgrade --force-reinstall --no-deps "https://github.com/Drug-Product-Tools/Tablet_uCT_scan/archive/refs/heads/main.zip"`
  - **Mac:** `~/tabpore-env/bin/pip install --upgrade --force-reinstall --no-deps "https://github.com/Drug-Product-Tools/Tablet_uCT_scan/archive/refs/heads/main.zip"`
- **Windows says `'py' is not recognized`:** Try replacing `py` with `python`. If that still fails, re-run the installer from [python.org/downloads](https://www.python.org/downloads/), choose **Modify**, and make sure **"Add python.exe to PATH"** is checked.
- **Mac asks to install "Command Line Developer Tools":** Click **Install**, wait for it to finish, then re-run Step 2.
- **My browser didn't open automatically:** Copy the `http://127.0.0.1:8765/?key=...` address printed in Command Prompt / Terminal and paste it into Chrome, Edge, Safari, or Firefox.
- **Want to try `tabpore` without your own scan?** Run `py -m tabpore demo` (Windows) or `~/tabpore-env/bin/tabpore demo` (Mac) to analyse a built-in synthetic tablet in under a minute.

</details>

---

## Contents

- [Quick Installation Guide (No Coding Required)](#quick-installation-guide-no-coding-required)
- [Workflow](#workflow)
- [Methods: Segmentation & Water Ingression](#methods-segmentation--water-ingression)
- [Validation](#validation)
- [Limitations & Best Practices](#limitations--best-practices)
- [The water model is an illustration, not a prediction](#the-water-model-is-an-illustration-not-a-prediction)
- [Command Line, Python & Technical Reference](#command-line-python--technical-reference)
- [References & License](#references--license)

---

## Workflow

### 1. Guided 5-Step Setup in the Browser

Click **New analysis** in the top bar to walk through five quick steps:

1. **Input files** — Drop a folder of 2D slices (TIFF, PNG, BMP, JPEG) or a 3D volume (`.tif`, `.mhd`/`.mha`, `.raw`/`.vol`, `.npy`), or click **Browse on this computer** to read large scans in place without copying.
2. **Slice selection** — Confirm the sample name and voxel size (auto-read from SkyScan `.log`, ImageJ TIFF, or MetaImage headers) and drag the top/bottom lines on the side view to crop out sample holders or empty air slices.
3. **Analysis goals** — Choose 2D/3D pore measurements and whether to compute the illustrative 3D water-channel model.
4. **Parameters & Interactive Slice Calibration** — Preview segmentation **live** on your scan slice (`Overlay`, `Split`, or `Mask`), compare methods (`Otsu`, `Multi-Otsu`, `ISO-50`, `Manual`), or **click pores and powders directly on the slice** (with an adjustable `1–7 px` hollow sample circle; click any marker again to remove it) to calibrate the threshold interactively before running.
5. **Review & run** — Check the runtime and memory estimate (low-memory slab mode turns on automatically when needed), start or queue the run, and watch live step-by-step progress.

### 2. Explore & Compare Results

Completed analyses open in a 4-tab **Results Inspector** (with Light/Dark mode, **Compare** table across runs, and **Queue** history in the top bar):

- **Orthogonal slices:** Synchronized XY, XZ, and YZ cross-sections with open/closed pore overlays, tablet outline, crosshairs, and slice-by-slice Z-porosity profile.
- **3D water channels:** Full-bleed interactive 3D viewer with a collapsible control dock to switch between *Water channels* (coloured by open/closed, water arrival with playback, water carried, or width), *Pore space*, and *Cut tablet*.
- **Profiles & distributions:** Axial, radial, and depth porosity profiles, local-thickness pore-size distribution, and the illustrative water-uptake curve.
- **Quality check & files:** Grey-level histogram, ±5 % / ±10 % threshold sensitivity, QC figures, full settings log, and one-click `.zip` export of every CSV, figure, VTK, and report file.

![3D water channel skeleton viewer with arrival-time playback and collapsible controls](docs/images/app_channels.png)

### 3. Processing Pipeline (Under the Hood)

```mermaid
flowchart LR
    A[Load scan<br/>crop / bin] --> B[Denoise<br/>auto from CNR]
    B --> C[Threshold<br/>Otsu / Multi-Otsu / ISO-50 / Calibrated]
    C --> D[Tablet envelope<br/>largest solid, 100 µm closing, fill]
    D --> E[Pores = envelope − solid<br/>drop specks < 8 voxels]
    E --> F[Porosity, open/closed,<br/>profiles, percolation, PSD]
    E --> G[3D centrelines → channels<br/>open/closed + capillary model]
    F --> H[Browser viewer, summary.json,<br/>CSVs, QC figures, VTK, report.md]
    G --> H
```

<details>
<summary><strong>What each metric means &amp; how slab low-memory mode works</strong></summary>

| Output | Plain-language meaning |
|---|---|
| **Total porosity** | Pore volume ÷ tablet envelope volume (*envelope* = solid + all internal pores after closing the surface with a 100 µm ball). |
| **Core porosity** | Porosity excluding an outer shell (default 100 µm)—insensitive to surface roughness. |
| **Open / closed porosity** | Open pores connect through face-connected pore voxels to the exterior air; closed pores are isolated inside the tablet. |
| **Threshold sensitivity** | Porosity recalculated when the threshold shifts ±5 % and ±10 % of the air–solid peak gap. |
| **Porosity profiles** | Density/porosity variation along the compression axis, from centre to edge, and by depth below the surface. |
| **Pore size (PSD)** | Local thickness (largest inscribed sphere diameter): volume-weighted mean and D10 / D50 / D90. |
| **Through-thickness percolation** | Whether a connected pore path spans from the top face to the bottom face in the core. |
| **Total porosity from density** *(optional)* | `1 − mass / (true density × envelope volume)`; subtracting CT porosity reveals sub-resolution porosity. |
| **Channel network & water model** | 3D medial-axis centrelines split into open/closed channels with radius, tortuosity, and illustrative Lucas–Washburn arrival times. |

**Low-memory mode (`auto` by default):** When a full scan would exceed 70 % of your RAM, `tabpore` automatically processes it slab by slab on disk (joining connected components across slabs with union-find and using an exact out-of-core distance transform). Automated tests verify voxel-for-voxel agreement with the in-memory pipeline.

</details>

---

## Methods: Segmentation & Water Ingression

### 1. Segmentation & Porosity

#### A. Noise Estimation & Automatic Denoising
From a random voxel sample across the scan (excluding any constant fill value outside the reconstruction circle), smoothed histogram modes identify the air peak $g_{\text{air}}$ and solid peak $g_{\text{solid}}$. Image noise $\sigma_{\text{noise}}$ is estimated from the outer flank of the air peak (a robust half-normal estimator that avoids partial-volume bias between air and solid):

$$
\sigma_{\text{noise}} = 1.4826 \cdot \operatorname{median}\!\left(\lvert g - g_{\text{air}} \rvert \;\middle|\; g < g_{\text{air}}\right), \qquad \text{CNR} = \frac{\lvert g_{\text{solid}} - g_{\text{air}} \rvert}{\sigma_{\text{noise}}}
$$

In `auto` mode, `tabpore` chooses **no filter** when $\text{CNR} \ge 8$, a **3D Gaussian filter** ($\sigma = 0.5\text{ voxel}$) when $2 \le \text{CNR} < 8$, and a **$3 \times 3 \times 3$ median filter** when $\text{CNR} < 2$.

#### B. Air–Solid Threshold Selection ($T$)
- **Otsu (default):** Selects the grey level $T$ maximizing between-class variance:

$$
T_{\text{Otsu}} = \arg\max_{T}\;\omega_0(T)\,\omega_1(T)\,\bigl(\mu_0(T) - \mu_1(T)\bigr)^2
$$

  where $\omega_0, \omega_1$ and $\mu_0, \mu_1$ are the voxel fractions and mean intensities below and above $T$.
- **Multi-Otsu ($K = 3$ classes):** Maximizes $\sum_{k=1}^{3} \omega_k(\mu_k - \mu_T)^2$ and uses the lowest cut $T_1$ to separate air/pores from the least-dense solid phase (useful when dense API and lighter excipients form separate peaks).
- **ISO-50:** Midpoint between the air and solid histogram peaks:

$$
T_{\text{ISO50}} = \frac{g_{\text{air}} + g_{\text{solid}}}{2}
$$

- **Interactive label-guided calibration (in the app):** Given user-clicked pixel samples for two adjacent intensity-ordered phases with means $\mu_1, \mu_2$ and standard deviations $s_1, s_2$, the boundary cut is placed at the dispersion-weighted midpoint:

$$
T_{1,2} = \frac{\mu_1 s_2 + \mu_2 s_1}{s_1 + s_2}
$$

#### C. Tablet Envelope, Pore Mask & Porosity Metrics
Let $S = \{x : I(x) > T\}$ be solid voxels (or $I(x) < T$ when pores are bright), and let $S_{\max}$ be the largest 26-connected solid component. The bulk **tablet envelope** $E$ is formed by morphological closing with a 3D ball $B_{r_c}$ of physical radius $r_c = 100\,\mu\text{m}$ followed by 3D cavity filling:

$$
E = \operatorname{FillHoles}\!\left((S_{\max} \oplus B_{r_c}) \ominus B_{r_c}\right)
$$

Internal **pores** $P$ are non-solid voxels inside $E$ after removing tiny 26-connected noise clusters smaller than $N_{\min}$ (default $8\text{ voxels}$):

$$
P = \operatorname{RemoveSmall}_{< N_{\min}}\!\left(E \setminus S\right)
$$

Pores are split into **open pores** $P_{\text{open}}$ (6-connected pore clusters touching the exterior $\Omega \setminus E$) and **closed pores** $P_{\text{closed}} = P \setminus P_{\text{open}}$:

$$
\phi_{\text{total}} = \frac{|P|}{|E|}, \qquad \phi_{\text{open}} = \frac{|P_{\text{open}}|}{|E|}, \qquad \phi_{\text{closed}} = \frac{|P_{\text{closed}}|}{|E|}
$$

To quantify threshold uncertainty, $\phi_{\text{total}}$ is recomputed with $E$ held fixed at shifted thresholds:

$$
T(\delta) = T + \delta\,(g_{\text{solid}} - g_{\text{air}}), \qquad \delta \in \{-0.10,\,-0.05,\,0,\,+0.05,\,+0.10\}
$$

If tablet mass $m$ and true (skeletal) density $\rho_{\text{true}}$ are supplied, total and sub-resolution porosity are computed from the envelope volume $V_E$:

$$
\phi_{\text{density}} = 1 - \frac{m}{\rho_{\text{true}}\,V_E}, \qquad \phi_{\text{sub-res}} = \phi_{\text{density}} - \phi_{\text{total}}
$$

---

### 2. Water Ingression Calculation (3D Channel Network)

> **Reminder:** This capillary model is an **illustration** on the resolved, rigid pore space—not a prediction of real tablet wetting or disintegration time ([full assumptions & literature](#the-water-model-is-an-illustration-not-a-prediction)).

#### A. 3D Channel Skeleton & Surface Inlets
1. Open pores $P_{\text{open}}$ and closed pores $P_{\text{closed}}$ are thinned separately to 3D medial-axis centrelines (Lee et al., 1994), and short dead-end wall bumps ($\le r_{\text{junction}}$) are pruned unless they reach the surface.
2. Each centreline voxel $u$ is assigned its local **inscribed pore radius** $r_u$ from the 3D Euclidean distance transform of pore space (clamped to $\ge 0.5\text{ voxel}$).
3. **Surface inlets** ($T_u = 0$) are open centreline voxels whose inscribed sphere reaches within one voxel of the tablet exterior: $d_{\text{surface}}(u) - r_u < 1\text{ voxel}$.

#### B. Step-by-Step Capillary (Lucas–Washburn) Arrival Time
Each step between 26-connected neighbouring centreline voxels $u \to w$ is treated as a cylindrical tube of length $\Delta l = \|\mathbf{x}_w - \mathbf{x}_u\|_2$ and mean radius $r = \tfrac{1}{2}(r_u + r_w)$.

With capillary driving pressure $P_c = \dfrac{2\gamma\cos\theta}{r}$ acting through the cumulative upstream hydraulic resistance $R_{\text{up}}(u)$ in series with the advancing liquid column $x \in [0, \Delta l]$, Hagen–Poiseuille flow gives:

$$
Q = \pi r^2 \frac{dx}{dt} = \frac{\dfrac{2\gamma\cos\theta}{r}}{R_{\text{up}}(u) + \dfrac{8\mu x}{\pi r^4}}
$$

Integrating from $x = 0$ to $x = \Delta l$ yields the exact transit time $\Delta t_{u \to w}$ across the step and the updated hydraulic resistance $R_{\text{up}}(w)$:

$$
\Delta t_{u \to w} = \frac{\pi r^3\,R_{\text{up}}(u)\,\Delta l}{2\gamma\cos\theta} + \frac{2\mu\,\Delta l^2}{\gamma r \cos\theta}
$$

$$
R_{\text{up}}(w) = R_{\text{up}}(u) + \frac{8\mu\,\Delta l}{\pi r^4}
$$

Along a single uniform tube of radius $r$ and length $L$, summing these steps reproduces the classical Lucas–Washburn law exactly:

$$
L^2 = \frac{\gamma r \cos\theta}{2\mu}\,t
$$

Default fluid properties are water at $37\,^\circ\text{C}$ ($\gamma = 0.0700\text{ N/m}$, $\mu = 0.692\text{ mPa}\cdot\text{s}$, $\theta = 0^\circ$). Within the model, pore geometry sets the filling order and all times scale with $\dfrac{\mu}{\gamma\cos\theta}$.

#### C. Network Propagation, Uptake Curve & Supply Volume
- **Earliest arrival ($T_w$):** A Dijkstra priority queue propagates the front from all surface inlets ($T_u = 0$) so every reachable open centreline voxel receives its fastest arrival time $T_w = \min_{u \to w}\bigl(T_u + \Delta t_{u \to w}\bigr)$.
- **Uptake curve ($f(t)$):** Each open pore voxel is assigned to its nearest open centreline voxel (3D Voronoi partition), giving each centreline node a pore volume $V_v$. The fraction of resolved open pore volume reached by time $t$ is:

$$
f(t) = \frac{\sum_{\{v \,:\, T_v \le t\}} V_v}{\sum_{v \in P_{\text{open}}} V_v}
$$

- **Channel supply volume ($V_{\text{fed}}$):** Summing $V_v$ back upstream along the arrival tree gives the total downstream pore volume fed through each node $u$:

$$
V_{\text{fed}}(u) = V_u + \sum_{w \,:\, \text{parent}(w) = u} V_{\text{fed}}(w)
$$

---

## Validation

`tabpore` has been validated against **published real tablet micro-CT scans** and **synthetic 3D ground-truth phantoms**.

### 1. Real Micro-CT Tablets (Published Literature Benchmark)

Tested with **default settings** at native 10 µm resolution (1.07 × 10⁹ voxels per scan, low-memory mode) against published Dragonfly analyses of selective-laser-sintered carvedilol tablets ([Ghanizadeh Tabriz et al., *Pharmaceutics* 2023](https://doi.org/10.3390/pharmaceutics15092230); open data [`doi:10.5281/zenodo.8284414`](https://doi.org/10.5281/zenodo.8284414); script: `examples/validate_literature.py`):

| Metric | Scan A (25 % laser) — Authors | Scan A — `tabpore` | Scan B (40 % / 55 % files) — Authors | Scan B — `tabpore` |
|---|---|---|---|---|
| **Filled tablet volume** | 466.05 mm³ | **468.92 mm³** (+0.6 %) | 449.76 / 449.25 mm³ | **452.60 mm³** (+0.6 %) |
| **Total porosity** | 28.37 % | **28.05 %** | 21.98 / 22.08 % | **22.22 %** |
| **Open (macro) porosity** | 21.82 % | **21.95 %** | 15.07 / 15.11 % | **15.79 %** |
| **Closed (micro) porosity** | 6.56 % | **6.10 %** | 6.91 / 6.97 % | **6.44 %** |
| **Runtime & peak RAM (2 cores)** | — | **15 min, 4.6 GB** | — | **16 min, 4.0 GB** |

**Key takeaway:** Total porosity agrees within **0.32 percentage points**, open and closed porosity within **0.75 points**, and tablet volume within **0.7 %**—completely automatically, with no manual touch-up.

### 2. Synthetic Ground-Truth Phantoms (`tabpore demo`)

Tested on synthetic biconvex minitablets (10.0 % true porosity, 15–45 µm spherical pores, 25 % dense API particles, blur + beam-hardening cupping + noise; 3 seeds per noise level):

| Noise level (measured CNR) | Auto filter chosen | Total porosity error | Open porosity error | Tablet volume error | True porosity inside ±10 % range |
|---|---|---|---|---|---|
| Low (13) | None | −1.10 pp | +0.28 pp | −0.2 % | **3 / 3** |
| Medium (4.9) | Gaussian σ = 0.5 | −1.30 pp | +0.45 pp | −0.0 % | **3 / 3** |
| High (1.5) | Median 3×3×3 | −2.43 pp | +0.27 pp | −0.1 % | **3 / 3** |

**Key takeaways:**
- Open porosity and tablet volume are recovered closely; the small underestimate comes from 1.5–2.5 voxel closed pores blurred near the scan resolution limit (a physical limit of CT).
- The **±10 % threshold sensitivity range contained the true porosity in every run (9 / 9)**.
- Geometric unit tests (`pytest`) also verify exact channel radii, Y-junctions, loops, isolated pockets, and the Lucas–Washburn equation to 12 digits.

<details>
<summary><strong>Detailed validation notes &amp; CNR filter calibration table</strong></summary>

- **Why the auto noise filter switches at CNR 8 and 2:** Calibrated across 10 noise levels (core porosity error in pp / false-pore share):

| Measured CNR | No filter | Gaussian σ 0.5 | Gaussian σ 0.8 | Median 3 |
|---|---|---|---|---|
| 18.8 | **−0.97 / 1.9 %** | −1.45 / 1.5 % | −2.55 / 1.7 % | −2.69 / 1.8 % |
| 11.3 | **−0.98 / 3.6 %** | −1.47 / 2.0 % | −2.56 / 1.7 % | −2.70 / 1.9 % |
| 7.2 | −0.84 / 6.3 % | **−1.47 / 2.7 %** | −2.51 / 1.9 % | −2.71 / 2.0 % |
| 5.5 | −0.53 / 11.5 % | **−1.42 / 4.2 %** | −2.51 / 2.0 % | −2.67 / 2.3 % |
| 3.8 | +0.57 / 23.1 % | **−1.24 / 6.9 %** | −2.43 / 2.5 % | −2.66 / 2.8 % |
| 3.1 | +2.63 / 37.4 % | **−0.97 / 10.0 %** | −2.30 / 3.2 % | −2.61 / 3.5 % |
| 1.7 | +3.25 / 40.8 % | −0.90 / 10.9 % | −2.28 / 3.4 % | **−2.61 / 3.7 %** |
| 1.4 | +8.09 / 59.0 % | +0.07 / 20.6 % | −2.08 / 5.1 % | **−2.53 / 5.4 %** |

- **Additional findings on the literature scans:**
  - Keeping closing radius as a physical length (**100 µm**) matches the authors' envelope within 0.6 % at any voxel size.
  - Downsampling/binning 10 µm scans to 20 µm loses ~3.8–4.0 percentage points of fine pores—prefer full-resolution low-memory mode and only compare scans at the same voxel size.
  - Default face connectivity (6-connectivity) matched the authors' open/closed split more closely than corner connectivity (26-connectivity).
  - **Region of interest & permeability check:** A 96³ synthetic blob (35.0 % true porosity at 5 µm, `--envelope full`) gave 35.5 % porosity and 1.42 darcy SNOW/OpenPNM permeability vs. 1.31 darcy on the noise-free mask.

</details>

---

## Limitations & Best Practices

Keep these six points in mind when interpreting results:

| Area | Limitation / What to do |
|---|---|
| **1. Scan resolution** | Micro-CT cannot resolve pores smaller than ~2–3 voxels (e.g. < 20–30 µm at 10 µm voxels). Expect CT porosity to be a **lower bound**. Enter tablet mass and true density (helium pycnometry) to see total vs. sub-resolution porosity. |
| **2. Threshold & filter sensitivity** | Absolute CT porosity shifts with threshold and denoising. Compare samples using **identical settings & voxel sizes**, verify the threshold visually in **Interactive Slice Calibration** (Step 4) and QC slices, and always report the **±10 % threshold sensitivity range**. |
| **3. Reconstruction artifacts** | Beam hardening (cupping) and ring artifacts are **not** corrected by `tabpore`. Correct them in your scanner's reconstruction software (e.g. NRecon) or analyse an interior ROI (`Full volume` envelope). |
| **4. Multi-phase tablets** | When dense API and lighter excipients form separate grey peaks, default Otsu may split the powders instead of air vs. solid—use **Multi-Otsu**, **ISO-50**, or **Interactive Slice Calibration** in Step 4. |
| **5. Sample holders & dense tablets** | Crop out any holder touching the tablet in Step 2 so it isn't merged into the tablet outline. In very dense tablets, connecting pores may lie below CT resolution, so treat low percolation/connectivity accordingly. |
| **6. Illustrative water model** | The 3D water-ingress model simulates capillary flow only through **resolved, rigid pores** and ignores sub-resolution pores, swelling, dissolution, gelling, cracking, air trapping, and inertia. Use it to **compare tablets scanned alike**, never as a real wetting or disintegration time (details below). |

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

---

## Command Line, Python & Technical Reference

Most users only need the browser app (`tabpore app`). Expand the sections below if you prefer scripting, batch CLI runs, ParaView/Fiji export, or development.

<details>
<summary><strong>Developer Install, Command Line (CLI) &amp; Python API</strong></summary>

### Install from source (Python 3.10+)

```bash
git clone https://github.com/Drug-Product-Tools/Tablet_uCT_scan.git tabpore
cd tabpore
pip install -e ".[viz]"        # + plotly for standalone network_3d.html
pip install -e ".[dev]"        # + pytest and OpenPNM
```

### Command line

```bash
# Browser app (runs locally on http://127.0.0.1:8765)
tabpore app                                     # options: --port, --workspace, --no-browser, --open RESULTS

# Built-in ground-truth test
tabpore demo

# Analyse one scan (whole tablet in low-memory mode)
tabpore run scans/tablet01/ -o results/tablet01 --voxel-size 5
tabpore run big_scan.tif -o results/big --voxel-size 10 --low-memory on --viewer-data

# Batch several scans into one table (optional mass & true density CSV: sample,tablet_mass_mg,true_density_g_cm3)
tabpore batch scans/*/ -o results/ --samples samples.csv

# Export and edit a YAML settings file
tabpore config -o my_settings.yaml
tabpore run scans/tablet01/ -o results/tablet01 -c my_settings.yaml
```

| Common CLI option | Purpose |
|---|---|
| `--voxel-size UM` | Voxel size in µm (required unless detected in scan metadata) |
| `--crop Z0 Z1 Y0 Y1 X0 X1` | Crop out a sample holder or empty slices |
| `--bin 2` | 2×2×2 binning on load (8× less memory, 2× larger voxels) |
| `--threshold {otsu,multiotsu,iso50,manual}` | Segmentation threshold (`--threshold-value` for manual) |
| `--denoise {auto,none,gaussian,median}` | Noise filter (`auto` chooses from measured CNR) |
| `--envelope {tablet,full}` | `full` treats the entire volume as sample (interior ROI) |
| `--low-memory {auto,on,off}` | Slab-based processing (`--memory-limit GB`, default 2 GB) |
| `--closing-radius-um 100` | Tablet outline closing ball radius in µm |
| `--network-method {streams,snow}` | 3D medial-axis channels (default) or PoreSpy SNOW network |
| `--contact-angle DEG` | Liquid contact angle for the illustrative ingress model (default 0°) |
| `--mass-mg`, `--true-density` | Compute total & sub-resolution porosity from helium pycnometry |
| `--no-network`, `--no-psd` | Skip slower steps for fast porosity checks |
| `--export-masks`, `--viewer-data` | Export calibrated TIFF masks / browser viewer data (`tabpore app --open OUT`) |

### Python API

```python
import tabpore as tp

vol, meta = tp.load_volume("scans/tablet01/", voxel_size_um=5.0)
res = tp.analyze(vol, tp.Config(threshold_method="otsu"), meta=meta)
print(res.porosity["total_percent"], res.porosity["open_percent"])
tp.save_results(res, "results/tablet01", sample="tablet01")

# Whole tablet at full resolution in low-memory mode
res = tp.run("scans/big.tif", "results/big", tp.Config(voxel_size_um=10, low_memory=True))
```

See [`examples/quickstart.py`](examples/quickstart.py) and [`examples/openpnm_permeability.py`](examples/openpnm_permeability.py) (Stokes-flow permeability on `--network-method snow` with OpenPNM).

</details>

<details>
<summary><strong>Supported Input Formats, Output Files &amp; External Viewers (ParaView / Fiji)</strong></summary>

### Supported inputs

| Format | Notes |
|---|---|
| **Folder of 2D slices** (TIFF, PNG, BMP, JPEG) | e.g. Bruker SkyScan / NRecon. Natural slice sorting; thumbnails skipped automatically; voxel size read from `.log`. |
| **Multi-page TIFF** | Including ImageJ/Fiji stacks (voxel size read from ImageJ metadata). |
| **MetaImage (`.mhd` + `.raw`, or `.mha`)** | Voxel size read from `ElementSpacing` (< 0.5 read as mm, larger as µm). |
| **Raw binary (`.raw` / `.vol`)** | Specify shape and dtype (`--raw-shape Z Y X --raw-dtype uint16`). |
| **NumPy (`.npy`)** | 3D array. |

*Zeiss `.txm` files are not read directly—export the reconstruction as a TIFF stack first.*

### Where results are saved & output structure

App runs are stored in `~/tabpore-app/runs/` (override with `--workspace` or `TABPORE_WORKSPACE`). Every run writes:

```text
results/tablet01/
├── summary.json                  all metrics, settings, metadata, package versions
├── report.md                     one-page summary with QC figures
├── profiles.csv                  axial, radial, and depth porosity profiles
├── threshold_sensitivity.csv     porosity at ±5 % and ±10 % threshold shifts
├── pore_size_distribution.csv    volume-weighted local-thickness distribution
├── figures/                      qc_histogram.png, qc_slices.png, qc_profiles.png, qc_psd.png, network_overview.png
├── network/                      channels.csv, nodes.csv, channels.vtk, ingress_uptake.csv, network_openpnm.npz, network_3d.html
├── masks/                        (with --export-masks) calibrated envelope.tif, pores.tif, open_pores.tif
└── viewer/                       data for the app's interactive Results Inspector
```

### Opening outputs in external software

- **ParaView:** Load `network/channels.vtk`, apply *Tube* (*Vary Radius → By Absolute Scalar* on `radius_um`), and colour by `open` or `arrival_s`.
- **Fiji / ImageJ / Dragonfly / Avizo:** Files in `masks/` are calibrated multi-page TIFFs (µm).
- **Standalone browser 3D:** Open `network/network_3d.html` (requires `plotly`).

</details>

<details>
<summary><strong>Development, Testing &amp; Code Layout</strong></summary>

```bash
pip install -e ".[dev]"
pytest                         # full test suite (~2 min on 2 cores)
tabpore demo --size medium     # end-to-end check against synthetic ground truth
```

- The water-model limitations section is generated from `src/tabpore/ingress_notes.py` (the single source of truth for the app, `report.md`, `summary.json`, and this README). After editing it, run `python tools/regen_readme_notes.py`.
- **Code layout (`src/tabpore/`):** `io.py` (loading/saving + slab reads), `segment.py` (denoising, thresholding, envelope), `porosity.py` (metrics), `lowmem.py` (disk-backed slab pipeline), `streams.py` (3D channel network & capillary ingress), `ingress_notes.py` (water-model assumptions & references), `_kernels.py` (Numba kernels), `network.py` (SNOW network), `visualize.py` (QC plots), `pipeline.py`, `cli.py`, `synthetic.py`, `config.py`, `viewer_data.py`, and `app/` (`server.py`, `worker.py`, `scan.py`, and `static/` containing `index.html`, `app.js`, `calibrator.js`, `view.html`, `view.js`, `app.css`, bundled three.js and fonts).

</details>

---

## References & License

<details>
<summary><strong>Method references</strong></summary>

- Felzenszwalb PF, Huttenlocher DP (2012). Distance transforms of sampled functions. *Theory of Computing.* [doi:10.4086/toc.2012.v008a019](https://doi.org/10.4086/toc.2012.v008a019)
- Ghanizadeh Tabriz A, et al. (2023). Selective laser sintered carvedilol tablets. *Pharmaceutics* 15, 2230. [doi:10.3390/pharmaceutics15092230](https://doi.org/10.3390/pharmaceutics15092230)
- Gostick JT (2017). Versatile and efficient pore network extraction method using marker-based watershed segmentation. *Physical Review E.* [doi:10.1103/PhysRevE.96.023307](https://doi.org/10.1103/PhysRevE.96.023307)
- Gostick JT, Khan ZA, Tranter TG, et al. (2019). PoreSpy: A Python toolkit for quantitative analysis of porous media images. *Journal of Open Source Software.* [doi:10.21105/joss.01296](https://doi.org/10.21105/joss.01296)
- Gostick J, Aghighi M, Hinebaugh J, et al. (2016). OpenPNM: A pore network modeling package. *Computing in Science & Engineering.* [doi:10.1109/MCSE.2016.49](https://doi.org/10.1109/MCSE.2016.49)
- Hildebrand T, Rüegsegger P (1997). A new method for the model-independent assessment of thickness in three-dimensional images. *Journal of Microscopy.* [doi:10.1046/j.1365-2818.1997.1340694.x](https://doi.org/10.1046/j.1365-2818.1997.1340694.x)
- Huber ML, et al. (2009). New international formulation for the viscosity of H₂O. *J. Phys. Chem. Ref. Data.* [doi:10.1063/1.3088050](https://doi.org/10.1063/1.3088050)
- Lee TC, Kashyap RL, Chu CN (1994). Building skeleton models via 3-D medial surface/axis thinning algorithms. *CVGIP.* [doi:10.1006/cgip.1994.1042](https://doi.org/10.1006/cgip.1994.1042)
- Lindquist WB, Lee SM, Coker DA, Jones KW, Spanne P (1996). Medial axis analysis of void structure in 3D tomographic images. *JGR: Solid Earth.* [doi:10.1029/95JB03039](https://doi.org/10.1029/95JB03039)
- Lucas R (1918). Ueber das Zeitgesetz des kapillaren Aufstiegs von Flüssigkeiten. *Kolloid-Zeitschrift.* [doi:10.1007/BF01461107](https://doi.org/10.1007/BF01461107)
- Otsu N (1979). A threshold selection method from gray-level histograms. *IEEE Trans. SMC.* [doi:10.1109/TSMC.1979.4310076](https://doi.org/10.1109/TSMC.1979.4310076)
- Vargaftik NB, Volkov BN, Voljak LD (1983). International tables of the surface tension of water. *J. Phys. Chem. Ref. Data.* [doi:10.1063/1.555688](https://doi.org/10.1063/1.555688)
- Washburn EW (1921). The dynamics of capillary flow. *Physical Review.* [doi:10.1103/PhysRev.17.273](https://doi.org/10.1103/PhysRev.17.273)

If you publish results from this package, please cite PoreSpy as well (and the SNOW paper if you use that network).

</details>

**License:** No license file is included yet. Bundled third-party assets keep their own licenses: three.js r147 & OrbitControls (MIT, `src/tabpore/app/static/vendor/three-LICENSE.txt`) and Inter / Space Grotesk fonts (SIL OFL 1.1, `src/tabpore/app/static/fonts/`).
