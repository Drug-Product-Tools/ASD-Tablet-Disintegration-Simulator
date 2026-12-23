"""asd_disint: ASD tablet disintegration simulator (add-on to tabpore).

Predicts disintegration of amorphous solid dispersion (ASD) tablets on top of
tabpore's micro-CT outputs (porosity, open/closed pore network, water ingress).
"""

__version__ = "0.1.0"

from .engine import (  # noqa: E402
    assign_homogeneous_phases,
    calibrate_k_gel,
    load_or_build_ct_volume,
    load_tabpore_viewer_labels,
    preview_ct_tablet,
    simulate_disintegration,
)
from .exemplar import EXEMPLARS, extract_structure_from_tabpore_run, preview_evaluate  # noqa: E402
from .export3d import build_3d_export_zip, export_3d_bundle, reconstruct_4d_volumes  # noqa: E402
from .parameters import (  # noqa: E402
    EXCIPIENT_PRESETS,
    MEDIUM_PRESETS,
    PARAMETER_GROUPS,
    PARAMETER_MAP,
    PARAMETERS,
    PERCOLATION_REFS,
    ROLE_PARAM_KEYS,
    ParameterSpec,
    analyze_psd,
    default_parameter_values,
    parse_empirical_psd,
    psd_volume_distribution,
    render_parameters_markdown,
    weight_to_volume_fractions,
)

__all__ = [
    "__version__",
    "EXEMPLARS",
    "EXCIPIENT_PRESETS",
    "MEDIUM_PRESETS",
    "PARAMETER_GROUPS",
    "PARAMETER_MAP",
    "PARAMETERS",
    "PERCOLATION_REFS",
    "ROLE_PARAM_KEYS",
    "ParameterSpec",
    "analyze_psd",
    "assign_homogeneous_phases",
    "build_3d_export_zip",
    "calibrate_k_gel",
    "default_parameter_values",
    "export_3d_bundle",
    "extract_structure_from_tabpore_run",
    "load_or_build_ct_volume",
    "load_tabpore_viewer_labels",
    "parse_empirical_psd",
    "preview_ct_tablet",
    "preview_evaluate",
    "psd_volume_distribution",
    "reconstruct_4d_volumes",
    "render_parameters_markdown",
    "simulate_disintegration",
    "weight_to_volume_fractions",
]
