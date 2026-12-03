"""Model-space accessories for the painter. Positive Z is up and negative Y is front."""

from math import cos, exp, pi, sin, sqrt
from functools import lru_cache

import bpy
from mathutils import Vector


TAU = 2 * pi
WHITE = (1.0, 1.0, 1.0, 1.0)
COLOR_LAYER = "Atelier dye"


def _linear8(hex_color):
    values = (int(hex_color[i:i + 2], 16) / 255 for i in (0, 2, 4))
    return tuple(v / 12.92 if v <= .04045 else ((v + .055) / 1.055) ** 2.4 for v in values) + (1.0,)


def _mix(a, b, t):
    return tuple(x * (1 - t) + y * t for x, y in zip(a, b))


@lru_cache(maxsize=1)
def _materials():
    recipes = {
        # The enamel, weave and velvet use different specular lobes.
        "Porcelain velvet": ("f1e4d7", .63, 0, .38, False),
        "Petal lining": ("ffffff", .67, 0, .32, True),
        "Petal welt": ("dbc0b3", .55, 0, .24, False),
        "Midnight grosgrain": ("27254a", .35, .02, .38, False),
        "Wisteria selvedge": ("777095", .43, .14, .21, False),
        "Old gold": ("b89554", .31, .76, .0, False),
        "Polished gold": ("e9c987", .23, .79, .0, False),
        "Amethyst": ("74539e", .20, .34, .0, False),
        "Amethyst shade": ("49376e", .22, .29, .0, False),
        "Seed pearl": ("f2e8de", .255, .18, .0, False),
        "Urushi lacquer": ("34263a", .21, .22, .0, False),
        "Brush horn": ("78605c", .26, .24, .0, False),
        "Brush hair": ("ffffff", .55, .01, .10, True),
        "Capillary ink": ("634247", .44, .005, .012, True),
        "Wet plum ink": ("211522", .38, .008, .0, False),
        "Wet hair glint": ("30212e", .35, .015, .0, False),
        "Brush silk": ("514363", .48, .035, .28, False),
    }
    mats = {}
    for name, (color, roughness, metallic, sheen, dye) in recipes.items():
        mat = bpy.data.materials.get("Atelier | " + name)
        if mat is None:
            mat = bpy.data.materials.new("Atelier | " + name)
            mat.use_nodes = True
            mat.diffuse_color = _linear8(color)
            bs = mat.node_tree.nodes.get("Principled BSDF")
            bs.inputs["Base Color"].default_value = mat.diffuse_color
            bs.inputs["Roughness"].default_value = roughness
            bs.inputs["Metallic"].default_value = metallic
            bs.inputs["Sheen Weight"].default_value = sheen
            if name in {"Urushi lacquer", "Seed pearl", "Amethyst", "Amethyst shade"}:
                bs.inputs["Coat Weight"].default_value = .38
                bs.inputs["Coat Roughness"].default_value = .19
            if name in {"Capillary ink","Wet plum ink","Wet hair glint"}:
                bs.inputs["Specular IOR Level"].default_value = .18 if name=="Wet plum ink" else .28
            if dye:
                vert = mat.node_tree.nodes.new("ShaderNodeVertexColor")
                vert.layer_name = COLOR_LAYER
                mat.node_tree.links.new(vert.outputs["Color"], bs.inputs["Base Color"])
        mats[name] = mat
    return mats


