# Put the m1 masked fighters into the baked 20 s fight scene on the EXISTING rigs (same bones, same actions) and
# render stills.   blender -b fight20_v8.blend -P m1_scene.py -- A_m1.blend B_m1.blend outdir pct shot...
#   shot = "<frame>"            film camera
#          "T:<A|B>:<az>:<frame>" head turnaround, other fighter hidden
#          "C:<frame>:x,y,z:tx,ty,tz:lens:WxH"   free camera
import bpy, sys, math
from mathutils import Vector, Matrix
a = sys.argv[sys.argv.index('--') + 1:]
SRC = {'A': a[0], 'B': a[1]}; OUT = a[2]; PCT = int(a[3]); SHOTS = a[4:]
sc = bpy.context.scene
SKIP = ('Cam_', 'WGT-', 'metarig', 'GroundShadow')
NEW = {'A': [], 'B': []}; LIGHTN = {'A': [], 'B': []}
for pre in 'AB':
    old = bpy.data.objects[pre + '_rig']
    mats0 = set(bpy.data.materials)
    with bpy.data.libraries.load(SRC[pre], link=False) as (src, dst):
        dst.objects = [n for n in src.objects if not n.startswith(SKIP)]
    col = bpy.data.collections.new('M' + pre); sc.collection.children.link(col)
    objs = [o for o in dst.objects if o is not None]
    nrig = next(o for o in objs if o.type == 'ARMATURE')
    err = max(((nrig.data.bones[b.name].head_local - b.head_local).length for b in old.data.bones if b.name in nrig.data.bones and not b.name.startswith('hair_')), default=0)
    miss = [b.name for b in nrig.data.bones if b.name not in old.data.bones]
    print(pre, 'rest bone max diff %.5f' % err, 'bones missing on film rig:', miss[:6])
    assert err < 1e-3 and not miss
    for o in objs:
        if o is nrig: continue
        col.objects.link(o); o.name = 'M' + pre + '_' + o.name
        if o.parent is nrig: o.parent = old            # bone-parented empties and proxies keep parent_bone and local matrix
        elif o.parent is None and o.type == 'MESH': o.parent = old; o.matrix_parent_inverse = Matrix.Identity(4)
        for m in o.modifiers:
            if getattr(m, 'object', None) is nrig: m.object = old
        if o.animation_data:
            for fc in o.animation_data.drivers:
                for v in fc.driver.variables:
                    for t in v.targets:
                        if t.id is nrig: t.id = old
        NEW[pre].append(o)
    bpy.data.objects.remove(nrig)
    for m in set(bpy.data.materials) - mats0:
        m.name = 'M' + pre + '_' + m.name.split('.')[0]
        if m.node_tree and 'light_dir' in m.node_tree.nodes: LIGHTN[pre].append(m.node_tree.nodes['light_dir'])
    for o in bpy.data.objects:      # the old meshes leave the picture
        if o.type == 'MESH' and o.name.startswith(pre + '_') and 'GroundShadow' not in o.name:
            o.hide_render = True; o.hide_viewport = True

def light_at(pre, f):
    """the film keys light_dir per shot on the old materials: read those keys and copy them onto the new ones"""
    m = bpy.data.materials[pre + '_SkinFace']; ad = m.node_tree.animation_data
    v = [m.node_tree.nodes['light_dir'].inputs[i].default_value for i in range(3)]
    if ad and ad.action:
        from bpy_extras import anim_utils
        cb = anim_utils.action_get_channelbag_for_slot(ad.action, ad.action_slot)
        for fc in cb.fcurves:
            if 'light_dir' in fc.data_path and 'inputs' in fc.data_path:
                i = int(fc.data_path.split('inputs[')[1].split(']')[0]); v[i] = fc.evaluate(f)
    for n in LIGHTN[pre]:
        for i in range(3): n.inputs[i].default_value = v[i]

def staff(frame=24):
    sc.frame_set(frame)
    rig = bpy.data.objects['B_rig']; pb = rig.pose.bones['DEF-spine.003']; Mx = rig.matrix_world @ pb.matrix
    Xa, Ya, Za = (Vector(Mx.col[i][:3]).normalized() for i in range(3))
    d = (Ya * 0.62 - Xa * 0.78).normalized()
    cen = Mx.translation + Ya * 0.12 - Za * 0.40
    bpy.ops.mesh.primitive_cylinder_add(vertices=20, radius=0.045, depth=4.4)
    ob = bpy.context.object; ob.name = 'MB_Staff'
    ob.matrix_world = Matrix.Translation(cen) @ d.to_track_quat('Z', 'Y').to_matrix().to_4x4()
    mw = ob.matrix_world.copy(); ob.parent = rig; ob.parent_type = 'BONE'; ob.parent_bone = 'DEF-spine.003'; ob.matrix_world = mw
    m = bpy.data.materials['MB_Shoe'].copy(); m.name = 'MB_StaffM'
    for n in m.node_tree.nodes:
        if n.bl_idname == 'ShaderNodeMix' and n.data_type == 'RGBA':
            for k, c in ((6, (0.012, 0.008, 0.006, 1)), (7, (0.070, 0.035, 0.020, 1))):
                if not n.inputs[k].is_linked: n.inputs[k].default_value = c
    LIGHTN['B'].append(m.node_tree.nodes['light_dir'])
    ob.data.materials.append(m); ob.data.materials.append(bpy.data.materials['MB_Outline'])
    so = ob.modifiers.new('Outline', 'SOLIDIFY'); so.thickness = 0.012; so.offset = 1.0
    so.use_flip_normals = True; so.use_rim = False; so.material_offset = 1
    for p in ob.data.polygons: p.use_smooth = True
    NEW['B'].append(ob)
