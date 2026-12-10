#!/usr/bin/env python3
"""Import an IAI slider actuator STL (e.g. from CADENAS 3Dfindit) into a description package.

The input is one STL file of the whole actuator (body, motor and slider). The script

  1. converts it to metres (millimetre input is detected automatically),
  2. splits off the slider: the flat separate piece sitting on top of the body,
  3. moves both parts into the frame convention of the IAI description packages:
       base_link origin on the bottom mounting face, centred across the body width,
       below the slider centre at the home position (motor end);
       +X in the travel direction (away from the motor), +Z up,
  4. writes the visual meshes <output>/visual/base_link.stl and <output>/visual/link_1.stl,
  5. prints the flange height, the body extents and collision boxes (a few boxes along the base,
     one box for the slider) as <collision> elements.

To create or update a whole description package, use generate.py, which uses these functions.

Example:
  ros2 run iai_resources import_mesh.py "RCP6-SA6C-WA-42P-6-150-P3-P-B-CJB(00).stl" \\
      src/iai_rcp6_sa6c_42p_6_150_description/meshes --stroke 0.150
"""
import argparse
import os
import struct
import sys

import numpy as np

AXES = {'x': 0, 'y': 1, 'z': 2}


# ---------------------------------------------------------------- STL I/O
def load_stl(path):
    """Return the triangles of an ASCII or binary STL as an (N, 3, 3) array."""
    with open(path, 'rb') as f:
        data = f.read()
    if data[:5].lower() == b'solid' and b'facet' in data[:1000]:
        verts = [line.split()[1:4] for line in data.decode(errors='ignore').splitlines()
                 if line.lstrip().startswith('vertex')]
        return np.array(verts, dtype=np.float64).reshape(-1, 3, 3)
    n = struct.unpack('<I', data[80:84])[0]
    rec = np.dtype([('n', '<f4', 3), ('v', '<f4', (3, 3)), ('a', '<u2')])
    return np.frombuffer(data, dtype=rec, count=n, offset=84)['v'].astype(np.float64)


def save_stl(path, tris, header=b'iai_resources import_mesh'):
    """Write triangles as a binary STL."""
    nrm = np.cross(tris[:, 1] - tris[:, 0], tris[:, 2] - tris[:, 0])
    length = np.linalg.norm(nrm, axis=1, keepdims=True)
    nrm = np.divide(nrm, length, out=np.zeros_like(nrm), where=length > 0)
    rec = np.dtype([('n', '<f4', 3), ('v', '<f4', (3, 3)), ('a', '<u2')])
    arr = np.zeros(len(tris), dtype=rec)
    arr['n'] = nrm
    arr['v'] = tris
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, 'wb') as f:
        f.write(header.ljust(80, b' ')[:80])
        f.write(struct.pack('<I', len(tris)))
        f.write(arr.tobytes())


# ---------------------------------------------------------------- geometry
class Part:
    def __init__(self, tris):
        self.tris = tris
        pts = tris.reshape(-1, 3)
        self.min = pts.min(0)
        self.max = pts.max(0)
        self.ext = self.max - self.min
        self.centre = (self.min + self.max) / 2


def connected_labels(n, a, b):
    """Label of the connected component of each of n nodes, given the edges a[i]-b[i]: the smallest node
    index in the component. Union-find with vectorised hooking and pointer jumping (numpy only, so that
    the script also runs in the browser without scipy)."""
    parent = np.arange(n)
    while True:
        pa, pb = parent[a], parent[b]  # roots, since parent is fully compressed here
        diff = pa != pb
        if not diff.any():
            return parent
        lo, hi = np.minimum(pa[diff], pb[diff]), np.maximum(pa[diff], pb[diff])
        np.minimum.at(parent, hi, lo)  # hook the larger root under the smaller one
        while True:  # compress: point every node to its root
            grand = parent[parent]
            if np.array_equal(grand, parent):
                break
            parent = grand


