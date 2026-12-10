"""Browser side of the package generator (runs in Pyodide, see app.js).

Uses iai_resources/scripts/generate.py and import_mesh.py unchanged: the page copies iai_resources into
the in-memory file system at /repo/iai_resources, the STL is written to /tmp, and the package is built
in /work and returned as a zip together with the data for the 3D preview.
"""
import io
import os
import shutil
import sys
import zipfile

import yaml

REPO = '/repo'
sys.path.insert(0, os.path.join(REPO, 'iai_resources', 'scripts'))
import generate  # noqa: E402
import import_mesh  # noqa: E402

CATALOGUE = os.path.join(REPO, 'iai_resources', 'actuators.yaml')
WORK = '/work'


def _catalogue():
    with open(CATALOGUE) as f:
        return yaml.safe_load(f)


def catalogue():
    """The actuators in the catalogue, for the page."""
    cat = _catalogue()
    out = []
    for e in cat['actuators']:
        a = generate.parse_actuator(e, cat)
        out.append({'order': a['order'], 'pkg': a['pkg'], 'speed': a['speed'],
                    'payload': list(a['payload'] or [])})
    out.sort(key=lambda a: a['order'])
    return out


def lookup(filename):
    """Order code read from the file name, and the catalogue entry for it (None if there is none)."""
    return describe_order(generate.order_from_stl(filename))


def describe_order(order):
    """Is the order code valid, its catalogue entry (None if there is none) and its datasheet."""
    order = order.strip().upper()
    cat = _catalogue()
    entry = next((e for e in cat['actuators'] if e['order'] == order), None)
    m = generate.ORDER_RE.match(order)
    return {
        'order': order,
        'valid': bool(m),
        'entry': None if entry is None else {'speed': entry['speed'], 'payload': list(entry.get('payload') or [])},
        'datasheet': (cat.get('models', {}).get(f"{m['series']}-{m['type']}", {}).get('datasheet') or '') if m else '',
    }


def build(stl_path, order, speed=None, payload=None, motor_end=None, log=print):
    """Import the STL and generate the package. Returns the zip and the preview data.

    Without speed, the catalogue entry of the order code is used; with speed (and payload), an actuator
    that is not in the catalogue can be generated.
    """
    order = order.strip().upper()
    if not generate.ORDER_RE.match(order):
        raise ValueError(f'"{order}" is not an order code like RCP6-SA6C-WA-42P-6-150-P3-P')
    cat = _catalogue()
    entry = next((e for e in cat['actuators'] if e['order'] == order), None)
    if speed is not None:
        entry = dict(entry or {}, order=order, speed=float(speed))
        if payload is not None:
            entry['payload'] = ([float(p) for p in payload] + [None, None])[:2]  # vertical may be missing
    if entry is None:
        raise ValueError(f'{order} is not in the catalogue: enter its max. speed and payload from the datasheet')
    if motor_end:
        entry = dict(entry, motor_end=motor_end)

    # option codes the catalogue does not know are accepted here (the command line refuses them)
    g = generate.ORDER_RE.match(order).groupdict()
    for code in [g['encoder'], g['controller'], g['cable']] + [o for o in g['options'].split('-') if o]:
        if code not in cat['codes']:
            cat['codes'][code] = 'see the IAI catalogue'
            log(f'note: option code {code} is not in the catalogue')

    a = generate.parse_actuator(entry, cat)
    shutil.rmtree(WORK, ignore_errors=True)
    pkg_dir = os.path.join(WORK, a['pkg'])
    lines = []

    def log_line(msg):
        lines.append(msg)
        log(msg)

    base, slider = import_mesh.import_stl(stl_path, log=log_line, **a['import'])
    used_end = next((ln.split()[4] for ln in lines if ln.startswith('motor end at the ')), None)
    import_mesh.write_meshes(os.path.join(pkg_dir, 'meshes'), base, slider)
    info = generate.mesh_info(a, pkg_dir)  # same as the command line: describe the saved meshes
    margin = import_mesh.stroke_margin(info, a['stroke'])

    env = generate.make_env()
    common = {'d': cat['defaults'], 'generated_note': generate.GENERATED_NOTE}
    files = generate.render_package(a, info, env, common)

    buf = io.BytesIO()
    with zipfile.ZipFile(buf, 'w', zipfile.ZIP_DEFLATED) as z:
        for rel, text in sorted(files.items()):
            z.writestr(f'{a["pkg"]}/{rel}', text)
        for m in ('base_link', 'link_1'):
            z.write(os.path.join(pkg_dir, 'meshes', 'visual', f'{m}.stl'), f'{a["pkg"]}/meshes/visual/{m}.stl')
        # iai_resources (materials, RViz configuration) is needed to build and view the package
        res = os.path.join(REPO, 'iai_resources')
        for root, dirs, names in os.walk(res):
            dirs[:] = sorted(d for d in dirs if d != '__pycache__')
            for n in sorted(names):
                path = os.path.join(root, n)
                z.write(path, os.path.join('iai_resources', os.path.relpath(path, res)))

    # the meshes as saved (float32), so the preview shows exactly what is in the zip
    vis = os.path.join(pkg_dir, 'meshes', 'visual')
    return {
        'pkg': a['pkg'],
        'name': a['name'],
        'zip': buf.getvalue(),
        'base': import_mesh.load_stl(os.path.join(vis, 'base_link.stl')).astype('<f4').tobytes(),
        'slider': import_mesh.load_stl(os.path.join(vis, 'link_1.stl')).astype('<f4').tobytes(),
        'base_boxes': [[list(map(float, c)), list(map(float, s))] for c, s in info['base_boxes']],
        'slider_boxes': [[list(map(float, c)), list(map(float, s))] for c, s in info['slider_boxes']],
        'flange_z': float(info['flange_z']),
        'stroke': a['stroke'],
        'speed': a['speed'],
        'margin': float(margin),
        'width': float(info['width']),
        'length': float(info['base_max'][0] - info['base_min'][0]),
        'motor_end': used_end,
        'readme': files['README.md'],
    }
