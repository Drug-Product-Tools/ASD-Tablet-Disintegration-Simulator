"""Exemplar micro-CT datasets (Ghanizadeh Tabriz et al. 2023) and UI design-preview
mechanistic surrogate.

The surrogate is intentionally labeled ``engine_mode = "design_preview"``. It implements the
literature scaling laws (Washburn/Darcy, Schott/Weibull swelling, Rumpf dry-to-wet strength,
Hofmeister salting-out, knock-out bottleneck ranking) so the interactive workbench UI can be
reviewed and iterated before replacing the backend with the full 3D micro-CT voxel CA engine.
"""

from __future__ import annotations

import math
from typing import Any

from .parameters import (
    PARAMETER_MAP,
    PERCOLATION_REFS,
    default_parameter_values,
    weight_to_volume_fractions,
)


EXEMPLARS: dict[str, dict[str, Any]] = {
    "exemplar_scan_a": {
        "id": "exemplar_scan_a",
        "name": "SLS carvedilol–PVPVA, 25% laser · Scan A (F1)",
        "short_name": "Exemplar · Scan A (25% laser)",
        "citation": "Ghanizadeh Tabriz et al., Pharmaceutics 2023, 15, 2230 (Zenodo 8284414)",
        "process": "Selective laser sintering (CO₂ laser 25%)",
        "is_exemplar": True,
        "structure": {
            "source_label": "Validation Scan A (tabpore benchmark)",
            "voxel_size_um": 10.0,
            "rve_voxels": 160,
            "diameter_mm": 10.0,
            "thickness_mm": 4.0,
            "envelope_volume_mm3": 468.92,
            "total_porosity_pct": 28.05,
            "open_porosity_pct": 21.95,
            "closed_porosity_pct": 6.10,
            "effective_radius_um": 28.5,
            "tortuosity": 1.65,
            "hardness_n": 10.4,
            "dry_tensile_mpa": 0.17,
            "bonding_note": "Sintered necks: dry tensile strength σ_t = 2F/(πDt) = 0.17 MPa from 10.4 N hardness.",
        },
        "formulation": [
            {
                "id": "asd_pvpva",
                "name": "Carvedilol–PVPVA ASD",
                "ratio_note": "3.125:96.875 w/w",
                "role": "asd_polymer",
                "polymer_type": "pvpva",
                "weight_pct": 100.0,
                "true_density_g_cm3": 1.19,
                "contact_angle_deg": 43.8,
                "d10_um": 38.0,
                "d50_um": 81.2,
                "d90_um": 155.0,
            }
        ],
        "medium": {
            "preset_id": "hcl_145",
            "name": "0.7% HCl · pH 1.45",
            "temp_c": 37.0,
            "ph": 1.45,
            "ionic_strength_m": 0.04,
            "viscosity_mpas": 0.69,
        },
        "endpoint": {"mode": "fragment_mm", "max_fragment_mm": 2.0, "detached_pct": 90.0},
        "parameter_overrides": {
            "dry_tensile_mpa": 0.17,
            "contact_angle_deg": 44.0,
            "t_gel_s": 25.0,
            "k_gel_um_s05": 3.5,
            "gel_visc_ratio": 45.0,
            "wet_dry_ratio": 0.35,
            "asd_wet_tack_mpa": 0.12,
            "salt_sensitivity": 0.75,
            "hofmeister_slope": -20.6,
            "whatif_ccs_pct": 0.0,
            "whatif_salt_pct": 0.0,
            "whatif_lactose_pct": 0.0,
        },
        "validation_note": (
            "Binary 3.125% carvedilol / 96.875% Kollidon VA64 amorphous dispersion with no disintegrant or salt. "
            "Published USP dissolution reaches ≥80% in 30 min via polymer erosion; Scan A (25% laser, higher open "
            "porosity, 10.4 N hardness) should break down faster than Scan B (40%/55% laser)."
        ),
    },
    "exemplar_scan_b": {
        "id": "exemplar_scan_b",
        "name": "SLS carvedilol–PVPVA, 40%/55% laser · Scan B (F2/F3)",
        "short_name": "Exemplar · Scan B (40%/55% laser)",
        "citation": "Ghanizadeh Tabriz et al., Pharmaceutics 2023, 15, 2230 (Zenodo 8284414)",
        "process": "Selective laser sintering (CO₂ laser 40% / 55%)",
        "is_exemplar": True,
        "structure": {
            "source_label": "Validation Scan B (tabpore benchmark)",
            "voxel_size_um": 10.0,
            "rve_voxels": 160,
            "diameter_mm": 10.0,
            "thickness_mm": 2.4,
            "envelope_volume_mm3": 452.60,
            "total_porosity_pct": 22.22,
            "open_porosity_pct": 15.79,
            "closed_porosity_pct": 6.44,
            "effective_radius_um": 19.0,
            "tortuosity": 2.05,
            "hardness_n": 18.9,
            "dry_tensile_mpa": 0.50,
            "bonding_note": "Denser sintered necks: σ_t = 0.50 MPa (F2, 18.9 N) to 0.71 MPa (F3, 24.4 N).",
        },
        "formulation": [
            {
                "id": "asd_pvpva",
                "name": "Carvedilol–PVPVA ASD",
                "ratio_note": "3.125:96.875 w/w",
                "role": "asd_polymer",
                "polymer_type": "pvpva",
                "weight_pct": 100.0,
                "true_density_g_cm3": 1.19,
                "contact_angle_deg": 43.8,
                "d10_um": 38.0,
                "d50_um": 81.2,
                "d90_um": 155.0,
            }
        ],
        "medium": {
            "preset_id": "hcl_145",
            "name": "0.7% HCl · pH 1.45",
            "temp_c": 37.0,
            "ph": 1.45,
            "ionic_strength_m": 0.04,
            "viscosity_mpas": 0.69,
        },
        "endpoint": {"mode": "fragment_mm", "max_fragment_mm": 2.0, "detached_pct": 90.0},
        "parameter_overrides": {
            "dry_tensile_mpa": 0.50,
            "contact_angle_deg": 44.0,
            "t_gel_s": 25.0,
            "k_gel_um_s05": 3.5,
            "gel_visc_ratio": 45.0,
            "wet_dry_ratio": 0.35,
            "asd_wet_tack_mpa": 0.12,
            "salt_sensitivity": 0.75,
            "hofmeister_slope": -20.6,
            "whatif_ccs_pct": 0.0,
            "whatif_salt_pct": 0.0,
            "whatif_lactose_pct": 0.0,
        },
        "validation_note": (
            "Denser sintered structure (15.8% open porosity vs 22.0% in Scan A; 3× higher dry tensile strength). "
            "Ordering check: Scan B must show stronger gel/wicking lock and slower predicted breakdown than Scan A."
        ),
    },
    "exemplar_hpmc_66": {
        "id": "exemplar_hpmc_66",
        "name": "Compressed 66% HPMC ASD + MCC + CCS + KCl + MgSt",
        "short_name": "Exemplar · 66% HPMC ASD (5-comp)",
        "citation": "Takano et al., Pharm. Res. 2020; Hofmeister salt rescue benchmark",
        "process": "Direct compression (flat-faced round tablet)",
        "is_exemplar": True,
        "structure": {
            "source_label": "Compressed HPMC ASD benchmark (5 components)",
            "voxel_size_um": 10.0,
            "rve_voxels": 160,
            "diameter_mm": 9.0,
            "thickness_mm": 3.4,
            "envelope_volume_mm3": 216.3,
            "total_porosity_pct": 19.5,
            "open_porosity_pct": 15.2,
            "closed_porosity_pct": 4.3,
            "effective_radius_um": 16.5,
            "tortuosity": 2.15,
            "hardness_n": 72.0,
            "dry_tensile_mpa": 1.50,
            "bonding_note": "Compressed ASD–MCC tablet (σ_t = 1.50 MPa) with CCS superdisintegrant and KCl salting-out excipient.",
        },
        "formulation": [
            {
                "id": "hpmc_asd",
                "name": "HPMC-AS / API ASD",
                "ratio_note": "66% drug-polymer dispersion",
                "role": "asd_polymer",
                "polymer_type": "hpmc_as",
                "weight_pct": 66.0,
                "true_density_g_cm3": 1.26,
                "contact_angle_deg": 68.0,
                "d10_um": 22.0,
                "d50_um": 55.0,
                "d90_um": 115.0,
            },
            {
                "id": "mcc",
                "name": "MCC (Avicel PH-102)",
                "role": "filler_insoluble",
                "weight_pct": 25.0,
                "true_density_g_cm3": 1.55,
                "contact_angle_deg": 38.0,
                "d10_um": 42.0,
                "d50_um": 100.0,
                "d90_um": 195.0,
            },
            {
                "id": "ccs",
                "name": "Croscarmellose Na (CCS)",
                "role": "disintegrant",
                "weight_pct": 4.0,
                "true_density_g_cm3": 1.54,
                "contact_angle_deg": 35.0,
                "d10_um": 18.0,
                "d50_um": 45.0,
                "d90_um": 110.0,
            },
            {
                "id": "kcl",
                "name": "Potassium Chloride (KCl)",
                "role": "salt_kosmotropic",
                "weight_pct": 4.0,
                "true_density_g_cm3": 1.98,
                "contact_angle_deg": 25.0,
                "d10_um": 20.0,
                "d50_um": 65.0,
                "d90_um": 150.0,
            },
            {
                "id": "mgst",
                "name": "Magnesium Stearate",
                "role": "lubricant",
                "weight_pct": 1.0,
                "true_density_g_cm3": 1.09,
                "contact_angle_deg": 115.0,
                "d10_um": 3.0,
                "d50_um": 10.0,
                "d90_um": 25.0,
            },
        ],
        "medium": {
            "preset_id": "sgf_12",
            "name": "SGF (no enzymes) · pH 1.2",
            "temp_c": 37.0,
            "ph": 1.2,
            "ionic_strength_m": 0.08,
            "viscosity_mpas": 0.69,
        },
        "endpoint": {"mode": "fragment_mm", "max_fragment_mm": 2.0, "detached_pct": 90.0},
        "parameter_overrides": {
            "dry_tensile_mpa": 1.50,
            "contact_angle_deg": 56.0,
            "lubricant_theta_delta": 10.0,
            "t_gel_s": 18.0,
            "k_gel_um_s05": 4.8,
            "gel_visc_ratio": 80.0,
            "wet_dry_ratio": 0.25,
            "asd_wet_tack_mpa": 0.16,
            "swelling_ratio": 7.0,
            "tau_d_s": 35.0,
            "sigma_swell_max_mpa": 0.65,
            "salt_sensitivity": 1.0,
            "hofmeister_slope": -20.6,
            "salt_dissolution_rate": 22.0,
            "whatif_ccs_pct": 0.0,
            "whatif_salt_pct": 0.0,
            "whatif_lactose_pct": 0.0,
        },
        "validation_note": (
            "Multi-component compressed HPMC ASD tablet (percolating ASD at 71% v/v solid) demonstrating "
            "voxel-scale homogeneous blending (10–100 µm) and Hofmeister KCl salting-out rescue of gel lock."
        ),
    },
}


