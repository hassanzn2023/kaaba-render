# DIM: build one shot and render its passes.
#   blender -b -P dim_shot.py -- <shot> <outdir> <castdir> [frames "0" | "0-47" | "0-119/2" | "list:0,12"] [WxH] [gpu]
import bpy, sys, os, math, random, json
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
bpy.ops.wm.read_factory_settings(use_empty=True)
import dim_lib as D
from dim_lib import pose, face, head, body, arm, foot, load_char, CAST
a = sys.argv[sys.argv.index('--') + 1:]
SHOT, OUT, CASTD = a[0], a[1], a[2]
FR = a[3] if len(a) > 3 else '0'
STEP = int(FR.split('/')[1]) if '/' in FR else 1; FR = FR.split('/')[0]          # "0-119/2": every second frame (drawn on twos)
FRAMES = [int(x) for x in FR[5:].split(',')] if FR.startswith('list:') else (list(range(int(FR.split('-')[0]), int(FR.split('-')[1]) + 1, STEP)) if '-' in FR else [int(FR)])
RES = tuple(int(x) for x in a[4].split('x')) if len(a) > 4 else (1080, 1920)
GPU = len(a) > 5 and a[5] == 'gpu'
def C(name, who=None, **kw): return load_char(name, f'{CASTD}/{who or name}.blend', **kw)

def crowd_market(rnd, skip=(), n=8, ymin=6, ymax=95):
    """townspeople along the alley: some walk away, some come toward us, some stand at the stalls. Returns their tick."""
    spots = []; acts = []
    for i in range(1, n + 1):
        if f'C{i}' in skip: continue
        for _ in range(40):
            x = rnd.uniform(-8.0, 8.0); y = rnd.uniform(ymin, ymax)
            if all((x - sx) ** 2 + (y - sy) ** 2 > 20 for sx, sy in spots): break
        spots.append((x, y)); k = rnd.random(); nm = f'C{i}'
        rot = 180 + rnd.uniform(-12, 12) if k < 0.4 else rnd.uniform(-12, 12) if k < 0.65 else (90 if x < 0 else -90) + rnd.uniform(-20, 20)
        C(nm, loc=(x, y), rot=rot, scale=rnd.uniform(0.93, 1.05), crowd=True)
        face(nm, rnd.choice(('neutral', 'calm', 'calm', 'narrow')))
        if k < 0.65: acts.append(('walk', nm, x, y, rot, rnd.random(), rnd.uniform(0.80, 0.98)))
        else: acts.append(('stand', nm, D.key(nm, 'stand', look=(rnd.uniform(4, 16), rnd.uniform(-20, 20), 0))))
    def tick(f):
        for a in acts:
            if a[0] == 'walk': D.walk(a[1], f, a[2], a[3], a[4], ph0=a[5], stride=a[6])
            else: D.put(a[1], a[2]); D.breathe(a[1], f)
    return tick

def s01(f):      # the bell tower over the sleeping city
    S = D.build_roof()
    return S, ((-10.0, -16.0, 15.0), (58.0, 300.0, 60.0), 30), dict(focus=300.0, gain=1.0, dof=0.0, sky=0.06, moon=[0.26, 0.15], set='roof', len=96), None
def s02(f):      # the market alive
    rnd = random.Random(11); S = D.build_market()
    tick = crowd_market(rnd, ymin=-12, ymax=62)
    return S, ((2.6, -30.0, 7.0), (-0.6, 40.0, 9.0), 27), dict(focus=34.0, gain=1.0, len=120), tick
def s03(f):      # SOL: his light flickers once; a hand goes to the mask
    rnd = random.Random(3); S = D.build_market()
    C('SOL', loc=(-1.2, 14.0), rot=8)
    A = D.key('SOL', 'stand', lean=1, arms=('hang_back', 'hang'), look=(1, -10, 0), slump=0.05); B = D.key('SOL', 'hand_to_mask')
    far = [('C2', 6.5, 30.0, 172), ('C5', -9.5, 44.0, 6), ('C7', 7.5, 50.0, 184), ('C4', 8.5, 70.0, -4)]; ph = {n: rnd.random() for n, *_ in far}       # all kept clear of his head and shoulders
    for n, x, y, rot in far: C(n, loc=(x, y), rot=rot, crowd=True); face(n, 'calm')
    marks = [(0, 1.0), (30, 1.0), (32, 0.20), (34, 0.95), (36, 0.10), (40, 0.75), (44, 0.30), (48, 0.60), (60, 0.45)]
    def tick(f):
        D.mix('SOL', A, B, D.ramp(f, 46, 84)); D.breathe('SOL', f)
        D.face_mix('SOL', 'calm', 'sad', D.ease(D.ramp(f, 30, 60)), glow=D.flicker(f, marks, 0.45) * (1 + 0.06 * math.sin(f * 0.9)))
        for n, x, y, rot in far: D.walk(n, f, x, y, rot, ph0=ph[n])
    return S, ((0.9, 5.9, 5.5), (-1.3, 14.0, 5.25), 58), dict(focus=8.4, gain=1.0, len=120), tick