class _Mesh:
    """Collect mesh islands into one skinnable mesh per attachment."""
    def __init__(self):
        self.vertices = []
        self.colors = []
        self.faces = []
        self.face_mats = []
        self.smooth = []
        self.material_names = []
        self.has_dye = False

    def vertex(self, point, color=WHITE):
        self.vertices.append(Vector(point))
        self.colors.append(color)
        if color != WHITE:
            self.has_dye = True
        return len(self.vertices) - 1

    def face(self, ids, mat, smooth=True):
        if mat not in self.material_names:
            self.material_names.append(mat)
        self.faces.append(tuple(ids))
        self.face_mats.append(self.material_names.index(mat))
        self.smooth.append(smooth)

    def skin(self, rows, mat, wrap=False, reverse=False, smooth=True):
        for a, b in zip(rows, rows[1:]):
            for j in range(len(a) if wrap else len(a) - 1):
                k = (j + 1) % len(a)
                face = (a[j], a[k], b[k], b[j])
                self.face(face[::-1] if reverse else face, mat, smooth)

    def emit(self, name, transform, anchor_fn, bone):
        data = bpy.data.meshes.new(name)
        data.from_pydata([transform(p) for p in self.vertices], [], self.faces)
        for label in self.material_names:
            data.materials.append(_materials()[label])
        data.polygons.foreach_set("material_index", self.face_mats)
        data.polygons.foreach_set("use_smooth", self.smooth)
        if self.has_dye:
            attr = data.color_attributes.new(name=COLOR_LAYER, type="FLOAT_COLOR", domain="POINT")
            attr.data.foreach_set("color", [v for color in self.colors for v in color])
        data.update()
        obj = bpy.data.objects.new(name, data)
        bpy.context.collection.objects.link(obj)
        anchor_fn(obj, bone)
        return obj


def _tube(mesh, points, radius, mat, sides=7, vary=None):
    """Parallel-transport a polygonal cross section along an open path."""
    points = [Vector(p) for p in points]
    if len(points) < 2:
        return
    tangent = (points[1] - points[0]).normalized()
    ref = Vector((0, 1, 0)) if abs(tangent.y) < .8 else Vector((1, 0, 0))
    u = tangent.cross(ref).normalized()
    rows = []
    for i, p in enumerate(points):
        tangent = (points[min(i + 1, len(points) - 1)] - points[max(0, i - 1)]).normalized()
        u = (u - tangent * u.dot(tangent)).normalized()
        v = tangent.cross(u)
        r = radius * (vary(i / (len(points) - 1)) if vary else 1)
        rows.append([mesh.vertex(p + r * (u * cos(TAU * j / sides) + v * sin(TAU * j / sides)))
                     for j in range(sides)])
    mesh.skin(rows, mat, wrap=True)
    mesh.face(rows[0][::-1], mat, False)
    mesh.face(rows[-1], mat, False)


def _ellipsoid(mesh, center, radii, mat, lon=16, lat=9):
    c = Vector(center)
    rx, ry, rz = radii
    south = mesh.vertex(c + Vector((0, 0, -rz)))
    rows = []
    for k in range(1, lat):
        p = pi * (k / lat - .5)
        rows.append([mesh.vertex(c + Vector((rx * cos(p) * cos(TAU * j / lon),
                                            ry * cos(p) * sin(TAU * j / lon), rz * sin(p))))
                     for j in range(lon)])
    north = mesh.vertex(c + Vector((0, 0, rz)))
    mesh.skin(rows, mat, wrap=True)
    for j in range(lon):
        q = (j + 1) % lon
        mesh.face((south, rows[0][q], rows[0][j]), mat)
        mesh.face((rows[-1][j], rows[-1][q], north), mat)


def _bezier(a, b, c, d, t):
    return (Vector(a) * (1-t)**3 + Vector(b) * (3*(1-t)**2*t)
            + Vector(c) * (3*(1-t)*t*t) + Vector(d) * t**3)


