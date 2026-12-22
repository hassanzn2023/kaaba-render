# DIM series: scene library (runs inside Blender 5.3, Cycles, CPU here / GPU on Modal).
# Sets are built by code from flat-colour pieces; the picture is lit in 2D from passes (see dim_comp.py):
#   static per shot: alb_bg (flat colours), emit_bg (self-lit parts only), lit_bg.exr (real lights on white diffuse,
#                    RGB, with shadows), lit0_bg.exr (moon + sky only, when the shot switches lamps off), z_bg, wy_bg
#   per frame:       alb_ch, nrm_ch, lit_ch.exr, g1.exr (floor alone with the cast's shadows)
# World: Z up, floor at z = 0, 1 m = 3.7 units (a fighter is 6.6 units tall; rigs are lifted by FLOOR).
import bpy, bmesh, math, os, json, random, time
from mathutils import Vector, Matrix, Euler
import numpy as np

FLOOR = 6.22            # rig origin height above the soles
U = 3.7                 # units per metre
sc = bpy.context.scene

def hexc(h, a=1.0):
    h = h.lstrip('#'); c = [int(h[i:i + 2], 16) / 255 for i in (0, 2, 4)]
    return (*[x / 12.92 if x <= 0.04045 else ((x + 0.055) / 1.055) ** 2.4 for x in c], a)

# ------------------------------------------------------------------ materials (flat emission; light comes from the passes)
MATS = {}
def flat(name, col, col2=None, scale=1.0, emit=0.0, thr=0.5):
    """flat colour; col2 + scale = two-tone mottling (plaster, cobbles); emit > 0 marks a self-lit surface (lamp, window, sign)"""
    if name in MATS: return MATS[name]
    m = bpy.data.materials.new(name); m.use_nodes = True; nt = m.node_tree; nt.nodes.clear()
    em = nt.nodes.new('ShaderNodeEmission'); em.name = 'E'
    if col2:
        tc = nt.nodes.new('ShaderNodeTexCoord'); vo = nt.nodes.new('ShaderNodeTexVoronoi'); vo.inputs['Scale'].default_value = scale
        nt.links.new(tc.outputs['Object'], vo.inputs['Vector'])
        no = nt.nodes.new('ShaderNodeTexNoise'); no.inputs['Scale'].default_value = scale * 0.23; nt.links.new(tc.outputs['Object'], no.inputs['Vector'])
        ad = nt.nodes.new('ShaderNodeMath'); ad.operation = 'ADD'; nt.links.new(vo.outputs['Distance'], ad.inputs[0]); nt.links.new(no.outputs['Fac'], ad.inputs[1])
        mr = nt.nodes.new('ShaderNodeMapRange'); mr.inputs['From Min'].default_value = thr + 0.38; mr.inputs['From Max'].default_value = thr + 0.46
        nt.links.new(ad.outputs[0], mr.inputs['Value'])
        mx = nt.nodes.new('ShaderNodeMix'); mx.data_type = 'RGBA'; mx.inputs[6].default_value = hexc(col); mx.inputs[7].default_value = hexc(col2)
        nt.links.new(mr.outputs['Result'], mx.inputs[0]); nt.links.new(mx.outputs[2], em.inputs[0])
    else:
        em.inputs[0].default_value = hexc(col)
    o = nt.nodes.new('ShaderNodeOutputMaterial'); nt.links.new(em.outputs[0], o.inputs[0])
    m['emit'] = float(emit); MATS[name] = m; return m
def outline_mat():
    if 'SetOutline' in MATS: return MATS['SetOutline']
    m = bpy.data.materials.new('SetOutline'); m.use_nodes = True; nt = m.node_tree; nt.nodes.clear()
    em = nt.nodes.new('ShaderNodeEmission'); em.name = 'E'; em.inputs[0].default_value = hexc('#0A0A10')
    tr = nt.nodes.new('ShaderNodeBsdfTransparent'); geo = nt.nodes.new('ShaderNodeNewGeometry'); mx = nt.nodes.new('ShaderNodeMixShader')
    nt.links.new(geo.outputs['Backfacing'], mx.inputs[0]); nt.links.new(em.outputs[0], mx.inputs[1]); nt.links.new(tr.outputs[0], mx.inputs[2])
    o = nt.nodes.new('ShaderNodeOutputMaterial'); nt.links.new(mx.outputs[0], o.inputs[0]); m['emit'] = 0.0; MATS['SetOutline'] = m; return m

# ------------------------------------------------------------------ geometry bags: many boxes, few objects
class Bag:
    def __init__(s): s.d = {}
    def _g(s, mat): return s.d.setdefault(mat.name, (mat, [], []))
    def box(s, mat, c, size, rot=0.0, tilt=0.0):
        m, V, F = s._g(mat); n = len(V); sx, sy, sz = [x / 2 for x in size]
        R = Matrix.Rotation(rot, 3, 'Z') @ Matrix.Rotation(tilt, 3, 'X')
        for dx, dy, dz in ((-1, -1, -1), (1, -1, -1), (1, 1, -1), (-1, 1, -1), (-1, -1, 1), (1, -1, 1), (1, 1, 1), (-1, 1, 1)):
            V.append(tuple(Vector(c) + R @ Vector((dx * sx, dy * sy, dz * sz))))
        for f in ((0, 3, 2, 1), (4, 5, 6, 7), (0, 1, 5, 4), (1, 2, 6, 5), (2, 3, 7, 6), (3, 0, 4, 7)): F.append(tuple(n + i for i in f))
    def cyl(s, mat, c, r, h, seg=12, r2=None):
        m, V, F = s._g(mat); n = len(V); r2 = r if r2 is None else r2
        for k, (rr, z) in enumerate(((r, -h / 2), (r2, h / 2))):
            for i in range(seg):
                a = 2 * math.pi * i / seg; V.append((c[0] + rr * math.cos(a), c[1] + rr * math.sin(a), c[2] + z))
        for i in range(seg):
            j = (i + 1) % seg; F.append((n + i, n + j, n + seg + j, n + seg + i))
        F.append(tuple(n + i for i in range(seg - 1, -1, -1))); F.append(tuple(n + seg + i for i in range(seg)))
    def ball(s, mat, c, r, seg=10, squash=1.0):
        m, V, F = s._g(mat); n = len(V); rings = seg // 2
        for j in range(rings + 1):
            t = math.pi * j / rings
            for i in range(seg):
                a = 2 * math.pi * i / seg; V.append((c[0] + r * math.sin(t) * math.cos(a), c[1] + r * math.sin(t) * math.sin(a), c[2] + r * squash * math.cos(t)))
        for j in range(rings):
            for i in range(seg):
                i2 = (i + 1) % seg; F.append((n + j * seg + i, n + (j + 1) * seg + i, n + (j + 1) * seg + i2, n + j * seg + i2))
    def build(s, prefix, outline=0.0, smooth=()):
        obs = []
        for name, (mat, V, F) in s.d.items():
            me = bpy.data.meshes.new(prefix + name); me.from_pydata(V, [], F); me.update()
            ob = bpy.data.objects.new(prefix + name, me); sc.collection.objects.link(ob); ob.data.materials.append(mat)
            if any(k in name for k in smooth):
                for p in me.polygons: p.use_smooth = True
            if outline and not mat.get('emit') and not name.startswith(('Ground', 'Sky')):
                ob.data.materials.append(outline_mat())
                so = ob.modifiers.new('Outline', 'SOLIDIFY'); so.thickness = outline; so.offset = 1.0
                so.use_flip_normals = True; so.use_rim = False; so.material_offset = 1
            ob['set'] = 1; obs.append(ob)
        return obs

