layout(location=0) in vec3 point;
layout(location=1) in vec3 normal;
layout(location=2) in vec2 uv;
layout(location=3) in vec4 instance;
layout(location=4) in vec4 shape;
uniform mat4 VP;
uniform vec3 shift,eye;
uniform int material,treeColumn,species;
flat out float distantBlend;
out vec3 position,up;
out vec2 texCoord;
out float tone,relativeHeight;
void main(){
    vec3 base=instance.xyz+shift;
    bool shrub=(species==7 || species==10) && instance.w<3.2;
    distantBlend=species<6?0.:smoothstep(shrub?20.:56.,shrub?35.:80.,length(eye.xz-base.xz));
    float c=shape.x,s=shape.y;
    vec3 p=point; p.xz*=shape.z;
    vec3 n=normal;n.xz/=shape.z;
    p.xz=mat2(c,s,-s,c)*p.xz;
    n.xz=mat2(c,s,-s,c)*n.xz;
    texCoord=uv;
    if(material==5){
        vec2 toward=normalize(eye.xz-base.xz+vec2(.0001));
        p.xz=vec2(toward.y,-toward.x)*point.x*shape.z;
        texCoord.x=(float(treeColumn)+clamp(uv.x,.002,.998))/3.;
    }
    position=base+p*instance.w;up=normalize(n);tone=shape.w;relativeHeight=point.y;
    gl_Position=VP*vec4(position,1.);
}