def s04(f):      # the bell: every head turns up to the tower
    rnd = random.Random(4); S = D.build_market(); K = []
    spots = [(-6.5, 10, 'C1'), (4.8, 13, 'C2'), (-2.0, 20, 'C3'), (7.2, 25, 'C4'), (-7.4, 31, 'C5'), (1.6, 36, 'C6'), (-3.6, 46, 'C7'), (5.4, 52, 'C8')]
    for x, y, n in spots:
        C(n, loc=(x, y), rot=180 + rnd.uniform(-25, 25), scale=rnd.uniform(0.94, 1.04), crowd=True)
        A = D.key(n, 'stand', look=(rnd.uniform(6, 18), rnd.uniform(-30, 30), 0)); B = D.key(n, 'look_up', up=rnd.uniform(24, 34), yaw=rnd.uniform(-8, 8))
        K.append((n, A, B, rnd.uniform(10, 26), rnd.uniform(12, 20)))
    def tick(f):
        for n, A, B, t0, d in K:
            u = D.ramp(f, t0, t0 + d); D.mix(n, A, B, u); D.breathe(n, f, 0.7); D.face_mix(n, 'calm', 'wide', D.ease(u))
    return S, ((0.6, -9.0, 3.2), (0.0, 60.0, 30.0), 24), dict(focus=30.0, gain=1.0, dof=0.3, len=72), tick
def s05(f):      # one light goes out; the others step away and turn their faces
    rnd = random.Random(5); S = D.build_market()
    C('C1', loc=(0.3, 22.0), rot=24)
    def hand(n):
        arm(n, 'R', (-0.20, -0.42, -0.88), (0.22, -0.80, 0.42), (0.15, -0.85, 0.35)); D.fingers(n, 'R', 14); head(n, pitch=30, yaw=-16, roll=-5)
    A = D.key('C1', 'stand', lean=-1, arms=('hang', 'hang_fwd'), look=(2, 8, 0)); B = D.key('C1', 'stand', tweak=hand, lean=1, arms=('limp', 'limp'), slump=0.45)
    ring = [('C3', -5.2, 20.5, -70, 'turn_away', 50), ('C5', 5.6, 21.5, 74, 'turn_away', -55), ('C2', -3.6, 29.0, -160, 'step_back', 0),
            ('C6', 4.4, 30.0, 160, 'turn_away', -40), ('C4', -6.0, 12.5, -40, 'step_back', 0), ('C7', 6.2, 13.5, 46, 'turn_away', -60), ('C8', 0.8, 38.0, 185, 'turn_away', 40)]
    K = []
    for n, x, y, rot, p, yaw in ring:
        C(n, loc=(x, y), rot=rot, scale=rnd.uniform(0.94, 1.04), crowd=True)
        a = D.key(n, 'stand', look=(rnd.uniform(0, 8), rnd.uniform(-10, 10), 0)); b = D.key(n, p, yaw=yaw) if p == 'turn_away' else D.key(n, p)
        K.append((n, a, b, rnd.uniform(40, 62), rnd.uniform(14, 22), 'narrow' if p == 'turn_away' else 'wide'))
    marks = [(0, 1.0), (10, 1.0), (12, 0.25), (14, 0.90), (17, 0.12), (20, 0.65), (24, 0.08), (27, 0.35), (30, 0.0)]
    def tick(f):
        D.mix('C1', A, B, D.ramp(f, 34, 78)); D.breathe('C1', f); D.face_mix('C1', 'calm', 'neutral', D.ease(D.ramp(f, 10, 30)), glow=D.flicker(f, marks, 0.0))
        for n, a, b, t0, d, fc in K:
            u = D.ramp(f, t0, t0 + d); D.mix(n, a, b, u); D.breathe(n, f, 0.7); D.face_mix(n, 'calm', fc, D.ease(u))
    return S, ((-0.6, 2.0, 5.0), (0.3, 22.0, 5.2), 34), dict(focus=20.0, gain=1.0, dof=0.4, len=120), tick
