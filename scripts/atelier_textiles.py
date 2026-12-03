"""Repaint Victoria Rubin's original UV islands for the ink painter costume."""
import math
import random

import numpy as np
from PIL import Image, ImageDraw


def _ramp(x, a, b):
    t = np.clip((x-a)/(b-a), 0, 1)
    return t*t*(3-2*t)


def _blend(a, b, weight):
    return a + (b-a)*weight[..., None]


def _tone(lum, colors):
    stops = [0, 90, 160, 205, 235, 255]
    return np.stack([np.interp(lum, stops, column) for column in zip(*colors)], axis=-1).astype('float32')


def _bezier(p0, p1, p2, p3, count):
    for i in range(count):
        t = i/(count-1)
        s = 1-t
        yield tuple(s**3*a+3*s*s*t*b+3*s*t*t*c+t**3*d for a,b,c,d in zip(p0,p1,p2,p3))


def _flower_ink(size):
    """Draw independent twisting plum branches with stippled pigment, lacquer and gilding."""
    layer = Image.new("RGBA",size)
    draw = ImageDraw.Draw(layer)
    w,h = size
    rng = random.Random(16832)
    def pt(x,y): return (x*w,y*h)
    def stroke(points, color, start, end):
        segs=list(_bezier(*points,42))
        for i,(p,q) in enumerate(zip(segs,segs[1:])):
            taper = start + (end-start)*i/(len(segs)-1)
            draw.line((pt(*p),pt(*q)), fill=color, width=max(1,round(w*taper)))
    def leaf(p, angle, scale, fill):
        cs,sn=math.cos(angle),math.sin(angle)
        outline = [(0,0),(.28,-.12),(.63,-.17),(1,0),(.70,.10),(.30,.11)]
        poly=[pt(p[0]+scale*(u*cs-v*sn),p[1]+scale*(u*sn+v*cs)) for u,v in outline]
        draw.polygon(poly,fill)
    def flower(x,y,r,ink,cc):
        rot=rng.uniform(-1,1)
        for k in range(5):
            angle=2*math.pi*k/5+rot
            cs,sn=math.cos(angle), math.sin(angle)
            # Round, slightly cleft petals, each with a separate brush-edge shadow.
            ct = [(.06,0),(.32,-.29),(.69,-.47),(.92,-.34),(1,-.13),(.92,0),(.99,.16),(.91,.34),(.68,.44),(.35,.29)]
            def poly(fac):
                return [pt(x+r*fac*(u*cs-v*sn),y+r*fac*(u*sn+v*cs)) for u,v in ct]
            draw.polygon(poly(1.0),fill=ink)
            draw.polygon(poly(.87),fill=cc)
            for s in (-.17,.16):
                a=pt(x+r*.16*cs,y+r*.16*sn);b=pt(x+r*.59*(cs-s*sn),y+r*.59*(sn+s*cs))
                draw.line((a,b), fill=ink, width=max(1,round(w*r*.045)))
        for j in range(9):
            ang=2*math.pi*j/9+rot*.54
            dist=r*(.19+(.14 if j%2 else .06));cx=x+dist*math.cos(ang);cy=y+dist*math.sin(ang)
            draw.line((pt(x,y),pt(cx,cy)),fill=(176,135,86,235),width=max(1,round(w*r*.04)))
            rr=r*.07;draw.ellipse((pt(cx-rr,cy-rr),pt(cx+rr,cy+rr)),fill=(239,206,142,255))
        rr=r*.10;draw.ellipse((pt(x-rr,y-rr),pt(x+rr,y+rr)),fill=(134,88,58,250))

    def spray(ox,oy,scale,flip=1,silver=False):
        def tr(p):return (ox+p[0]*scale*flip,oy+p[1]*scale)
        ink=(111,107,136,188) if silver else (60,54,93,221)
        fine=(138,130,148,171) if silver else (100,84,108,204)
        branches=[
            ([(0,0),(.023,-.010),(.065,-.047),(.084,-.070)],.0024,.0016),
            ([(.084,-.070),(.103,-.10),(.109,-.143),(.142,-.164)],.0016,.00045),
            ([(.055,-.042),(.053,-.063),(.047,-.077),(.058,-.104)],.0013,.00046),
            ([(.094,-.089),(.118,-.090),(.143,-.086),(.172,-.110)],.00125,.00035),
            ([(.113,-.128),(.094,-.141),(.103,-.151),(.090,-.163)],.00093,.0003),
            ([(.027,-.019),(.040,-.029),(.035,-.054),(.024,-.062)],.00096,.00033),
            ([(.122,-.099),(.136,-.112),(.133,-.118),(.140,-.131)],.00087,.0003)]
        for idx,(control,a,b) in enumerate(branches):
            stroke([tr(p) for p in control],ink if idx<3 else fine,a*scale,b*scale)
            if idx<3:
                stroke([tr((x+.001,y-.001)) for x,y in control],(191,162,112,162),a*.20*scale,b*.15*scale)
        for x,y,s in [(.053,-.070,.010),(.058,-.101,.0077),(.086,-.066,.0058),(.105,-.106,.0102),(.130,-.152,.0088),(.150,-.097,.0077),(.112,-.087,.0068),(.094,-.155,.0050),(.138,-.124,.0060),(.032,-.054,.0055)]:
            px,py=tr((x,y)); kind=rng.random()
            if silver:
                dark,light=(149,139,164,188),(229,216,220,238)
            elif kind<.55:
                dark,light=(130,100,132,240),(213,185,203,255)
            else:
                dark,light=(99,98,137,231),(185,183,211,243)
            flower(px,py,s*scale,dark,light)
        for x,y,angle in [(.067,-.057,-1.7),(.074,-.060,-.1),(.104,-.091,-.3),(.128,-.148,-2.4),(.095,-.092,-2.0),(.052,-.066,-2.4),(.032,-.040,-2.0)]:
            leaf(tr((x,y)),angle if flip>0 else math.pi-angle,scale*.011,(118,119,145,190))
        for x,y in [(.144,-.166),(.170,-.108),(.090,-.164),(.058,-.104),(.025,-.065)]:
            for n in range(2):
                k=.0014*(n+1);px,py=tr((x+rng.uniform(-.003,.003),y+rng.uniform(-.003,.003)))
                draw.ellipse([pt(px-k*scale,py-k*scale),pt(px+k*scale,py+k*scale)],fill=(182,139,159,230))
    # Front is at U=.5. The side sprays follow the uppermost petal-shaped skirt panels.
    spray(.547,.782,.88)
    spray(.421,.718,.60,-1,True)
    spray(.934,.782,.69,-1)
    spray(.072,.720,.51,1,True)
    # Smaller shoulder embroidery remains upright on each sleeve island.
    spray(.064,.392,.55)
    spray(.934,.389,.55,-1)
    return layer


