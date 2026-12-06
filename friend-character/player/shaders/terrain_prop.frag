#version 330 core
#include "lighting.glsl"
in vec3 position,up;
in vec2 texCoord;
in float tone,relativeHeight;
flat in float distantBlend;
out vec4 color;
uniform int material;
uniform vec3 sun,eye;
uniform sampler2D surface,rockNormals;
void main(){
    // Resolve coverage over complete fragment quads before the LOD transition
    // discards neighbours used by the hardware's implicit mip derivatives.
    vec4 tex=textureGrad(surface,texCoord,dFdx(texCoord),dFdy(texCoord));
    if((material==2||material==5||material==6) && tex.a<.32)discard;
    if(material==6 && abs(dot(normalize(eye.xz-position.xz),normalize(up.xz)))<.75) discard;
    float threshold=fract(52.9829189*fract(dot(gl_FragCoord.xy,vec2(.06711056,.00583715))));
    if((material==5 && threshold>=distantBlend) || (material!=5 && threshold<distantBlend)) discard;
    vec3 albedo=tex.rgb;
    float roughness=1.;
    vec3 N=normalize(up);
    if(material==0){
        vec3 detail=texture(rockNormals,texCoord).rgb;
        vec2 bump=detail.rg*2.-1.;roughness=detail.b;
        vec3 dx=dFdx(position),dy=dFdy(position);
        vec2 s=dFdx(texCoord),t=dFdy(texCoord);
        vec3 tx=dx*t.y-dy*s.y,ty=dy*s.x-dx*t.x;
        float signUV=sign(s.x*t.y-s.y*t.x);
        N=normalize(N+signUV*.36*(bump.x*tx+bump.y*ty)*inversesqrt(max(dot(tx,tx),dot(ty,ty))+.0000001));
        float Y=dot(albedo,vec3(.28,.59,.13));
        albedo=mix(albedo,vec3(Y)*vec3(1.11,1.035,.85),.71)*1.18+vec3(.060,.052,.039);
    }
    if(material==2) {
        N=normalize(mix(N*sign(dot(N,eye-position)),vec3(0,1,0),.40));
        albedo*=vec3(.81,1.07,.91);
    }
    float shade=material==5?1.:shadowVisibility(position,.00048);
    vec3 illumination=vec3(.35,.43,.51)+vec3(1.09,.98,.76)*max(dot(N,sun),0.)*shade;
    if(material==2) illumination+=vec3(.08,.10,.045);
    if(material==5) illumination=vec3(.91,.97,.94);
    if(material==6) illumination=vec3(.92,1.00,.97)*(.71+.29*shade);
    float contact=mix(.65,1.,smoothstep(.0,.30,relativeHeight));
    vec3 light=albedo*tone*illumination*contact;
    if(material==0) {
        vec3 halfVector=normalize(sun+normalize(eye-position));
        light+=vec3(.030,.027,.021)*pow(max(dot(N,halfVector),0.),mix(45.,9.,roughness))*(1.-.7*roughness)*shade;
    }
    float haze=1.-exp(-.00175*max(distance(eye,position)-12.,0.));
    color=vec4(toDisplay(mix(light,vec3(.255,.338,.398),haze)),1.);
}
