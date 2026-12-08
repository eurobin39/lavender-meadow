#version 330 core
#include "lighting.glsl"
#include "meadow_sculpture.glsl"
in vec3 position,up;
in vec2 texPosition,relativeXZ;
in float woods;
in vec4 planting;
out vec4 color;
uniform vec3 sun,eye,actor;
uniform sampler2D pasture,pathTex,grassDetail,pathDetail,canopyMask,aerial;
void main(){
    vec2 uv=texPosition;
    float d=distance(position,eye);
    // Two independently rotated photographic tiles retain fine detail across the trail.
    vec2 grassUV=.50*uv, laneUV=.6875*uv;
    vec2 oblique=mat2(.375,.5,-.5,.375)*uv;
    float macro=clamp(planting.w,0.,1.);
    vec3 grass=mix(texture(pasture,grassUV).rgb,texture(pasture,oblique).rgb,.24+.19*macro);
    float mottling=clamp(2.4*texture(pasture,uv*.05078125).g + .7*texture(pasture,uv*.015625).g,0.,1.);
    float harvest=clamp(.65*macro+.63*mottling-.08,0.,1.);
    float luminance=dot(grass,vec3(.30,.58,.12));
    grass=mix(grass, luminance*mix(vec3(.64,.99,.47),vec3(.90,1.02,.58),harvest),.62);
    grass*=mix(vec3(.60,.79,.60),vec3(.93,1.05,.80),harvest);
    grass=mix(grass,grass*vec3(.37,.58,.48)+vec3(.005,.012,.008),woods*(.72+.24*mottling));
    vec3 scrubA=texture(aerial,uv*.046875).rgb;
    vec3 scrubB=texture(aerial,mat2(.015625,.0234375,-.0234375,.015625)*uv).rgb;
    float groundBreakup=clamp(.24+1.48*dot(scrubA,vec3(.27,.60,.13))+.71*scrubB.g,.19,1.17);
    float broad=smoothstep(7.,30.,d);
    vec3 land=grass*mix(vec3(.63,.77,.71),vec3(1.21,1.12,.97),groundBreakup)
             + vec3(.012,.017,.007);
    grass=mix(grass,land,broad);
    vec3 dirt=mix(texture(pathTex,laneUV).rgb,texture(pathTex,mat2(.4375,.375,-.375,.4375)*uv+vec2(.31,.17)).rgb,
                  .16+.33*texture(aerial,uv*.0625).g);
    float worn=clamp(planting.z*(.89+.14*texture(grassDetail,grassUV*.4375).b),0.,1.);
    // The path scan contains living grass. Pale mineral dust appears on its worn centre.
    dirt=mix(dirt,vec3(dot(dirt,vec3(.30,.58,.12)))*vec3(1.13,1.02,.76),.44)+vec3(.023,.018,.009);
    vec3 albedo=mix(grass,dirt,worn);
    vec3 surfaceDetail=mix(texture(grassDetail,grassUV).rgb,texture(pathDetail,laneUV).rgb,worn);
    vec3 N=normalize(up);
    vec3 T=normalize(vec3(N.y,-N.x,0.)),B=normalize(cross(T,N));
    vec2 bump=(surfaceDetail.rg*2.-1.)*(1.-smoothstep(8.,39.,d))*.34;
    N=normalize(N+T*bump.x+B*bump.y);
    // The same analytic rows are populated by 3D lavender sprigs near the viewer.
    float rowCoordinate=planting.x/1.20;
    float rowDistance=abs(fract(rowCoordinate)-.5)*1.20;
    float row=mix(1.-smoothstep(.15,.43,rowDistance),.49,smoothstep(.22,.91,fwidth(rowCoordinate)));
    float lavender=clamp(planting.y,0.,1.)*(1.-worn)*smoothstep(8.,23.,d);
    // The ribbons fuse optically into sage-purple parcels by the next hillside.
    float rooted=(1.-smoothstep(8.,22.,d))*planting.y*row*(1.-worn);
    albedo*=mix(vec3(1.),vec3(.78,.84,.72),rooted);
    float soft=smoothstep(27.,87.,d);
    row=mix(row,.50,soft*.91);
    vec3 flowers=mix(vec3(.094,.087,.133),vec3(.202,.142,.252),.64*harvest+.30*mottling);
    float side=.88+.16*sin(6.2831853*(rowCoordinate+.11))*(1.-soft);
    float bloom=.69+.52*groundBreakup;
    albedo=mix(albedo,mix(albedo,flowers*bloom,.83)*side,lavender*(.21+.79*row));
    albedo*=mix(1.,.50+.78*groundBreakup,.88*broad);
    float canopyGrain=smoothstep(.22,.62,groundBreakup);
    albedo=mix(albedo,albedo*mix(vec3(.34,.49,.39),vec3(.94,1.,.89),canopyGrain),
               broad*woods*.74);
    vec3 naturalSky=vec3(.35,.43,.51)*(.70+.30*surfaceDetail.b);
    float diffuse=max(dot(N,sun),0.);
    float treeShade=texture(canopyMask,relativeXZ/512.+.5).r;
    treeShade*=1.-smoothstep(235.,253.,max(abs(relativeXZ.x),abs(relativeXZ.y)));
    float shade=min(shadowVisibility(position,.00028),1.-treeShade*.86);
    shade*=sculptureSun(position,N,sun);
    float contact=exp(-dot(position.xz-actor.xz,position.xz-actor.xz)*35.)*.14;
    vec3 light=albedo*(naturalSky*(1.-contact-.19*treeShade)+vec3(1.10,.98,.75)*diffuse*shade);
    // Tilt and cloud cover still read on the second and third ridgelines.
    light*=mix(.85,1.04,smoothstep(.35,.91,diffuse))*(.94+.08*macro);
    float haze=1.-exp(-.00175*max(d-12.,0.));
    light=mix(light,vec3(.255,.338,.398),haze);
    color=vec4(toDisplay(light),1.);
}
