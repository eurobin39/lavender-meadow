#version 330 core
layout(location=0) in vec3 position;
layout(location=1) in vec3 normal;
layout(location=2) in vec2 uv;
layout(location=3) in vec3 pigment;
layout(location=4) in vec4 placement;
layout(location=5) in vec4 variation;
layout(location=6) in vec2 slope;
uniform mat4 vp;
uniform vec3 eye, actor, sun;
uniform vec2 originOffset;
uniform vec3 windPhase;
uniform float time;
uniform vec4 bounds;
uniform int species, mode;
out vec3 worldPos, worldNormal, dye;
out vec2 texcoord;
out float relativeHeight;
flat out float distanceToPlant, hue, phase, facing;
vec3 rotated(vec3 p) {
    return vec3(variation.y*p.x+variation.x*p.z,p.y,-variation.x*p.x+variation.y*p.z);
}
void main() {
    vec3 anchor=placement.xyz+vec3(originOffset.x,0.,originOffset.y);
    vec3 toEye=eye-anchor;
    distanceToPlant=min(length(toEye.xz),length((actor-anchor).xz));
    hue=variation.z;phase=variation.w;
    vec3 p;
    if(mode==0) {
        p=rotated(position);
        worldNormal=rotated(normal);
        dye=pow(pigment,vec3(2.2));
        texcoord=uv;
        facing=0.;
    } else {
        vec2 face=mode==2?normalize(sun.xz):normalize(toEye.xz+vec2(.0001));
        vec3 right=vec3(face.y,0.,-face.x);
        float mid=.5*(bounds.x+bounds.y);
        float extent=bounds.y-bounds.x+.41*bounds.z+.008;
        p=right*position.x*(2.10*bounds.z)+vec3(0.,mid+(position.y-.5)*extent,0.);
        texcoord=vec2(position.x+.5,1.-position.y);
        float localAngle=atan(face.x,face.y)-atan(variation.x,variation.y);
        facing=mod(localAngle*.636619772+4.,4.);
        worldNormal=vec3(0,1,0);dye=vec3(1.);
    }
    relativeHeight=clamp((p.y-bounds.x)/max(.001,bounds.y-bounds.x),0.,1.);
    if(species<3)p.xz*=1.13;
    p.y+=dot(slope,p.xz)*mix(1.,.35,smoothstep(.02,.70,relativeHeight));
    vec2 windXZ=placement.xz;
    float breath=sin(dot(windXZ,vec2(.54,.34))+windPhase.x-1.55*time)+.45*sin(dot(windXZ,vec2(1.16,-.71))+windPhase.y-2.49*time);
    float tremor=sin(variation.w*37.+2.54*time+windXZ.x*.74+windPhase.z);
    float amount=species<3?.019:.027;
    p.xz+=relativeHeight*relativeHeight*amount*(breath*vec2(.81,.45)+tremor*vec2(.22,-.12));
    vec2 fromActor=anchor.xz+p.xz*placement.w-actor.xz;
    float part=(1.-smoothstep(.06,.42,length(fromActor)))*relativeHeight*relativeHeight;
    p.xz+=normalize(fromActor+vec2(.0001))*part*(species<3?.105:.080);
    worldPos=anchor+p*placement.w;
    gl_Position=vp*vec4(worldPos,1.);
}
