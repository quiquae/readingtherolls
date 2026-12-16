"""What nothing reaches: macros, CSS classes, JS files, templates, Python defs.

Usage: python scripts/deadcode.py

A textual scan, not a proof. It answers "does any template, script or module
even mention this name", which is the question worth asking before deleting
something: a name nothing anywhere spells is safe to remove, and a name that
shows up is not, whatever the reason. Route handlers always report as
unreferenced, because a decorator is what reaches them. Ignore those.

Reads the stylesheet at web/static/css/site.css, which since 13 September 2026
is the stylesheet itself and not a build artefact. It used to read three
sources in scratchpad/, a folder git ignores, so on any machine but one this
scan silently found zero classes and reported everything as live.
"""
import glob
import os
import re

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
os.chdir(ROOT)

T = {p: open(p).read() for p in glob.glob('web/templates/*.html')}
J = {p: open(p).read() for p in glob.glob('web/static/js/*.js')}
PY = {p: open(p).read() for p in
      glob.glob('web/*.py') + glob.glob('web/routes/*.py') + glob.glob('etl/*.py')}
# Tests and scripts name things too, and a name they hold is a name in use.
# Without these, `chip-base` read as dead while `web/tests/test_families_page.py`
# and `scripts/complaints.py` both assert on it, so deleting it would have
# turned a tidy-up into two failures. Kept separate from PY, because the
# "unreferenced def" pass below should still only judge web/ code.
REFS = {p: open(p).read() for p in
        glob.glob('web/tests/*.py') + glob.glob('scripts/*.py')}
alltpl = '\n'.join(T.values())
alljs = '\n'.join(J.values())
allpy = '\n'.join(PY.values())

# 1. macros
mac = open('web/templates/_macros.html').read()
names = re.findall(r'{%-?\s*macro\s+(\w+)\(', mac)
unused = [n for n in names
          if not re.search(r'macros\.' + n + r'\(', alltpl)
          and len(re.findall(r'\b' + n + r'\(', mac)) < 2]
print('MACROS unused:', unused)

# 2. CSS classes
#
# A class can be LIVE without its name appearing anywhere, because the name
# is built from a value: `class="badge badge-{{ r['kind'] }}"` produces
# badge-reissue, badge-revocation and five more that no file spells. The
# first version of this reported all seven as unused, which would have led
# someone to delete working CSS. So collect the interpolated prefixes first
# and treat anything under them as live, then say how many were spared, so
# the number is not mistaken for a licence to delete.
css = open('web/static/css/site.css').read()
css += open('web/static/css/print.css').read()
css = re.sub(r'/\*.*?\*/', '', css, flags=re.S)
classes = sorted(set(re.findall(r'\.([a-zA-Z_][\w-]*)', css)))
hay = alltpl + alljs + allpy + "\n".join(REFS.values())
# `foo-{{ ... }}` in a template, or `"foo-" + x` / `f"foo-{x}"` in code
dynamic = set(re.findall(r'([a-zA-Z][\w-]*-)\{\{', alltpl))
dynamic |= set(re.findall(r'["\']([a-zA-Z][\w-]*-)["\']\s*\+', alljs + allpy))
dynamic |= set(re.findall(r'([a-zA-Z][\w-]*-)\{', allpy))
absent = [c for c in classes if c not in hay]
dead = [c for c in absent
        if not any(c.startswith(p) and c != p.rstrip('-') for p in dynamic)]
spared = [c for c in absent if c not in dead]
print('CSS classes built from a value, so live though unspelled (%d): %s'
      % (len(spared), ' '.join(sorted(spared))))
print('CSS classes with no textual use (%d):' % len(dead))
print(' '.join(dead))

# 3. JS files
for p in sorted(J):
    b = os.path.basename(p)
    if b not in alltpl and b not in alljs and b not in allpy:
        print('JS unreferenced:', p)

# 4. templates
for p in sorted(T):
    b = os.path.basename(p)
    if b in ('base.html', '_macros.html'):
        continue
    hits = (len(re.findall(re.escape(b), allpy))
            + len(re.findall(re.escape(b),
                             '\n'.join(v for k, v in T.items() if k != p))))
    if hits == 0:
        print('TEMPLATE unreferenced:', p)

# 5. python defs (web only) never named elsewhere
for p, s in PY.items():
    if not p.startswith('web/'):
        continue
    for m in re.finditer(r'^(?:    )?def (\w+)\(', s, re.M):
        n = m.group(1)
        if n.startswith('test_') or n in ('register', 'create_app'):
            continue
        rest = allpy.replace(m.group(0), '', 1) + alltpl
        if not re.search(r'\b' + re.escape(n) + r'\b', rest):
            print('PY unreferenced: %s:%s' % (p, n))
