"""Single source of truth for ASD tablet disintegration parameters, excipient presets,
percolation reference thresholds, and formulation conversions.

The UI sliders and ``docs/asd_literature/parameters.md`` are both generated from this module.
"""

from __future__ import annotations

import math
from dataclasses import asdict, dataclass
from typing import Any


@dataclass(frozen=True)
class ParameterSpec:
    """Metadata for one adjustable simulation slider."""

    key: str
    group: str
    label: str
    symbol: str
    unit: str
    default: float
    min: float
    max: float
    step: float
    lit_range: tuple[float, float] | None
    guidance: str
    citation: str
    zero_is_off: bool = False

    def to_dict(self) -> dict[str, Any]:
        d = asdict(self)
        d["lit_range"] = list(self.lit_range) if self.lit_range is not None else None
        d["is_user_input"] = self.lit_range is None
        return d


PARAMETER_GROUPS: tuple[dict[str, str], ...] = (
    {
        "id": "polymer_gel",
        "title": "Polymer gel",
        "subtitle": "Surface gel layer kinetics & pore sealing",
    },
    {
        "id": "wetting",
        "title": "Wetting & capillarity",
        "subtitle": "Washburn/Darcy liquid ingress & sub-voxel wicking",
    },
    {
        "id": "bonding",
        "title": "Bonding & fracture",
        "subtitle": "Dry-to-wet cohesive strength & disruption stress",
    },
    {
        "id": "disintegrant",
        "title": "Superdisintegrant",
        "subtitle": "Schott swelling & Weibull disintegration force",
    },
    {
        "id": "salt",
        "title": "Salt salting-out",
        "subtitle": "Hofmeister polymer dehydration & salt dissolution",
    },
    {
        "id": "what_if",
        "title": "What-if additions",
        "subtitle": "Virtual excipient levers overlaid onto the current CT tablet",
    },
)