def _dress(image):
    src=np.asarray(image.convert('RGBA'))
    rgb=src[:,:,:3].astype('float32')
    r,g,b=rgb.transpose(2,0,1)
    y,x=np.ogrid[0:1:complex(src.shape[0]),0:1:complex(src.shape[1])]
    lum=.24*r+.57*g+.19*b
    snow=_tone(lum,[(54,48,62),(107,101,120),(159,151,167),(201,194,203),(231,227,228),(252,248,241)])
    indigo=_tone(lum,[(20,17,36),(29,27,51),(47,47,79),(69,68,108),(91,89,132),(111,111,152)])
    gold=_tone(lum,[(61,37,35),(108,73,53),(161,120,77),(203,169,116),(232,205,158),(249,229,183)])
    # Magenta velvet, lace ground and straps form distinction from the ochre overdress.
    plum=_ramp(b-g,2,18)*_ramp(r-g,7,24)
    pink=np.maximum(plum,.70*_ramp(b-g,2,13)*_ramp(r-g,4,22))
    out=_blend(snow,indigo,pink)
    warm=r-b
    # Retain dimensional artist-painted brass buttons and fine gilded seams.
    gilded=_ramp(warm,65,112)*_ramp(r-g,18,37)
    out=_blend(out,gold,gilded)
    waist=((y>.452)&(y<.519)&(x>.26)&(x<.739))*_ramp(g-b,5,20)
    buttons=(abs(x-.5)<.055)*_ramp(warm,60,106)
    out=_blend(out,indigo, (waist*(1-buttons)).astype('float32'))
    # Neutralize the old printed jewel beneath the new three-dimensional brooch.
    brooch=((abs(x-.5)<.029)&(y>.296)&(y<.351))*gilded
    out=_blend(out,np.broadcast_to(np.array([76.,73.,102.]),out.shape),brooch)
    # Woven dobby in the velvet. Each repeat comprises two interlocking fine diamonds.
    gy=np.indices(src.shape[:2],dtype='float32')
    yy,xx=gy[0],gy[1]
    lattice=(np.cos((xx/33+yy/46)*2*math.pi)>.985)|(np.cos((xx/33-yy/46)*2*math.pi)>.985)
    out+=lattice[...,None]*pink[...,None]*np.array([6.7,5.6,6.1],dtype='float32')
    crossings=(1.8*np.sin(yy*.95)+1.2*np.sin(xx*1.72))*np.minimum(.65,.24+.40*pink)
    out+=crossings[...,None]
    cloth=Image.fromarray(np.dstack((np.clip(out,0,255).astype('uint8'),src[:,:,3])))
    embroidery=_flower_ink(image.size)
    # Embroidery never crosses under the edge of the scalloped bodice/outer skirt panel.
    region=np.where(y>.524, _ramp(g-b,3,14), 1-pink)
    embro_alpha=np.asarray(embroidery.getchannel('A')).astype('float32')*region*(src[:,:,3]/255.)
    embroidery.putalpha(Image.fromarray(np.clip(embro_alpha,0,255).astype('uint8')))
    cloth=Image.alpha_composite(cloth,embroidery)
    cloth.putalpha(image.getchannel('A'))
    return cloth