def s08(f):      # NOX: no light in her eyes
    S = D.build_market()
    C('NOX', loc=(1.0, 12.0), rot=14)
    A = D.key('NOX', 'stand', lean=-1, arms=('hang', 'hang_back'), look=(9, -22, 3)); B = D.key('NOX', 'stand', lean=-1, arms=('hang', 'hang_back'), look=(-3, -8, 0))
    rnd = random.Random(8); bg = crowd_market(rnd, n=5, ymin=30, ymax=90)
    def tick(f):
        D.mix('NOX', A, B, D.ramp(f, 24, 84), lag=0.0); D.breathe('NOX', f)
        bl = max(0.0, 1 - abs(f - 96) / 5.0)                      # one slow blink of the dull eyes
        D.face_mix('NOX', 'dark', 'closed', bl, glow=0.0); bg(f)
    return S, ((-1.6, 3.6, 5.75), (1.0, 12.0, 5.55), 62), dict(focus=8.9, gain=1.0, len=120), tick
def s07(f):      # all faces turned away, but one: NOX watches him go
    rnd = random.Random(7); S = D.build_market()
    C('NOX', loc=(0.6, 30.0), rot=4); C('C1', loc=(-0.9, 12.5), rot=14); face('C1', 'neutral', glow=0.0)
    A = D.key('NOX', 'stand', lean=1, arms=('hang', 'hang_fwd'), look=(2, -4, 0)); B = D.key('NOX', 'stand', lean=-1, arms=('hang_fwd', 'hang'), look=(6, -24, 2))
    K = []
    for n, x, y, rot, yaw in (('C3', -7.6, 26.0, -80, 30), ('C5', 7.4, 27.5, 84, -30), ('C2', -6.4, 38.0, -100, 25), ('C6', 6.6, 39.0, 104, -25), ('C4', -3.0, 50.0, 170, 20), ('C7', 4.2, 55.0, 190, -20)):
        C(n, loc=(x, y), rot=rot, scale=rnd.uniform(0.94, 1.04), crowd=True); K.append((n, D.key(n, 'turn_away', yaw=yaw))); face(n, 'narrow')
    def tick(f):
        D.mix('NOX', A, B, D.ramp(f, 40, 110)); D.breathe('NOX', f); face('NOX', 'dark')
        D.walk('C1', f, -0.9, 12.5, 14, ph0=0.1, stride=0.62, limp=True); head('C1', pitch=20, roll=5); D._upd()      # the unlit man leaves past the camera, a dark soft shape
        for n, k in K: D.put(n, k); D.breathe(n, f, 0.8)
    return S, ((1.4, 4.5, 6.3), (0.4, 30.0, 5.3), 38), dict(focus=25.6, gain=1.0, len=144), tick
def Z(y): return D.stair_z(y)
def s06(f):      # the unlit man goes down alone; the lamps die behind him
    S = D.build_stairs(); C('C1', loc=(-1.0, 40.0, Z(40.0)), rot=180); face('C1', 'neutral', glow=0.0)
    def tick(f): D.stair_walk('C1', f, -1.0, p0=13.3, limp=True, drop=16)
    return S, ((2.6, 30.5, Z(30.5) + 8.2), (-0.9, 50.0, Z(50.0) + 4.6), 36), dict(focus=26.0, gain=1.0, lamps_off=True, dof=0.3, sky=0.02, key=[0.3, -0.5, 0.8], len=120), tick
def s09(f):      # the unlit stand on the stair, backs to us; NOX walks down between them
    rnd = random.Random(9); S = D.build_stairs(); K = []
    rows = [('C1', -5.6, 30), ('C2', 4.8, 36), ('C3', -1.2, 45), ('C4', 6.4, 51), ('C5', -6.6, 57), ('C6', 1.4, 66), ('C7', -3.4, 78), ('C8', 5.6, 87)]
    for n, x, y in rows:
        C(n, loc=(x, y + 1.2, Z(y + 1.2)), rot=180 + rnd.uniform(-6, 6), scale=rnd.uniform(0.94, 1.04), crowd=True)
        K.append((n, D.key(n, 'hang', drop=rnd.uniform(14, 28), roll=rnd.uniform(-6, 6)))); face(n, 'neutral', glow=0.0)
    C('NOX', loc=(0.9, 20.0, Z(20.0)), rot=180); face('NOX', 'dark')
    def tick(f):
        D.stair_walk('NOX', f, 0.9, p0=6.0, limp=False, drop=8, yaw=14 * math.sin(f / 144 * math.pi))
        for n, k in K: D.put(n, k); D.breathe(n, f, 0.6)
    return S, ((2.2, -3.0, 13.5), (0.0, 52.0, -22.0), 35), dict(focus=30.0, gain=1.0, lamps_off=True, dof=0.3, sky=0.02, key=[0.3, -0.5, 0.8], len=144), tick