PARAMETERS: tuple[ParameterSpec, ...] = (
    # ── Polymer gel (user-adjustable; review gives no kinetic equation) ──────
    ParameterSpec(
        key="t_gel_s",
        group="polymer_gel",
        label="Gel onset lag",
        symbol="t_gel",
        unit="s",
        default=25.0,
        min=0.0,
        max=180.0,
        step=5.0,
        lit_range=None,
        guidance=(
            "Hydration delay before wetted ASD polymer transitions into a pore-sealing gel. "
            "Shorter lag (5–20 s) mimics fast-hydrating PVPVA/PVP; longer lag (40–90 s) mimics "
            "more hydrophobic enteric grades such as HPMCAS at acidic pH."
        ),
        citation="User input (no rate law in literature review; see docs/asd_literature/README.md §1)",
    ),
    ParameterSpec(
        key="k_gel_um_s05",
        group="polymer_gel",
        label="Gel growth constant",
        symbol="k_gel",
        unit="µm/s^0.5",
        default=3.5,
        min=0.0,
        max=20.0,
        step=0.25,
        lit_range=None,
        guidance=(
            "Diffusive gel-front growth rate in δ_gel(t) = k_gel·√(t − t_gel). "
            "Pore throats seal when δ_gel reaches their inscribed radius. "
            "Set to 0 to disable gel sealing."
        ),
        citation="User input (no kinetic equation in literature review)",
    ),
    ParameterSpec(
        key="gel_visc_ratio",
        group="polymer_gel",
        label="Gel viscosity multiplier",
        symbol="η_gel / η_w",
        unit="×",
        default=45.0,
        min=1.0,
        max=500.0,
        step=5.0,
        lit_range=(6.0, 200.0),
        guidance=(
            "Effective fluid viscosity ratio inside hydrated gel-lined pores relative to water "
            "(η_w ≈ 0.69 mPa·s at 37 °C). Low-MW HPMC (10k) sits near 6×; high-MW entangled gels "
            "can exceed 100–4000×."
        ),
        citation="Joshi (2011), PMC5448872 (HPMC 2 wt% viscosity 6–4,000 cP across M_n 10k–86k)",
    ),
    # ── Wetting & capillarity ────────────────────────────────────────────────
    ParameterSpec(
        key="contact_angle_deg",
        group="wetting",
        label="Contact angle",
        symbol="θ",
        unit="°",
        default=44.0,
        min=5.0,
        max=89.0,
        step=1.0,
        lit_range=(17.5, 86.0),
        guidance=(
            "Solid–liquid wetting angle driving Young–Laplace pressure (∝ cos θ). "
            "Literature values: PEG 2000 ~17.5°, PVPVA (VA64) ~43.8°, Soluplus ~64.0°, "
            "hydrophobic API (diosgenin) ~85.9°. Must be < 90° for spontaneous wicking."
        ),
        citation="DDDT (doi:10.2147/DDDT.S577261); Markl & Zeitler (2017), PMC5382187",
    ),
    ParameterSpec(
        key="surface_tension_mNm",
        group="wetting",
        label="Surface tension",
        symbol="γ",
        unit="mN/m",
        default=70.0,
        min=30.0,
        max=75.0,
        step=1.0,
        lit_range=(45.0, 72.8),
        guidance=(
            "Liquid–air surface tension of dissolution medium. Pure water at 37 °C is ~70.0 mN/m "
            "(72.8 mN/m at 20 °C); biorelevant or surfactant-containing media drop to 45–55 mN/m."
        ),
        citation="Markl & Zeitler (2017), PMC5382187",
    ),
    ParameterSpec(
        key="subvoxel_porosity",
        group="wetting",
        label="Sub-voxel porosity",
        symbol="ε_sub",
        unit="%",
        default=2.0,
        min=0.0,
        max=15.0,
        step=0.5,
        lit_range=(0.0, 8.0),
        guidance=(
            "Unresolved intra-particle pores below micro-CT voxel resolution (typically < 10 µm) "
            "that still allow slow background wicking through nominally solid voxels."
        ),
        citation="Markl et al. (2018); Ferdoush et al. (2023), PMC10786181",
    ),
    ParameterSpec(
        key="lubricant_theta_delta",
        group="wetting",
        label="Lubricant wetting penalty",
        symbol="Δθ_lub",
        unit="°",
        default=0.0,
        min=0.0,
        max=35.0,
        step=1.0,
        lit_range=None,
        guidance=(
            "Additional contact-angle increase from hydrophobic lubricant filming (e.g., MgSt "
            "over-blending can prolong disintegration by 2–5 min and shift transport toward m ≈ 1)."
        ),
        citation="User input (qualitative +2–5 min trend in Markl & Zeitler 2017, PMC5382187)",
    ),
    # ── Bonding & fracture ───────────────────────────────────────────────────
    ParameterSpec(
        key="dry_tensile_mpa",
        group="bonding",
        label="Dry tensile strength",
        symbol="σ_t,dry",
        unit="MPa",
        default=0.17,
        min=0.05,
        max=4.0,
        step=0.02,
        lit_range=(0.15, 2.5),
        guidance=(
            "Dry cohesive strength from diametral compression σ_t = 2F/(πDt) or Rumpf equation. "
            "Compressed ASD tablets typically target ~2.0 MPa; SLS carvedilol–VA64 exemplars range "
            "from 0.17 MPa (25% laser, 10.4 N) to 0.50–0.71 MPa (40–55% laser, 18.9–24.4 N)."
        ),
        citation="Takano et al. (2020), PMID:31794228; Ghanizadeh Tabriz et al. (2023), PMC10537056",
    ),
    ParameterSpec(
        key="wet_dry_ratio",
        group="bonding",
        label="Wet / dry strength ratio",
        symbol="σ_wet / σ_dry",
        unit="–",
        default=0.35,
        min=0.02,
        max=1.0,
        step=0.02,
        lit_range=None,
        guidance=(
            "Fraction of dry interparticle bond strength remaining after wetting breaks H-bonds "
            "and plasticizes amorphous domains. Lower values (0.05–0.20) reflect soluble/brittle "
            "bridges; higher values (0.30–0.65) reflect sintered or cohesive polymer necks."
        ),
        citation="User input (qualitative dry-to-wet weakening in Markl & Zeitler 2017)",
    ),
    ParameterSpec(
        key="asd_wet_tack_mpa",
        group="bonding",
        label="ASD gel tack adhesion",
        symbol="σ_tack",
        unit="MPa",
        default=0.12,
        min=0.0,
        max=0.8,
        step=0.02,
        lit_range=None,
        guidance=(
            "Additional viscous adhesion across hydrated ASD–ASD contacts that opposes "
            "disintegrant stress and holds gelled surface shells together."
        ),
        citation="User input (pairwise ASD–ASD wet adhesion modifier, literature review §5.3)",
    ),
    ParameterSpec(
        key="effervescent_stress_mpa",
        group="bonding",
        label="Effervescent stress",
        symbol="σ_eff",
        unit="MPa",
        default=0.0,
        min=0.0,
        max=0.6,
        step=0.02,
        lit_range=None,
        guidance=(
            "Local gas-generation disruption pressure (e.g., KHCO₃ / K₂CO₃ in acidic medium "
            "generating CO₂ micro-bubbles). Active when carbonate salt is present at low pH."
        ),
        citation="User input (qualitative KHCO₃ synergy in Hughey et al. 2013, PMID:23348153)",
    ),
    # ── Superdisintegrant ────────────────────────────────────────────────────
    ParameterSpec(
        key="swelling_ratio",
        group="disintegrant",
        label="Disintegrant swelling ratio",
        symbol="Q_max",
        unit="×",
        default=6.0,
        min=1.0,
        max=12.0,
        step=0.5,
        lit_range=(4.0, 10.0),
        guidance=(
            "Equilibrium volumetric expansion ratio of the active superdisintegrant: "
            "CCS 4–8×, SSG ~10×, XPVP minimal free swelling (operates via strain recovery)."
        ),
        citation="Markl & Zeitler (2017), PMC5382187; PMC9781198",
    ),
    ParameterSpec(
        key="tau_d_s",
        group="disintegrant",
        label="Force development time",
        symbol="τ_d",
        unit="s",
        default=45.0,
        min=5.0,
        max=300.0,
        step=5.0,
        lit_range=(15.0, 120.0),
        guidance=(
            "Characteristic Weibull time to reach 63.2% of maximum swelling force F_∞. "
            "Disintegration time correlates strongly with force rate (1/τ_d) rather than F_∞ alone."
        ),
        citation="Markl & Zeitler (2017), PMC5382187 (Weibull disintegration force kinetics)",
    ),
    ParameterSpec(
        key="sigma_swell_max_mpa",
        group="disintegrant",
        label="Peak swelling stress",
        symbol="σ_swell,∞",
        unit="MPa",
        default=0.45,
        min=0.0,
        max=2.0,
        step=0.05,
        lit_range=None,
        guidance=(
            "Effective local tensile stress generated by a fully hydrated superdisintegrant "
            "pocket at reference loading (4% w/w). Scales with disintegrant volume fraction."
        ),
        citation="User input (no universal stress value in literature review)",
    ),
    # ── Salt salting-out ─────────────────────────────────────────────────────
    ParameterSpec(
        key="salt_sensitivity",
        group="salt",
        label="Polymer salt sensitivity",
        symbol="α_salt",
        unit="–",
        default=0.75,
        min=0.0,
        max=1.5,
        step=0.05,
        lit_range=None,
        guidance=(
            "Responsiveness of the carrier polymer's gel layer to kosmotropic salting-out "
            "(1.0 = HPMC cloud-point benchmark; 0.6–0.9 = PVPVA dissolution-rate suppression; "
            "0.0 = insensitive or chaotropic salt)."
        ),
        citation="User input (HPMC cloud-point data in Joshi 2011; PVPVA in Xi et al. 2020)",
    ),
    ParameterSpec(
        key="hofmeister_slope",
        group="salt",
        label="Hofmeister cloud-point shift",
        symbol="dT_cp/dM",
        unit="°C/M",
        default=-20.6,
        min=-90.0,
        max=20.0,
        step=1.0,
        lit_range=(-86.0, 14.3),
        guidance=(
            "Salt-induced cloud-point temperature shift (HPMC reference): "
            "PO₄³⁻ −86.0, SO₄²⁻ −72.6, Cl⁻ −20.6, Br⁻ −9.2 (kosmotropic / salting-out); "
            "I⁻ +9.4, SCN⁻ +14.3 °C/M (chaotropic / salting-in)."
        ),
        citation="Joshi (2011), PMC5448872",
    ),
    ParameterSpec(
        key="salt_dissolution_rate",
        group="salt",
        label="Salt dissolution rate",
        symbol="k_salt",
        unit="µm/s",
        default=18.0,
        min=1.0,
        max=60.0,
        step=1.0,
        lit_range=None,
        guidance=(
            "Intrinsic pore-level dissolution speed of the inorganic salt. Faster dissolution "
            "(finer salt PSD) builds high local ionic strength before the ASD gel can seal pores."
        ),
        citation="User input (qualitative IDR & PSD dominance in Xi et al. 2020, PMID:32185516)",
    ),
    # ── What-if additions (for interactive exploration on the CT scan) ───────
    ParameterSpec(
        key="whatif_ccs_pct",
        group="what_if",
        label="What-if disintegrant (CCS)",
        symbol="w_CCS*",
        unit="% w/w",
        default=0.0,
        min=0.0,
        max=10.0,
        step=0.5,
        lit_range=(2.0, 5.0),
        guidance=(
            "Overlay virtual croscarmellose sodium onto the CT solid phase (homogeneously "
            "distributed) to see how swelling stress shifts the bottleneck ranking. "
            "Typical tablet range: 2–5% w/w."
        ),
        citation="Markl & Zeitler (2017), PMC5382187 (CCS typical level 2–5% w/w)",
        zero_is_off=True,
    ),
    ParameterSpec(
        key="whatif_salt_pct",
        group="what_if",
        label="What-if kosmotropic salt (KCl)",
        symbol="w_salt*",
        unit="% w/w",
        default=0.0,
        min=0.0,
        max=15.0,
        step=0.5,
        lit_range=(2.0, 10.0),
        guidance=(
            "Overlay virtual fast-dissolving kosmotropic salt into the tablet solid phase to "
            "explore salting-out gel suppression. Takano et al. rescued HPMC ASD release at ≥2% w/w."
        ),
        citation="Takano et al. (2020), PMID:31794228; Xi et al. (2020), PMID:32185516",
        zero_is_off=True,
    ),
    ParameterSpec(
        key="whatif_lactose_pct",
        group="what_if",
        label="What-if soluble filler (Lactose)",
        symbol="w_lac*",
        unit="% w/w",
        default=0.0,
        min=0.0,
        max=35.0,
        step=1.0,
        lit_range=(10.0, 30.0),
        guidance=(
            "Replace a fraction of the ASD solid phase with soluble filler (lactose) to open "
            "pore walls upon dissolution and reduce ASD volume fraction toward non-percolating levels."
        ),
        citation="Markl & Zeitler (2017), PMC5382187",
        zero_is_off=True,
    ),
)