def split_components(tris, decimals=6):
    """Split triangles into connected pieces (shared vertices)."""
    verts = np.round(tris.reshape(-1, 3), decimals)
    _, inv = np.unique(verts, axis=0, return_inverse=True)
    faces = inv.reshape(-1, 3)
    edges = np.concatenate([faces[:, [0, 1]], faces[:, [1, 2]], faces[:, [2, 0]]])
    label = connected_labels(inv.max() + 1, edges[:, 0], edges[:, 1])
    face_label = label[faces[:, 0]]
    return [Part(tris[face_label == c]) for c in np.unique(face_label)]


def centre_below(body, slider, up, travel):
    """Centre height of the body along the slider's length (not of the whole body, which may carry a motor
    on top or below at one end)."""
    pts = body.tris.reshape(-1, 3)
    below = pts[(pts[:, travel] >= slider.min[travel]) & (pts[:, travel] <= slider.max[travel]), up]
    return (below.min() + below.max()) / 2 if len(below) else body.centre[up]


def find_slider(parts, up, travel, tol):
    """The slider is the flat piece lying within the footprint of another piece, in its upper half.

    "Upper half" is measured on the part of the body below the slider, so that a motor mounted on top of
    the body at one end (e.g. RCP5-BA6) does not count.
    """
    width = 3 - up - travel
    candidates = []
    for c in parts:
        flat = c.ext[up] < 0.5 * min(c.ext[travel], c.ext[width])
        if not flat:
            continue
        for b in parts:
            if b is c:
                continue
            inside = all(c.min[a] >= b.min[a] - tol and c.max[a] <= b.max[a] + tol for a in (travel, width))
            if not inside:
                continue
            on_top = c.min[up] > centre_below(b, c, up, travel)
            if inside and on_top:
                candidates.append((c.ext[travel] * c.ext[width], c, b))
                break
    if not candidates:
        return None, None
    candidates.sort(key=lambda x: -x[0])
    return candidates[0][1], candidates[0][2]


def bottom_plane(tris, up, sign, min_share=0.25):
    """Lowest large face pointing down: the mounting surface (ignores e.g. a cable exit below the body)."""
    nrm = np.cross(tris[:, 1] - tris[:, 0], tris[:, 2] - tris[:, 0])
    area = np.linalg.norm(nrm, axis=1) / 2
    unit = nrm / np.maximum(np.linalg.norm(nrm, axis=1, keepdims=True), 1e-15)
    down = unit[:, up] * sign < -0.99
    level = np.round(tris[down][:, :, up].mean(1) * sign, 4)
    levels, inv = np.unique(level, return_inverse=True)
    level_area = np.bincount(inv, weights=area[down])
    big = levels[level_area >= min_share * level_area.max()]
    return big.min() * sign


def slab_points(tris, lo, hi):
    """Points of the triangles clipped to lo <= x <= hi: vertices inside plus edge crossings."""
    pts = tris.reshape(-1, 3)
    inside = pts[(pts[:, 0] >= lo) & (pts[:, 0] <= hi)]
    a = tris.reshape(-1, 3)
    b = tris[:, [1, 2, 0]].reshape(-1, 3)
    cross = [inside]
    for c in (lo, hi):
        m = (a[:, 0] - c) * (b[:, 0] - c) < 0
        s = (c - a[m, 0]) / (b[m, 0] - a[m, 0])
        cross.append(a[m] + s[:, None] * (b[m] - a[m]))
    return np.concatenate(cross)


