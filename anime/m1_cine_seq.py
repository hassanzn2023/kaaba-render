# Cinematic SHOT (locked camera): passes for a frame range, for m1_cine_seq_comp.py. Resumable (skips finished frames).
#   blender -b fight20_v8.blend -P m1_cine_seq.py -- A_m1.blend B_m1.blend outdir <f0-f1> camx,camy,camz tx,ty,tz lens sunx,suny,sunz WxH [faces.json]
# Once per shot (static/):  alb_bg, z_bg, lit_bg (trees only), g0 (ground alone, trees casting), z_g (ground distance)
# Per frame (fNNNN/):       alb_ch, nrm_ch, z_ch, lit_ch, g1 (ground alone, trees AND fighters casting), meta.json
# The fighters' shadow on the ground is g0 - g1, so the heavy set light pass is rendered only once.
import bpy, sys, os, math, json
from mathutils import Vector
a = sys.argv[sys.argv.index('--') + 1:]
OUTD = a[2]
if a[3].startswith('list:'): FLIST = [int(x) for x in a[3][5:].split(',')]
else: _f0, _f1 = [int(x) for x in a[3].split('-')]; FLIST = list(range(_f0, _f1 + 1))
F0, F1 = min(FLIST), max(FLIST)
CAM_S, TGT_S = a[4], a[5]; LENS = float(a[6])     # 'x,y,z' or '<bonekey>:dx,dy,dz' (bone position at the shot's first frame + offset)
SUN = Vector([float(x) for x in a[7].split(',')]).normalized()
W, H = [int(x) for x in a[8].split('x')]
FACES_SCHED = json.load(open(a[9])) if len(a) > 9 else {'A': [[F0, 'fierce']], 'B': [[F0, 'fierce']]}
ZMAX = 400.0; SHADOW_R = float(os.environ.get('SHADOW_R', 95))
argv0 = sys.argv[:]
sys.argv = sys.argv[:sys.argv.index('--') + 1] + a[:2] + [OUTD, '100']
exec(compile(open(os.path.join(os.path.dirname(os.path.abspath(__file__)), 'm1_scene.py')).read(), 'm1_scene.py', 'exec'))
sys.argv = argv0
sc = bpy.context.scene; vl = bpy.context.view_layer
BONES = {'head': 'DEF-spine.006', 'chest': 'DEF-spine.003', 'hips': 'DEF-spine'}
def spot(spec):
    if ':' not in spec: return [float(x) for x in spec.split(',')]
    key, off = spec.split(':'); off = Vector([float(x) for x in off.split(',')])
    if key == 'mid':
        p = sum(((bpy.data.objects[c + '_rig'].matrix_world @ bpy.data.objects[c + '_rig'].pose.bones['DEF-spine'].matrix).translation for c in 'AB'), Vector()) / 2
    else:
        c, b = key.split('_'); r = bpy.data.objects[c + '_rig']; p = (r.matrix_world @ r.pose.bones[BONES[b]].matrix).translation
    return list(p + off)
sc.frame_set(int(os.environ.get('CINE_ANCHOR', F0)))      # one anchor per SHOT: jobs of the same shot must share the camera
CAM, TGT = spot(CAM_S), spot(TGT_S)
print('CAMERA', [round(x, 2) for x in CAM], [round(x, 2) for x in TGT], LENS)
cam = free_cam(CAM, TGT, LENS); sc.camera = cam
if os.environ.get('CINE_GPU'):
    prefs = bpy.context.preferences.addons['cycles'].preferences; kind = None
    for t in ('OPTIX', 'CUDA'):
        try:
            prefs.compute_device_type = t; prefs.refresh_devices()
            if any(d.type == t for d in prefs.devices): kind = t; break
        except Exception: pass
    if kind:
        for d in prefs.devices: d.use = d.type == kind
        sc.cycles.device = 'GPU'
    print('DEVICE', kind or 'CPU', [(d.name, d.type, d.use) for d in prefs.devices], flush=True)
sc.render.resolution_x, sc.render.resolution_y, sc.render.resolution_percentage = W, H, 100

CH = [o for pre in 'AB' for o in NEW[pre] if o.type == 'MESH' and 'Proxy' not in o.name]
for o in bpy.data.objects:       # fake shafts, painted blob shadows and the film's flying leaves are not used here
    if o.type == 'MESH' and (o.name.startswith(('Shaft', 'Leaf')) or 'GroundShadow' in o.name): o.hide_render = True