PARAMETER_MAP: dict[str, ParameterSpec] = {p.key: p for p in PARAMETERS}

# Per-component parameter mapping: clicking a component on Setup Page 2 displays ONLY its relevant levers.
ROLE_PARAM_KEYS: dict[str, tuple[str, ...]] = {
    "asd_polymer": (
        "t_gel_s",
        "k_gel_um_s05",
        "gel_visc_ratio",
        "contact_angle_deg",
        "asd_wet_tack_mpa",
        "salt_sensitivity",
    ),
    "filler_insoluble": ("contact_angle_deg", "subvoxel_porosity"),
    "filler_soluble": ("contact_angle_deg", "wet_dry_ratio"),
    "disintegrant": ("swelling_ratio", "tau_d_s", "sigma_swell_max_mpa"),
    "salt_kosmotropic": ("hofmeister_slope", "salt_dissolution_rate"),
    "salt_effervescent": ("hofmeister_slope", "salt_dissolution_rate", "effervescent_stress_mpa"),
    "salt_chaotropic": ("hofmeister_slope", "salt_dissolution_rate"),
    "lubricant": ("lubricant_theta_delta",),
    "_tablet_medium": ("dry_tensile_mpa", "wet_dry_ratio", "surface_tension_mNm", "subvoxel_porosity"),
}