def fit_boxes(tris, slab, tol, min_len):
    """Axis-aligned boxes along X that enclose the mesh.

    The mesh is cut into slices of length `slab`; consecutive slices whose Y/Z outline differs by at
    most `tol` are merged into one box. Boxes shorter than `min_len` are merged into the neighbour with
    the most similar outline (union, so the result always encloses the mesh).
    Returns a list of (centre, size).
    """
    x_min, x_max = tris[:, :, 0].min(), tris[:, :, 0].max()
    n = max(1, int(np.ceil((x_max - x_min) / slab)))
    edges = np.linspace(x_min, x_max, n + 1)
    slices = []  # [x_lo, x_hi, y_min, z_min, y_max, z_max]
    for lo, hi in zip(edges[:-1], edges[1:]):
        sel = tris[(tris[:, :, 0].max(1) >= lo) & (tris[:, :, 0].min(1) <= hi)]
        pts = slab_points(sel, lo, hi)
        if len(pts):
            slices.append([lo, hi, *pts[:, 1:].min(0), *pts[:, 1:].max(0)])

    def union(a, b):
        return [min(a[0], b[0]), max(a[1], b[1]), min(a[2], b[2]), min(a[3], b[3]), max(a[4], b[4]), max(a[5], b[5])]

    def outline_diff(a, b):
        return max(abs(a[k] - b[k]) for k in (2, 3, 4, 5))

    groups = [slices[0]]
    for sl in slices[1:]:
        if outline_diff(sl, groups[-1]) <= tol:
            groups[-1] = union(groups[-1], sl)
        else:
            groups.append(sl)
    while len(groups) > 1:
        lengths = [g[1] - g[0] for g in groups]
        i = int(np.argmin(lengths))
        if lengths[i] >= min_len:
            break
        j = min((k for k in (i - 1, i + 1) if 0 <= k < len(groups)), key=lambda k: outline_diff(groups[i], groups[k]))
        groups[min(i, j)] = union(groups[i], groups[j])
        del groups[max(i, j)]
    return [(np.array([(g[0] + g[1]) / 2, (g[2] + g[4]) / 2, (g[3] + g[5]) / 2]),
             np.array([g[1] - g[0], g[4] - g[2], g[5] - g[3]])) for g in groups]


def collision_xml(boxes, indent):
    out = []
    for c, size in boxes:
        out += [f'{indent}<collision>',
                f'{indent}  <origin xyz="{c[0]:.4f} {c[1]:.4f} {c[2]:.4f}" rpy="0 0 0"/>',
                f'{indent}  <geometry>',
                f'{indent}    <box size="{size[0]:.4f} {size[1]:.4f} {size[2]:.4f}"/>',
                f'{indent}  </geometry>',
                f'{indent}</collision>']
    return '\n'.join(out)


# ---------------------------------------------------------------- library
def import_stl(path, up='y', scale=None, motor_end=None, log=print):
    """Read an actuator STL and return (base, slider) triangles in the base_link frame."""
    tris = load_stl(path)
    ext = np.ptp(tris.reshape(-1, 3), axis=0)
    scale = scale if scale else (0.001 if ext.max() > 5 else 1.0)
    tris = tris * scale
    tol = 0.002
    log(f'read {len(tris)} triangles from {os.path.basename(path)}, scale {scale:g} -> size {np.round(ext * scale, 4)} m')

    up = AXES[up]
    ext = np.ptp(tris.reshape(-1, 3), axis=0)
    travel = int(np.argmax(np.where(np.arange(3) == up, -1, ext)))
    width = 3 - up - travel

    parts = split_components(tris)
    slider, body = find_slider(parts, up, travel, tol)
    if slider is None:
        raise ValueError(f'found {len(parts)} separate piece(s), but none is a slider lying on top of the body. '
                         'Check the up axis, or the slider may be merged with the body in this file.')
    base = np.concatenate([p.tris for p in parts if p is not slider])
    log(f'{len(parts)} pieces; slider: {len(slider.tris)} triangles, '
        f'{slider.ext[travel] * 1000:.1f} x {slider.ext[width] * 1000:.1f} x {slider.ext[up] * 1000:.1f} mm')

    # new axes: +X away from the motor end, +Z up (towards the slider)
    z_dir = np.eye(3)[up] * (1 if slider.centre[up] > centre_below(body, slider, up, travel) else -1)
    base_pts = base.reshape(-1, 3)
    if motor_end:
        motor_at_max = motor_end == 'max'
    else:
        # the motor housing is the tallest part of the base
        top = base_pts[np.argmax(base_pts[:, up] * z_dir[up])]
        motor_at_max = top[travel] > slider.centre[travel]
    log(f'motor end at the {"max" if motor_at_max else "min"} end of the input {"xyz"[travel]} axis')
    x_dir = np.eye(3)[travel] * (-1 if motor_at_max else 1)
    y_dir = np.cross(z_dir, x_dir)
    R = np.vstack([x_dir, y_dir, z_dir])  # rows: new axes expressed in input coordinates

    origin = slider.centre.copy()
    origin[width] = (body.min[width] + body.max[width]) / 2
    origin[up] = bottom_plane(base, up, z_dir[up])
    return (base - origin) @ R.T, (slider.tris - origin) @ R.T


