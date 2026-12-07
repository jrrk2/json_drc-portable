#!/usr/bin/env python3
"""himbaechel2json.py: a routed JSON written by nextpnr-himbaechel (xilinx), in the dialect json2dcp reads.

    himbaechel2json.py <routed.json> <out.json> --tilegrid <prjxray-db>/<family>/<device>/tilegrid.json
                       [--fasm <routed.fasm>] [--netlist <synthesis.json> [--top <module>]]

nextpnr-himbaechel names a pip 'X<col>Y<row>/dst/src' by grid position and a site relative to its
tile; json2dcp wants full tile names, 'src->dst' and device site names. Cells and routes are not
changed.

--fasm     checks the result against the FASM nextpnr wrote for the same route: every INT_L/INT_R
           pip must be in both, except prjxray's bitless always-on pips. Exit 1 if they differ.
--netlist  gives the sub-cells of an I/O macro (name$subcell$...) the X_ORIG_MACRO_PRIM attribute
           json2dcp rebuilds IOBUF, IOBUFDS and OBUFDS from, taken from the type the instance has
           in the netlist nextpnr was given. Without it json2dcp falls back on the instance name
           (IOBUF_3), which only suits netlists that name macros after their primitive.
"""
import argparse, json, re, sys, collections
ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
ap.add_argument('src'); ap.add_argument('out')
ap.add_argument('--tilegrid', required=True)
ap.add_argument('--fasm'); ap.add_argument('--netlist'); ap.add_argument('--top')
args = ap.parse_args()
src, fasm, out = args.src, args.fasm, args.out
tg = json.load(open(args.tilegrid)); grid = {(v['grid_x'], v['grid_y']): k for k, v in tg.items()}
d = json.load(open(src)); m = d['modules'][next(iter(d['modules']))]

def tile(xy):
    a = re.fullmatch(r'X(\d+)Y(\d+)', xy); return grid[(int(a[1]), int(a[2]))]
sitecache = {}
def site_of(t, s):
    """a tile-relative site name (TYPE_X<dx>Y<dy>, offsets from the tile's lowest site of that prefix) as a device site name"""
    k = (t, s)
    if k not in sitecache:
        a = re.fullmatch(r'(\w+?)_X(\d+)Y(\d+)', s); pre, dx, dy = a[1], int(a[2]), int(a[3])
        xs = [(int(b[1]), int(b[2])) for b in (re.fullmatch(re.escape(pre) + r'_X(\d+)Y(\d+)', x) for x in tg[t].get('sites', {})) if b]
        if not xs: raise KeyError('%s has no %s site' % (t, pre))
        x0, y0 = min(x for x, _ in xs), min(y for _, y in xs)
        sitecache[k] = '%s_X%dY%d' % (pre, x0 + dx, y0 + dy)
    return sitecache[k]
shapes = collections.Counter(); oddex = {}; jpips = set()
def wire(w):
    if w.startswith('SITEWIRE/'): return w
    p = w.split('/')
    if len(p) == 2 and re.fullmatch(r'X\d+Y\d+', p[0]): return tile(p[0]) + '/' + p[1]
    shapes['odd wire'] += 1; oddex.setdefault('wire', w); return w
def pip(p):
    """himbaechel 'X/dst/src' -> 'src->dst', with site wires as SITEWIRE/site/wire"""
    if not p: return p
    q = p.split('/')
    if len(q) != 3 or not re.fullmatch(r'X\d+Y\d+', q[0]):
        shapes['unparsed'] += 1; oddex.setdefault('unparsed', p); return p
    t = tile(q[0])
    def end(x):
        a = re.fullmatch(r'(\w+_X\d+Y\d+)\.(\S+)', x)
        if a: return 'SITEWIRE/%s/%s' % (site_of(t, a[1]), a[2]), True
        return t + '/' + x, False
    (ds, dsite), (ss, ssite) = end(q[1]), end(q[2])
    shapes[('site' if ssite else 'tile') + '->' + ('site' if dsite else 'tile')] += 1
    if not ssite and not dsite: jpips.add((t, q[1], q[2]))
    return ss + '->' + ds

nr = 0
for k, n in m['netnames'].items():
    a = n.get('attributes', {})
    if 'ROUTING' not in a: continue
    t = a['ROUTING'].split(';'); o = []
    for i in range(0, len(t) - 2, 3):
        o += [wire(t[i]), pip(t[i + 1]), t[i + 2]]
    a['ROUTING'] = ';'.join(o) + (';' if a['ROUTING'].endswith(';') else ''); nr += 1