# ── Percolation reference thresholds (corrected) ─────────────────────────────
PERCOLATION_REFS: dict[str, Any] = {
    "site_sc_6": {
        "value": 0.3116,
        "label": "3D simple-cubic site percolation (6-connectivity)",
        "note": "Threshold where randomly distributed voxels of one solid phase form a spanning gel network.",
    },
    "continuum_spheres": {
        "value": 0.2895,
        "label": "3D overlapping-sphere continuum percolation",
        "note": "Relevant baseline for polydisperse spherical particles seeded by volume fraction.",
    },
    "site_sc_26": {
        "value": 0.0976,
        "label": "3D cubic 26-connectivity percolation",
        "note": "Lower bound when corner-touching gelled voxels coalesce.",
    },
    "drug_load_intragranular": {
        "value": 0.20,
        "label": "Intragranular hydrophobic drug-load percolation (~20% v/v)",
        "note": "Literature context for drug-rich surface layer transitions (not total ASD volume fraction).",
    },
    "compaction_density_note": (
        "Note: ρ_c = 0.44–0.60 reported in PMC8569717 is a Leuenberger compaction relative-density "
        "threshold, NOT the ASD phase-connectivity threshold. Connectivity is checked directly on the "
        "generated 3D voxel phase map."
    ),
}