def extract_structure_from_tabpore_run(run_info: dict[str, Any], summary: dict[str, Any] | None = None) -> dict[str, Any]:
    """Build a simulator CT structure descriptor from a completed tabpore run and its ``summary.json``."""
    s = summary or run_info.get("summary") or {}
    por = s.get("porosity") or {}
    tab = s.get("tablet") or s.get("geometry") or {}
    psd_lt = s.get("pore_size_local_thickness") or {}
    net = s.get("network") or {}

    diam = tab.get("diameter_mm") or tab.get("equivalent_diameter_mm") or 8.0
    thick = tab.get("height_mm") or tab.get("thickness_mm") or 3.2

    # Prefer measured open-pore bottleneck throat radius, then open channel radius, then local thickness D50/2
    bn = net.get("bottleneck_radius_um_open") or {}
    ch_open = net.get("channel_radius_um_open_length_weighted") or {}
    r_e_val = (
        bn.get("median")
        or bn.get("mean")
        or ch_open.get("median")
        or ch_open.get("mean")
        or (float(psd_lt["d50_um"]) * 0.5 if psd_lt.get("d50_um") else None)
        or (float(psd_lt["mean_thickness_um"]) * 0.5 if psd_lt.get("mean_thickness_um") else None)
    )
    r_e = max(3.0, float(r_e_val)) if r_e_val else 18.0

    tort_dict = net.get("tortuosity_link_channels") or {}
    tort_val = tort_dict.get("mean") or tort_dict.get("median") or net.get("mean_tortuosity") or 1.8
    vs = float(s.get("voxel_size_um") or 10.0)

    return {
        "run_id": run_info.get("id"),
        "has_real_ct_volume": bool(run_info.get("viewer")),
        "source_label": f"Micro-CT scan: {run_info.get('sample') or run_info.get('id')}",
        "voxel_size_um": round(vs, 2),
        "rve_voxels": 160,
        "diameter_mm": round(float(diam), 2),
        "thickness_mm": round(float(thick), 2),
        "envelope_volume_mm3": round(float(tab.get("envelope_volume_mm3") or 0.0), 2),
        "total_porosity_pct": round(float(por.get("total_percent") or 15.0), 2),
        "open_porosity_pct": round(float(por.get("open_percent") or 10.0), 2),
        "closed_porosity_pct": round(float(por.get("closed_percent") or 5.0), 2),
        "effective_radius_um": round(r_e, 1),
        "tortuosity": round(max(1.0, float(tort_val)), 2),
        "hardness_n": None,
        "dry_tensile_mpa": 1.2,
        "bonding_note": "Extracted directly from completed tabpore micro-CT scan & 3D segmented voxel volume.",
    }


