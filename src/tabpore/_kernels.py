"""Compiled (numba) kernels: distance maps, local thickness, skeleton graphs and capillary ingress.

numba is installed with PoreSpy, which tabpore already needs. Every kernel works on plain
NumPy arrays and is checked against a slower reference implementation in the tests.
"""

from __future__ import annotations

import numpy as np
from numba import njit, prange


# ----------------------------------------------------------------------------- distance map

@njit(cache=True, parallel=True)
def edt_axis0_sq(f, out):
    """One pass of the separable squared Euclidean distance transform.

    For every column ``b`` of ``f`` (shape (n, m)): ``out[q, b] = min_p (q - p)^2 + f[p, b]``
    (Felzenszwalb & Huttenlocher, Theory of Computing 8:415, 2012). ``f`` holds squared
    distances from the other axes, +inf where a line has no background. Exact for integer
    inputs below 2^24 (float32 output).
    """
    n, m = f.shape
    for b in prange(m):
        v = np.empty(n, np.int64)
        zz = np.empty(n + 1, np.float64)
        k = -1
        for q in range(n):
            fq = np.float64(f[q, b])
            if not np.isfinite(fq):
                continue
            if k < 0:
                k = 0
                v[0] = q
                zz[0] = -np.inf
                zz[1] = np.inf
                continue
            while True:
                p = v[k]
                s = ((fq + q * q) - (np.float64(f[p, b]) + p * p)) / (2.0 * (q - p))
                if s <= zz[k]:
                    k -= 1
                else:
                    break
            k += 1
            v[k] = q
            zz[k] = s
            zz[k + 1] = np.inf
        if k < 0:
            for q in range(n):
                out[q, b] = np.inf
            continue
        j = 0
        for q in range(n):
            while zz[j + 1] < q:
                j += 1
            p = v[j]
            out[q, b] = (q - p) * (q - p) + np.float64(f[p, b])


# ----------------------------------------------------------------------------- local thickness

@njit(cache=True)
def paint_local_thickness(ridx, radii, mask, out, c0, c1):
    """Local thickness by painting maximal balls (exactly equal to the EDT-per-radius method).

    ``ridx[z, y, x]`` is the index into ascending ``radii`` of the largest radius not above the
    distance-map value (-1 for none). A voxel p gets max R(c) over centres c with
    |p - c| < R(c) (distance rounded to float32, as the distance map is). Centres whose ball
    lies inside a neighbour's ball are skipped, which cannot change any maximum. Only planes
    c0 <= z < c1 of ``out`` are written.
    """
    Z, Y, X = ridx.shape
    for z in range(Z):
        for y in range(Y):
            for x in range(X):
                k = ridx[z, y, x]
                if k < 0:
                    continue
                R = radii[k]
                dominated = False
                for dz in range(-1, 2):
                    zz = z + dz
                    if zz < 0 or zz >= Z:
                        continue
                    for dy in range(-1, 2):
                        yy = y + dy
                        if yy < 0 or yy >= Y:
                            continue
                        for dx in range(-1, 2):
                            xx = x + dx
                            if xx < 0 or xx >= X or (dz == 0 and dy == 0 and dx == 0):
                                continue
                            kk = ridx[zz, yy, xx]
                            if kk > k and radii[kk] >= R + np.sqrt(dz * dz + dy * dy + dx * dx) + 1e-9:
                                dominated = True
                                break
                        if dominated:
                            break
                    if dominated:
                        break
                if dominated:
                    continue
                rf = np.float32(R)
                h = int(np.ceil(R))
                za, zb = max(c0, z - h), min(c1, z + h + 1)
                ya, yb = max(0, y - h), min(Y, y + h + 1)
                xa, xb = max(0, x - h), min(X, x + h + 1)
                for pz in range(za, zb):
                    dz2 = (pz - z) * (pz - z)
                    for py in range(ya, yb):
                        dzy2 = dz2 + (py - y) * (py - y)
                        for px in range(xa, xb):
                            if not mask[pz, py, px]:
                                continue
                            d = np.sqrt(np.float32(dzy2 + (px - x) * (px - x)))
                            if d < R and out[pz - c0, py, px] < rf:
                                out[pz - c0, py, px] = rf


# ----------------------------------------------------------------------------- skeleton graph

