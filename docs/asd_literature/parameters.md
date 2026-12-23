# ASD Disintegration Simulator — Parameter & Slider Registry

_Auto-generated from [`src/asd_disint/parameters.py`](../../src/asd_disint/parameters.py) via `python tools/regen_asd_parameters.py`. Do not edit by hand._

Parameters **with** a literature range display a shaded green band on their slider and flag in amber when moved outside. Parameters **without** a literature range are tagged **User input**.

## Polymer gel

_Surface gel layer kinetics & pore sealing_

| Parameter | Symbol | Unit | Default | Slider range | Literature band | Source |
|---|---|---|---:|---|---|---|
| Gel onset lag (`t_gel_s`) | `t_gel` | s | 25 | 0 – 180 | **User input** | User input (no rate law in literature review; see docs/asd_literature/README.md §1) |
| Gel growth constant (`k_gel_um_s05`) | `k_gel` | µm/s^0.5 | 3.5 | 0 – 20 | **User input** | User input (no kinetic equation in literature review) |
| Gel viscosity multiplier (`gel_visc_ratio`) | `η_gel / η_w` | × | 45 | 1 – 500 | 6 – 200 | Joshi (2011), PMC5448872 (HPMC 2 wt% viscosity 6–4,000 cP across M_n 10k–86k) |

## Wetting & capillarity

_Washburn/Darcy liquid ingress & sub-voxel wicking_

| Parameter | Symbol | Unit | Default | Slider range | Literature band | Source |
|---|---|---|---:|---|---|---|
| Contact angle (`contact_angle_deg`) | `θ` | ° | 44 | 5 – 89 | 17.5 – 86 | DDDT (doi:10.2147/DDDT.S577261); Markl & Zeitler (2017), PMC5382187 |
| Surface tension (`surface_tension_mNm`) | `γ` | mN/m | 70 | 30 – 75 | 45 – 72.8 | Markl & Zeitler (2017), PMC5382187 |
| Sub-voxel porosity (`subvoxel_porosity`) | `ε_sub` | % | 2 | 0 – 15 | 0 – 8 | Markl et al. (2018); Ferdoush et al. (2023), PMC10786181 |
| Lubricant wetting penalty (`lubricant_theta_delta`) | `Δθ_lub` | ° | 0 | 0 – 35 | **User input** | User input (qualitative +2–5 min trend in Markl & Zeitler 2017, PMC5382187) |

## Bonding & fracture

_Dry-to-wet cohesive strength & disruption stress_

| Parameter | Symbol | Unit | Default | Slider range | Literature band | Source |
|---|---|---|---:|---|---|---|
| Dry tensile strength (`dry_tensile_mpa`) | `σ_t,dry` | MPa | 0.17 | 0.05 – 4 | 0.15 – 2.5 | Takano et al. (2020), PMID:31794228; Ghanizadeh Tabriz et al. (2023), PMC10537056 |
| Wet / dry strength ratio (`wet_dry_ratio`) | `σ_wet / σ_dry` | – | 0.35 | 0.02 – 1 | **User input** | User input (qualitative dry-to-wet weakening in Markl & Zeitler 2017) |
| ASD gel tack adhesion (`asd_wet_tack_mpa`) | `σ_tack` | MPa | 0.12 | 0 – 0.8 | **User input** | User input (pairwise ASD–ASD wet adhesion modifier, literature review §5.3) |
| Effervescent stress (`effervescent_stress_mpa`) | `σ_eff` | MPa | 0 | 0 – 0.6 | **User input** | User input (qualitative KHCO₃ synergy in Hughey et al. 2013, PMID:23348153) |

## Superdisintegrant

_Schott swelling & Weibull disintegration force_

| Parameter | Symbol | Unit | Default | Slider range | Literature band | Source |
|---|---|---|---:|---|---|---|
| Disintegrant swelling ratio (`swelling_ratio`) | `Q_max` | × | 6 | 1 – 12 | 4 – 10 | Markl & Zeitler (2017), PMC5382187; PMC9781198 |
| Force development time (`tau_d_s`) | `τ_d` | s | 45 | 5 – 300 | 15 – 120 | Markl & Zeitler (2017), PMC5382187 (Weibull disintegration force kinetics) |
| Peak swelling stress (`sigma_swell_max_mpa`) | `σ_swell,∞` | MPa | 0.45 | 0 – 2 | **User input** | User input (no universal stress value in literature review) |

## Salt salting-out

_Hofmeister polymer dehydration & salt dissolution_

| Parameter | Symbol | Unit | Default | Slider range | Literature band | Source |
|---|---|---|---:|---|---|---|
| Polymer salt sensitivity (`salt_sensitivity`) | `α_salt` | – | 0.75 | 0 – 1.5 | **User input** | User input (HPMC cloud-point data in Joshi 2011; PVPVA in Xi et al. 2020) |
| Hofmeister cloud-point shift (`hofmeister_slope`) | `dT_cp/dM` | °C/M | -20.6 | -90 – 20 | -86 – 14.3 | Joshi (2011), PMC5448872 |
| Salt dissolution rate (`salt_dissolution_rate`) | `k_salt` | µm/s | 18 | 1 – 60 | **User input** | User input (qualitative IDR & PSD dominance in Xi et al. 2020, PMID:32185516) |

## What-if additions

_Virtual excipient levers overlaid onto the current CT tablet_

| Parameter | Symbol | Unit | Default | Slider range | Literature band | Source |
|---|---|---|---:|---|---|---|
| What-if disintegrant (CCS) (`whatif_ccs_pct`) | `w_CCS*` | % w/w | 0 | 0 – 10 | 2 – 5 | Markl & Zeitler (2017), PMC5382187 (CCS typical level 2–5% w/w) |
| What-if kosmotropic salt (KCl) (`whatif_salt_pct`) | `w_salt*` | % w/w | 0 | 0 – 15 | 2 – 10 | Takano et al. (2020), PMID:31794228; Xi et al. (2020), PMID:32185516 |
| What-if soluble filler (Lactose) (`whatif_lactose_pct`) | `w_lac*` | % w/w | 0 | 0 – 35 | 10 – 30 | Markl & Zeitler (2017), PMC5382187 |

## Percolation Reference Thresholds (Corrected)

| Reference | Value | Notes |
|---|---:|---|
| 3D simple-cubic site percolation (6-connectivity) | 0.3116 | Threshold where randomly distributed voxels of one solid phase form a spanning gel network. |
| 3D overlapping-sphere continuum percolation | 0.2895 | Relevant baseline for polydisperse spherical particles seeded by volume fraction. |
| 3D cubic 26-connectivity percolation | 0.0976 | Lower bound when corner-touching gelled voxels coalesce. |
| Intragranular hydrophobic drug-load percolation (~20% v/v) | 0.2 | Literature context for drug-rich surface layer transitions (not total ASD volume fraction). |

> Note: ρ_c = 0.44–0.60 reported in PMC8569717 is a Leuenberger compaction relative-density threshold, NOT the ASD phase-connectivity threshold. Connectivity is checked directly on the generated 3D voxel phase map.