def _ear(side):
    mesh = _Mesh()
    right = side > 0
    height = .704 if right else .738
    tilt = .178 if right else .225

    def profile(t):
        # A rounded spoon-shaped leaf: narrow insertion, plump middle, curl at the tip.
        center = Vector((side * (.292 + tilt * (t**1.25) - .028 * sin(TAU*t)),
                         -.054 + (.101 if right else .079) * t - .069 * sin(pi*t),
                         -.134 + height*t))
        width = .126 * (max(0, sin(pi*t)) ** .58) * (.79 + .34*t)
        thick = .046 * (max(0, sin(pi*t)) ** .53)
        angle = side * (-.13 + .56*t - .15*sin(pi*t))
        u = Vector((cos(angle), sin(angle), 0))
        v = Vector((-sin(angle), cos(angle), 0))
        return center, u, v, width, thick

    def surface(t, across, front=True):
        c, u, v, w, d = profile(t)
        s = sqrt(max(0, 1 - across**2))
        # The plush rim stands just proud of the shallow recessed face.
        depth = d * ((-s + .74*s**4) if front else (.98*s))
        return c + across*w*u + depth*v

    sides = 48
    rings = []
    start = mesh.vertex(profile(0)[0])
    for step in range(1, 45):
        t = step / 45
        rings.append([mesh.vertex(surface(t, cos(TAU*j/sides), sin(TAU*j/sides) < 0))
                      for j in range(sides)])
    tip = mesh.vertex(profile(1)[0])
    mesh.skin(rings, "Porcelain velvet", wrap=True)
    for j in range(sides):
        q = (j + 1) % sides
        mesh.face((start, rings[0][q], rings[0][j]), "Porcelain velvet")
        mesh.face((rings[-1][j], rings[-1][q], tip), "Porcelain velvet")

    rose = _linear8("c79296")
    warm = _linear8("e9b9b4")
    ivory = _linear8("f0cfbe")
    lining = []
    for k in range(35):
        d = k / 34
        t = .148 + .742*d
        inset = .59 * max(.017, sin(pi*d)**.47)
        row = []
        for j in range(15):
            f = 2*j/14 - 1
            q = surface(t, f*inset) - profile(t)[2] * .00145
            color = _mix(_mix(rose, warm, d ** .56), ivory, .65 * abs(f)**1.7)
            row.append(mesh.vertex(q, color))
        lining.append(row)
    mesh.skin(lining, "Petal lining")
    for direction in (-1, 1):
        path = []
        for k in range(38):
            d = k / 37
            t = .148 + .742*d
            inset = .59 * max(.017, sin(pi*d)**.47)
            path.append(surface(t, direction*inset) - profile(t)[2]*.0017)
        _tube(mesh, path, .00165, "Petal welt", 6,
              lambda v: .32 + .68*sin(pi*v)**.43)
    return mesh


def _gem(mesh, center, scale):
    def offset(x, y, z):
        return Vector(center) + Vector((x, y, z))*scale
    # Rose-cut amethyst in a closed oval bezel. The front is negative Y.
    _ellipsoid(mesh, center, (.031*scale,.012*scale,.041*scale), "Old gold", 24, 9)
    rings = []
    for rx, rz, y, phase in ((.025,.034,-.009,0),(.026,.034,-.015,0),
                              (.015,.020,-.025,pi/8)):
        rings.append([mesh.vertex(offset(rx*cos(TAU*j/8+phase),y,rz*sin(TAU*j/8+phase)))
                      for j in range(8)])
    for a,b in zip(rings,rings[1:]):
        for j in range(8):
            k=(j+1)%8
            mesh.face((a[j],a[k],b[j]), "Amethyst", False)
            mesh.face((a[k],b[k],b[j]), "Amethyst shade" if j%3==0 else "Amethyst", False)
    apex = mesh.vertex(offset(-.004,-.027,.001))
    for j in range(8):
        mesh.face((rings[-1][j], rings[-1][(j+1)%8], apex), "Amethyst", False)
    for a in (pi/4,3*pi/4,5*pi/4,7*pi/4):
        _ellipsoid(mesh,offset(.023*cos(a),-.014,.030*sin(a)),(.0035*scale,)*3,"Polished gold",9,6)


