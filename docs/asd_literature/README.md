# ASD tablet disintegration: literature basis and modelling decisions

Source review: [Literature Review: ASD Tablet Disintegration Mechanisms, Equations & 3D Micro-CT Modeling](https://docs.google.com/document/d/1A6LL-VzoJ_GOpUDZNEgf4CpciU3QJziczxtXO1VaRPc/edit).

The full slider/parameter list (default, slider range, literature band, source) is in
[parameters.md](parameters.md). It is generated from `src/asd_disint/parameters.py`, so the app's
sliders and this table always match. Regenerate with `python tools/regen_asd_parameters.py`.

## Product decisions

| Topic | Decision |
|---|---|
| Where it lives | A "Disintegration" mode inside the tabpore app (same server, scans, design, Compare tab). |
| Structure source | CT-driven only: every simulation starts from a completed tabpore analysis. |
| First case | Exemplar = tabpore validation set, Ghanizadeh Tabriz et al. 2023 (SLS carvedilol 3.125 % / Kollidon VA64 96.875 %, amorphous). |
| Uncertain parameters | Exposed as sliders. Each shows a literature band where one exists; otherwise it is marked **user input**. |
| Results emphasis | Mechanism/bottleneck ranking first; predicted time second, as an uncalibrated range. |

## Modelling decisions for the gaps in the review

1. **Gel layer kinetics: user parameters.** The review gives no rate law, so gel growth is driven by
   two adjustable parameters: onset lag `t_gel` and growth constant `k_gel`. The gel thickness behind a
   wetted pore wall is δ_gel(t) = k_gel · √(t − t_gel). A pore throat is sealed when δ_gel ≥ its
   inscribed radius. Open gel-lined pores conduct with viscosity η_w · `gel_visc_ratio`.
2. **Percolation: corrected thresholds.** ρ_c = 0.44–0.60 (PMC8569717) is a *compaction relative-density*
   threshold, so it is **not** used for phase connectivity. ASD-phase connectivity is **computed directly**
   on the generated phase map (spanning-cluster test with the same connectivity as tabpore). The reference
   values shown in the UI are: 3D simple-cubic site percolation p_c ≈ 0.3116 (6-connectivity),
   ≈ 0.0976 (26-connectivity), and ≈ 0.2895 for overlapping spheres (continuum).
   The ~20 % v/v drug-load threshold and the ~35 % lumefantrine–PVPVA limit stay as literature context
   for *drug-rich* domain percolation.
3. **Phase identity: homogeneity assumption.** Micro-CT separates pore from solid only. Solid voxels are
   assigned to components at random in proportion to their **true volume fractions**
   φ_i = (w_i/ρ_t,i) / Σ_j (w_j/ρ_t,j). Particles are seeded as voxel clusters sized from each
   component's PSD (log-normal from D10/D50/D90, volume-weighted), with a fixed random seed. Optional
   clustering can be added later. Any component whose location is unknown is spread homogeneously.
4. **Salt effect: user parameter per polymer.** The Hofmeister cloud-point slopes (°C/M) are HPMC data
   (Joshi 2011) and are used as the literature default for HPMC. Every polymer gets a
   `salt_sensitivity` multiplier (0 = no salting-out response, 1 = HPMC-like). PVPVA has no practical
   cloud point, so its effect acts on gel growth (k_gel is scaled down by the local salting-out factor),
   matching Xi et al. 2020, where salt dissolution rate dominated.
5. **Unquantified terms: arbitrary user inputs.** Wet/dry bond strength ratio, effervescent stress,
   lubricant contact-angle penalty, the ASD–ASD gel-tack modifier and the disintegrant force constants
   are sliders with neutral defaults and no literature band. The UI labels them "user input".
6. **Endpoint: user choice.** Default: no connected solid fragment larger than 2 mm (USP ⟨701⟩ basket
   mesh ≈ 1.8–2.2 mm). Alternative: a chosen percentage of solid mass detached.

## Exemplar facts (Ghanizadeh Tabriz et al., Pharmaceutics 2023, 15, 2230)

| | Scan A (F1) | Scan B (F2 / F3) |
|---|---|---|
| Formulation | 3.125 % carvedilol / 96.875 % VA64 | same |
| Laser intensity | 25 % | 40 % / 55 % |
| Tablet | 10 mm × 4.0 mm, 100 mg | 10 mm × 2.4 / 2.2 mm |
| Hardness → σ_t = 2F/(πDt) | 10.4 N → 0.17 MPa | 18.9 / 24.4 N → 0.50 / 0.71 MPa |
| tabpore porosity | 28.05 % total, 21.95 % open | 22.22 % total, 15.79 % open |
| Blend PSD | mean 81.2 µm | same |
| Medium | 900 mL pH 1.45 HCl, 37 °C, paddle 50 rpm | same |

No disintegration time was reported. The first validation target is ordering (A faster than B).