def _shoes(image):
    src=np.asarray(image.convert('RGBA')); rgb=src[:,:,:3].astype('float32')
    r,g,b=rgb.transpose(2,0,1); lum=.24*r+.57*g+.19*b
    velvet=_tone(lum,[(12,13,26),(24,25,48),(43,42,76),(63,61,101),(89,85,127),(120,113,150)])
    brass=_tone(lum,[(61,37,35),(108,73,53),(161,120,77),(203,169,116),(232,205,158),(249,229,183)])
    # The crossed pink straps and original raised gold ornament become gilded bindings.
    trim=np.maximum(_ramp(g-b,2,20),_ramp(r-g,60,110))
    return Image.fromarray(np.dstack((_blend(velvet,brass,trim).clip(0,255).astype('uint8'),src[:,:,3])))


def _hair(image, index):
    src=np.asarray(image.convert('RGBA'));rgb=src[:,:,:3].astype('float32')
    lum=.35*rgb[:,:,0]+.43*rgb[:,:,1]+.22*rgb[:,:,2]
    h,w=lum.shape
    y,x=np.ogrid[0:1:complex(h),0:1:complex(w)]
    # Restore density in the bright sheets with finer undulating lines following each lock.
    # No extra grain on the scalp atlas, whose islands have a different grain direction.
    if index in (22,25):
        phase=x*136+1.25*np.sin(y*4+x*6)+.29*np.sin(y*19+x*28)
        filaments=3.4*np.sin(phase*2*math.pi)+1.4*np.sin(phase*3.1*math.pi)+.8*np.sin(phase*4.4*math.pi)
        locks = (.5+.5*np.cos(2*math.pi*(x*9+.18*np.sin(y*7+x*5))))**3
        glint = np.exp(-((y-.35-.032*np.cos(x*16))/.16)**2)
        broad = 6*np.cos(2*math.pi*(x*3.5+.09*np.sin(y*9)))
        lum=np.clip(235+(lum-244)*1.70+filaments+broad-19*locks+9*glint,0,255)
        colors=[(78,66,74),(125,106,108),(165,151,151),(205,192,188),(234,223,213),(249,239,224)]
    elif index==19:
        colors=[(73,57,66),(112,89,93),(159,138,138),(196,177,170),(224,209,196),(240,228,209)]
    else:
        # This hair material is the wide textile ribbon holding the raised ponytail.
        colors=[(20,19,37),(31,31,55),(45,45,73),(54,53,88),(63,61,99),(79,74,114)]
    out=_tone(lum,colors)
    return Image.fromarray(np.dstack((out.clip(0,255).astype('uint8'),src[:,:,3])))


def paint_textures(g, images):
    """Repaint bound diffuse atlases and return images keyed by glTF image index.

    Hair colours are baked into the new bitmaps. Normalize the glTF material's
    old yellow/green base factor so the resulting colour matches in all viewers.
    """
    materials=g['materials']
    for material in materials:
        name=material['name']
        if name.endswith('_CLOTH') or '_HAIR' in name:
            pbr=material['pbrMetallicRoughness']
            tex=pbr['baseColorTexture']['index']
            index=g['textures'][tex]['source']
            if 'Tops' in name:
                images[index]=_dress(images[index])
            elif 'Shoes' in name:
                images[index]=_shoes(images[index])
            elif '_HAIR' in name:
                images[index]=_hair(images[index],index)
                pbr['baseColorFactor']=[1,1,1,1]
    return images