# ── Excipient preset library (true densities, contact angles, default PSDs) ──
EXCIPIENT_PRESETS: tuple[dict[str, Any], ...] = (
    # ASD carrier polymers / binary ASDs
    {
        "id": "asd_pvpva",
        "name": "ASD · Copovidone (PVPVA / VA64)",
        "role": "asd_polymer",
        "true_density_g_cm3": 1.19,
        "contact_angle_deg": 43.8,
        "d10_um": 38.0,
        "d50_um": 81.2,
        "d90_um": 155.0,
        "cloud_point_c": None,
        "salt_sensitivity": 0.75,
        "t_gel_s": 25.0,
        "k_gel_um_s05": 3.5,
        "note": "High gelling propensity at high ASD loading; salt dissolution rate dominates over cloud point (Xi et al. 2020).",
    },
    {
        "id": "asd_hpmc",
        "name": "ASD · HPMC",
        "role": "asd_polymer",
        "true_density_g_cm3": 1.29,
        "contact_angle_deg": 55.0,
        "d10_um": 30.0,
        "d50_um": 75.0,
        "d90_um": 160.0,
        "cloud_point_c": 60.0,
        "salt_sensitivity": 1.0,
        "t_gel_s": 15.0,
        "k_gel_um_s05": 5.5,
        "note": "High water binding & strong erosion-controlling gel layer; strong Hofmeister cloud-point shift (Takano et al. 2020; Joshi 2011).",
    },
    {
        "id": "asd_soluplus",
        "name": "ASD · Soluplus",
        "role": "asd_polymer",
        "true_density_g_cm3": 1.18,
        "contact_angle_deg": 64.0,
        "d10_um": 45.0,
        "d50_um": 120.0,
        "d90_um": 240.0,
        "cloud_point_c": 40.0,
        "salt_sensitivity": 0.95,
        "t_gel_s": 20.0,
        "k_gel_um_s05": 4.2,
        "note": "Thermoreversible hydrogel near 37–40 °C; Hofmeister-sensitive, synergistic with KHCO₃ in acid (Hughey et al. 2013).",
    },
    {
        "id": "asd_hpmcas",
        "name": "ASD · HPMCAS (enteric)",
        "role": "asd_polymer",
        "true_density_g_cm3": 1.28,
        "contact_angle_deg": 72.0,
        "d10_um": 20.0,
        "d50_um": 55.0,
        "d90_um": 120.0,
        "cloud_point_c": None,
        "salt_sensitivity": 0.35,
        "t_gel_s": 60.0,
        "k_gel_um_s05": 1.8,
        "note": "More hydrophobic enteric carrier; slower hydration in acid, ionizes & dissolves at pH ≥ 5.5–6.8 (PMC4766115).",
    },
    {
        "id": "asd_pvp",
        "name": "ASD · PVP (K30)",
        "role": "asd_polymer",
        "true_density_g_cm3": 1.20,
        "contact_angle_deg": 38.0,
        "d10_um": 35.0,
        "d50_um": 85.0,
        "d90_um": 170.0,
        "cloud_point_c": None,
        "salt_sensitivity": 0.60,
        "t_gel_s": 18.0,
        "k_gel_um_s05": 3.8,
        "note": "Highly hydrophilic, deliquescent polymer prone to rapid moisture uptake and surface gelling.",
    },
    # Fillers
    {
        "id": "filler_mcc",
        "name": "Microcrystalline cellulose (MCC)",
        "role": "filler_insoluble",
        "true_density_g_cm3": 1.56,
        "contact_angle_deg": 42.0,
        "d10_um": 40.0,
        "d50_um": 100.0,
        "d90_um": 190.0,
        "note": "Plastic insoluble filler providing capillary wicking conduits.",
    },
    {
        "id": "filler_lactose",
        "name": "Lactose monohydrate",
        "role": "filler_soluble",
        "true_density_g_cm3": 1.54,
        "contact_angle_deg": 30.0,
        "d10_um": 35.0,
        "d50_um": 95.0,
        "d90_um": 185.0,
        "note": "Water-soluble filler; pore-wall dissolution enlarges flow channels and lowers breakup work.",
    },
    {
        "id": "filler_dcp",
        "name": "Dibasic calcium phosphate (DCP)",
        "role": "filler_insoluble",
        "true_density_g_cm3": 2.46,
        "contact_angle_deg": 58.0,
        "d10_um": 50.0,
        "d50_um": 140.0,
        "d90_um": 260.0,
        "note": "Dense brittle insoluble filler (2.46 g/cm³); high mass % translates to much smaller volume %.",
    },
    # Superdisintegrants
    {
        "id": "disint_ccs",
        "name": "Croscarmellose sodium (CCS)",
        "role": "disintegrant",
        "true_density_g_cm3": 1.54,
        "contact_angle_deg": 35.0,
        "d10_um": 18.0,
        "d50_um": 45.0,
        "d90_um": 110.0,
        "swelling_ratio": 6.0,
        "note": "Swelling (4–8×) + wicking + deformation; pH-dependent ionization & MgSt-sensitive.",
    },
    {
        "id": "disint_xpvp",
        "name": "Crospovidone (XPVP)",
        "role": "disintegrant",
        "true_density_g_cm3": 1.22,
        "contact_angle_deg": 40.0,
        "d10_um": 25.0,
        "d50_um": 70.0,
        "d90_um": 160.0,
        "swelling_ratio": 2.0,
        "note": "Viscoelastic strain recovery + wicking; non-gelling and less pH-sensitive.",
    },
    {
        "id": "disint_ssg",
        "name": "Sodium starch glycolate (SSG)",
        "role": "disintegrant",
        "true_density_g_cm3": 1.56,
        "contact_angle_deg": 34.0,
        "d10_um": 20.0,
        "d50_um": 42.0,
        "d90_um": 80.0,
        "swelling_ratio": 10.0,
        "note": "Extensive (~10×) omni-directional swelling; overuse or high ionic/acidic media can gel and clog pores.",
    },
    # Salts
    {
        "id": "salt_kcl",
        "name": "Potassium chloride (KCl)",
        "role": "salt_kosmotropic",
        "true_density_g_cm3": 1.98,
        "contact_angle_deg": 25.0,
        "d10_um": 20.0,
        "d50_um": 65.0,
        "d90_um": 150.0,
        "hofmeister_slope": -20.6,
        "note": "Fast-dissolving kosmotropic chloride salt (Cl⁻ slope −20.6 °C/M in HPMC).",
    },
    {
        "id": "salt_nacl",
        "name": "Sodium chloride (NaCl)",
        "role": "salt_kosmotropic",
        "true_density_g_cm3": 2.16,
        "contact_angle_deg": 25.0,
        "d10_um": 25.0,
        "d50_um": 75.0,
        "d90_um": 160.0,
        "hofmeister_slope": -20.6,
        "note": "Kosmotropic chloride salt tested in PVPVA compacts (Xi et al. 2020).",
    },
    {
        "id": "salt_na2so4",
        "name": "Sodium sulfate (Na₂SO₄)",
        "role": "salt_kosmotropic",
        "true_density_g_cm3": 2.66,
        "contact_angle_deg": 25.0,
        "d10_um": 20.0,
        "d50_um": 60.0,
        "d90_um": 140.0,
        "hofmeister_slope": -72.6,
        "note": "Strong kosmotropic sulfate anion (SO₄²⁻ slope −72.6 °C/M in HPMC).",
    },
    {
        "id": "salt_khco3",
        "name": "Potassium bicarbonate (KHCO₃)",
        "role": "salt_effervescent",
        "true_density_g_cm3": 2.17,
        "contact_angle_deg": 28.0,
        "d10_um": 25.0,
        "d50_um": 70.0,
        "d90_um": 160.0,
        "hofmeister_slope": -32.0,
        "note": "Kosmotropic salting-out + CO₂ effervescence in acidic medium (≥1% w/w in Hughey et al. 2013).",
    },
    {
        "id": "salt_ki",
        "name": "Potassium iodide (KI · chaotropic)",
        "role": "salt_chaotropic",
        "true_density_g_cm3": 3.12,
        "contact_angle_deg": 28.0,
        "d10_um": 25.0,
        "d50_um": 75.0,
        "d90_um": 160.0,
        "hofmeister_slope": 9.4,
        "note": "Chaotropic control salt (I⁻ slope +9.4 °C/M); salts-in and does NOT suppress gelation.",
    },
    # Lubricant
    {
        "id": "lub_mgst",
        "name": "Magnesium stearate (MgSt)",
        "role": "lubricant",
        "true_density_g_cm3": 1.09,
        "contact_angle_deg": 110.0,
        "d10_um": 3.0,
        "d50_um": 8.0,
        "d90_um": 18.0,
        "note": "Hydrophobic boundary lubricant; coats surfaces, raises θ, and prolongs disintegration.",
    },
)