def _bow(scale=1.0, roll=0.0, center=(0,0,0), chest=False):
    mesh = _Mesh()
    def warp(p):
        x,y,z = p
        return Vector(center) + scale * Vector((x*cos(roll)-z*sin(roll), y, x*sin(roll)+z*cos(roll)))

    for side in (-1,1):
        wing = []
        trims = [[],[]]
        def loop_point(t,s):
            arch = sin(pi*t)
            # Uneven upper and lower lobes and a deep center pinch make the silk fold over itself.
            w = .022 + .064 * arch**.72
            x = side * (.010 + .171*arch**.84 - .013*abs(s)*arch**1.2)
            y = (.050*sin(TAU*t) + .010*arch - .016*arch*(1-s*s)
                 + .010*cos(pi*t)*s + .020*sin(2.4*pi*s + .8*t)*exp(-4.4*arch)*arch**.24)
            z = .030*arch + .012*sin(TAU*t) + w*s + .014*s*s*arch
            if chest:
                z -= .020*arch
            return warp((x,y,z))
        for i in range(39):
            t = i / 38
            wing.append([mesh.vertex(loop_point(t,-1+2*j/14)) for j in range(15)])
            for j,s in enumerate((-.96,.96)):
                trims[j].append(loop_point(t,s))
        mesh.skin(wing,"Midnight grosgrain",reverse=side<0)
        for path in trims:
            _tube(mesh,path,.0016*scale,"Wisteria selvedge",6)

        tails = []
        trims = [[],[]]
        def tail_point(t,s):
            l = (.235 if side>0 else .193)*(1.23 if chest else 1)
            c = _bezier((side*.008,.030,-.006),(side*.034,.024,-.072),
                        (side*.132,.047,-l*.66),(side*(.099 if side>0 else .120),.027,-l),t)
            w = .030 + .014*sin(pi*.83*t) + .004*t
            notch = .022 * (1-abs(s))*t**11
            return warp(c + Vector((w*s, .010*sin(2.35*pi*t-.5)*s + .006*s*s, notch + .006*t*s)))
        for i in range(26):
            t = i / 25
            tails.append([mesh.vertex(tail_point(t,-1+2*j/10)) for j in range(11)])
            for j,s in enumerate((-.94,.94)):
                trims[j].append(tail_point(t,s))
        mesh.skin(tails,"Midnight grosgrain",reverse=True)
        for path in trims:
            _tube(mesh,path,.0015*scale,"Wisteria selvedge",6)

    # A softly compressed silk knot with diagonal wrap creases.
    rows = []
    for i in range(9):
        x = -.03 + i*.0075
        p = x/.03
        rows.append([mesh.vertex(warp((x, -.004 + (.024+.006*(1-p*p))*cos(TAU*j/24),
                                     (.033+.005*(1-p*p))*sin(TAU*j/24) - .003*p)))
                     for j in range(24)])
    mesh.skin(rows,"Midnight grosgrain",wrap=True)
    mesh.face(rows[0][::-1],"Midnight grosgrain")
    mesh.face(rows[-1],"Midnight grosgrain")

    jewel_center = warp((0,-.031,0))
    _gem(mesh, jewel_center, scale*(1.08 if chest else .65))
    if chest:
        ring_pts = [warp((.010*cos(TAU*j/24),-.040,-.048+.015*sin(TAU*j/24))) for j in range(25)]
        _tube(mesh,ring_pts,.0022*scale,"Polished gold",7)
        _ellipsoid(mesh,warp((0,-.038,-.078)),(.012*scale,.011*scale,.021*scale),"Seed pearl",18,10)
    return mesh


def add_accessories(head_width, head_top, head_center_y, anchor_fn, chest=None):
    """Attach the circlet, ears and bows; chest is an optional surface point in world space."""
    origin = Vector((0, head_center_y, head_top))
    def head_space(p):
        return origin + head_width*p

    items = []
    band = _Mesh()
    # The band sinks beneath the hair on its lower arcs.
    for offset, radius, label in ((0,.009,"Midnight grosgrain"),(-.010,.0024,"Old gold")):
        path = [Vector((.47*sin(t), -.102+offset-.018*cos(t), -.239+.251*cos(t)))
                for t in [-.5*pi + pi*i/48 for i in range(49)]]
        _tube(band,path,radius,label,8)
    items.append(band.emit("Atelier · silk circlet",head_space,anchor_fn,"head"))
    for s, suffix in ((-1,"R"),(1,"L")):
        items.append(_ear(s).emit("Atelier · velvet hare ear."+suffix,head_space,anchor_fn,"head"))
        # Bows follow the rounded front of the crown. Each side leans gently away from center.
        bow = _bow(.84, s*.24, (s*.329, -.204, -.022))
        items.append(bow.emit("Atelier · indigo cockade."+suffix, head_space, anchor_fn,"head"))
    if chest is not None:
        chest = Vector(chest)
        collar = _bow(1.02, -.035, chest=True)
        items.append(collar.emit("Atelier · amethyst lavallière",
                                 lambda p: chest + head_width*p, anchor_fn,"upperChest"))
    return items