def _clamp(x: float, lo: float, hi: float) -> float:
    return max(lo, min(hi, x))


def _effective_formulation(formulation: list[dict[str, Any]], params: dict[str, float]) -> list[dict[str, Any]]:
    """Apply optional what-if virtual additions on top of the base formulation."""
    rows = [dict(r) for r in formulation if float(r.get("weight_pct", 0.0)) > 0]
    if not rows:
        rows = [dict(EXEMPLARS["exemplar_scan_a"]["formulation"][0])]

    w_ccs = max(0.0, float(params.get("whatif_ccs_pct", 0.0)))
    w_salt = max(0.0, float(params.get("whatif_salt_pct", 0.0)))
    w_lac = max(0.0, float(params.get("whatif_lactose_pct", 0.0)))
    added = w_ccs + w_salt + w_lac
    if added > 0:
        scale = max(0.15, (100.0 - min(added, 85.0)) / 100.0)
        for r in rows:
            r["weight_pct"] = float(r.get("weight_pct", 0.0)) * scale
        if w_ccs > 0:
            rows.append({
                "id": "whatif_ccs",
                "name": "What-if CCS (virtual)",
                "role": "disintegrant",
                "weight_pct": w_ccs,
                "true_density_g_cm3": 1.54,
                "contact_angle_deg": 35.0,
                "d10_um": 18.0,
                "d50_um": 45.0,
                "d90_um": 110.0,
                "virtual": True,
            })
        if w_salt > 0:
            rows.append({
                "id": "whatif_salt",
                "name": "What-if KCl (virtual)",
                "role": "salt_kosmotropic",
                "weight_pct": w_salt,
                "true_density_g_cm3": 1.98,
                "contact_angle_deg": 25.0,
                "d10_um": 20.0,
                "d50_um": 65.0,
                "d90_um": 150.0,
                "virtual": True,
            })
        if w_lac > 0:
            rows.append({
                "id": "whatif_lactose",
                "name": "What-if Lactose (virtual)",
                "role": "filler_soluble",
                "weight_pct": w_lac,
                "true_density_g_cm3": 1.54,
                "contact_angle_deg": 30.0,
                "d10_um": 35.0,
                "d50_um": 95.0,
                "d90_um": 185.0,
                "virtual": True,
            })
    return weight_to_volume_fractions(rows)