MEDIUM_PRESETS: tuple[dict[str, Any], ...] = (
    {
        "id": "hcl_145",
        "name": "0.7% HCl · pH 1.45 (Exemplar medium)",
        "temp_c": 37.0,
        "ph": 1.45,
        "ionic_strength_m": 0.04,
        "viscosity_mpas": 0.69,
    },
    {
        "id": "hcl_01n",
        "name": "0.1 N HCl · pH 1.2 (Gastric)",
        "temp_c": 37.0,
        "ph": 1.2,
        "ionic_strength_m": 0.10,
        "viscosity_mpas": 0.69,
    },
    {
        "id": "pbs_68",
        "name": "Phosphate buffer · pH 6.8 (Intestinal)",
        "temp_c": 37.0,
        "ph": 6.8,
        "ionic_strength_m": 0.08,
        "viscosity_mpas": 0.70,
    },
    {
        "id": "water_37",
        "name": "Purified water · 37 °C",
        "temp_c": 37.0,
        "ph": 7.0,
        "ionic_strength_m": 0.0,
        "viscosity_mpas": 0.69,
    },
    {
        "id": "water_20",
        "name": "Purified water · 20 °C (Benchtop)",
        "temp_c": 20.0,
        "ph": 7.0,
        "ionic_strength_m": 0.0,
        "viscosity_mpas": 1.00,
    },
)


