"""Through-thickness permeability of a tabpore pore network with OpenPNM.

Needs the pore-body network (SNOW), so run tabpore with ``--network-method snow``:

    tabpore run scan_folder -o results/tablet01 --network-method snow

    pip install openpnm
    python examples/openpnm_permeability.py results/tablet01

Water flows from the pores open at one face to the pores open at the other face
along the compression axis (whole tablet: surface pores in the first/last 10 % of
the thickness; region of interest: pores on the two volume faces). Pore bodies and
throats are treated as spheres-in-cuboids ("pyramids_and_cuboids" size factors),
with their inscribed diameters from the SNOW extraction.

The result is an estimate from the CT-resolved pore space only: pores and
throats below the scan resolution are missing, so a network that does not
percolate here can still let water in through finer pores.
"""

from __future__ import annotations

import argparse
import json
from pathlib import Path

import numpy as np
import pandas as pd

DARCY_M2 = 9.869233e-13


def permeability(results: Path, face_fraction: float = 0.10, dp_pa: float = 1000.0) -> dict:
    import openpnm as op
    from scipy.sparse import coo_matrix
    from scipy.sparse.csgraph import connected_components

    summary = json.loads((results / "summary.json").read_text())
    net = dict(np.load(results / "network" / "network_openpnm.npz"))
    pores = pd.read_csv(results / "network" / "pores.csv")
    vs = summary["voxel_size_um"]
    roi = summary["config"]["envelope_mode"] == "full"
    tablet = summary["tablet"]
    axis = int(np.argmax(np.abs(tablet["compression_axis_zyx"])))

    axial = pores["axial_position_um"].to_numpy()
    surface = pores["surface_pore"].to_numpy(bool)
    if roi:
        shape = summary["analysed_shape_zyx"]
        length_m = shape[axis] * vs * 1e-6
        other = [shape[k] * vs * 1e-6 for k in range(3) if k != axis]
        area_m2 = other[0] * other[1]
        L_um = shape[axis] * vs
        # pores on the two faces: the volume-equivalent sphere reaches the face
        half = pores["equivalent_diameter_um"].to_numpy() / 2
        inlet = surface & (axial - half <= 2 * vs)
        outlet = surface & (axial + half >= L_um - 2 * vs)
    else:
        L_um = tablet["thickness_mm"] * 1000.0
        length_m = L_um * 1e-6
        area_m2 = np.pi * (tablet["diameter_mm"] * 1e-3 / 2) ** 2  # face area of a round tablet
        band = face_fraction * L_um
        inlet = surface & (axial <= band)
        outlet = surface & (axial >= L_um - band)

    # keep only the clusters that join inlet and outlet; the rest carry no flow
    conns = net["throat.conns"]
    n = len(pores)
    adj = coo_matrix((np.ones(len(conns)), (conns[:, 0], conns[:, 1])), shape=(n, n))
    _, cluster = connected_components(adj, directed=False)
    spanning = np.intersect1d(np.unique(cluster[inlet]), np.unique(cluster[outlet]))
    out = {"inlet_pores": int(inlet.sum()), "outlet_pores": int(outlet.sum()),
           "spanning_clusters": int(spanning.size)}
    if spanning.size == 0:
        out.update(permeability_m2=0.0, permeability_darcy=0.0,
                   note="no CT-resolved pore path joins the two faces")
        return out

    pn = op.io.network_from_porespy(net)
    pn["pore.inlet"], pn["pore.outlet"] = inlet, outlet
    op.topotools.trim(network=pn, pores=np.flatnonzero(~np.isin(cluster, spanning)))
    pn["pore.diameter"] = pn["pore.inscribed_diameter"]
    pn["throat.diameter"] = pn["throat.inscribed_diameter"]
    pn["throat.spacing"] = pn["throat.total_length"]
    pn.add_model(propname="throat.hydraulic_size_factors",
                 model=op.models.geometry.hydraulic_size_factors.pyramids_and_cuboids)
    pn.add_model(propname="throat.diffusive_size_factors",
                 model=op.models.geometry.diffusive_size_factors.pyramids_and_cuboids)
    pn.regenerate_models()
    water = op.phase.Water(network=pn)
    water.add_model(propname="throat.hydraulic_conductance",
                    model=op.models.physics.hydraulic_conductance.generic_hydraulic)
    water.regenerate_models()

    flow = op.algorithms.StokesFlow(network=pn, phase=water)
    flow.set_value_BC(pores=pn.pores("inlet"), values=dp_pa)
    flow.set_value_BC(pores=pn.pores("outlet"), values=0.0)
    flow.run()
    q = abs(float(flow.rate(pores=pn.pores("inlet"))[0]))  # m³/s
    mu = float(np.mean(water["pore.viscosity"]))
    k = q * mu * length_m / (area_m2 * dp_pa)
    out.update(flow_m3_s=q, length_m=length_m, area_m2=area_m2, permeability_m2=k,
               permeability_darcy=k / DARCY_M2, pores_in_spanning_clusters=int(pn.Np))
    return out


def main(argv=None) -> None:
    p = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    p.add_argument("results", type=Path, help="tabpore output folder (with summary.json and network/)")
    p.add_argument("--face-fraction", type=float, default=0.10,
                   help="whole tablet: share of the thickness counted as top/bottom face")
    args = p.parse_args(argv)
    r = permeability(args.results, args.face_fraction)
    for k, v in r.items():
        print(f"{k:28s} {v:.4g}" if isinstance(v, float) else f"{k:28s} {v}")


if __name__ == "__main__":
    main()