def _core_surrogate(
    structure: dict[str, Any],
    eff_form: list[dict[str, Any]],
    medium: dict[str, Any],
    params: dict[str, float],
    endpoint: dict[str, Any],
    *,
    disable_gel: bool = False,
    instant_wicking: bool = False,
    zero_wet_cohesion: bool = False,
    max_swelling: bool = False,
) -> dict[str, float]:
    """Evaluate coupled time scales (wicking, gelation, cohesion, fracture) for preview & knock-out."""
    # Phase true volume fractions
    phi_asd = sum(r["volume_fraction"] for r in eff_form if r.get("role") == "asd_polymer")
    phi_disint = sum(r["volume_fraction"] for r in eff_form if r.get("role") == "disintegrant")
    phi_salt_kosmo = sum(
        r["volume_fraction"]
        for r in eff_form
        if r.get("role") in ("salt_kosmotropic", "salt_effervescent")
    )
    phi_salt_eff = sum(r["volume_fraction"] for r in eff_form if r.get("role") == "salt_effervescent")
    phi_sol = sum(r["volume_fraction"] for r in eff_form if r.get("role") == "filler_soluble")
    phi_lub = sum(r["volume_fraction"] for r in eff_form if r.get("role") == "lubricant")

    # Structural descriptors from micro-CT
    eps_open = _clamp(float(structure.get("open_porosity_pct", 15.0)) / 100.0, 0.01, 0.65)
    eps_sub = _clamp(float(params.get("subvoxel_porosity", 2.0)) / 100.0, 0.0, 0.2)
    eps_eff = eps_open + 0.35 * eps_sub
    r_e_m = _clamp(float(structure.get("effective_radius_um", 20.0)), 1.0, 200.0) * 1e-6
    tau = _clamp(float(structure.get("tortuosity", 1.8)), 1.0, 6.0)
    L_half_m = max(0.4, float(structure.get("thickness_mm", 3.0)) * 0.5) * 1e-3

    # Medium & wetting
    temp_c = float(medium.get("temp_c", 37.0))
    ph = float(medium.get("ph", 1.45))
    eta_w = (0.69e-3 if temp_c >= 30.0 else 1.00e-3) * (1.0 + 0.012 * (37.0 - temp_c))
    eta_w = _clamp(eta_w, 0.4e-3, 1.8e-3)
    gamma = _clamp(float(params.get("surface_tension_mNm", 70.0)), 20.0, 80.0) * 1e-3
    theta_deg = _clamp(
        float(params.get("contact_angle_deg", 44.0))
        + float(params.get("lubricant_theta_delta", 0.0))
        + (12.0 if phi_lub > 0.005 else 0.0),
        5.0,
        89.0,
    )
    cos_theta = max(0.015, math.cos(math.radians(theta_deg)))

    # 1) Capillary wicking timescale (modified Washburn with constrictivity & dead-end throat drag)
    # Ferdoush et al. (2023) 4D micro-CT wetting fronts span ~60–200 s across pharmaceutical tablets
    sol_boost = 1.0 + 2.8 * phi_sol
    washburn_coeff = (eps_eff / (tau ** 2.0)) * (gamma * r_e_m * cos_theta / (2.0 * eta_w)) * sol_boost
    conn_factor = (0.22 / max(eps_open, 0.03)) ** 1.45
    t_wick_base = (L_half_m ** 2) / max(washburn_coeff, 1e-13)
    t_wick = 3.0 if instant_wicking else _clamp(t_wick_base * 1800.0 * conn_factor, 20.0, 2400.0)

    # 2) Salting-out gel suppression (Hofmeister slope + salt dissolution speed + polymer salt sensitivity)
    salt_sens = _clamp(float(params.get("salt_sensitivity", 0.75)), 0.0, 1.5)
    hof_slope = float(params.get("hofmeister_slope", -20.6))
    k_salt = _clamp(float(params.get("salt_dissolution_rate", 18.0)), 1.0, 60.0)
    kosmo_power = max(0.0, -hof_slope / 25.0)  # Cl- ~0.82, SO4-- ~2.9, I- = 0
    salt_fast = (k_salt / 18.0) ** 0.5
    salt_suppression = _clamp(
        1.0 - math.exp(-18.0 * phi_salt_kosmo * salt_sens * (0.45 + 0.55 * kosmo_power) * salt_fast),
        0.0,
        0.92,
    )

    # 3) Polymer gelation & surface pore sealing
    p_c = PERCOLATION_REFS["site_sc_6"]["value"]
    percolation_amp = 1.0 if phi_asd >= p_c else max(0.12, (phi_asd / p_c) ** 2.0)
    t_gel = max(0.0, float(params.get("t_gel_s", 25.0)))
    k_gel = 0.0 if disable_gel else max(0.0, float(params.get("k_gel_um_s05", 3.5))) * (1.0 - salt_suppression)
    visc_ratio = 1.0 if disable_gel else max(1.0, float(params.get("gel_visc_ratio", 45.0))) ** (1.0 - 0.65 * salt_suppression)

    # Time to seal typical pore throat radius R_e at wetted outer surface: delta_gel = k_gel * sqrt(t - t_gel) = R_e
    if k_gel <= 1e-4 or phi_asd <= 0.02:
        t_seal = 1e6
        gel_wick_ratio = 0.0
    else:
        r_e_um = r_e_m * 1e6
        t_seal = t_gel + (r_e_um / max(k_gel * percolation_amp * 1.4, 1e-4)) ** 2
        gel_wick_ratio = t_wick / max(t_seal, 1.0)

    # Fraction of surface pores gel-blocked before core wicking finishes
    gel_lock_frac = 0.0 if disable_gel else _clamp(
        percolation_amp * (1.0 - math.exp(-1.05 * gel_wick_ratio)) * (1.0 - 0.85 * salt_suppression),
        0.0,
        0.96,
    )

    # 4) Wet cohesive strength vs swelling + effervescence stress
    sigma_dry = max(0.02, float(params.get("dry_tensile_mpa", 0.17)))
    wet_ratio = 0.02 if zero_wet_cohesion else _clamp(float(params.get("wet_dry_ratio", 0.35)), 0.02, 1.0)
    asd_tack = 0.0 if (zero_wet_cohesion or disable_gel) else (
        float(params.get("asd_wet_tack_mpa", 0.12)) * (phi_asd ** 1.5) * (1.0 - 0.7 * salt_suppression)
    )
    sol_weaken = 1.0 - 0.55 * phi_sol
    sigma_coh_wet = max(0.005, (sigma_dry * wet_ratio * sol_weaken) + asd_tack)

    # Swelling & effervescent stress (gel layer dampens stress transmission & blocks interior disintegrant)
    q_max = _clamp(float(params.get("swelling_ratio", 6.0)), 1.0, 12.0)
    tau_d = _clamp(float(params.get("tau_d_s", 45.0)), 5.0, 300.0)
    sig_sw_ref = max(0.0, float(params.get("sigma_swell_max_mpa", 0.45)))
    gel_dampen = 1.0 - 0.76 * gel_lock_frac
    if max_swelling:
        # Even strong disintegrant cannot fracture a gel-sealed dry core until water penetrates
        sigma_swell = max(1.0, sigma_coh_wet * 2.4) * max(0.24, gel_dampen)
    else:
        disint_factor = (phi_disint / 0.035) ** 0.85 if phi_disint > 0 else 0.0
        sigma_swell = sig_sw_ref * disint_factor * (q_max / 6.0) ** 0.5 * gel_dampen

    sig_eff = float(params.get("effervescent_stress_mpa", 0.0))
    if phi_salt_eff > 0 and ph < 4.5:
        sig_eff += 0.25 * (phi_salt_eff / 0.02)

    stress_margin = (sigma_swell + sig_eff) / max(sigma_coh_wet, 1e-4)

    # 5) Coupled disintegration time (fracture pathway vs slow surface erosion pathway)
    visc_drag = 1.0 + 1.55 * gel_lock_frac * math.log10(max(visc_ratio, 1.0) + 1.0)
    t_wick_eff = t_wick * visc_drag

    # Solid-fraction consolidation factor (denser tablets erode & hydrate substantially slower)
    solid_frac = 1.0 - eps_open
    consolidation = ((solid_frac / 0.78) ** 2.6) * ((0.22 / max(eps_open, 0.04)) ** 0.55)
    geom_factor = (L_half_m / 2.0e-3) ** 0.45  # weak thickness scaling vs consolidation/porosity

    if stress_margin >= 1.0:
        # Crack-driven fragmentation once water reaches interior disintegrant
        t_break = (
            t_wick_eff * 0.62
            + tau_d * (1.0 / (stress_margin ** 0.7))
            + 20.0 * (sigma_coh_wet / 0.15) * (1.0 + 2.4 * gel_lock_frac)
        )
    else:
        # Sub-critical stress: surface gel-locked erosion & water softening
        gel_barrier = 1.0 + 5.8 * gel_lock_frac * (0.6 + 0.4 * math.log10(max(visc_ratio, 1.0) + 1.0))
        coh_barrier = 1.0 + 1.8 * (sigma_coh_wet / 0.22)
        sw_assist = 1.0 / (1.0 + 0.65 * stress_margin)
        t_erode = 55.0 * geom_factor * consolidation * gel_barrier * coh_barrier * sw_assist * (1.0 - 0.45 * phi_sol)
        t_break = t_wick_eff * 0.40 + t_erode

    # Endpoint adjustment
    if endpoint.get("mode") == "detached_pct":
        target = _clamp(float(endpoint.get("detached_pct", 90.0)), 50.0, 99.0)
        t_break *= (target / 90.0) ** 1.15
    else:
        frag_mm = _clamp(float(endpoint.get("max_fragment_mm", 2.0)), 0.5, 5.0)
        t_break *= (2.0 / frag_mm) ** 0.28

    t_break = _clamp(t_break, 12.0, 7200.0)

    # Power-law wetting front exponent m (0.5 = Darcy, 1.0 = Case II gel/relaxation)
    m_exp = _clamp(0.50 + 0.44 * gel_lock_frac + (0.08 if phi_lub > 0.005 else 0.0), 0.48, 1.02)

    return {
        "t_disint_s": t_break,
        "t_wick_s": t_wick_eff,
        "t_seal_s": min(t_seal, 1e5),
        "gel_wick_ratio": gel_wick_ratio,
        "gel_lock_frac": gel_lock_frac,
        "stress_margin": stress_margin,
        "sigma_coh_wet": sigma_coh_wet,
        "sigma_swell": sigma_swell + sig_eff,
        "phi_asd": phi_asd,
        "phi_disint": phi_disint,
        "phi_salt": phi_salt_kosmo,
        "phi_sol": phi_sol,
        "salt_suppression": salt_suppression,
        "m_exponent": m_exp,
        "eps_open": eps_open,
    }