SET = [o for o in bpy.data.objects if o.type == 'MESH' and o not in CH and not o.hide_render and not o.name.startswith(('WGT', 'MA_', 'MB_', 'A_', 'B_'))]
GROUND = [o for o in SET if o.name.startswith('Ground')]
view = (Vector(CAM) - Vector(TGT)).normalized()
for m in bpy.data.materials:
    if m.node_tree and 'light_dir' in m.node_tree.nodes:
        n = m.node_tree.nodes['light_dir']
        if m.node_tree.animation_data: m.node_tree.animation_data_clear()
        for i in range(3): n.inputs[i].default_value = view[i]

def mat_emit(name, build):
    m = bpy.data.materials.new(name); m.use_nodes = True; nt = m.node_tree; nt.nodes.clear()
    col = build(nt)
    em = nt.nodes.new('ShaderNodeEmission'); nt.links.new(col, em.inputs[0])
    tr = nt.nodes.new('ShaderNodeBsdfTransparent'); geo = nt.nodes.new('ShaderNodeNewGeometry'); mx = nt.nodes.new('ShaderNodeMixShader')
    nt.links.new(geo.outputs['Backfacing'], mx.inputs[0]); nt.links.new(em.outputs[0], mx.inputs[1]); nt.links.new(tr.outputs[0], mx.inputs[2])
    o = nt.nodes.new('ShaderNodeOutputMaterial'); nt.links.new(mx.outputs[0], o.inputs[0]); return m
def b_nrm(nt):
    g = nt.nodes.new('ShaderNodeNewGeometry'); v = nt.nodes.new('ShaderNodeVectorMath'); v.operation = 'MULTIPLY_ADD'
    nt.links.new(g.outputs['Normal'], v.inputs[0]); v.inputs[1].default_value = (0.5, 0.5, 0.5); v.inputs[2].default_value = (0.5, 0.5, 0.5); return v.outputs[0]
def b_z(nt):
    c = nt.nodes.new('ShaderNodeCameraData'); m = nt.nodes.new('ShaderNodeMath'); m.operation = 'DIVIDE'
    nt.links.new(c.outputs['View Distance'], m.inputs[0]); m.inputs[1].default_value = ZMAX
    p = nt.nodes.new('ShaderNodeMath'); p.operation = 'POWER'; nt.links.new(m.outputs[0], p.inputs[0]); p.inputs[1].default_value = 0.5
    return p.outputs[0]
M_NRM = mat_emit('PassNormal', b_nrm); M_Z = mat_emit('PassZ', b_z)
M_DIF = bpy.data.materials.new('PassDiffuse'); M_DIF.use_nodes = True
M_DIF.node_tree.nodes['Principled BSDF'].inputs['Base Color'].default_value = (0.8, 0.8, 0.8, 1)
M_DIF.node_tree.nodes['Principled BSDF'].inputs['Roughness'].default_value = 1.0
try: M_DIF.node_tree.nodes['Principled BSDF'].inputs['Specular IOR Level'].default_value = 0.0
except Exception: pass
sd = bpy.data.lights.new('CineSun', 'SUN'); sd.energy = math.pi / 0.8; sd.angle = math.radians(1.2)
so = bpy.data.objects.new('CineSun', sd); sc.collection.objects.link(so)
so.rotation_euler = (-SUN).to_track_quat('-Z', 'Y').to_euler(); so.hide_render = True
for o in SET:
    far = o.matrix_world.translation.xy.length > SHADOW_R
    if o.name.startswith('TreeCrown') or far: o.visible_shadow = False

def show(chars, sets, cam_chars=True, cam_sets=True, ground_only=False):
    for o in CH: o.hide_render = not chars; o.visible_camera = cam_chars
    for o in SET: o.hide_render = not sets; o.visible_camera = cam_sets and (not ground_only or o in GROUND)
def render(path, override=None, raw=False, samples=12, sun=False):
    vl.material_override = override; so.hide_render = not sun
    sc.render.film_transparent = True
    sc.view_settings.view_transform = 'Raw' if raw else 'Standard'
    sc.cycles.samples = samples; sc.cycles.max_bounces = 0; sc.cycles.transparent_max_bounces = 24
    isz = os.path.basename(path).startswith('z_')
    sc.render.image_settings.file_format = 'PNG'; sc.render.image_settings.color_mode = 'BW' if isz else 'RGBA'
    sc.render.image_settings.color_depth = '16' if isz else '8'
    sc.render.filepath = path; bpy.ops.render.render(write_still=True)