def s10(f):      # the two of them, apart, the tower behind
    S = D.build_roof()
    C('SOL', loc=(-5.2, 7.0), rot=58); C('NOX', loc=(5.4, 11.0), rot=-64)
    A = D.key('SOL', 'stand', lean=1, arms=('hip', 'hang'), look=(-6, -40, 0)); B = D.key('SOL', 'stand', lean=1, arms=('hip', 'hang'), look=(2, 16, 0))
    A2 = D.key('NOX', 'stand', lean=-1, arms=('hang_fwd', 'behind'), look=(8, 30, 0)); B2 = D.key('NOX', 'stand', lean=1, arms=('hang', 'hang_fwd'), look=(2, -14, 0))
    marks = [(0, 0.8), (100, 0.8), (102, 0.25), (104, 0.8), (107, 0.15), (112, 0.7), (130, 0.8)]
    def tick(f):
        D.mix('SOL', A, B, D.ramp(f, 26, 60)); D.breathe('SOL', f); face('SOL', 'calm', glow=D.flicker(f, marks, 0.8))
        D.mix('NOX', A2, B2, D.ramp(f, 66, 112)); D.breathe('NOX', f); face('NOX', 'dark')
    return S, ((-1.0, -19.0, 8.6), (1.2, 30.0, 9.5), 27), dict(focus=28.0, gain=1.5, dof=0.25, sky=0.06, moon=[0.20, 0.13], set='roof', key=[-0.4, -0.5, 0.75], len=144), tick
def s11(f):      # his light fails; her hand goes to his mask
    S = D.build_roof(lantern=(6.2, 19.5))
    C('SOL', loc=(-1.45, 14.0), rot=84); C('NOX', loc=(1.6, 14.2), rot=-86)
    A = D.key('SOL', 'stand', lean=-1, arms=('hang', 'hang_back'), look=(20, 6, -6), slump=0.25); B = D.key('SOL', 'stand', lean=-1, arms=('hang', 'hang_back'), look=(6, 0, -3), slump=0.0)
    A2 = D.key('NOX', 'stand', lean=1, arms=('hang', 'hang_fwd'), look=(0, 0, 0)); B2 = D.key('NOX', 'reach', side='R')
    marks = [(0, 0.55), (14, 0.55), (16, 0.15), (18, 0.50), (30, 0.45), (32, 0.08), (35, 0.40), (56, 0.35), (58, 0.05), (62, 0.30), (90, 0.22), (92, 0.04), (96, 0.18)]
    def tick(f):
        D.mix('SOL', A, B, D.ramp(f, 60, 104)); D.breathe('SOL', f); face('SOL', 'sad', glow=D.flicker(f, marks, 0.18))
        D.mix('NOX', A2, B2, D.ramp(f, 22, 106)); D.breathe('NOX', f, 0.6); face('NOX', 'dark')
    return S, ((0.5, -1.2, 5.9), (0.0, 14.0, 5.0), 34), dict(focus=15.2, gain=1.7, dof=0.6, sky=0.06, moon=[0.80, 0.11], set='roof', key=[0.5, -0.6, 0.62], len=120), tick
SHOTS = {'S01': s01, 'S02': s02, 'S03': s03, 'S04': s04, 'S05': s05, 'S06': s06, 'S07': s07, 'S08': s08, 'S09': s09, 'S10': s10, 'S11': s11}

D.setup_render(GPU)
S, (cl, ct, lens), meta, TICK = SHOTS[SHOT](FRAMES[0])
cam = D.camera(cl, ct, lens, RES); D.aim_toon_at_camera(cl, ct)
meta.update(shot=SHOT, cam=list(cl), tgt=list(ct), lens=lens, size=list(RES), zmax=D.ZMAX, wy=[D.WY0, D.WY1])
print('CAST', list(CAST), 'set objs', len(S['objs']), 'lights', len(D.LIGHTS), flush=True)
import time; t0 = time.time()
if not os.path.exists(f'{OUT}/static/meta.json'): D.static_passes(S, f'{OUT}/static', meta, lamps_off=meta.get('lamps_off', False)); print('STATIC sec %.0f' % (time.time() - t0), flush=True)
for f in FRAMES:
    if os.path.exists(f'{OUT}/f{f:04d}/meta.json'): continue
    t0 = time.time()
    if TICK: TICK(f); print('TICK sec %.1f' % (time.time() - t0), flush=True)
    D.frame_passes(S, f'{OUT}/f{f:04d}', dict(frame=f, lamps_off=meta.get('lamps_off', False), sky=meta.get('sky', 0.05))); print('FRAME', f, 'sec %.0f' % (time.time() - t0), flush=True)
print('ALL DONE')
