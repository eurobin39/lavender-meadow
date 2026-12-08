// The direct-light visibility integral samples the apparent disk of an extended sun.
// Local-space primitives match the silver sphere and the stepped limestone/brass plinth.
uniform vec3 sculptureOrigin;
uniform bool softSun;
const float rayFar = 1.e5;
const vec3 orbCentre = vec3(0., 1.01, 0.);
const float orbRadius = .555;

float rayBall(vec3 o, vec3 d, vec3 c, float r) {
    vec3 v = o-c;
    float b=dot(v,d), disc=b*b-dot(v,v)+r*r;
    if (disc<0.) return rayFar;
    float t=-b-sqrt(disc);
    return t>.001 ? t : rayFar;
}
float rayDrum(vec3 o, vec3 d, float r, float low, float high) {
    float a=dot(d.xz,d.xz), b=dot(o.xz,d.xz), c=dot(o.xz,o.xz)-r*r;
    float result=rayFar, delta=b*b-a*c;
    if(a>.000001 && delta>=0.) {
        float t=(-b-sqrt(delta))/a, y=o.y+t*d.y;
        if(t>.001 && y>=low && y<=high)result=t;
    }
    if(abs(d.y)>.000001) {
        float cap=d.y<0.?high:low;
        float t=(cap-o.y)/d.y;
        vec2 p=o.xz+t*d.xz;
        if(t>.001 && dot(p,p)<=r*r)result=min(result,t);
    }
    return result;
}
float pedestalHit(vec3 o,vec3 d,out int part) {
    float best=rayDrum(o,d,.87,-.33,.115);
    part=1;
    float t=rayDrum(o,d,.66,.112,.187);
    if(t<best){best=t;part=2;}
    t=rayDrum(o,d,.255,.185,.409);
    if(t<best){best=t;part=3;}
    t=rayDrum(o,d,.265,.406,.473);
    if(t<best){best=t;part=4;}
    return best;
}
float diskVisibility(vec3 o,vec3 d) {
    if(rayBall(o,d,orbCentre,orbRadius)<rayFar)return 0.;
    int part;
    return pedestalHit(o,d,part)<rayFar?0.:1.;
}
float sculptureSun(vec3 world,vec3 normal,vec3 sun) {
    vec3 o=world-sculptureOrigin+normal*.004+sun*.0018;
    if(dot(o.xz,o.xz)>13. || o.y>1.58 || o.y<-.65)return 1.;
    if(!softSun) return diskVisibility(o,sun);
    // Bound the entire light cone first. Fully lit pixels and the sphere's
    // umbra need no disk samples; only silhouettes require the 32 shadow rays.
    vec3 toCentre=orbCentre-o;
    float along=dot(toCentre,sun);
    float perp=length(toCentre-along*sun);
    float coneRadius=.186*length(toCentre);
    if(along>orbRadius && perp+coneRadius<orbRadius)return 0.;
    bool reachesBall=along>0. && perp<orbRadius+coneRadius;
    bool reachesBase=false;
    if(o.y<.474) {
        float hi=(.474-o.y)/sun.y, lo=max(0.,(-.33-o.y)/sun.y);
        vec2 a=o.xz+lo*sun.xz, v=(hi-lo)*sun.xz;
        float nearest=length(a+v*clamp(-dot(a,v)/max(dot(v,v),.000001),0.,1.));
        reachesBase=nearest<.871+.54*hi;
    }
    if(!reachesBall && !reachesBase)return 1.;
    vec3 tangent=normalize(cross(vec3(0,1,0),sun)), bitangent=cross(sun,tangent);
    // Thirty-two equal-area, deterministic disk strata. No frame-to-frame noise.
    const int count=32;
    const float cosGolden=-.737368878, sinGolden=.675490294;
    vec2 radial=vec2(1,0);
    float sum=0.;
    for(int i=0;i<count;++i) {
        float r=.182*sqrt((float(i)+.5)/float(count));
        vec3 direction = normalize(sun+r*(radial.x*tangent+radial.y*bitangent));
        sum += diskVisibility(o,direction);
        radial=mat2(cosGolden,sinGolden,-sinGolden,cosGolden)*radial;
    }
    return sum/float(count);
}
