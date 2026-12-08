#version 330 core
#include "lighting.glsl"
#include "meadow_sculpture.glsl"
#include "meadow_avatar_ray.glsl"
in vec3 localPosition,localNormal;
flat in int surface;
out vec4 color;
uniform vec3 eye,sun;
uniform bool mirrorOn;
uniform samplerCube fieldColor, fieldDepth;
uniform sampler2D stone;

vec3 decode(vec3 c){
    return mix(c/12.92,pow((c+.055)/1.055,vec3(2.4)),step(.04045,c));
}
vec3 stonePigment(vec3 p,vec3 n,int part) {
    if(part==4) return vec3(.38,.206,.065);
    vec3 w=pow(abs(n),vec3(4));w/=max(.00001,w.x+w.y+w.z);
    vec3 albedo=texture(stone,p.yz*1.35).rgb*w.x+texture(stone,p.xz*1.35).rgb*w.y+
                texture(stone,p.xy*1.35).rgb*w.z;
    return vec3(.21,.158,.108)+vec3(.69,.60,.46)*(.37*albedo+dot(albedo,vec3(.23,.44,.12)));
}
vec3 illuminate(vec3 diffuse,vec3 n,vec3 p,float visibility) {
    float sky=.52+.19*n.y;
    return diffuse*(vec3(.72,.84,1.)*sky+vec3(1.09,.93,.70)*max(dot(n,sun),0.)*visibility);
}
const float nearProbe=.045, farProbe=1100.;
// Each texel stores a rasterized world triangle depth from the 90-degree cube face.
// Convert projected depth to metres measured from the sculpture centre.
float capturedDistance(vec3 radialVector) {
    float depth=textureLod(fieldDepth,radialVector,0.).r;
    if(depth>.999995)return rayFar;
    float faceZ=nearProbe*farProbe/(farProbe-depth*(farProbe-nearProbe));
    return faceZ*length(radialVector)/max(max(abs(radialVector.x),abs(radialVector.y)),abs(radialVector.z));
}
vec3 traceLandscape(vec3 o,vec3 d,out float tHit) {
    vec3 relative=o-orbCentre;
    float t=.009,previous=0.;
    for(int k=0;k<57;++k) {
        vec3 radial=relative+t*d;
        float gap=capturedDistance(radial)-length(radial);
        if(gap<=.0025) {
            float lo=previous,hi=t;
            for(int j=0;j<6;++j) {
                float mid=(lo+hi)*.5;vec3 q=relative+mid*d;
                if(capturedDistance(q)>length(q))lo=mid;else hi=mid;
            }
            tHit=hi;
            return decode(textureLod(fieldColor,relative+hi*d,.40).rgb);
        }
        previous=t;
        t+=clamp(.65*gap,.014,.20+.72*t);
        if(t>830.)break;
    }
    tHit=rayFar;
    return decode(textureLod(fieldColor,d,.4).rgb);
}
vec3 pedestalNormal(vec3 pos,int part){
    float top=part==1?.115:part==2?.187:part==3?.409:.473;
    return abs(pos.y-top)<.0025?vec3(0,1,0):normalize(vec3(pos.x,0,pos.z));
}
void main() {
    vec3 world=localPosition+sculptureOrigin, n=normalize(localNormal);
    vec3 viewDirection=normalize(eye-world);
    float vis=shadowVisibility(world,.00036)*sculptureSun(world,n,sun);
    vec3 lit;
    if(surface==0) {
        if(mirrorOn) {
            vec3 outgoing=reflect(-viewDirection,n);
            vec3 start=localPosition+.002*n;
            float closest;
            vec3 reflected=traceLandscape(start,outgoing,closest);
            int part;
            float stoneT=pedestalHit(start,outgoing,part);
            if(stoneT<closest) {
                closest=stoneT;
                vec3 p=start+stoneT*outgoing;
                vec3 normal=pedestalNormal(p,part);
                reflected=illuminate(stonePigment(p,normal,part),normal,p,sculptureSun(p+sculptureOrigin,normal,sun));
            }
            vec3 avatarColor, avatarNormal;
            if(traceAvatar(start+sculptureOrigin,outgoing,closest,avatarColor,avatarNormal)){
                vec3 p=world+outgoing*closest;
                reflected=illuminate(avatarColor,avatarNormal,p,shadowVisibility(p,.0005));
            }
            float grazing=pow(1.-max(dot(n,viewDirection),0.),5.);
            lit=reflected*mix(vec3(.905,.934,.956),vec3(.997),grazing)+vec3(.008,.011,.014);
        } else {
            lit=illuminate(vec3(.28,.29,.30),n,world,vis);
        }
        float gloss=pow(max(dot(n,normalize(sun+viewDirection)),0.),490.);
        lit+=vec3(1.,.92,.76)*gloss*2.35*vis;
    } else {
        vec3 pigment=stonePigment(localPosition,n,surface);
        lit=illuminate(pigment,n,world,vis);
        if(surface==4)lit+=vec3(.34,.24,.14)*pow(max(dot(n,normalize(sun+viewDirection)),0.),52.)*vis;
    }
    color=vec4(toDisplay(lit),1.);
}