def preview_evaluate(payload: dict[str, Any]) -> dict[str, Any]:
    """Run the UI design-preview surrogate + knock-out mechanism ranking + OAT sensitivity."""
    ex_id = payload.get("exemplar_id")
    base_ex = EXEMPLARS.get(ex_id) if ex_id in EXEMPLARS else EXEMPLARS["exemplar_scan_a"]

    structure = dict(base_ex["structure"])
    if isinstance(payload.get("structure"), dict):
        structure.update({k: v for k, v in payload["structure"].items() if v is not None})

    formulation = payload.get("formulation") or base_ex["formulation"]
    medium = dict(base_ex["medium"])
    if isinstance(payload.get("medium"), dict):
        medium.update({k: v for k, v in payload["medium"].items() if v is not None})

    endpoint = dict(base_ex["endpoint"])
    if isinstance(payload.get("endpoint"), dict):
        endpoint.update({k: v for k, v in payload["endpoint"].items() if v is not None})

    params = default_parameter_values()
    params.update(base_ex.get("parameter_overrides") or {})
    if isinstance(payload.get("params"), dict):
        for k, v in payload["params"].items():
            if k in PARAMETER_MAP and v is not None:
                params[k] = float(v)

    eff_form = _effective_formulation(formulation, params)
    base = _core_surrogate(structure, eff_form, medium, params, endpoint)
    t0 = base["t_disint_s"]

    # ── Knock-out mechanism ranking (switch each bottleneck to ideal in turn) ──
    ko_gel = _core_surrogate(structure, eff_form, medium, params, endpoint, disable_gel=True)
    ko_wick = _core_surrogate(structure, eff_form, medium, params, endpoint, instant_wicking=True)
    ko_coh = _core_surrogate(structure, eff_form, medium, params, endpoint, zero_wet_cohesion=True)
    ko_sw = _core_surrogate(structure, eff_form, medium, params, endpoint, max_swelling=True)

    raw_savings = {
        "polymer_gel": max(0.0, t0 - ko_gel["t_disint_s"]),
        "capillary_wicking": max(0.0, t0 - ko_wick["t_disint_s"]),
        "wet_cohesion": max(0.0, t0 - ko_coh["t_disint_s"]),
        "swelling_stress": max(0.0, t0 - ko_sw["t_disint_s"]),
    }
    total_sav = sum(raw_savings.values()) or 1.0

    mech_meta = {
        "polymer_gel": {
            "title": "Polymer gel sealing pores",
            "color": "#9333EA",
            "desc": (
                f"Hydrated ASD ({base['phi_asd']*100:.0f}% v/v) seals ~{base['gel_lock_frac']*100:.0f}% of open "
                f"surface pores (G/W = {base['gel_wick_ratio']:.2f})."
                if base["gel_lock_frac"] > 0.2
                else "Gel sealing is largely suppressed or below percolation."
            ),
        },
        "capillary_wicking": {
            "title": "Slow capillary wicking",
            "color": "#0284C7",
            "desc": (
                f"Open porosity {structure['open_porosity_pct']:.1f}%, R_e {structure['effective_radius_um']:.0f} µm, "
                f"τ {structure['tortuosity']:.2f} govern water entry (m = {base['m_exponent']:.2f})."
            ),
        },
        "wet_cohesion": {
            "title": "High wet cohesive strength",
            "color": "#D97706",
            "desc": (
                f"Wet bond strength (~{base['sigma_coh_wet']:.2f} MPa incl. gel tack) resists breakup."
            ),
        },
        "swelling_stress": {
            "title": "Insufficient swelling / disruption stress",
            "color": "#E11D48",
            "desc": (
                f"Swelling + effervescent stress ({base['sigma_swell']:.2f} MPa) is "
                f"{'above' if base['stress_margin'] >= 1.0 else 'below'} wet cohesion "
                f"(margin {base['stress_margin']:.2f}×)."
            ),
        },
    }

    bottlenecks = []
    for k, sav in sorted(raw_savings.items(), key=lambda kv: kv[1], reverse=True):
        pct_share = round(100.0 * sav / total_sav)
        bottlenecks.append({
            "id": k,
            "title": mech_meta[k]["title"],
            "share_pct": pct_share,
            "knockout_saving_s": round(sav, 1),
            "color": mech_meta[k]["color"],
            "description": mech_meta[k]["desc"],
        })
    # Normalize rounded shares to sum cleanly to 100
    diff = 100 - sum(b["share_pct"] for b in bottlenecks)
    if bottlenecks:
        bottlenecks[0]["share_pct"] = max(0, bottlenecks[0]["share_pct"] + diff)
        bottlenecks[0]["dominant"] = True
        for b in bottlenecks[1:]:
            b["dominant"] = False

    # Regime classification
    top_id = bottlenecks[0]["id"]
    if base["gel_lock_frac"] >= 0.45 and top_id == "polymer_gel":
        regime = {"label": "Gel-locked · erosion", "tone": "purple"}
    elif base["stress_margin"] >= 1.15 and t0 <= 240.0:
        regime = {"label": "Crack-driven · rapid", "tone": "green"}
    elif top_id == "capillary_wicking":
        regime = {"label": "Wicking-limited", "tone": "blue"}
    elif top_id == "wet_cohesion":
        regime = {"label": "Cohesion-limited", "tone": "amber"}
    else:
        regime = {"label": "Swelling-limited", "tone": "rose"}

    # ── Kinetics curves (60 points from 0 to T_max) ──
    t_horizon = max(180.0, min(3600.0, math.ceil((t0 * 1.45) / 60.0) * 60.0))
    n_pts = 61
    t_arr = [round(t_horizon * i / (n_pts - 1), 1) for i in range(n_pts)]
    water_uptake = []
    gel_blocked = []
    disint_force = []
    disint_mass = []

    tau_w = max(8.0, base["t_wick_s"] * 0.55)
    t_gel = max(0.0, float(params["t_gel_s"]))
    tau_d = max(5.0, float(params["tau_d_s"]))
    has_disint = base["phi_disint"] > 1e-4

    for t in t_arr:
        # Water uptake (Washburn / anomalous power-law saturation)
        wu = 100.0 * (1.0 - math.exp(-((t / tau_w) ** base["m_exponent"])))
        # Gel-blocked surface pores %
        if t <= t_gel or base["gel_lock_frac"] <= 1e-4:
            gb = 0.0
        else:
            gb = 100.0 * base["gel_lock_frac"] * (1.0 - math.exp(-((t - t_gel) / max(15.0, base["t_seal_s"])) ** 0.75))
        # Disintegrant force development (% of peak)
        if not has_disint or t <= 0:
            df = 0.0
        else:
            df = 100.0 * (1.0 - math.exp(-((t / tau_d) ** 1.35))) * min(1.0, wu / 35.0)
        # Disintegrated mass % (sigmoidal / Weibull reaching ~90% at t0)
        shape = 2.6 if base["stress_margin"] >= 1.0 else 1.55
        scale_t = t0 / (math.log(10.0) ** (1.0 / shape))
        dm = 100.0 * (1.0 - math.exp(-((t / max(scale_t, 1.0)) ** shape)))

        water_uptake.append(round(wu, 1))
        gel_blocked.append(round(gb, 1))
        disint_force.append(round(df, 1))
        disint_mass.append(round(dm, 1))

    # ── OAT Lever sensitivity tornado ──
    levers = [
        ("k_gel_um_s05", "Gel growth rate", max(0.5, params["k_gel_um_s05"] * 0.7), min(20.0, params["k_gel_um_s05"] * 1.3 + 0.5)),
        ("open_porosity_pct", "Open porosity (CT)", max(3.0, structure["open_porosity_pct"] * 0.75), min(45.0, structure["open_porosity_pct"] * 1.25)),
        ("contact_angle_deg", "Contact angle θ", max(10.0, params["contact_angle_deg"] - 12.0), min(86.0, params["contact_angle_deg"] + 12.0)),
        ("wet_dry_ratio", "Wet/dry strength", max(0.05, params["wet_dry_ratio"] * 0.65), min(0.95, params["wet_dry_ratio"] * 1.35)),
        ("whatif_ccs_pct", "What-if CCS (+4%)", params["whatif_ccs_pct"], min(10.0, params["whatif_ccs_pct"] + 4.0)),
        ("whatif_salt_pct", "What-if KCl (+4%)", params["whatif_salt_pct"], min(15.0, params["whatif_salt_pct"] + 4.0)),
    ]
    sensitivity = []
    for key, label, lo_val, hi_val in levers:
        if key == "open_porosity_pct":
            s_lo = dict(structure, open_porosity_pct=lo_val)
            s_hi = dict(structure, open_porosity_pct=hi_val)
            t_lo = _core_surrogate(s_lo, eff_form, medium, params, endpoint)["t_disint_s"]
            t_hi = _core_surrogate(s_hi, eff_form, medium, params, endpoint)["t_disint_s"]
        else:
            p_lo = dict(params, **{key: lo_val})
            p_hi = dict(params, **{key: hi_val})
            f_lo = _effective_formulation(formulation, p_lo)
            f_hi = _effective_formulation(formulation, p_hi)
            t_lo = _core_surrogate(structure, f_lo, medium, p_lo, endpoint)["t_disint_s"]
            t_hi = _core_surrogate(structure, f_hi, medium, p_hi, endpoint)["t_disint_s"]
        # delta relative to baseline t0 in minutes
        d_fast = min(t_lo - t0, t_hi - t0, 0.0) / 60.0
        d_slow = max(t_lo - t0, t_hi - t0, 0.0) / 60.0
        sensitivity.append({
            "key": key,
            "label": label,
            "delta_fast_min": round(d_fast, 2),
            "delta_slow_min": round(d_slow, 2),
            "span_min": round(abs(d_slow - d_fast), 2),
        })
    sensitivity.sort(key=lambda r: r["span_min"], reverse=True)

    # Check which sliders are outside their literature band
    out_of_band = []
    for k, val in params.items():
        spec = PARAMETER_MAP[k]
        if spec.lit_range is not None:
            if spec.zero_is_off and abs(val) < 1e-9:
                continue
            lo, hi = spec.lit_range
            if val < lo - 1e-9 or val > hi + 1e-9:
                out_of_band.append(k)

    p_c = PERCOLATION_REFS["site_sc_6"]["value"]
    return {
        "engine_mode": "design_preview",
        "engine_notice": (
            "UI design preview using literature scaling surrogate. "
            "Full 3D micro-CT voxel CA engine will replace this solver in the next milestone."
        ),
        "structure": structure,
        "medium": medium,
        "endpoint": endpoint,
        "effective_formulation": eff_form,
        "params": params,
        "out_of_band": out_of_band,
        "bottlenecks": bottlenecks,
        "regime": regime,
        "predicted_time": {
            "median_s": round(t0, 1),
            "low_s": round(t0 * 0.68, 1),
            "high_s": round(t0 * 1.48, 1),
            "median_min": round(t0 / 60.0, 1),
            "low_min": round((t0 * 0.68) / 60.0, 1),
            "high_min": round((t0 * 1.48) / 60.0, 1),
            "calibrated": False,
        },
        "diagnostics": {
            "gel_wick_ratio": round(base["gel_wick_ratio"], 2),
            "gel_lock_pct": round(base["gel_lock_frac"] * 100.0, 1),
            "stress_margin": round(base["stress_margin"], 2),
            "wetting_exponent_m": round(base["m_exponent"], 2),
            "asd_volume_fraction": round(base["phi_asd"], 3),
            "percolation_pc": p_c,
            "asd_percolating": base["phi_asd"] >= p_c,
            "salt_suppression_pct": round(base["salt_suppression"] * 100.0, 1),
            "sigma_coh_wet_mpa": round(base["sigma_coh_wet"], 3),
            "sigma_swell_mpa": round(base["sigma_swell"], 3),
        },
        "kinetics": {
            "t_horizon_s": t_horizon,
            "t_s": t_arr,
            "water_uptake_pct": water_uptake,
            "gel_blocked_pct": gel_blocked,
            "disintegrant_force_pct": disint_force,
            "disintegrated_mass_pct": disint_mass,
        },
        "sensitivity": sensitivity,
        "voxel_preview": {
            "open_porosity": round(base["eps_open"], 3),
            "gel_lock_frac": round(base["gel_lock_frac"], 3),
            "phi_disint": round(base["phi_disint"], 3),
            "phi_salt": round(base["phi_salt"], 3),
            "stress_margin": round(base["stress_margin"], 2),
            "aspect_ratio": round(
                float(structure.get("thickness_mm", 3.5)) / max(float(structure.get("diameter_mm", 10.0)), 1.0),
                3,
            ),
            "t_disint_s": round(t0, 1),
            "t_horizon_s": t_horizon,
        },
    }