LIGHTS = []          # (object, group) : group 'lamp' can be switched off by a shot, 'sky' stays
def point(loc, col, energy, radius=0.6, group='lamp'):
    d = bpy.data.lights.new('L', 'POINT'); d.color = col; d.energy = energy; d.shadow_soft_size = radius
    o = bpy.data.objects.new('L', d); o.location = loc; sc.collection.objects.link(o); LIGHTS.append((o, group)); return o
def sun(direction, col, energy, group='sky'):
    d = bpy.data.lights.new('S', 'SUN'); d.color = col; d.energy = energy; d.angle = math.radians(3)
    o = bpy.data.objects.new('S', d); sc.collection.objects.link(o)
    o.rotation_euler = (-Vector(direction).normalized()).to_track_quat('-Z', 'Y').to_euler(); LIGHTS.append((o, group)); return o

WARM = (1.0, 0.62, 0.28); AMBER = (1.0, 0.72, 0.36); TEAL = (0.25, 0.9, 0.85); ROSE = (1.0, 0.35, 0.5); MOON = (0.55, 0.68, 1.0)

# ------------------------------------------------------------------ SET: night market alley (runs along +Y, 6 m wide)
def build_market(seed=3, length=230.0, lamps=True):
    rnd = random.Random(seed); B = Bag(); W = 23.0
    ground = flat('GroundCobble', '#4A4650', '#403C47', scale=2.6, thr=0.30)
    B.box(ground, (0, length / 2 - 40, -0.5), (W + 90, length + 160, 1.0))
    plaster = [flat('Wall%d' % i, a, b, scale=0.09, thr=0.62) for i, (a, b) in enumerate((('#6A6270', '#5A5262'), ('#5B5A6E', '#4D4C5F'), ('#70645E', '#5F544F'),
               ('#565E6A', '#484F5A'), ('#6B5A66', '#5A4B56')))]
    trim = flat('Trim', '#3A3440'); roofm = flat('RoofTile', '#3B3442', '#2E2835', scale=0.5); dark = flat('WinDark', '#1B1E2B')
    winlit = [flat('WinLitA', '#FFC66E', emit=1.0), flat('WinLitB', '#FFDFA0', emit=1.0), flat('WinLitC', '#8FE0D8', emit=1.0)]
    awn = [flat('Awn%d' % i, c) for i, c in enumerate(('#8E3B36', '#2E6668', '#9A7430', '#5B3F7A', '#3F6B43'))]
    wood = flat('Wood', '#5A4332', '#4A3628', scale=1.3); wood2 = flat('WoodDark', '#3A2C22')
    goods = [flat('Goods%d' % i, c) for i, c in enumerate(('#C2553B', '#D9A441', '#7DA65A', '#B9B2A2', '#8A5AA8', '#D97C3A'))]
    paper = [flat('Lantern%d' % i, c, emit=1.0) for i, c in enumerate(('#FFB05A', '#FF7E4A', '#FFD27A'))]
    signs = [flat('SignTeal', '#4FE8DC', emit=1.0), flat('SignRose', '#FF5F8A', emit=1.0), flat('SignAmber', '#FFB648', emit=1.0)]
    cloth = [flat('Banner%d' % i, c) for i, c in enumerate(('#7A2F3A', '#2B4E6A', '#6A5A2A'))]
    for side in (-1, 1):
        y = -70.0
        while y < length + 60:
            wdt = rnd.uniform(17, 27); h = rnd.uniform(26, 50); dep = 22.0; x = side * (W / 2 + dep / 2 + rnd.uniform(0, 1.2))
            wall = rnd.choice(plaster); cy = y + wdt / 2
            B.box(wall, (x, cy, h / 2), (dep, wdt - 0.5, h))
            B.box(roofm, (x - side * 0.8, cy, h + 0.9), (dep + 2.6, wdt + 1.0, 1.8))
            B.box(trim, (x - side * (dep / 2 + 0.15), cy, 9.4), (0.5, wdt - 0.3, 0.7))
            fx = x - side * (dep / 2 + 0.12)                                   # facade plane
            for fl in range(1, int((h - 8) // 7.5) + 1):
                z = 9.5 + (fl - 1) * 7.5 + 4.0
                nwin = max(2, int(wdt // 6))
                for k in range(nwin):
                    wy = cy - wdt / 2 + (k + 0.5) * wdt / nwin
                    lit = rnd.random() < 0.34
                    B.box(rnd.choice(winlit) if lit else dark, (fx, wy, z), (0.3, 2.6, 3.6))
                    B.box(trim, (fx - side * 0.1, wy, z - 2.1), (0.7, 3.3, 0.4))
                    if lit and lamps and rnd.random() < 0.18: point((fx - side * 1.6, wy, z), AMBER, 500 * U, 1.2)
                    if rnd.random() < 0.3: B.box(trim, (fx - side * 0.25, wy, z), (0.35, 0.3, 3.6))
            # ground floor: door, shop window or stall under an awning
            B.box(wood2, (fx, cy - wdt * 0.28, 4.3), (0.35, 4.2, 8.6))
            if rnd.random() < 0.8:
                ac = rnd.choice(awn); sw = min(wdt * 0.5, 11.0); sy = cy + wdt * 0.12
                B.box(ac, (fx - side * 3.0, sy, 9.6), (6.4, sw, 0.3), tilt=0.0, rot=0.0)
                B.box(ac, (fx - side * 6.1, sy, 9.0), (0.3, sw, 1.4))
                for e in (-1, 1): B.cyl(wood2, (fx - side * 5.9, sy + e * (sw / 2 - 0.3), 4.6), 0.16, 9.2, 6)
                B.box(wood, (fx - side * 3.4, sy, 3.2), (5.0, sw - 1.0, 0.5))
                for e in (-1, 1): B.box(wood2, (fx - side * 3.4, sy + e * (sw / 2 - 1.0), 1.6), (4.6, 0.5, 3.2))
                for gx in range(3):
                    for gy in range(int(sw // 1.5) - 1):
                        if rnd.random() < 0.85:
                            g = rnd.choice(goods); px = fx - side * (1.8 + gx * 1.4); py = sy - sw / 2 + 1.4 + gy * 1.5
                            if rnd.random() < 0.5: B.ball(g, (px, py, 3.95), 0.52, 8)
                            else: B.box(g, (px, py, 3.9), (1.0, 1.0, 0.9), rot=rnd.uniform(0, 1))
                lm = rnd.choice(paper); lx = fx - side * 5.2
                B.ball(lm, (lx, sy, 8.0), 0.75, 10, squash=1.25); B.cyl(wood2, (lx, sy, 9.0), 0.05, 0.9, 5)
                if lamps: point((lx - side * 0.2, sy, 7.4), WARM, 8200 * U, 0.5)
            if rnd.random() < 0.45:
                sg = rnd.choice(signs); B.box(sg, (fx - side * 1.3, cy - wdt * 0.34, 12.5), (2.2, 0.3, 3.4))
                B.box(trim, (fx - side * 0.7, cy - wdt * 0.34, 14.4), (1.6, 0.25, 0.25))
                if lamps: point((fx - side * 2.6, cy - wdt * 0.34, 12.0), TEAL if 'Teal' in sg.name else ROSE if 'Rose' in sg.name else AMBER, 1500 * U, 0.8)
            if rnd.random() < 0.5: B.box(rnd.choice(cloth), (fx - side * 0.4, cy + wdt * 0.36, 16.0), (0.15, 2.4, 7.5))
            for _ in range(rnd.randint(0, 2)):                                   # crates and barrels at the wall foot
                px = fx - side * rnd.uniform(1.2, 2.2); py = cy + rnd.uniform(-wdt / 2 + 1, wdt / 2 - 1)
                if rnd.random() < 0.5: B.cyl(wood, (px, py, 1.7), 1.05, 3.4, 10)
                else: B.box(wood, (px, py, 1.3), (2.4, 2.4, 2.6), rot=rnd.uniform(0, 0.6))
            y += wdt
    # lantern strings across the alley
    y = -30.0
    while y < length:
        zc = rnd.uniform(19, 25); n = 7
        for i in range(n):
            t = i / (n - 1); x = (t - 0.5) * (W + 1.0); z = zc - 2.6 * math.sin(math.pi * t)
            lm = rnd.choice(paper); B.ball(lm, (x, y, z), 0.62, 8, squash=1.2)
            if lamps and i == 3: point((x, y, z - 0.9), WARM, 900 * U, 0.6)
        B.box(wood2, (0, y, zc - 1.2), (W + 1.5, 0.06, 0.06))
        y += rnd.uniform(15, 22)
    # the bell tower closes the street, far and high
    stone = flat('TowerStone', '#4C4858', '#403C4C', scale=0.06, thr=0.6); ty = length + 95
    B.box(stone, (0, ty, 60), (30, 30, 120)); B.box(trim, (0, ty, 121.5), (34, 34, 3))
    for dx, dy in ((-13, -13), (13, -13), (13, 13), (-13, 13)): B.box(stone, (dx, ty + dy, 134), (4, 4, 22))
    B.box(roofm, (0, ty, 147), (36, 36, 4)); B.cyl(roofm, (0, ty, 160), 18, 22, 4, r2=0.5)
    B.ball(flat('Bell', '#B89A52'), (0, ty, 131), 7.0, 12, squash=1.15); B.box(flat('BelfryGlow', '#FFE2A8', emit=1.0), (0, ty, 124.5), (20, 20, 0.4))
    if lamps: point((0, ty - 4, 128), AMBER, 60000 * U, 3.0)
    for i in range(26):                                                           # far roofs behind, as silhouettes
        x = rnd.uniform(-170, 170); B.box(rnd.choice(plaster), (x, length + rnd.uniform(60, 190), rnd.uniform(18, 45)), (rnd.uniform(18, 34), 26, rnd.uniform(36, 90)))
    obs = B.build('Mk_', outline=0.07, smooth=('Lantern', 'Goods', 'Bell'))
    sun((-0.30, 0.55, 0.78), MOON, 0.9)
    return dict(name='market', objs=obs, ground=[o for o in obs if o.name.startswith('Mk_Ground')], length=length, width=W)

# ------------------------------------------------------------------ SET: the long stair down under the city (descends along +Y)
STEP_D, STEP_H = 3.0, 1.55
def stair_z(y): return -STEP_H * max(0, int(y // STEP_D))
def build_stairs(seed=5, steps=64, lamps=True):
    rnd = random.Random(seed); B = Bag(); Wd = 19.0
    st = flat('GroundStep', '#56525F'); edge = flat('StepEdge', '#8A8694')
    wall = flat('StWall', '#4A4654', '#3D3947', scale=0.11, thr=0.6); dark = flat('StDark', '#17161D'); trim = flat('StTrim', '#343039')
    iron = flat('Iron', '#22212A'); paper = [flat('StLantern%d' % i, c, emit=1.0) for i, c in enumerate(('#FFB05A', '#FFC878'))]
    B.box(st, (0, -14, -0.6), (Wd, 30, 1.2))                                        # top landing
    for i in range(steps):
        y = i * STEP_D; z = -STEP_H * i
        B.box(st, (0, y + STEP_D / 2, z - 3.0), (Wd, STEP_D, 6.0)); B.box(edge, (0, y + 0.26, z - 0.09), (Wd, 0.52, 0.22))
    L = steps * STEP_D; zb = -STEP_H * steps
    B.box(st, (0, L + 30, zb - 0.6), (Wd + 30, 60, 1.2))                             # bottom landing, lost in the dark
    for side in (-1, 1):
        for k in range(-2, steps // 4 + 6):
            y = k * 4 * STEP_D; z = -STEP_H * 4 * max(k, 0)
            B.box(wall, (side * (Wd / 2 + 3.0), y + 2 * STEP_D, z + 8.0), (6.0, 4 * STEP_D + 0.2, 44.0))
            B.box(trim, (side * (Wd / 2 + 0.1), y + 2 * STEP_D, z + 10.5 - 3.1), (0.5, 4 * STEP_D, 0.6))
    for k in range(-1, steps // 6 + 3):                                                # ribs and a stepped ceiling
        y = k * 6 * STEP_D; z = -STEP_H * 6 * max(k, 0)
        for side in (-1, 1): B.box(trim, (side * (Wd / 2 - 0.5), y, z + 9.5), (1.6, 1.8, 30.0))
        B.box(trim, (0, y, z + 25.5), (Wd + 1, 1.8, 2.2)); B.box(dark, (0, y + 3 * STEP_D, z + 24.0), (Wd + 12, 6 * STEP_D + 0.3, 1.0))
    i = 2
    while i < steps:
        side = 1 if (i // 5) % 2 == 0 else -1; y = i * STEP_D + 1.5; z = -STEP_H * i
        x = side * (Wd / 2 - 0.9)
        B.box(iron, (x + side * 0.4, y, z + 11.2), (0.9, 0.14, 0.14)); B.ball(rnd.choice(paper), (x, y, z + 10.2), 0.72, 10, squash=1.3)
        if lamps: point((x - side * 0.5, y, z + 9.8), WARM, 5200 * U, 0.5)
        i += 5
    if lamps: point((0, L + 30, zb + 10), TEAL, 16000 * U, 6.0, group='sky')        # a cold glow from far below
    obs = B.build('St_', outline=0.06, smooth=('Lantern',))
    return dict(name='stairs', objs=obs, ground=[o for o in obs if o.name.startswith('St_GroundStep')], length=L)

# ------------------------------------------------------------------ SET: a rooftop over the city, the bell tower beyond
def build_roof(seed=9, lamps=True, lantern=(1.0, 24.6)):
    rnd = random.Random(seed); B = Bag()
    slab = flat('GroundRoof', '#4C4955', '#443F4D', scale=3.2, thr=0.30); par = flat('Parapet', '#5A5663', '#4C4856', scale=0.2, thr=0.6)
    trim = flat('RfTrim', '#35313B'); iron = flat('RfIron', '#22212A'); tank = flat('Tank', '#5C4A3A', '#4C3C2E', scale=1.2)
    B.box(slab, (0, 0, -0.6), (64, 54, 1.2)); B.box(par, (0, 0, -22), (64.2, 54.2, 42))
    for x, y, sx, sy in ((0, 27, 64, 1.6), (0, -27, 64, 1.6), (32, 0, 1.6, 54), (-32, 0, 1.6, 54)): B.box(par, (x, y, 1.1), (sx, sy, 2.4)); B.box(trim, (x, y, 2.4), (sx + 0.5, sy + 0.5, 0.3))
    B.cyl(tank, (-20, 12, 6.0), 5.2, 8.0, 14); B.cyl(trim, (-20, 12, 10.6), 5.6, 1.2, 14, r2=0.6)
    for dx, dy in ((-3, -3), (3, -3), (3, 3), (-3, 3)): B.cyl(iron, (-20 + dx, 12 + dy, 1.0), 0.25, 2.0, 6)
    B.box(par, (19, 16, 3.0), (6, 5, 6)); B.box(trim, (19, 16, 6.3), (6.8, 5.8, 0.6)); B.box(par, (23, -14, 2.0), (9, 6, 4)); B.box(iron, (-6, 20, 5.5), (0.2, 0.2, 11))
    B.box(iron, (-6, 20, 10.8), (5, 0.12, 0.12)); B.box(iron, (6, -18, 0.25), (16, 0.3, 0.3))
    lan = flat('RfLantern', '#FFB868', emit=1.0); lx, ly = lantern; B.ball(lan, (lx, ly, 3.4), 0.7, 10, squash=1.25); B.box(iron, (lx, ly, 1.4), (0.3, 0.3, 2.8))
    if lamps: point((lx, ly - 0.7, 3.5), WARM, 9000 * U, 0.5)
    walls = [flat('Cw%d' % i, a, b, scale=0.07, thr=0.62) for i, (a, b) in enumerate((('#565262', '#4A4656'), ('#4C5362', '#414756'), ('#5E5458', '#51484C')))]
    roofm = flat('CRoof', '#37323E', '#2C2833', scale=0.4); wl = [flat('CWinA', '#FFC66E', emit=1.0), flat('CWinB', '#FFDFA0', emit=1.0), flat('CWinC', '#7FD8D0', emit=1.0)]
    for i in range(210):                                                                # the city below, falling away to the horizon
        y = rnd.uniform(46, 760); x = rnd.uniform(-520, 520)
        if abs(x - 70) < 34 and abs(y - 300) < 34: continue
        w = rnd.uniform(18, 40); d = rnd.uniform(18, 40); top = rnd.uniform(-58, -8) - y * 0.035
        B.box(rnd.choice(walls), (x, y, top - 60), (w, d, 120)); B.box(roofm, (x, y, top + 0.8), (w + 2, d + 2, 1.6))
        for _ in range(rnd.randint(2, 9)):
            B.box(rnd.choice(wl), (x + rnd.uniform(-w / 2 + 2, w / 2 - 2), y - d / 2 - 0.2, top - rnd.uniform(4, 36)), (2.2, 0.3, 3.0))
    for i in range(70):                                                                 # street lamps glimpsed between the houses
        B.ball(flat('CLamp', '#FFA850', emit=1.0), (rnd.uniform(-420, 420), rnd.uniform(50, 620), rnd.uniform(-70, -48)), 1.6, 6)
    stone = flat('TowerStone', '#4C4858', '#403C4C', scale=0.06, thr=0.6); tx, ty = 70.0, 300.0; base = -90.0; hgt = 200.0
    B.box(stone, (tx, ty, base + hgt / 2), (34, 34, hgt)); B.box(trim, (tx, ty, base + hgt + 1.5), (39, 39, 3))
    for dx, dy in ((-15, -15), (15, -15), (15, 15), (-15, 15)): B.box(stone, (tx + dx, ty + dy, base + hgt + 15), (4.5, 4.5, 24))
    B.box(roofm, (tx, ty, base + hgt + 29), (41, 41, 4)); B.cyl(roofm, (tx, ty, base + hgt + 44), 21, 26, 4, r2=0.5)
    B.ball(flat('Bell', '#B89A52'), (tx, ty, base + hgt + 13), 8.0, 12, squash=1.15)
    B.box(flat('BelfryGlow', '#FFE2A8', emit=1.0), (tx, ty, base + hgt + 4.0), (24, 24, 0.5))
    for zz in (0.30, 0.46, 0.62, 0.78): B.box(flat('BelfryGlow', '#FFE2A8', emit=1.0), (tx + rnd.choice((-8, 0, 8)), ty - 17.2, base + hgt * zz), (4, 0.3, 8))
    if lamps: point((tx, ty - 6, base + hgt + 9), AMBER, 90000 * U, 3.0, group='sky')
    obs = B.build('Rf_', outline=0.07, smooth=('Lantern', 'Bell', 'Tank', 'CLamp'))
    sun((-0.45, 0.45, 0.77), MOON, 3.2); sun((0.2, -0.3, -0.9), (1.0, 0.6, 0.3), 0.25)          # moon, and the city's glow from below
    return dict(name='roof', objs=obs, ground=[o for o in obs if o.name.startswith('Rf_GroundRoof')], tower=(tx, ty, base + hgt + 13))

# ------------------------------------------------------------------ cast
CAST = {}
def load_char(name, path, loc=(0, 0), rot=0.0, scale=1.0, crowd=False):
    """append a built fighter; returns its record. rot in degrees: 0 faces -Y (toward a camera looking along +Y)."""
    mats0 = set(bpy.data.materials); lite = os.path.join(os.path.dirname(path), 'lite', os.path.basename(path))
    baked = crowd and os.path.exists(lite)          # crowd members come pre-decimated (dim_lite.py): no modifier to run on every pass
    if baked: path = lite
    with bpy.data.libraries.load(path, link=False) as (src, dst):
        dst.objects = [n for n in src.objects if not n.startswith(('Cam_', 'WGT-', 'metarig', 'GroundShadow'))]
    rig = None; objs = []
    for o in dst.objects:
        if o is None: continue
        sc.collection.objects.link(o); o.name = f'{name}_{o.name}'
        if o.type == 'ARMATURE': rig = o
        elif o.type == 'MESH':
            objs.append(o); o.hide_viewport = True          # posing updates the scene many times: keep the heavy meshes out of those (renders still see them)
            if 'Proxy' in o.name: o.hide_render = True
            elif crowd and not baked and len(o.data.vertices) > 9000:
                d = o.modifiers.new('Lite', 'DECIMATE'); d.ratio = 0.22
                while o.modifiers.find('Lite') > 0: o.modifiers.move(o.modifiers.find('Lite'), 0)
    light_nodes = []
    accn = []
    for m in set(bpy.data.materials) - mats0:
        m.name = f'{name}_{m.name.split(".")[0]}'
        if m.node_tree and 'acc_glow' in m.node_tree.nodes: accn.append(m.node_tree.nodes['acc_glow'])
        if m.node_tree and 'light_dir' in m.node_tree.nodes: light_nodes.append(m.node_tree.nodes['light_dir'])
    for o in objs:                         # the armature modifier does not follow the rig object: meshes ride on it as children
        if o.parent is None: o.parent = rig; o.matrix_parent_inverse = Matrix.Identity(4)
    rig.location = (loc[0], loc[1], FLOOR * scale + (loc[2] if len(loc) > 2 else 0.0)); rig.rotation_euler = (0, 0, math.radians(rot)); rig.scale = (scale,) * 3
    for pb in rig.pose.bones:
        if 'IK_FK' in pb.keys() and pb.name.startswith('upper_arm_parent'): pb['IK_FK'] = 1.0      # arms FK, legs IK
    face = bpy.data.materials.get(f'{name}_SkinFace')
    rec = dict(name=name, rig=rig, objs=[o for o in objs if 'Proxy' not in o.name], face=face, light=light_nodes, scale=scale, crowd=crowd, acc=accn)
    CAST[name] = rec; return rec

FACES = {   # (h_L, h_R, k_L, k_R, c_L, c_R, glow)
    'fierce': (1.0, 1.0, 0.62, 0.62, 0.022, 0.022, 1.0), 'neutral': (0.92, 0.92, 0.12, 0.12, 0.060, 0.060, 1.0),
    'calm': (0.78, 0.78, 0.05, 0.05, 0.075, 0.075, 1.0), 'wide': (1.30, 1.30, 0.0, 0.0, 0.20, 0.20, 1.0),
    'narrow': (0.42, 0.42, 0.30, 0.30, 0.030, 0.030, 1.0), 'sad': (0.80, 0.80, -0.42, -0.42, 0.045, 0.045, 0.9),
    'closed': (0.10, 0.10, 0.0, 0.0, 0.20, 0.20, 0.55), 'dark': (0.92, 0.92, 0.12, 0.12, 0.060, 0.060, 0.0),
}
def face(name, state, glow=None):
    nt = CAST[name]['face'].node_tree; v = list(FACES[state])
    if glow is not None: v[6] = glow
    for k, x in zip(('h_L', 'h_R', 'k_L', 'k_R', 'c_L', 'c_R', 'glow'), v): nt.nodes[f'mask_{k}'].outputs[0].default_value = x
    CAST[name]['glow'] = v[6]
    for n in CAST[name]['acc']: n.outputs[0].default_value = v[6]            # the accents live and die with the eyes

# ------------------------------------------------------------------ poses (rest = standing, arms hanging). Directions are in the
# character's own space: x = its left, y = behind it (it faces -y), z = up.
def _upd(): bpy.context.view_layer.update()
def _h(name):
    import zlib; return zlib.crc32(name.encode())
def reset(name):
    for pb in CAST[name]['rig'].pose.bones:
        pb.location = (0, 0, 0); pb.rotation_quaternion = (1, 0, 0, 0); pb.rotation_euler = (0, 0, 0); pb.scale = (1, 1, 1)
def head(name, pitch=0.0, yaw=0.0, roll=0.0, neck=0.4):
    """pitch + = look down, yaw + = turn to its left, roll + = tilt to its left"""
    rig = CAST[name]['rig']
    for b, k in (('neck', neck), ('head', 1 - neck)):
        pb = rig.pose.bones[b]; pb.rotation_mode = 'XYZ'
        pb.rotation_euler = (math.radians(-pitch * k), math.radians(yaw * k), math.radians(-roll * k))
def body(name, dx=0.0, dy=0.0, dz=0.0, pitch=0.0, yaw=0.0, roll=0.0, chest_yaw=0.0, chest_pitch=0.0, chest_roll=0.0):
    rig = CAST[name]['rig']; pb = rig.pose.bones['torso']; pb.rotation_mode = 'XYZ'
    pb.location = (dx, dy, dz); pb.rotation_euler = (math.radians(-pitch), math.radians(roll), math.radians(yaw))
    cb = rig.pose.bones['chest']; cb.rotation_mode = 'XYZ'; cb.rotation_euler = (math.radians(-chest_pitch), math.radians(chest_roll), math.radians(chest_yaw))
def foot(name, side, dx=0.0, dy=0.0, dz=0.0, yaw=0.0, pitch=0.0):
    pb = CAST[name]['rig'].pose.bones[f'foot_ik.{side}']; pb.rotation_mode = 'XYZ'
    pb.location = (dx, dy, dz); pb.rotation_euler = (math.radians(pitch), 0, math.radians(yaw))
def _aim(rig, bone, d):
    pb = rig.pose.bones[bone]; _upd()
    M = pb.matrix.copy(); y = Vector(d).normalized(); x = Vector(M.col[0][:3]); x = (x - y * x.dot(y))
    if x.length < 1e-4: x = Vector((1, 0, 0)) - y * y.x
    x.normalize(); z = x.cross(y)
    T = Matrix((x, y, z)).transposed().to_4x4(); T.translation = M.translation
    pb.matrix = T; _upd()
def arm(name, side, upper, fore=None, hand=None):
    """aim the FK arm bones (character space vectors, pointing from joint to joint)"""
    rig = CAST[name]['rig']; _aim(rig, f'upper_arm_fk.{side}', upper)
    if fore is not None: _aim(rig, f'forearm_fk.{side}', fore)
    if hand is not None: _aim(rig, f'hand_fk.{side}', hand)
def fingers(name, side, curl=0.0):
    rig = CAST[name]['rig']
    for f in ('f_index', 'f_middle', 'f_ring', 'f_pinky'):
        for j, k in (('01', 1.0), ('02', 1.1), ('03', 0.7)):
            pb = rig.pose.bones.get(f'{f}.{j}.{side}')
            if pb: pb.rotation_mode = 'XYZ'; pb.rotation_euler = (math.radians(curl * k), 0, 0)

def shoulder(name, side, raise_=0.0, fwd=0.0):
    sg = 1 if side == 'L' else -1; _aim(CAST[name]['rig'], f'shoulder.{side}', (0.94 * sg, 0.18 - fwd, -0.29 + raise_))
ARMS = {   # (upper, forearm, finger curl): character space, written for the LEFT arm (x mirrored for the right)
    'hang': ((0.12, 0.04, -1.0), (0.05, -0.30, -1.0), 16),          # relaxed, elbow a little bent
    'hang_fwd': ((0.10, -0.16, -1.0), (0.02, -0.46, -1.0), 24),     # the arm on the free-leg side swings forward
    'hang_back': ((0.14, 0.20, -1.0), (0.10, -0.02, -1.0), 10),
    'hip': ((0.35, 0.25, -0.90), (-0.49, -0.33, -0.52), 30),        # hand resting on the hip / sash
    'behind': ((0.08, 0.30, -1.0), (-0.28, 0.34, -0.90), 22),       # hand behind the back
    'limp': ((0.13, -0.10, -1.0), (0.03, -0.26, -1.0), 30),             # dead weight: hangs a little in front of the hip, never behind it
}
def set_arm(name, side, kind, swing=0.0):
    sg = 1 if side == 'L' else -1; u, f, c = ARMS[kind]
    arm(name, side, (u[0] * sg, u[1] + swing, u[2]), (f[0] * sg, f[1] + swing, f[2])); fingers(name, side, c)
def natural(name, lean=None, arms=None, look=(0, 0, 0), ease=1.0, slump=0.0):
    """a living stance, never a soldier's: weight on one leg, hips and shoulders tilted against each other, the free
    knee bent and its foot turned out, the head off-axis, the two arms doing different things. Varies per character."""
    rnd = random.Random(_h(name) % 9973 if lean is None or arms is None else 1)
    lean = lean if lean is not None else rnd.choice((-1, 1))                  # +1: weight on its left leg
    arms = arms or rnd.choice((('hang', 'hang_fwd'), ('hip', 'hang'), ('hang_back', 'hang_fwd'), ('behind', 'hang'), ('hang', 'hip')))
    if lean < 0: arms = (arms[1], arms[0]) if rnd.random() < 0.5 else arms
    k = ease; sup, free = ('L', 'R') if lean > 0 else ('R', 'L')
    body(name, dx=0.17 * lean * k, dy=0.03, dz=-0.12 - 0.05 * slump, roll=-4.0 * lean * k, pitch=1.5 - 6 * slump, yaw=-5.0 * lean * k,
         chest_roll=6.5 * lean * k, chest_yaw=8.0 * lean * k, chest_pitch=1.0 - 8 * slump)
    foot(name, sup, yaw=(8 if sup == 'L' else -8))
    foot(name, free, dx=(-0.16 if free == 'R' else 0.16) * k, dy=-0.30 * k, dz=0.0, yaw=(-26 if free == 'R' else 26) * k, pitch=0)
    shoulder(name, sup, raise_=0.05 * k); shoulder(name, free, raise_=-0.05 * k, fwd=0.03)
    set_arm(name, 'L', arms[0]); set_arm(name, 'R', arms[1])
    head(name, pitch=look[0] + 3 * slump, yaw=look[1] - 4 * lean * k, roll=look[2] + 3.5 * lean * k)

def pose(name, kind, **kw):
    """named poses built from the helpers; every pose starts from rest"""
    reset(name); S = ('L', 'R')
    if kind == 'stand': natural(name, **{k: v for k, v in kw.items() if k in ('lean', 'arms', 'look', 'ease', 'slump')})
    elif kind == 'stand_b': natural(name, lean=kw.get('lean', -1), arms=kw.get('arms', ('hip', 'hang')), look=kw.get('look', (0, 0, 0)))
    elif kind == 'look_up':
        natural(name, look=(-kw.get('up', 26), kw.get('yaw', 0), 0), ease=0.8)
    elif kind == 'turn_away':      # face turned away and down, shoulders closed
        yw = kw.get('yaw', 55); natural(name, lean=(1 if yw > 0 else -1), arms=('hang_fwd', 'hip') if yw > 0 else ('hip', 'hang_fwd'), look=(22, yw, 0), slump=0.5)
        sgn = 1 if yw > 0 else -1; body(name, dx=0.15 * sgn, dz=-0.10, yaw=yw * 0.38, pitch=6, roll=-3 * sgn, chest_yaw=yw * 0.25, chest_roll=5 * sgn, chest_pitch=4)
    elif kind == 'step_back':
        body(name, dx=0.08, dy=0.50, dz=-0.14, pitch=-6, roll=2, chest_yaw=-12, chest_roll=-3); foot(name, 'L', dy=0.95, yaw=16); foot(name, 'R', dx=-0.1, dy=-0.12, yaw=-14)
        arm(name, 'L', (0.30, -0.10, -1), (0.05, -0.75, -0.65)); arm(name, 'R', (-0.22, -0.40, -0.9), (-0.05, -0.90, 0.10)); fingers(name, 'L', 34); fingers(name, 'R', 12)
        head(name, pitch=5, yaw=-8, roll=-4)
    elif kind == 'hand_to_mask':   # right hand rises to the face
        natural(name, lean=1, arms=('hang_back', 'hang'), look=(12, -6, -4), slump=0.35)
        arm(name, 'R', (-0.10, -0.85, -0.50), (0.45, 0.25, 0.86), (0.35, 0.35, 0.87)); fingers(name, 'R', 24)
    elif kind == 'reach':          # left arm reaches forward at face height
        sd = kw.get('side', 'L'); sg = 1 if sd == 'L' else -1          # a slow, careful hand toward someone's face: the body leans in after it
        natural(name, lean=-sg, arms=('hang', 'hang'), look=(-3, 0, 5 * sg), ease=0.8)
        body(name, dx=-0.10 * sg, dy=-0.20, dz=-0.10, pitch=kw.get('lean_fwd', -9), roll=2 * sg, chest_yaw=-14 * sg, chest_pitch=kw.get('lean_fwd', -9) * 0.6, chest_roll=-4 * sg)
        foot(name, sd, dy=-0.85, yaw=10 * sg); foot(name, 'R' if sd == 'L' else 'L', dy=0.25, yaw=-18 * sg)
        arm(name, sd, (0.10 * sg, -0.90, -0.36), (-0.12 * sg, -0.82, 0.56), (-0.10 * sg, -0.88, 0.46)); fingers(name, sd, 20)
    elif kind == 'hang':           # unlit: arms dead, head dropped
        r = random.Random(_h(name) % 7919); ln = r.choice((-1, 1))                 # gone out: the weight sags to one side, nothing holds the head
        natural(name, lean=ln, arms=('limp', 'limp'), look=(kw.get('drop', 24), 6 * ln, kw.get('roll', 4) + 7 * ln), ease=0.75, slump=0.55)
        shoulder(name, 'L', raise_=-0.03 - 0.03 * ln, fwd=0.10); shoulder(name, 'R', raise_=-0.03 + 0.03 * ln, fwd=0.10)
    elif kind == 'walk':           # one frame of a slow walk: ph in 0..1
        ph = kw.get('ph', 0.0); a = math.sin(2 * math.pi * ph); c = math.cos(2 * math.pi * ph); st = kw.get('stride', 0.95)
        body(name, dz=-0.08 - 0.05 * abs(c), roll=1.5 * a, chest_yaw=-7 * a, pitch=3)
        foot(name, 'L', dy=-st * a, dz=0.30 * max(0.0, c), pitch=-18 * max(0.0, c), yaw=6)
        foot(name, 'R', dy=st * a, dz=0.30 * max(0.0, -c), pitch=-18 * max(0.0, -c), yaw=-6)
        arm(name, 'L', (0.10, 0.30 * a + 0.02, -1), (0.05, 0.30 * a - 0.18, -1)); arm(name, 'R', (-0.10, -0.30 * a + 0.02, -1), (-0.05, -0.30 * a - 0.18, -1))
        for s in S: fingers(name, s, 18)
    else: raise ValueError(kind)
    _upd()

# ------------------------------------------------------------------ motion: keys are snapshots of a pose; frames blend between them
def ease(t): t = min(1.0, max(0.0, t)); return t * t * (3 - 2 * t)
def ramp(f, a, b): return 0.0 if b <= a else min(1.0, max(0.0, (f - a) / (b - a)))
def snap(name):
    _upd(); return {pb.name: pb.matrix_basis.copy() for pb in CAST[name]['rig'].pose.bones}
def key(name, kind, tweak=None, **kw):
    pose(name, kind, **kw)
    if tweak: tweak(name); _upd()
    return snap(name)
LAG = (('head', -0.10), ('neck', -0.10), ('forearm', 0.10), ('hand', 0.16), ('f_', 0.20), ('thumb', 0.20), ('chest', -0.04))
def mix(name, a, b, u, lag=1.0):
    """blend two keys; u is raw 0..1. The head leads, the hands trail, so nothing arrives at once."""
    for pb in CAST[name]['rig'].pose.bones:
        A = a[pb.name]; Bm = b[pb.name]
        if A == Bm: pb.matrix_basis = A; continue
        off = next((o for k, o in LAG if pb.name.startswith(k)), 0.0) * lag
        t = ease((u - max(0.0, off)) / (1 - abs(off))) if off >= 0 else ease(u / (1 + off))
        la, qa, sa = A.decompose(); lb, qb, sb = Bm.decompose()
        pb.matrix_basis = Matrix.LocRotScale(la.lerp(lb, t), qa.slerp(qb, t), sa.lerp(sb, t))
def put(name, a): mix(name, a, a, 0.0)
def breathe(name, f, amp=1.0):
    """a held pose still breathes and shifts its weight; call after the pose is set"""
    rig = CAST[name]['rig']; ph = (_h(name) % 628) / 100.0; t = f / 24.0
    b = math.sin(t * 2 * math.pi / 3.6 + ph); w = math.sin(t * 2 * math.pi / 7.3 + ph * 1.7)
    for bone, ax, deg in (('chest', 'X', -1.1 * b), ('head', 'X', 0.55 * b + 0.5 * w), ('head', 'Z', 0.7 * w), ('torso', 'Y', 0.45 * w)):
        pb = rig.pose.bones[bone]; pb.matrix_basis = pb.matrix_basis @ Matrix.Rotation(math.radians(deg * amp), 4, ax)
    for sd in ('L', 'R'):
        pb = rig.pose.bones[f'shoulder.{sd}']; pb.matrix_basis = pb.matrix_basis @ Matrix.Rotation(math.radians(0.9 * b * amp), 4, 'X')
    tb = rig.pose.bones['torso']; tb.location.x += 0.012 * w * amp
FACE_K = ('h_L', 'h_R', 'k_L', 'k_R', 'c_L', 'c_R', 'glow')
def face_mix(name, a, b, t, glow=None):
    nt = CAST[name]['face'].node_tree; v = [x + (y - x) * t for x, y in zip(FACES[a], FACES[b])]
    if glow is not None: v[6] = glow
    for k, x in zip(FACE_K, v): nt.nodes[f'mask_{k}'].outputs[0].default_value = x
    CAST[name]['glow'] = v[6]
    for n in CAST[name]['acc']: n.outputs[0].default_value = v[6]
def flicker(f, marks, rest):
    """glow by frame from (frame, value) marks; holds the last value"""
    if f <= marks[0][0]: return marks[0][1]
    for (fa, va), (fb, vb) in zip(marks, marks[1:]):
        if fa <= f < fb: return va if (fb - fa) <= 3 else va + (vb - va) * (f - fa) / (fb - fa)
    return rest
def place(name, x, y, z=0.0, rot=None):
    rec = CAST[name]; rig = rec['rig']; rig.location = (x, y, FLOOR * rec['scale'] + z)
    if rot is not None: rig.rotation_euler = (0, 0, math.radians(rot))
WALK_T = 1.15                              # seconds for one full cycle of the slow walk
def walk(name, f, x0, y0, rot, ph0=0.0, stride=0.95, z=0.0, limp=False):
    """walk in a straight line: the body travels exactly what the planted foot pushes back"""
    t = f / 24.0; sc_ = CAST[name]['scale']; v = 4.0 * stride * sc_ / WALK_T * 0.64      # 0.64: mean of |cos| , the sine stance
    r = math.radians(rot); pose(name, 'walk', ph=ph0 + t / WALK_T, stride=stride)
    if limp:
        for sd in ('L', 'R'): set_arm(name, sd, 'limp')
    place(name, x0 + math.sin(r) * v * t, y0 - math.cos(r) * v * t, z, rot)
STAIR_T = 0.80                             # seconds per tread when going down
def stair_walk(name, f, x, p0=0.0, limp=True, drop=14, yaw=0.0):
    """go down the long stair facing +Y, one tread per step, feet landing on the treads' centres"""
    reset(name); rec = CAST[name]; sc_ = rec['scale']; p = p0 + (f / 24.0) / STAIR_T
    yb = STEP_D * p + STEP_D / 2; zb = -STEP_H * p - 0.30 - 0.40 * abs(math.sin(math.pi * p))      # high over the planted foot, sinking as the next one reaches down
    place(name, x, yb, zb, 180.0)
    def footpos(par):                       # par 0: lands on even treads, 1: on odd
        q = (p - par) / 2.0; k = math.floor(q + 0.25); fr = (q + 0.25 - k) * 2.0      # fr 0..1 planted on tread 2k+par, 1..2 swinging to the next
        n = 2 * k + par
        if fr <= 1.0: return STEP_D * n + STEP_D / 2, -STEP_H * n, 0.0
        s_ = ease(fr - 1.0); return STEP_D * (n + 2 * s_) + STEP_D / 2, -STEP_H * (n + 2 * s_) + 0.75 * math.sin(math.pi * s_), -22 * math.sin(math.pi * s_)
    for sd, par, sx in (('L', 0, 1), ('R', 1, -1)):
        fy, fz, pt = footpos(par)
        foot(name, sd, dy=-(fy - yb) / sc_, dz=(fz - zb) / sc_, yaw=6 * sx, pitch=pt)
    a = math.sin(math.pi * p)
    body(name, pitch=-5, roll=2.0 * a, chest_yaw=-5 * a, chest_pitch=-6)
    for sd in ('L', 'R'):
        if limp: set_arm(name, sd, 'limp', swing=0.06 * a * (1 if sd == 'L' else -1))
        else: set_arm(name, sd, 'hang', swing=0.22 * a * (1 if sd == 'L' else -1))
    head(name, pitch=drop, yaw=yaw, roll=3 * a); _upd()

# ------------------------------------------------------------------ camera and passes
def camera(loc, tgt, lens, res=(1080, 1920)):
    cd = bpy.data.cameras.new('Cam'); cd.lens = lens; cd.clip_end = 2000; cd.sensor_fit = 'VERTICAL' if res[1] > res[0] else 'HORIZONTAL'
    co = bpy.data.objects.new('Cam', cd); sc.collection.objects.link(co); co.location = Vector(loc)
    co.rotation_euler = (Vector(tgt) - co.location).to_track_quat('-Z', 'Y').to_euler(); sc.camera = co
    sc.render.resolution_x, sc.render.resolution_y = res; return co

def _mat_emit(name, build):
    m = bpy.data.materials.new(name); m.use_nodes = True; nt = m.node_tree; nt.nodes.clear(); col = build(nt)
    em = nt.nodes.new('ShaderNodeEmission'); nt.links.new(col, em.inputs[0])
    tr = nt.nodes.new('ShaderNodeBsdfTransparent'); geo = nt.nodes.new('ShaderNodeNewGeometry'); mx = nt.nodes.new('ShaderNodeMixShader')
    nt.links.new(geo.outputs['Backfacing'], mx.inputs[0]); nt.links.new(em.outputs[0], mx.inputs[1]); nt.links.new(tr.outputs[0], mx.inputs[2])
    o = nt.nodes.new('ShaderNodeOutputMaterial'); nt.links.new(mx.outputs[0], o.inputs[0]); return m
ZMAX = 600.0; WY0, WY1 = -120.0, 480.0
def _b_nrm(nt):
    g = nt.nodes.new('ShaderNodeNewGeometry'); v = nt.nodes.new('ShaderNodeVectorMath'); v.operation = 'MULTIPLY_ADD'
    nt.links.new(g.outputs['Normal'], v.inputs[0]); v.inputs[1].default_value = (0.5,) * 3; v.inputs[2].default_value = (0.5,) * 3; return v.outputs[0]
def _b_z(nt):
    c = nt.nodes.new('ShaderNodeCameraData'); m = nt.nodes.new('ShaderNodeMath'); m.operation = 'DIVIDE'
    nt.links.new(c.outputs['View Distance'], m.inputs[0]); m.inputs[1].default_value = ZMAX
    p = nt.nodes.new('ShaderNodeMath'); p.operation = 'POWER'; nt.links.new(m.outputs[0], p.inputs[0]); p.inputs[1].default_value = 0.5; return p.outputs[0]
def _b_wy(nt):
    g = nt.nodes.new('ShaderNodeNewGeometry'); s = nt.nodes.new('ShaderNodeSeparateXYZ'); nt.links.new(g.outputs['Position'], s.inputs[0])
    m = nt.nodes.new('ShaderNodeMapRange'); m.inputs['From Min'].default_value = WY0; m.inputs['From Max'].default_value = WY1
    nt.links.new(s.outputs['Y'], m.inputs['Value']); return m.outputs['Result']
PM = {}
def _pass_mats():
    if PM: return PM
    PM['nrm'] = _mat_emit('PassNormal', _b_nrm); PM['z'] = _mat_emit('PassZ', _b_z); PM['wy'] = _mat_emit('PassWY', _b_wy)
    d = bpy.data.materials.new('PassDiffuse'); d.use_nodes = True; bs = d.node_tree.nodes['Principled BSDF']
    bs.inputs['Base Color'].default_value = (0.8, 0.8, 0.8, 1); bs.inputs['Roughness'].default_value = 1.0
    try: bs.inputs['Specular IOR Level'].default_value = 0.0
    except Exception: pass
    PM['dif'] = d; return PM

def setup_render(gpu=False):
    r = sc.render; r.engine = 'CYCLES'; sc.cycles.device = 'CPU'; sc.cycles.use_denoising = False
    sc.cycles.max_bounces = 0; sc.cycles.transparent_max_bounces = 24; sc.cycles.pixel_filter_type = 'BLACKMAN_HARRIS'; sc.cycles.filter_width = 1.2
    sc.view_settings.look = 'None'; r.film_transparent = True; r.use_persistent_data = True
    w = bpy.data.worlds.new('W'); sc.world = w; w.use_nodes = True; w.node_tree.nodes['Background'].inputs[1].default_value = 0.0
    if gpu:
        prefs = bpy.context.preferences.addons['cycles'].preferences; kind = None
        for t in ('OPTIX', 'CUDA'):
            try:
                prefs.compute_device_type = t; prefs.refresh_devices()
                if any(d.type == t for d in prefs.devices): kind = t; break
            except Exception: pass
        if kind:
            for d in prefs.devices: d.use = d.type == kind
            sc.cycles.device = 'GPU'
        print('DEVICE', kind or 'CPU', flush=True)

def _render(path, override=None, raw=False, samples=12, lights=None, exr=False, sky=0.0):
    vl = bpy.context.view_layer; vl.material_override = override
    for o, g in LIGHTS: o.hide_render = lights is None or g not in lights
    sc.world.node_tree.nodes['Background'].inputs[0].default_value = (0.45, 0.55, 1.0, 1); sc.world.node_tree.nodes['Background'].inputs[1].default_value = sky
    sc.view_settings.view_transform = 'Raw' if raw else 'Standard'; sc.cycles.samples = samples
    sc.cycles.use_denoising = bool(exr)          # only the light passes: a diffuse light field denoises cleanly, drawn lines would smear
    isz = os.path.basename(path).startswith(('z_', 'wy_')); im = sc.render.image_settings
    if exr: im.file_format = 'OPEN_EXR'; im.color_mode = 'RGBA'; im.color_depth = '16'; im.exr_codec = 'ZIP'
    else: im.file_format = 'PNG'; im.color_mode = 'BW' if isz else 'RGBA'; im.color_depth = '16' if isz else '8'
    sc.render.filepath = path; bpy.ops.render.render(write_still=True)

def _show(setd, chars, sets, cam_chars=True, cam_sets=True, ground_only=False):
    for rec in CAST.values():
        for o in rec['objs']: o.hide_render = not chars; o.visible_camera = cam_chars
    for o in setd['objs']: o.hide_render = not sets; o.visible_camera = cam_sets and (not ground_only or o in setd['ground'])

def aim_toon_at_camera(cam, tgt):
    v = (Vector(cam) - Vector(tgt)).normalized()
    for rec in CAST.values():
        for n in rec['light']:
            for i in range(3): n.inputs[i].default_value = v[i]

def eye_lights():
    """a small coloured light in front of every lit mask, so eyes tint what is near them"""
    for name, rec in CAST.items():
        g = rec.get('glow', 1.0); key = 'eye_' + name
        if key in rec:
            old = rec.pop(key); LIGHTS[:] = [(o, gr) for o, gr in LIGHTS if o is not old]; bpy.data.objects.remove(old)
        if g <= 0.02: continue
        nt = rec['face'].node_tree; col = (1, 1, 1)
        for n in nt.nodes:
            if n.bl_idname == 'ShaderNodeMix' and n.data_type == 'RGBA' and not n.inputs[7].is_linked and n.inputs[0].is_linked:
                c = n.inputs[7].default_value
                if max(c[:3]) > 0.6 and (max(c[:3]) - min(c[:3])) > 0.4: col = c[:3]
        rig = rec['rig']; M = rig.matrix_world @ rig.pose.bones['DEF-spine.006'].matrix
        p = M.translation + Vector(M.col[1][:3]).normalized() * 0.35 * rec['scale'] - Vector(M.col[2][:3]).normalized() * 0.0
        fwd = (rig.matrix_world.to_3x3() @ Vector((0, -1, 0))).normalized()
        rec[key] = point(p + fwd * 1.5 * rec['scale'] - Vector((0, 0, 0.5)), col, 26 * U * g, 0.3, group='eyes')

def static_passes(setd, out, meta, lamps_off=False, samples=(64, 48)):
    os.makedirs(out, exist_ok=True); P = _pass_mats()
    emit0 = {}
    _show(setd, False, True)
    _render(f'{out}/alb_bg.png', samples=samples[0]); _render(f'{out}/z_bg.png', P['z'], raw=True, samples=4); _render(f'{out}/wy_bg.png', P['wy'], raw=True, samples=4)
    for m in bpy.data.materials:                      # self-lit parts only
        if m.node_tree and 'E' in m.node_tree.nodes and not m.get('emit'):
            e = m.node_tree.nodes['E']; emit0[m.name] = e.inputs[1].default_value; e.inputs[1].default_value = 0.0
    _render(f'{out}/emit_bg.png', samples=16)
    for n, v in emit0.items(): bpy.data.materials[n].node_tree.nodes['E'].inputs[1].default_value = v
    _render(f'{out}/lit_bg.exr', P['dif'], raw=True, samples=samples[1], lights=('lamp', 'sky'), exr=True, sky=meta.get('sky', 0.05))
    if lamps_off: _render(f'{out}/lit0_bg.exr', P['dif'], raw=True, samples=samples[1], lights=('sky',), exr=True, sky=meta.get('sky', 0.05))
    _show(setd, False, True, ground_only=True)
    _render(f'{out}/g0.exr', P['dif'], raw=True, samples=32, lights=('lamp', 'sky'), exr=True, sky=meta.get('sky', 0.05)); _render(f'{out}/z_g.png', P['z'], raw=True, samples=4)
    json.dump(meta, open(f'{out}/meta.json', 'w'))

def frame_passes(setd, out, info, samples=(24, 32)):
    _upd()
    from bpy_extras.object_utils import world_to_camera_view
    os.makedirs(out, exist_ok=True); P = _pass_mats(); eye_lights()
    _show(setd, True, False)
    _render(f'{out}/alb_ch.png', samples=samples[0]); _render(f'{out}/nrm_ch.png', P['nrm'], raw=True, samples=6); _render(f'{out}/z_ch.png', P['z'], raw=True, samples=4)
    _show(setd, True, True, cam_sets=False)
    _render(f'{out}/lit_ch.exr', P['dif'], raw=True, samples=samples[1], lights=('lamp', 'sky', 'eyes'), exr=True, sky=info.get('sky', 0.05))
    if info.get('lamps_off'): _render(f'{out}/lit0_ch.exr', P['dif'], raw=True, samples=samples[1], lights=('sky', 'eyes'), exr=True, sky=info.get('sky', 0.05))
    _show(setd, True, True, cam_chars=False, ground_only=True)
    _render(f'{out}/g1.exr', P['dif'], raw=True, samples=32, lights=('lamp', 'sky', 'eyes'), exr=True, sky=info.get('sky', 0.05))
    pts = {}
    for name, rec in CAST.items():
        rig = rec['rig']
        for k, b in (('head', 'DEF-spine.006'), ('chest', 'DEF-spine.003'), ('handL', 'DEF-hand.L'), ('handR', 'DEF-hand.R')):
            w = (rig.matrix_world @ rig.pose.bones[b].matrix).translation; q = world_to_camera_view(sc, sc.camera, w)
            pts[f'{name}_{k}'] = {'w': list(w), 'uv': [q.x, 1 - q.y], 'glow': rec.get('glow', 1.0)}
    info = dict(info); info['pts'] = pts; json.dump(info, open(f'{out}/meta.json', 'w'))