staff()

FACES = {   # (h_L, h_R, k_L, k_R, c_L, c_R, glow): mask eye states
    'fierce': (1.0, 1.0, 0.62, 0.62, 0.022, 0.022, 1.0), 'neutral': (0.92, 0.92, 0.12, 0.12, 0.060, 0.060, 1.0),
    'wide': (1.30, 1.30, 0.0, 0.0, 0.20, 0.20, 1.0), 'narrow': (0.42, 0.42, 0.30, 0.30, 0.030, 0.030, 1.0),
    'closed': (0.10, 0.10, 0.0, 0.0, 0.20, 0.20, 0.55), 'dark': (0.10, 0.10, 0.0, 0.0, 0.20, 0.20, 0.0), 'hurt': (0.10, 0.60, 0.0, -0.55, 0.20, 0.030, 0.8),
}
def set_face(pre, st):
    nt = bpy.data.materials[f'M{pre}_SkinFace'].node_tree
    for k, v in zip(('h_L', 'h_R', 'k_L', 'k_R', 'c_L', 'c_R', 'glow'), FACES[st]): nt.nodes[f'mask_{k}'].outputs[0].default_value = v
def free_cam(loc, tgt, lens):
    cd = bpy.data.cameras.new('Free'); cd.lens = lens; co = bpy.data.objects.new('Free', cd); sc.collection.objects.link(co)
    co.location = Vector(loc); co.rotation_euler = (Vector(tgt) - co.location).to_track_quat('-Z', 'Y').to_euler(); return co
def head_c(pre):
    rig = bpy.data.objects[pre + '_rig']; Mh = rig.matrix_world @ rig.pose.bones['DEF-spine.006'].matrix
    return Mh.translation + Vector(Mh.col[1][:3]).normalized() * 0.42, -Vector(Mh.col[2][:3])     # centre, facing (bone -Z is not face: fixed below)
FILMCAM = sc.camera; MARK = [(m.frame, m.camera) for m in sc.timeline_markers]
for m in list(sc.timeline_markers): sc.timeline_markers.remove(m)
def film_cam_at(f):
    c = FILMCAM
    for fr, cam in sorted(MARK, key=lambda t: t[0]):
        if fr <= f and cam: c = cam
    return c
sc.render.resolution_percentage = PCT; sc.render.image_settings.file_format = 'PNG'
RES = (sc.render.resolution_x, sc.render.resolution_y)
for s in SHOTS:
    for pre in 'AB':
        for o in NEW[pre]:
            if 'Proxy' not in o.name: o.hide_render = False
    for pre in 'AB': set_face(pre, 'fierce')
    if s.startswith('E'):      # expression still: E:<A|B>:<state>:<frame>
        _, ch, st, f = s.split(':'); set_face(ch, st); s = f'T:{ch}:0:{f}'; ENAME = f'e_{ch}_{st}'
    else: ENAME = None
    if s.startswith('T'):
        _, ch, az, f = s.split(':'); f = int(f); sc.frame_set(f)
        for o in NEW['B' if ch == 'A' else 'A']: o.hide_render = True
        cen, _ = head_c(ch)
        nose = bpy.data.objects[f'M{ch}_P_nose'].matrix_world.translation
        fwd = nose - cen; fwd.z = 0; fwd.normalize(); A = math.radians(float(az))
        d = Vector((fwd.x * math.cos(A) - fwd.y * math.sin(A), fwd.x * math.sin(A) + fwd.y * math.cos(A), 0.10))
        sc.camera = free_cam(cen + d * 5.4, cen + Vector((0, 0, -0.25)), 70); sc.render.resolution_x = sc.render.resolution_y = 1080
        name = ENAME or f't_{ch}_{az}'
    elif s.startswith('C'):
        _, f, loc, tgt, lens, wh = s.split(':'); f = int(f); sc.frame_set(f)
        sc.camera = free_cam([float(x) for x in loc.split(',')], [float(x) for x in tgt.split(',')], float(lens))
        sc.render.resolution_x, sc.render.resolution_y = [int(x) for x in wh.split('x')]; name = f'c_{f:04d}_{wh}'
    else:
        f = int(s); sc.frame_set(f); sc.camera = film_cam_at(f); sc.render.resolution_x, sc.render.resolution_y = RES; name = f'm_{f:04d}'
    for pre in 'AB': light_at(pre, f)
    sc.render.filepath = f'{OUT}/{name}.png'; bpy.ops.render.render(write_still=True); print('DONE', sc.render.filepath)
