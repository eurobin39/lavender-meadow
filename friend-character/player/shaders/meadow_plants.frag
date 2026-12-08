#version 330 core
#include "lighting.glsl"
#include "meadow_sculpture.glsl"
in vec3 worldPos, worldNormal, dye;
in vec2 texcoord;
in float relativeHeight;
flat in float distanceToPlant,hue,phase,facing;
uniform int species,mode;
uniform bool hasTexture,depthOnly;
uniform vec3 sun,eye,lod;
uniform sampler2D botanical,impostors;
out vec4 color;

vec4 sampleView(int view) {
    int index=species*4+(view%4);
    vec2 tile=vec2(index%8,index/8);
    return texture(impostors,(tile+clamp(texcoord,vec2(.001),vec2(.999)))/vec2(8.,5.));
}
void main(){
    float noise=fract(52.9829189*fract(dot(gl_FragCoord.xy,vec2(.06711056,.00583715)) + .169*phase));
    if(!depthOnly){
        float transition=smoothstep(lod.x,lod.y,distanceToPlant);
        if((mode==0 && noise<transition)||(mode==1 && noise>=transition))discard;
        if(smoothstep(lod.z*.83,lod.z,distanceToPlant)>noise)discard;
    }
    float coverage=1.;
    vec4 leaf=vec4(dye,1.);
    if(mode!=0) {
        int base=int(floor(facing));float part=smoothstep(.15,.85,fract(facing));
        // Blending premultiplied samples keeps gaps between distant spikes open.
        vec4 a=sampleView(base),b=sampleView(base+1);
        leaf.a=mix(a.a,b.a,part);
        float cutoff=mix(.31,.14,smoothstep(5.,36.,distanceToPlant));
        if(leaf.a<cutoff*.72)discard;
        coverage=smoothstep(cutoff*.5,cutoff+.29,leaf.a);
        leaf.rgb=mix(a.rgb*a.a,b.rgb*b.a,part)/max(leaf.a,.001);
    } else if(hasTexture) {
        vec4 texel=texture(botanical,texcoord);
        if(texel.a<.19)discard;
        coverage=smoothstep(.16,.76,texel.a);
        leaf.rgb*=texel.rgb;
    }
    if(depthOnly){color=vec4(1);return;}
    float visibility=1.;
    if(distanceToPlant<18.) {
        vec4 q=lightVP*vec4(worldPos,1.);vec3 p=q.xyz/q.w*.5+.5;
        if(all(greaterThan(p,vec3(0))) && all(lessThan(p,vec3(1))))
            visibility=texture(shadowMap,vec3(p.xy,p.z-.0011));
    }
    visibility*=sculptureSun(worldPos,vec3(0,1,0),sun);
    float lightTerm=.69;
    if(mode==0){
        vec3 n=normalize(worldNormal);
        float ndl=dot(n,sun);
        lightTerm=.23+.64*max(0.,ndl)+.18*max(0.,-ndl);
    }
    vec3 skylight=vec3(.59,.65,.76);
    vec3 sunlight=vec3(1.02,.92,.78)*lightTerm*(.22+.78*visibility);
    vec3 lighting=skylight+sunlight;
    float occlusion=mode==0?mix(.74,1.,smoothstep(.01,.55,relativeHeight)):1.;
    vec3 variation=mix(vec3(.93,.99,1.09),vec3(1.09,1.026,.93),hue);
    vec3 rgb=leaf.rgb*variation*lighting*occlusion;
    float haze=(1.-exp(-.005*length(worldPos-eye)))*.32;
    rgb=mix(rgb,vec3(.49,.59,.65),haze);
    color=vec4(toDisplay(rgb),coverage);
}