@njit(cache=True)
def trace_paths(indptr, nbr, is_node, cluster, n_clusters, cap_e):
    """Split a voxel skeleton into branches.

    Voxels with exactly two skeleton neighbours are path voxels; all others are node voxels,
    grouped into ``cluster`` ids. Each branch runs from a node voxel through path voxels to a
    node voxel. Closed loops of path voxels get a new cluster id at their first voxel.
    ``cap_e`` bounds the number of branches (node-voxel adjacencies plus loops).
    Returns (cluster_a, cluster_b, path_ptr, path_vox, loop_voxels).
    """
    n = is_node.shape[0]
    visited = np.zeros(n, np.bool_)
    ea = np.empty(cap_e, np.int64)
    eb = np.empty(cap_e, np.int64)
    ptr = np.zeros(cap_e + 1, np.int64)
    pv = np.empty(n + 2 * cap_e, np.int64)
    loops = np.empty(cap_e, np.int64)
    ne = 0
    npv = 0
    nl = 0
    for u in range(n):
        if not is_node[u]:
            continue
        for k in range(indptr[u], indptr[u + 1]):
            w = nbr[k]
            if is_node[w] or visited[w]:
                continue
            pv[npv] = u
            npv += 1
            pv[npv] = w
            npv += 1
            visited[w] = True
            prev = u
            cur = w
            end = -1
            while True:
                a = nbr[indptr[cur]]
                b = nbr[indptr[cur] + 1]
                nxt = b if a == prev else a
                if a == prev and b == prev:
                    break
                pv[npv] = nxt
                npv += 1
                if is_node[nxt]:
                    end = nxt
                    break
                if visited[nxt]:
                    break
                visited[nxt] = True
                prev = cur
                cur = nxt
            ea[ne] = cluster[u]
            eb[ne] = cluster[end] if end >= 0 else cluster[u]
            ne += 1
            ptr[ne] = npv
    nc = n_clusters
    for s in range(n):
        if is_node[s] or visited[s]:
            continue
        # a closed loop without any node voxel
        visited[s] = True
        pv[npv] = s
        npv += 1
        prev = s
        cur = nbr[indptr[s]]
        while cur != s:
            pv[npv] = cur
            npv += 1
            visited[cur] = True
            a = nbr[indptr[cur]]
            b = nbr[indptr[cur] + 1]
            nxt = b if a == prev else a
            prev = cur
            cur = nxt
        pv[npv] = s
        npv += 1
        loops[nl] = s
        nl += 1
        ea[ne] = nc
        eb[ne] = nc
        nc += 1
        ne += 1
        ptr[ne] = npv
    return ea[:ne].copy(), eb[:ne].copy(), ptr[:ne + 1].copy(), pv[:npv].copy(), loops[:nl].copy()


# ----------------------------------------------------------------------------- capillary ingress

@njit(cache=True)
def _heap_push(ht, hn, size, t, node):
    i = size
    ht[i] = t
    hn[i] = node
    while i > 0:
        p = (i - 1) >> 1
        if ht[p] <= ht[i]:
            break
        ht[p], ht[i] = ht[i], ht[p]
        hn[p], hn[i] = hn[i], hn[p]
        i = p
    return size + 1


@njit(cache=True)
def _heap_pop(ht, hn, size):
    t = ht[0]
    node = hn[0]
    size -= 1
    ht[0] = ht[size]
    hn[0] = hn[size]
    i = 0
    while True:
        a = 2 * i + 1
        b = a + 1
        s = i
        if a < size and ht[a] < ht[s]:
            s = a
        if b < size and ht[b] < ht[s]:
            s = b
        if s == i:
            break
        ht[s], ht[i] = ht[i], ht[s]
        hn[s], hn[i] = hn[i], hn[s]
        i = s
    return t, node, size


@njit(cache=True)
def washburn_arrival(indptr, nbr, coords, radius_m, sources, vs_m, mu, gcos):
    """Earliest arrival of a capillary-driven liquid front along a centreline graph.

    Each step between neighbouring centreline voxels is a cylinder (mean radius r of its two
    ends, length l). A front entering it with upstream hydraulic resistance R_up advances by
    Lucas-Washburn flow through the tubes in series: crossing it takes
        t = pi r^3 R_up l / (2 gamma cos(theta)) + 2 mu l^2 / (gamma r cos(theta))
    and adds 8 mu l / (pi r^4) to the resistance. Along one unbranched tube this reproduces
    the Washburn result exactly. Flow sharing between branches is ignored (each front is fed
    by its own fastest path). Returns (time s, path length m, upstream resistance, parent).
    """
    n = radius_m.shape[0]
    T = np.full(n, np.inf)
    L = np.zeros(n)
    Rup = np.zeros(n)
    parent = np.full(n, -1, np.int64)
    cap = nbr.shape[0] + n + 1
    ht = np.empty(cap, np.float64)
    hn = np.empty(cap, np.int64)
    size = 0
    for i in range(n):
        if sources[i]:
            T[i] = 0.0
            size = _heap_push(ht, hn, size, 0.0, i)
    while size > 0:
        t, u, size = _heap_pop(ht, hn, size)
        if t > T[u]:
            continue
        for k in range(indptr[u], indptr[u + 1]):
            w = nbr[k]
            dz = coords[w, 0] - coords[u, 0]
            dy = coords[w, 1] - coords[u, 1]
            dx = coords[w, 2] - coords[u, 2]
            dl = np.sqrt(dz * dz + dy * dy + dx * dx) * vs_m
            r = 0.5 * (radius_m[u] + radius_m[w])
            tt = t + np.pi * r ** 3 * Rup[u] * dl / (2.0 * gcos) + 2.0 * mu * dl * dl / (gcos * r)
            if tt < T[w]:
                T[w] = tt
                Rup[w] = Rup[u] + 8.0 * mu * dl / (np.pi * r ** 4)
                L[w] = L[u] + dl
                parent[w] = u
                if size >= cap:
                    break
                size = _heap_push(ht, hn, size, tt, w)
    return T, L, Rup, parent


@njit(cache=True)
def accumulate_downstream(order, parent, vol):
    """Volume supplied through each node of a flow tree (like drainage area in hydrology).

    ``order`` lists nodes from last-reached to first-reached, so every node comes before its
    parent; each node passes its own volume plus everything downstream of it to its parent.
    """
    fed = vol.copy()
    for k in range(order.size):
        v = order[k]
        p = parent[v]
        if p >= 0:
            fed[p] += fed[v]
    return fed