# Two names that differ only in characters EDIF does not allow (nextpnr's replica x$dup1 beside the
# netlist's own x_dup1) become one name in the checkpoint, and Vivado then refuses to open it.
def unique(table, what):
    legal = lambda n: re.sub(r'[^A-Za-z0-9_\[\]]', '_', n)
    seen = collections.Counter(legal(n) for n in table); taken = set(legal(n) for n in table); out_t = {}; n_ren = 0
    for n, v in table.items():
        k = n
        if seen[legal(n)] > 1 and legal(n) != n:
            i = 0
            while legal(k) in taken:
                i += 1; k = '%s$u%d' % (n, i)
            taken.add(legal(k)); n_ren += 1
        out_t[k] = v
    if n_ren: print('%d %s renamed apart from names EDIF would merge them with' % (n_ren, what))
    return out_t
m['cells'] = unique(m['cells'], 'cells'); m['netnames'] = unique(m['netnames'], 'nets')

# A flip-flop route-through (nextpnr -o ff-routethru-ref, X_ORIG_TYPE FF_ROUTETHRU) is a main flip-flop held
# transparent: in the checkpoint it is an LDCE whose gate is tied low and inverted (IS_G_INVERTED, the slice's
# CLKINV), GE high and CLR low -- the configuration the bitstream has (LATCH, CLKINV, the clock pin idle at 0).
const = {}
for k, n in m['netnames'].items():
    if k in ('$PACKER_GND_NET', '$PACKER_VCC_NET') and n.get('bits'):
        const[k] = n['bits'][0]
n_rt = 0
for k, v in m['cells'].items():
    if v.get('attributes', {}).get('X_ORIG_TYPE') != 'FF_ROUTETHRU':
        continue
    v['attributes']['X_ORIG_TYPE'] = 'LDCE'
    v.setdefault('parameters', {}).update({'IS_G_INVERTED': '1', 'INIT': '0'})
    for port, net in (('CK', '$PACKER_GND_NET'), ('CE', '$PACKER_VCC_NET'), ('SR', '$PACKER_GND_NET')):
        if net in const and port not in v['connections']:
            v['connections'][port] = [const[net]]
            v.setdefault('port_directions', {})[port] = 'input'
    n_rt += 1
if n_rt: print('%d flip-flop route-throughs written as transparent LDCE latches' % n_rt)

if args.netlist:
    syn = json.load(open(args.netlist))['modules']
    cells = syn[args.top if args.top else next(iter(syn))]['cells']
    nm = collections.Counter()
    for k, v in m['cells'].items():
        if '$subcell$' in k:
            t = cells.get(k.split('$subcell$')[0], {}).get('type')
            if t: v['attributes']['X_ORIG_MACRO_PRIM'] = t
            nm[t or '(not in the netlist)'] += 1
    print('macro sub-cells', dict(nm))
json.dump(d, open(out, 'w'))

# the FASM agrees?
if not fasm:
    print(f'{len(m["cells"])} cells, {nr} routed nets'); print('pip shapes', dict(shapes)); print('odd', oddex)
    sys.exit(0)
fp = set()
for l in open(fasm):
    a = re.match(r'(INT_[LR]_X\d+Y\d+)\.([A-Za-z0-9_]+)\.([A-Za-z0-9_]+)\s*$', l)
    if a: fp.add((a[1], a[2], a[3]))
isint = lambda p: re.match(r'INT_[LR]_X', p[0])
free = lambda p: re.fullmatch(r'(FAN|BYP)_BOUNCE\d', p[1]) and re.fullmatch(r'(FAN|BYP)_ALT\d', p[2]) or (re.fullmatch(r'BYP_ALT\d', p[2]) and re.fullmatch(r'BYP(_L)?\d', p[1]))
a = {p for p in jpips if isint(p) and not free(p)}; b = {p for p in fp if not free(p)}
print(f'{len(m["cells"])} cells, {nr} routed nets'); print('pip shapes', dict(shapes)); print('odd', oddex)
print(f'INT pips: json {len(a)}, fasm {len(b)}, json only {len(a-b)}, fasm only {len(b-a)}')
print(' json only', sorted(a - b)[:8]); print(' fasm only', sorted(b - a)[:8])
sys.exit(1 if a != b else 0)