from bpy_extras.object_utils import world_to_camera_view
def uv(p): q = world_to_camera_view(sc, cam, Vector(p)); return [q.x, 1 - q.y]
def bone(pre, b): r = bpy.data.objects[pre + '_rig']; return (r.matrix_world @ r.pose.bones[b].matrix).translation.copy()
def face_at(pre, f):
    st = 'fierce'
    for fr, s in FACES_SCHED.get(pre, []):
        if f >= fr: st = s
    return st

ST = f'{OUTD}/static'; os.makedirs(ST, exist_ok=True)
sc.frame_set(F0)
if not os.path.exists(f'{ST}/done'):
    show(False, True); render(f'{ST}/alb_bg.png', samples=64); render(f'{ST}/z_bg.png', M_Z, raw=True, samples=4)
    render(f'{ST}/lit_bg.png', M_DIF, raw=True, samples=48, sun=True)
    show(False, True, ground_only=True); render(f'{ST}/g0.png', M_DIF, raw=True, samples=32, sun=True); render(f'{ST}/z_g.png', M_Z, raw=True, samples=4)
    p = world_to_camera_view(sc, cam, Vector(CAM) + SUN * 1000.0)
    json.dump({'sun_uv': [p.x, 1 - p.y], 'sun': list(SUN), 'cam': CAM, 'tgt': TGT, 'lens': LENS, 'zmax': ZMAX, 'size': [W, H], 'f0': F0, 'f1': F1}, open(f'{ST}/meta.json', 'w'))
    open(f'{ST}/done', 'w').write('1'); print('STATIC done')
import time
sc.render.use_persistent_data = True
def pose_sig():
    out = []
    for pre in 'AB':
        r = bpy.data.objects[pre + '_rig']
        out += [round(x, 4) for pb in r.pose.bones if pb.name.startswith('DEF-') for x in (r.matrix_world @ pb.matrix).translation]
    return tuple(out)
PREV = (None, None, None)
for f in FLIST:
    d = f'{OUTD}/f{f:04d}'
    if os.path.exists(f'{d}/meta.json'): continue
    os.makedirs(d, exist_ok=True); t0 = time.time()
    sc.frame_set(f)
    key = (pose_sig(), face_at('A', f), face_at('B', f))
    if key == PREV[0]:            # a held drawing: reuse the previous frame's passes
        json.dump({'frame': f, 'dup_of': PREV[1]}, open(f'{d}/meta.json', 'w')); print('FRAME', f, 'dup of', PREV[1], flush=True); continue
    PREV = (key, f, None)
    for pre in 'AB': set_face(pre, face_at(pre, f))
    show(True, False); render(f'{d}/alb_ch.png', samples=24); render(f'{d}/nrm_ch.png', M_NRM, raw=True, samples=6)
    show(True, True, cam_sets=False); render(f'{d}/lit_ch.png', M_DIF, raw=True, samples=32, sun=True)
    show(True, True, cam_chars=False, ground_only=True); render(f'{d}/g1.png', M_DIF, raw=True, samples=32, sun=True)
    pts = {}
    for pre in 'AB':
        for k, b in (('head', 'DEF-spine.006'), ('chest', 'DEF-spine.003'), ('hips', 'DEF-spine'), ('handL', 'DEF-hand.L'), ('handR', 'DEF-hand.R'),
                     ('toeL', 'DEF-toe.L'), ('toeR', 'DEF-toe.R'), ('footL', 'DEF-foot.L'), ('footR', 'DEF-foot.R'), ('armL', 'DEF-forearm.L'), ('armR', 'DEF-forearm.R')):
            w = bone(pre, b); pts[f'{pre}_{k}'] = {'w': list(w), 'uv': uv(w)}
    json.dump({'frame': f, 'pts': pts, 'faces': {p: face_at(p, f) for p in 'AB'}}, open(f'{d}/meta.json', 'w'))
    print('FRAME', f, 'sec %.1f' % (time.time() - t0), flush=True)
print('ALL DONE')