def weight_to_volume_fractions(components: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Convert weight percentages (w_pct) to true volume fractions using true density (ρ_t).

    φ_i = (w_i / ρ_t,i) / Σ_j (w_j / ρ_t,j)
    """
    vols = []
    for c in components:
        w = max(0.0, float(c.get("weight_pct", 0.0)))
        rho = max(0.1, float(c.get("true_density_g_cm3", 1.25)))
        vols.append(w / rho)
    total_v = sum(vols) or 1.0
    total_w = sum(max(0.0, float(c.get("weight_pct", 0.0))) for c in components) or 1.0
    out = []
    for c, v in zip(components, vols):
        w = max(0.0, float(c.get("weight_pct", 0.0)))
        psd = analyze_psd(c.get("d10_um"), c.get("d50_um"), c.get("d90_um"))
        row = dict(c)
        row["weight_norm_pct"] = round(100.0 * w / total_w, 2)
        row["volume_pct"] = round(100.0 * v / total_v, 2)
        row["volume_fraction"] = round(v / total_v, 4)
        row["psd_stats"] = psd
        out.append(row)
    return out


def analyze_psd(d10: float | None, d50: float | None, d90: float | None) -> dict[str, Any]:
    """Reconstruct log-normal PSD parameters from (D10, D50, D90) and flag asymmetry."""
    if not d10 or not d50 or not d90 or d10 <= 0 or d50 <= 0 or d90 <= 0:
        return {"valid": False, "asymmetric": False, "note": "Enter positive D10 < D50 < D90"}
    if not (d10 < d50 < d90):
        return {"valid": False, "asymmetric": True, "note": "Expected D10 < D50 < D90"}
    mu = math.log(d50)
    sigma = math.log(d90 / d10) / (2.0 * 1.28155)
    r_low = d50 / d10
    r_high = d90 / d50
    asym_ratio = max(r_low, r_high) / max(min(r_low, r_high), 1e-9)
    asymmetric = asym_ratio > 1.5
    note = (
        f"Asymmetric PSD (D50/D10={r_low:.2f} vs D90/D50={r_high:.2f}); empirical curve preferable."
        if asymmetric
        else f"Log-normal fit: μ={mu:.2f}, σ={sigma:.2f}"
    )
    return {
        "valid": True,
        "mu": round(mu, 4),
        "sigma": round(sigma, 4),
        "span": round((d90 - d10) / d50, 3),
        "asym_ratio": round(asym_ratio, 3),
        "asymmetric": asymmetric,
        "note": note,
    }


def _norm_cdf(z: float) -> float:
    return 0.5 * (1.0 + math.erf(z / math.sqrt(2.0)))


def parse_empirical_psd(raw_bins: list[dict[str, Any]]) -> dict[str, Any] | None:
    """Normalize empirical volume-weighted PSD bins ``[{"d_um": d, "vol_pct": v}, ...]``
    and extract exact cumulative D10, D50, D90 quantiles."""
    pts: list[tuple[float, float]] = []
    for row in raw_bins or []:
        if not isinstance(row, dict):
            continue
        try:
            d = float(row.get("d_um", 0.0))
            v = float(row.get("vol_pct", row.get("vol_frac", 0.0)))
        except (TypeError, ValueError):
            continue
        if d > 0 and v >= 0:
            pts.append((d, v))
    if len(pts) < 2:
        return None
    pts.sort(key=lambda x: x[0])
    tot = sum(v for _, v in pts)
    if tot <= 0:
        return None
    bins = [{"d_um": round(d, 3), "vol_frac": v / tot, "vol_pct": round(100.0 * v / tot, 3)} for d, v in pts]

    # Cumulative volume fraction for quantile interpolation
    cums = []
    acc = 0.0
    for b in bins:
        acc += b["vol_frac"]
        cums.append((b["d_um"], acc))

    def _q(target: float) -> float:
        prev_d, prev_c = cums[0][0] * 0.5, 0.0
        for d, c in cums:
            if c >= target:
                if c <= prev_c:
                    return d
                frac = (target - prev_c) / (c - prev_c)
                # Log-diameter interpolation across bin
                return math.exp(math.log(max(prev_d, 1e-3)) + frac * (math.log(d) - math.log(max(prev_d, 1e-3))))
            prev_d, prev_c = d, c
        return cums[-1][0]

    return {
        "bins": bins,
        "d10_um": round(_q(0.10), 2),
        "d50_um": round(_q(0.50), 2),
        "d90_um": round(_q(0.90), 2),
    }


def psd_volume_distribution(
    component: dict[str, Any],
    sim_voxel_um: float,
    *,
    cutoff_factor: float = 1.4,
) -> dict[str, Any]:
    """Compute continuous resolved vs. sub-voxel volume fractions from a component's
    full volume PSD (empirical laser-diffraction bins or split log-normal fit to D10/D50/D90).

    Supports simulation voxel sizes down to ``0.5 µm`` (Nyquist cutoff ``0.7 µm``).
    Particles with diameter ``d >= cutoff_factor * sim_voxel_um`` are placed as discrete
    3D spherical particles whose realized voxel volume distribution matches the volume PSD;
    finer particles ``d < cutoff_factor * sim_voxel_um`` are carried homogeneously in the
    sub-voxel effective medium.
    """
    vx_um = max(0.5, float(sim_voxel_um))
    cutoff_um = max(0.5 * float(cutoff_factor), vx_um * float(cutoff_factor))
    z90 = 1.2815515655

    def _attach_number_weights(bins_list: list[dict[str, float]]) -> list[dict[str, float]]:
        if not bins_list:
            return []
        raw_n = [b["w"] / max(b["d_um"] ** 3, 1e-6) for b in bins_list]
        n_sum = sum(raw_n) or 1.0
        return [
            {"d_um": b["d_um"], "w": b["w"], "p_num": rn / n_sum}
            for b, rn in zip(bins_list, raw_n)
        ]

    emp = parse_empirical_psd(component.get("psd_bins") or [])
    if emp is not None:
        bins = emp["bins"]
        d10, d50, d90 = emp["d10_um"], emp["d50_um"], emp["d90_um"]
        f_res = sum(b["vol_frac"] for b in bins if b["d_um"] >= cutoff_um)
        f_res = max(0.0, min(1.0, f_res))
        f_sub = 1.0 - f_res
        res_bins = [b for b in bins if b["d_um"] >= cutoff_um]
        if res_bins and f_res > 1e-6:
            r_tot = sum(b["vol_frac"] for b in res_bins) or 1.0
            res_mean = sum(b["d_um"] * (b["vol_frac"] / r_tot) for b in res_bins)
            res_sample_bins = _attach_number_weights(
                [{"d_um": b["d_um"], "w": b["vol_frac"] / r_tot} for b in res_bins]
            )
        else:
            res_mean = cutoff_um
            res_sample_bins = []
        return {
            "source": "empirical_psd",
            "d10_um": d10,
            "d50_um": d50,
            "d90_um": d90,
            "cutoff_um": round(cutoff_um, 3),
            "f_resolved": round(f_res, 4),
            "f_subvoxel": round(f_sub, 4),
            "resolved_mean_um": round(res_mean, 2),
            "resolved_bins": res_sample_bins,
        }

    # Parametric split log-normal volume distribution matching D10, D50, D90 exactly
    d50 = max(0.2, float(component.get("d50_um") or 65.0))
    d10 = float(component.get("d10_um") or (d50 * 0.45))
    d90 = float(component.get("d90_um") or (d50 * 2.0))
    d10 = max(0.1, min(d10, d50 * 0.95))
    d90 = max(d50 * 1.05, d90)

    mu = math.log(d50)
    sig_lo = max(0.05, math.log(d50 / d10) / z90)
    sig_hi = max(0.05, math.log(d90 / d50) / z90)

    ln_c = math.log(cutoff_um)
    sig_at_c = sig_lo if cutoff_um <= d50 else sig_hi
    cdf_c = _norm_cdf((ln_c - mu) / sig_at_c)
    f_sub = max(0.0, min(1.0, cdf_c))
    f_res = 1.0 - f_sub

    # Build 20-point discrete volume bins over the resolved tail [max(cutoff, D01), D99]
    res_sample_bins: list[dict[str, float]] = []
    if f_res > 0.005:
        d_lo = max(cutoff_um, math.exp(mu - 2.326 * sig_lo))
        d_hi = max(d_lo * 1.15, math.exp(mu + 2.326 * sig_hi))
        n_b = 20
        edges = [math.exp(math.log(d_lo) + (math.log(d_hi) - math.log(d_lo)) * i / n_b) for i in range(n_b + 1)]
        raw_w = []
        mids = []
        for a, b in zip(edges[:-1], edges[1:]):
            mid = math.sqrt(a * b)
            ca = _norm_cdf((math.log(a) - mu) / (sig_lo if a <= d50 else sig_hi))
            cb = _norm_cdf((math.log(b) - mu) / (sig_lo if b <= d50 else sig_hi))
            w = max(0.0, cb - ca)
            if w > 0:
                mids.append(mid)
                raw_w.append(w)
        w_sum = sum(raw_w) or 1.0
        res_sample_bins = _attach_number_weights(
            [{"d_um": round(m, 3), "w": w / w_sum} for m, w in zip(mids, raw_w)]
        )
        res_mean = sum(b["d_um"] * b["w"] for b in res_sample_bins)
    else:
        res_mean = cutoff_um

    return {
        "source": "d10_d50_d90_lognormal",
        "d10_um": round(d10, 2),
        "d50_um": round(d50, 2),
        "d90_um": round(d90, 2),
        "cutoff_um": round(cutoff_um, 3),
        "f_resolved": round(f_res, 4),
        "f_subvoxel": round(f_sub, 4),
        "resolved_mean_um": round(res_mean, 2),
        "resolved_bins": res_sample_bins,
    }


def default_parameter_values() -> dict[str, float]:
    return {p.key: p.default for p in PARAMETERS}


def render_parameters_markdown() -> str:
    """Generate docs/asd_literature/parameters.md from the live parameter registry."""
    lines = [
        "# ASD Disintegration Simulator — Parameter & Slider Registry",
        "",
        "_Auto-generated from [`src/asd_disint/parameters.py`](../../src/asd_disint/parameters.py) "
        "via `python tools/regen_asd_parameters.py`. Do not edit by hand._",
        "",
        "Parameters **with** a literature range display a shaded green band on their slider and flag "
        "in amber when moved outside. Parameters **without** a literature range are tagged **User input**.",
        "",
    ]
    by_group: dict[str, list[ParameterSpec]] = {}
    for p in PARAMETERS:
        by_group.setdefault(p.group, []).append(p)
    for g in PARAMETER_GROUPS:
        lines.append(f"## {g['title']}")
        lines.append("")
        lines.append(f"_{g['subtitle']}_")
        lines.append("")
        lines.append("| Parameter | Symbol | Unit | Default | Slider range | Literature band | Source |")
        lines.append("|---|---|---|---:|---|---|---|")
        for p in by_group.get(g["id"], []):
            band = f"{p.lit_range[0]:g} – {p.lit_range[1]:g}" if p.lit_range else "**User input**"
            lines.append(
                f"| {p.label} (`{p.key}`) | `{p.symbol}` | {p.unit} | {p.default:g} "
                f"| {p.min:g} – {p.max:g} | {band} | {p.citation} |"
            )
        lines.append("")
    lines.append("## Percolation Reference Thresholds (Corrected)")
    lines.append("")
    lines.append("| Reference | Value | Notes |")
    lines.append("|---|---:|---|")
    for k in ("site_sc_6", "continuum_spheres", "site_sc_26", "drug_load_intragranular"):
        r = PERCOLATION_REFS[k]
        lines.append(f"| {r['label']} | {r['value']:.4g} | {r['note']} |")
    lines.append("")
    lines.append(f"> {PERCOLATION_REFS['compaction_density_note']}")
    lines.append("")
    return "\n".join(lines)