def describe(base, slider, slab=0.005, box_tol=0.003, min_box=0.015):
    """Values for the description package, from the meshes in the base_link frame."""
    b_min, b_max = base.reshape(-1, 3).min(0), base.reshape(-1, 3).max(0)
    s_min, s_max = slider.reshape(-1, 3).min(0), slider.reshape(-1, 3).max(0)
    base_boxes = fit_boxes(base, slab, box_tol, min_box)
    return {
        # body width: of the longest box, so that e.g. a cable exit on the side does not count
        'width': float(max(base_boxes, key=lambda b: b[1][0])[1][1]),
        'flange_z': float(s_max[2]),
        'slider_x_max': float(s_max[0]),
        'base_min': b_min.tolist(),
        'base_max': b_max.tolist(),
        'base_boxes': base_boxes,
        'slider_boxes': fit_boxes(slider, slab, box_tol, np.inf),  # one box
    }


def stroke_margin(info, stroke):
    """Distance between the slider at full stroke and the end of the body (negative: slider leaves the body)."""
    return info['base_max'][0] - (stroke + info['slider_x_max'])


def write_meshes(output, base, slider):
    save_stl(os.path.join(output, 'visual', 'base_link.stl'), base)
    save_stl(os.path.join(output, 'visual', 'link_1.stl'), slider)


# ---------------------------------------------------------------- command line
def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument('stl', help='STL of the whole actuator')
    ap.add_argument('output', help='meshes directory of the description package')
    ap.add_argument('--up', default='y', choices='xyz',
                    help='up axis of the input file (default: y, as in IAI / 3Dfindit downloads)')
    ap.add_argument('--scale', type=float, default=None,
                    help='scale to metres (default: 0.001 if the model is larger than 5 units, else 1)')
    ap.add_argument('--motor-end', choices=('min', 'max'), default=None,
                    help='end of the input travel axis where the motor is (default: side of the tallest part)')
    ap.add_argument('--stroke', type=float, default=None, help='stroke in metres, to check the slider travel')
    ap.add_argument('--slab', type=float, default=0.005,
                    help='slice length for fitting the collision boxes in metres (default: 0.005)')
    ap.add_argument('--box-tol', type=float, default=0.003,
                    help='slices whose outline differs by less than this share a box, in metres (default: 0.003)')
    ap.add_argument('--min-box', type=float, default=0.015,
                    help='shorter boxes are merged into a neighbour, in metres (default: 0.015)')
    ap.add_argument('--force', action='store_true', help='overwrite existing meshes')
    args = ap.parse_args(argv)

    try:
        base, slider = import_stl(args.stl, args.up, args.scale, args.motor_end)
    except ValueError as e:
        sys.exit(f'error: {e}')
    existing = [f for f in ('visual/base_link.stl', 'visual/link_1.stl') if os.path.exists(os.path.join(args.output, f))]
    if existing and not args.force:
        sys.exit(f'error: {", ".join(existing)} already exist in {args.output} (use --force to overwrite)')
    write_meshes(args.output, base, slider)
    info = describe(base, slider, args.slab, args.box_tol, args.min_box)

    print(f'wrote meshes to {args.output}')
    print(f'  flange height (slider top above base_link): {info["flange_z"]:.4f} m')
    print(f'  body from x = {info["base_min"][0]:.4f} m (motor end) to x = {info["base_max"][0]:.4f} m, '
          f'width {info["width"]:.4f} m, lowest point z = {info["base_min"][2]:.4f} m')
    if args.stroke is not None:
        margin = stroke_margin(info, args.stroke)
        print(f'  slider at full stroke ends {margin * 1000:.1f} mm before the body end')
        if margin < 0:
            print('  warning: the slider leaves the body at full stroke, check --stroke and the model')
    print(f'\nbase_link collision ({len(info["base_boxes"])} boxes):')
    print(collision_xml(info['base_boxes'], '      '))
    print('\nlink_1 collision (1 box):')
    print(collision_xml(info['slider_boxes'], '      '))


if __name__ == '__main__':
    main()