def _lathe(mesh, profile, mat, sectors=36, center_fn=None):
    rows = []
    for z, r in profile:
        c = center_fn(z) if center_fn else Vector((0,0,0))
        rows.append([mesh.vertex(c + Vector((r*cos(TAU*j/sectors), r*sin(TAU*j/sectors),z)))
                     for j in range(sectors)])
    mesh.skin(rows,mat,wrap=True)
    mesh.face(rows[0][::-1],mat,False)
    mesh.face(rows[-1],mat,False)


def add_brush(start, end, anchor_fn, bone):
    """Attach a lacquer writing brush. Endpoints run from its butt to the wet tip."""
    start, end = Vector(start), Vector(end)
    axis = end-start
    length = axis.length
    if length <= 0:
        raise ValueError("The brush endpoints must be distinct.")
    z_axis = axis.normalized()
    y_ref = Vector((0,1,0)) if abs(z_axis.y)<.9 else Vector((1,0,0))
    x_axis = y_ref.cross(z_axis).normalized()
    y_axis = z_axis.cross(x_axis).normalized()

    def to_world(p):
        return start + length*(x_axis*p.x + y_axis*p.y + z_axis*p.z)

    mesh = _Mesh()
    _lathe(mesh,[(0,.009),(.006,.015),(.019,.017),(.03,.014),(.14,.011),(.32,.0115),
                 (.56,.014),(.65,.018),(.688,.023),(.71,.024)],"Urushi lacquer")
    _lathe(mesh,[(.003,.014),(.006,.016),(.011,.0172),(.016,.017),(.019,.016)],"Old gold")
    _lathe(mesh,[(.668,.019),(.673,.024),(.683,.026),(.69,.025),(.697,.023)],"Old gold")
    _lathe(mesh,[(.693,.024),(.704,.027),(.732,.036),(.747,.039),(.756,.038)],"Brush horn")
    _lathe(mesh,[(.742,.0378),(.744,.040),(.750,.040),(.753,.0385)],"Polished gold")
    for z,r,w in ((.032,.0145,.002),(.051,.0137,.0014),(.614,.0167,.0016),
                  (.624,.0172,.0023),(.648,.0187,.0015),(.677,.0253,.0013)):
        _lathe(mesh,[(z-w,r),(z,r+.0008),(z+w,r)],"Polished gold",32)

    # Hand-painted geometric ginkgo leaves arranged around the grip shoulder.
    for i in range(5):
        phase = TAU*i/5
        for sign in (-1,1):
            points=[]
            for j in range(16):
                t=j/15
                z=.585+.026*t
                angle=phase+sign*.36*sin(pi*t)
                r=.0144+(z-.56)*.052+.0003
                points.append((r*cos(angle),r*sin(angle),z))
            _tube(mesh,points,.00085,"Old gold",5,
                  lambda t:.25+.75*sin(pi*t)**.4)

    def tuft(t, angle, extra=0):
        # Crown emerges narrow from the ferrule, bellies out, then pulls into a wet twisted tip.
        envelope = (1-t)**.81 * (.035+.043*sin(pi*t)**1.06)
        r = envelope * (1+.024*cos(13*angle+1.6*t)+.014*sin(23*angle-2.7*t)) + extra
        bend = (.025*t**2 - .025*t**5) * 1.6
        return Vector((bend + r*cos(angle), -.013*t**3 + .013*t**7 + r*sin(angle),
                       .750+.250*t))
    # Sample the loading front along each real hair bundle. Pigment has wicked
    # further along a few narrow fibres, creating tapered streaks without a
    # straight ring or staircase across the tuft.
    rootcol, midcol, staincol, wicked = (_linear8(c) for c in
                                         ("9a7962","dfcaac","b18a79","634247"))
    rings, sectors = 48,96
    stain_ring, ink_ring = 26,31
    wet=_linear8("211522")
    rows=[]
    for i in range(rings):
        s=i/rings
        row=[]
        for j in range(sectors):
            a=TAU*j/sectors
            streak=max(0.,cos(15*a-.4+.38*sin(3*a)))**3
            wave=.030*sin(4*a+.24)+.019*sin(7*a-1.6)+.015*cos(11*a+.5)-.103*streak
            # Keep the gold collar and the tip fixed.
            t=s+wave*sin(pi*s)**2
            mild=min(1.,max(0.,(s-.23)/.25))
            stronger=min(1.,max(0.,(s-.40)/(stain_ring/rings-.40)))
            color=_mix(_mix(rootcol,midcol,min(1,s*4)),staincol,mild*mild*(3-2*mild))
            color=_mix(color,wicked,stronger*stronger*(3-2*stronger))
            shade=.94+.06*cos(13*a+t)**2
            col=tuple(v*shade for v in color[:3])+(1.,)
            if stain_ring<i<ink_ring:
                f=(i-stain_ring)/(ink_ring-stain_ring)
                col=_mix(wicked,wet,f*f*(3-2*f))
            elif i>=ink_ring:
                col=WHITE
            row.append(mesh.vertex(tuft(t,a),col))
        rows.append(row)
    stain_start=[mesh.vertex(mesh.vertices[idx],wicked) for idx in rows[stain_ring]]
    stain_end=[mesh.vertex(mesh.vertices[idx],wet) for idx in rows[ink_ring]]
    for i,(lo,hi) in enumerate(zip(rows,rows[1:])):
        if i==stain_ring:
            lo=stain_start
        if i==ink_ring-1:
            hi=stain_end
        for j in range(sectors):
            k=(j+1)%sectors
            a=TAU*(j+.5)/sectors
            if i<stain_ring:
                label="Brush hair"
            elif i<ink_ring:
                label="Capillary ink"
            else:
                # A handful of bundles catch light inside the dark wet core.
                shimmer=sin(12*a+.44*sin(3*a)+.35*i/rings)
                label="Wet hair glint" if shimmer>.91 and i<rings-3 else "Wet plum ink"
            mesh.face((lo[j],lo[k],hi[k],hi[j]),label)
    mesh.face(rows[0][::-1],"Brush hair")
    apex=mesh.vertex((0,0,1))
    for j in range(sectors):
        mesh.face((rows[-1][j],rows[-1][(j+1)%sectors],apex),"Wet plum ink")

    # A real threaded silk cord hangs in gravity space, even with a slanted brush.
    # It moves with the holder once bound.
    cord = _Mesh()
    grav = Vector((0,0,-1))
    side = x_axis if abs(x_axis.z)<.7 else y_axis
    p0=start+length*(x_axis*.011+z_axis*.011)
    p1=p0+length*(side*.036+grav*.025)
    p2=p0+length*(side*.036+grav*.093)
    p3=p0+length*(side*.022+grav*.108)
    for offset in (-.003,.003):
        path=[_bezier(p0+length*y_axis*offset,p1+length*y_axis*offset*1.7,
                      p2+length*y_axis*offset*1.3,p3,t/24) for t in range(25)]
        _tube(cord,path,.00165*length,"Brush silk",7)
    _ellipsoid(cord,p3,(.007*length,)*3,"Old gold",12,8)
    for i in range(14):
        a=TAU*i/14
        flare=Vector((cos(a),sin(a),0))
        tip=p3+length*(grav*(.047+.004*cos(3*a))+flare*.008)
        path=[_bezier(p3,p3+length*(grav*.012+flare*.002),
                      p3+length*(grav*.035+flare*.011),tip,j/11) for j in range(12)]
        _tube(cord,path,.0017*length,"Brush silk",6,lambda t:1-.55*t)
    item=mesh.emit("Atelier · lacquer and wolf-hair brush",to_world,anchor_fn,bone)
    cord.emit("Atelier · knotted brush tassel",lambda p:p,anchor_fn,bone)
    return item
