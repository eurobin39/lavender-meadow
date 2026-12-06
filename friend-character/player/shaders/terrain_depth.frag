#version 330 core
in vec2 texCoord;
in vec3 position,up;
uniform vec3 eye;
uniform sampler2D surface;
uniform int material;
void main(){
    float alpha=textureGrad(surface,texCoord,dFdx(texCoord),dFdy(texCoord)).a;
    if((material==2||material==6) && alpha<.32)discard;
    if(material==6 && abs(dot(normalize(eye.xz-position.xz),normalize(up.xz)))<.75)discard;
}
