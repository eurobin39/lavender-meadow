"""Paint the complexion and the two small corneal reflections on Victoria's UVs."""
import numpy as np
from PIL import Image


def _feather(x, y, cx, cy, width, height):
    return np.exp(-.5 * (((x-cx)/width)**2 + ((y-cy)/height)**2))


def _deposit(rgb, pigment, opacity):
    return rgb + (np.asarray(pigment,dtype=np.float32)-rgb)*opacity[...,None]


def _finish(src, rgb):
    out=np.asarray(src).copy()
    out[:,:,:3]=np.clip(np.rint(rgb),0,255).astype(np.uint8)
    return Image.fromarray(out)


def _skin(src):
    # Slightly warm the foundation while retaining all existing painted modeling.
    rgb=np.asarray(src)[:,:,:3].astype(np.float32)
    rgb=rgb*np.array([.974,.948,.946],np.float32)+np.array([.7,.7,.5],np.float32)
    return rgb


def _face(src):
    w,h=src.size
    x=(np.arange(w,dtype=np.float32)[None,:]+.5)/w
    y=(np.arange(h,dtype=np.float32)[:,None]+.5)/h
    rgb=_skin(src)
    # Symmetric UV islands were located against the cheeks, nose, eyelids and
    # mouth on the actual rest mesh. Subtle asymmetry keeps the color organic.
    signed=x-.501
    u=np.abs(signed)
    drift=.0020*np.sin(x*17+y*11)
    cheek=_feather(u,y,.176,.641+drift,.063,.029)
    outer=_feather(u,y,.232,.611+drift,.055,.036)
    chin=_feather(u,y,0,.794,.058,.019)
    rgb=_deposit(rgb,(219,135,150),.26*cheek+.11*outer)
    rgb=_deposit(rgb,(230,170,169),.085*chin)
    # Mauve-pink reflected from the lower lid. A wide falloff keeps the eyes soft.
    lower_y=.593-.009*((u-.154)/.082)**2
    under=_feather(u,y,.161,lower_y,.066,.015)
    lateral=_feather(u,y,.224,.548,.027,.039)
    top=_feather(u,y,.161,.505,.057,.020)
    rgb=_deposit(rgb,(209,150,156),.15*under+.15*lateral+.09*top)

    # Alar wings and the underside of the tip define the nose with soft, low-chroma shadows.
    nose=_feather(u,y,0,.660,.029,.028)
    wings=_feather(u,y,.017,.683-(u-.017)*.17,.0072,.0048)
    columella=_feather(u,y,0,.688,.005,.006)
    bridge=_feather(u,y,.027,.636,.010,.030)
    rgb=_deposit(rgb,(224,158,151),.19*nose)
    rgb=_deposit(rgb,(180,124,128),.29*wings+.12*columella+.055*bridge)
    rgb=_deposit(rgb,(251,216,198),.12*_feather(u,y,0,.660,.009,.010))

    # A softly modeled rose lip. Preserve the existing smile and the original
    # corners, even when expression targets stretch this texture.
    half=.044
    across=np.clip(u/half,0,1.8)
    taper=np.exp(-.55*(across**5))
    cupid=.749-.0043*np.exp(-.5*((u-.013)/.0070)**2)+.0023*across**1.5
    lower=.760+.007*np.clip(1-across**1.65,0,1)
    top_lip=np.exp(-.5*((y-cupid)/.0048)**2)*taper
    bottom_lip=np.exp(-.5*((y-lower)/.0058)**2)*taper
    corners=_feather(u,y,.044,.756,.006,.0037)
    contour=.7564+.0013*np.exp(-.5*(u/.011)**2)-.0008*across
    seam=np.exp(-.5*((y-contour)/.0022)**2)*taper
    rgb=_deposit(rgb,(193,108,119),.45*top_lip)
    rgb=_deposit(rgb,(229,141,151),.53*bottom_lip)
    rgb=_deposit(rgb,(152,93,106),.19*seam+.10*corners)
    # Soften the broad, white baked glint into a small satin reflection.
    glint=_feather(signed,y,-.002,.770,.015,.0038)
    rgb=_deposit(rgb,(241,184,184),.38*glint)
    satin=_feather(signed,y,-.006,.7671,.008,.0016)
    rgb=_deposit(rgb,(253,214,208),.26*satin)
    return _finish(src,rgb)


def _body(src):
    rgb=np.asarray(src)[:,:,:3].astype(np.float32)
    # The source body map also holds painted white stockings and gold trim.
    # Limit warmth to the skin-colored islands, including the neck and hands.
    warm=np.clip((rgb[:,:,0]-rgb[:,:,1]-4)/17,0,1)
    neutral=np.clip((rgb[:,:,2]-105)/47,0,1)
    weight=warm*neutral
    skin=_skin(src)
    return _finish(src,rgb+(skin-rgb)*weight[...,None])


def _glints(src):
    rgb=np.asarray(src)[:,:,:3].astype(np.float32)
    h,w=rgb.shape[:2]
    y=(np.arange(h,dtype=np.float32)[:,None]+.5)/h
    # The reflected window is warm cream. The smaller, low reflection borrows
    # the iris's champagne tone and reads at a lower intensity.
    value=rgb.mean(axis=2)/255.
    high=np.array([234,212,187],np.float32)+value[...,None]*np.array([20,34,48],np.float32)
    low=np.array([177,133,117],np.float32)+value[...,None]*np.array([65,72,69],np.float32)
    blend=np.clip((y-.49)/.09,0,1)
    return _finish(src,high+(low-high)*blend[...,None])


def paint_complexion(g,images):
    """Return a shallow copy with revised face skin, body skin and highlight textures."""
    revised=dict(images)
    for i,rec in enumerate(g["images"]):
        name=rec["name"]
        if name=="F00_000_Face_00":
            revised[i]=_face(images[i])
        elif name=="F00_002_Body_00":
            revised[i]=_body(images[i])
        elif name=="F00_000_EyeHighlight_00":
            revised[i]=_glints(images[i])
    return revised
