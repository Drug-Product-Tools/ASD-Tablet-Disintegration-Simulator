"""asd_disint: ASD tablet disintegration simulator (add-on to tabpore).

Predicts disintegration of amorphous solid dispersion (ASD) tablets on top of
tabpore's micro-CT outputs (porosity, open/closed pore network, water ingress).
"""

__version__ = "0.1.0"

from .exemplar import EXEMPLARS, extract_structure_from_tabpore_run, preview_evaluate  # noqa: E402
from .parameters import (  # noqa: E402
    EXCIPIENT_PRESETS,
    MEDIUM_PRESETS,
    PARAMETER_GROUPS,
    PARAMETER_MAP,
    PARAMETERS,
    PERCOLATION_REFS,
    ParameterSpec,
    analyze_psd,
    default_parameter_values,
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
    "ParameterSpec",
    "analyze_psd",
    "default_parameter_values",
    "extract_structure_from_tabpore_run",
    "preview_evaluate",
    "render_parameters_markdown",
    "weight_to_volume_fractions",
]
