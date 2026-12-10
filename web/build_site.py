#!/usr/bin/env python3
"""Assemble the web page (GitHub Pages) into one folder.

Copies the page (web/) and bundles iai_resources (catalogue, templates, scripts, materials, RViz
configuration) into iai_resources.json, which the page loads into Pyodide. Standard library only.

  python3 web/build_site.py _site
  python3 -m http.server -d _site 8000     # then open http://localhost:8000
"""
import json
import os
import shutil
import sys

WEB = os.path.dirname(os.path.abspath(__file__))
REPO = os.path.dirname(WEB)
PAGE_FILES = ['index.html', 'app.js', 'viewer.js', 'style.css', 'web.py']
SKIP_DIRS = {'__pycache__'}


def main(out):
    os.makedirs(out, exist_ok=True)
    for f in PAGE_FILES:
        shutil.copy(os.path.join(WEB, f), os.path.join(out, f))

    bundle = {}
    res = os.path.join(REPO, 'iai_resources')
    for root, dirs, names in os.walk(res):
        dirs[:] = sorted(d for d in dirs if d not in SKIP_DIRS)
        for n in sorted(names):
            if n.endswith('.pyc'):
                continue
            path = os.path.join(root, n)
            with open(path, encoding='utf-8') as f:
                bundle[os.path.relpath(path, REPO)] = f.read()
    with open(os.path.join(out, 'iai_resources.json'), 'w', encoding='utf-8') as f:
        json.dump(bundle, f)
    print(f'{out}: page + {len(bundle)} files of iai_resources')


if __name__ == '__main__':
    if len(sys.argv) != 2:
        sys.exit(__doc__)
    main(sys.argv[1])
