#version 330 core
layout(location=0) in vec3 position;
layout(location=1) in vec3 normal;
layout(location=2) in float part;
uniform mat4 vp;
uniform vec3 sculptureOrigin;
out vec3 localPosition,localNormal;
flat out int surface;
void main(){
    localPosition=position;localNormal=normal;surface=int(part+.5);
    gl_Position=vp*vec4(sculptureOrigin+position,1.);
}
