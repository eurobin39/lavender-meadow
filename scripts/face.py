"""Procedural stylised face for the first Artist-inspired character study.

Coordinates: Z up, the face looks toward -Y.  All visible face features are
shallow fitted surfaces, rather than exposed spherical eyeballs.  Blender 4.5.
"""
import math
import bpy
from mathutils import Vector


def build_face():
    made = []

    def material(name, color, roughness=.5, subsurface=0.0):
        mat = bpy.data.materials.new(name)
        mat.diffuse_color = (*color, 1)
        mat.use_nodes = True
        bsdf = mat.node_tree.nodes.get('Principled BSDF')
        bsdf.inputs['Base Color'].default_value = (*color, 1)
        bsdf.inputs['Roughness'].default_value = roughness
        if 'iris' in name.lower() or 'pupils' in name.lower():
            bsdf.inputs['Roughness'].default_value = .46
            bsdf.inputs['Specular IOR Level'].default_value = .16
        if 'Subsurface Weight' in bsdf.inputs:
            bsdf.inputs['Subsurface Weight'].default_value = subsurface
            bsdf.inputs['Subsurface Radius'].default_value = (1.0, .45, .28)
        return mat

    skin = material('Face | warm porcelain', (.77, .535, .445), .49, .09)
    lid_skin = material('Face | eyelid skin', (.69, .411, .345), .51, .06)
    sclera = material('Face | warm eye white', (.82, .79, .715), .23)
    lash = material('Face | umber eyelashes', (.044, .017, .014), .6)
    lower_lid = material('Face | subtle lower lid', (.39, .186, .156), .6)
    brow = material('Face | soft taupe eyebrows', (.235, .153, .104), .7)
    iris_rim = material('Face | iris limbal ring', (.017, .006, .005), .22)
    iris_mid = material('Face | iris warm brown', (.073, .024, .019), .22)
    iris_inner = material('Face | iris amber fibres', (.145, .047, .027), .24)
    pupil = material('Face | pupils', (.009, .004, .003), .17)
    catchlight = material('Face | eye catchlights', (.98, .93, .80), .1)
    cb = catchlight.node_tree.nodes.get('Principled BSDF')
    if 'Emission Color' in cb.inputs:
        cb.inputs['Emission Color'].default_value = (.75, .70, .62, 1)
        cb.inputs['Emission Strength'].default_value = .25
    upper_lip = material('Face | rose upper lip', (.46, .155, .142), .43)
    lower_lip_mat = material('Face | rose lower lip', (.64, .264, .239), .35)
    mouth_dark = material('Face | smile seam', (.16, .035, .033), .68)
    nose_shadow = material('Face | nostril soft umber', (.34, .135, .111), .7)

    def mesh(name, verts, faces, mat, extra_mats=()):
        data = bpy.data.meshes.new(name + ' geometry')
        data.from_pydata(verts, [], faces)
        data.materials.append(mat)
        for item in extra_mats:
            data.materials.append(item)
        data.update()
        obj = bpy.data.objects.new(name, data)
        bpy.context.collection.objects.link(obj)
        for poly in data.polygons:
            poly.use_smooth = True
        obj['asset_part'] = 'face'
        made.append(obj)
        return obj

    def face_front(obj):
        """Orient open face patches toward the viewer, also after mirroring."""
        for poly in obj.data.polygons:
            if poly.normal.y > 0:
                poly.flip()
        obj.data.update()
        return obj

    def gauss(x, z, cx, cz, sx, sz):
        return math.exp(-((x-cx)/sx)**2-((z-cz)/sz)**2)

    def shape_at_z(z):
        t = max(-1, min(1, (z-2.71)/.69))
        s = math.sqrt(max(0, 1-t*t))
        # A soft round cheek transitions into a smaller rounded jaw.
        jaw = 1.0 - .18 * max(0, min(1, (2.59-z)/.51))
        return .525*s*jaw, .445*s

    def face_y(x, z):
        width, depth = shape_at_z(z)
        if width < .001:
            return 0
        ratio = max(-1.0, min(1.0, x/width))
        # Slightly flatter than a sphere through the eye/cheek plane.
        front = -depth * (max(0, 1-ratio*ratio)**.43)
        # Cheeks, nasal bridge, tip and alar wings are part of the skin mesh.
        front -= .016*(gauss(x,z,.30,2.60,.14,.15) + gauss(x,z,-.30,2.60,.14,.15))
        front -= .040*gauss(x,z,0,2.72,.048,.155)
        front -= .067*gauss(x,z,0,2.595,.052,.054)
        front -= .019*(gauss(x,z,.052,2.568,.032,.029) + gauss(x,z,-.052,2.568,.032,.029))
        front += .009*gauss(x,z,0,2.538,.049,.015)
        # Eye sockets recess gently; lips and the chin keep a soft muzzle.
        front += .018*(gauss(x,z,.215,2.795,.155,.095) + gauss(x,z,-.215,2.795,.155,.095))
        front -= .010*gauss(x,z,0,2.414,.16,.075)
        front -= .008*gauss(x,z,0,2.24,.15,.095)
        return front

    # Closed, smoothly deformed head, with fine sampling over the face.
    n_phi, n_lat = 160, 128
    verts = [(0, 0, 3.40)]
    for j in range(1, n_lat):
        theta = math.pi*j/n_lat
        z = 2.71+.69*math.cos(theta)
        width, depth = shape_at_z(z)
        for i in range(n_phi):
            phi = 2*math.pi*i/n_phi
            x = width*math.cos(phi)
            if math.sin(phi) < 0:
                y = face_y(x,z)
            else:
                y = (depth+.014*math.sin(theta))*math.sin(phi)
            verts.append((x,y,z))
    bottom = len(verts)
    verts.append((0,0,2.02))
    faces = []
    for i in range(n_phi):
        faces.append((0, 1+i, 1+(i+1)%n_phi))
    for j in range(n_lat-2):
        a = 1+j*n_phi
        b = a+n_phi
        for i in range(n_phi):
            ni = (i+1)%n_phi
            faces.append((a+i,b+i,b+ni,a+ni))
    last = 1+(n_lat-2)*n_phi
    for i in range(n_phi):
        faces.append((last+i,bottom,last+(i+1)%n_phi))
    head = mesh('Face_Head_Sculpt',verts,faces,skin)
    head['design_note'] = 'Integrated cheek, jaw, nasal bridge and nose tip; no separate nose ball'
    # A gentle cheek tint remains part of the skin material, with no floating
    # blush patches or texture-image dependency.
    tint = head.data.color_attributes.new(name='FaceTint', type='FLOAT_COLOR', domain='POINT')
    for i, vertex in enumerate(head.data.vertices):
        x,y,z = vertex.co
        front_weight = max(0, min(1, -y/.30))
        weight = .24*front_weight*(gauss(x,z,.305,2.60,.125,.11)+gauss(x,z,-.305,2.60,.125,.11))
        base=(.77,.535,.445)
        rose=(.77,.385,.345)
        tint.data[i].color=tuple(a+(b-a)*weight for a,b in zip(base,rose))+(1,)
    head_mat=skin.copy()
    head_mat.name='Face | porcelain with cheek tint'
    head.data.materials[0]=head_mat
    color_node=head_mat.node_tree.nodes.new('ShaderNodeVertexColor')
    color_node.layer_name='FaceTint'
    head_mat.node_tree.links.new(color_node.outputs['Color'],head_mat.node_tree.nodes.get('Principled BSDF').inputs['Base Color'])

    def ribbon(name, lower, upper, mat, count=72):
        vv=[]
        for i in range(count+1):
            u=-1+2*i/count
            vv.extend((lower(u),upper(u)))
        ff=[(2*i,2*i+1,2*i+3,2*i+2) for i in range(count)]
        return face_front(mesh(name,vv,ff,mat))

    def tube(name, points, radius, mat, radial=7, taper=None):
        vv=[]
        for i,p in enumerate(points):
            p=Vector(p)
            direction=Vector(points[min(i+1,len(points)-1)])-Vector(points[max(0,i-1)])
            direction.normalize()
            side=direction.cross(Vector((0,1,0)))
            if side.length<1e-5:
                side=direction.cross(Vector((0,0,1)))
            side.normalize()
            other=direction.cross(side).normalized()
            rr=radius*(taper(i/(len(points)-1)) if taper else 1)
            for k in range(radial):
                angle=2*math.pi*k/radial
                q=p+rr*(math.cos(angle)*side+math.sin(angle)*other)
                vv.append(tuple(q))
        ff=[]
        for i in range(len(points)-1):
            for k in range(radial):
                ff.append((i*radial+k,i*radial+(k+1)%radial,(i+1)*radial+(k+1)%radial,(i+1)*radial+k))
        return mesh(name,vv,ff,mat)

    def eye_z(u, upper):
        # Inner-to-outer corners have a subtle rising line.
        baseline=2.783+.014*u
        s=max(0,1-u*u)**.67
        return baseline+(.053*s if upper else -.036*s)

    def eye_pos(sign,u,z,offset=.0):
        x=sign*(.215+.150*u)
        # Very shallow convex cornea; fitted to the head rather than an eyeball.
        y=face_y(x,z)-.009-.010*max(0,1-u*u)-offset
        return x,y,z

    def eye_disk(name, sign, cx, cz, radius, mat, off=.002, rings=5, segments=80, mats=()):
        def point(dx,dz):
            x=sign*(cx+dx)
            z=cz+dz
            u=(cx+dx-.215)/.150
            # The iris is a circular surface occluded by both eyelids.  Clip
            # its projection to the almond instead of shrinking the iris to
            # fit: this avoids an exposed white crescent and startled look.
            z=max(eye_z(u,False)+.0005,min(eye_z(u,True)-.0005,z))
            xx,yy,zz=eye_pos(sign,u,z,off)
            return xx,yy,zz
        vv=[point(0,0)]
        for ring in range(1,rings+1):
            r=radius*ring/rings
            for k in range(segments):
                a=2*math.pi*k/segments
                vv.append(point(r*math.cos(a),r*math.sin(a)))
        ff=[]
        for k in range(segments):
            ff.append((0,1+k,1+(k+1)%segments))
        for ring in range(rings-1):
            a=1+ring*segments
            b=a+segments
            for k in range(segments):
                ff.append((a+k,b+k,b+(k+1)%segments,a+(k+1)%segments))
        obj=face_front(mesh(name,vv,ff,mat,mats))
        # Radial, irregular warm fibres within the iris; no image dependencies.
        if mats:
            for p in obj.data.polygons:
                p.material_index=1 if ((p.index % segments)*17)%19<5 else 0
        return obj

    for sign,label in [(-1,'L'),(1,'R')]:
        # Almond-shaped surface with no exposed spherical geometry.
        vv=[]
        nu,nv=80,16
        for i in range(nu+1):
            u=-1+2*i/nu
            lo,hi=eye_z(u,False),eye_z(u,True)
            for j in range(nv+1):
                z=lo+(hi-lo)*j/nv
                vv.append(eye_pos(sign,u,z))
        ff=[]
        for i in range(nu):
            for j in range(nv):
                a=i*(nv+1)+j
                ff.append((a,a+nv+1,a+nv+2,a+1))
        face_front(mesh('Face_'+label+'_Almond_Sclera',vv,ff,sclera))
        eye_disk('Face_'+label+'_Iris_Rim',sign,.207,2.788,.070,iris_rim,.002)
        eye_disk('Face_'+label+'_Iris',sign,.207,2.788,.064,iris_mid,.003,mats=(iris_inner,))
        eye_disk('Face_'+label+'_Pupil',sign,.207,2.790,.027,pupil,.004)
        eye_disk('Face_'+label+'_Catchlight',sign,.186,2.809,.0075,catchlight,.005,rings=2,segments=32)
        eye_disk('Face_'+label+'_Catchlight_Small',sign,.226,2.774,.0032,catchlight,.005,rings=2,segments=20)

        # Skin folds lie just outside the almond, with a tapered lash edge.
        for top in (True,False):
            def inner(u,top=top):
                return eye_pos(sign,u,eye_z(u,top),.001)
            def outer(u,top=top):
                z=eye_z(u,top)+(1 if top else -1)*(.018 if top else .012)*max(0,1-u*u)**.7
                x,y,z=eye_pos(sign,u,z,.000)
                return x,y+.003,z
            ribbon('Face_'+label+('_Upper_Lid' if top else '_Lower_Lid'),inner,outer,skin)
            pts=[eye_pos(sign,-1+2*i/80,eye_z(-1+2*i/80,top),.004) for i in range(81)]
            tube('Face_'+label+('_Upper_Lash' if top else '_Lower_Rim'),pts,.0056 if top else .0022,lash if top else lower_lid,taper=lambda t:.15+.85*math.sin(math.pi*t)**.5)
        # A short outer lash wing, rather than doll-like radial spikes.
        pts=[]
        for i in range(13):
            t=i/12
            x=sign*(.352+.027*t)
            z=2.810+.016*t
            pts.append((x,face_y(x,z)-.014,z))
        tube('Face_'+label+'_Lash_Wing',pts,.0055,lash,taper=lambda t:(1-t)**.7+.05)

        # Tapered eyebrows, light enough to sit under ivory bangs.
        def brow_edge(u,upper):
            t=(u+1)/2
            x=sign*(.076+.282*t)
            z=2.966+.037*math.sin(math.pi*t)-.008*t
            thick=.013*math.sin(math.pi*t)**.55
            z+=(1 if upper else -1)*thick
            return x,face_y(x,z)-.004,z
        ribbon('Face_'+label+'_Eyebrow',lambda u:brow_edge(u,False),lambda u:brow_edge(u,True),brow)

        # Small, subdued nostril arcs follow the integrated nose wings.
        pts=[]
        for i in range(17):
            t=i/16
            x=sign*(.030+.035*t)
            z=2.563-.006*math.sin(math.pi*t)+.002*t
            pts.append((x,face_y(x,z)-.002,z))
        tube('Face_'+label+'_Nostril',pts,.0019,nose_shadow,taper=lambda t:.08+.92*math.sin(math.pi*t))

    # Fitted lip ribbons with a restrained cupid's bow and raised smile corners.
    def seam_z(u):
        return 2.401+.023*abs(u)**1.7

    def lip_point(u,which):
        x=.124*u
        s=max(0,1-u*u)
        seam=seam_z(u)
        if which=='upper':
            # Two soft peaks, a shallow central cupid dip.
            z=seam+s*(.014+.009*math.exp(-((abs(u)-.28)/.16)**2)-.005*math.exp(-(u/.13)**2))
        elif which=='lower':
            z=seam-.026*s**.75
        else:
            z=seam
        protrusion=.007+.010*s if which=='lower' else .006+.006*s
        return x,face_y(x,z)-protrusion,z

    ribbon('Face_Upper_Lip',lambda u:lip_point(u,'seam'),lambda u:lip_point(u,'upper'),upper_lip)
    ribbon('Face_Lower_Lip',lambda u:lip_point(u,'lower'),lambda u:lip_point(u,'seam'),lower_lip_mat)
    points=[]
    for i in range(81):
        u=-1+2*i/80
        x,y,z=lip_point(u,'seam')
        points.append((x,y-.003,z))
    tube('Face_Smile_Seam',points,.0025,mouth_dark,taper=lambda t:.12+.88*math.sin(math.pi*t)**.45)

    # Subtle raised lower-lip highlight follows the lip itself.
    pts=[]
    for i in range(33):
        u=-.44+.88*i/32
        z=seam_z(u)-.018*max(0,1-u*u)
        pts.append((.124*u,face_y(.124*u,z)-.018,z))
    lip_highlight=material('Face | lip satin highlight',(.71,.34,.30),.28)
    tube('Face_Lower_Lip_Highlight',pts,.0015,lip_highlight,taper=lambda t:math.sin(math.pi*t)**.75+.02)
    # Keep the eye line / forehead aligned to the hair while shortening the
    # cheek-to-chin proportions by ten percent.  New chin height is 2.095.
    for obj in made:
        for vertex in obj.data.vertices:
            if vertex.co.z < 2.77:
                vertex.co.z=2.77+.90*(vertex.co.z-2.77)
        obj.data.update()
    return made

