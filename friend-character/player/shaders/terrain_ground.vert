#version 330 core
layout(location=0) in vec3 point;
layout(location=1) in vec3 normal;
layout(location=2) in vec4 field;
layout(location=3) in float woodland;
out float woods;
out vec2 relativeXZ;
uniform mat4 VP;
uniform vec3 shift;
uniform vec2 texOrigin;
out vec3 position,up;
out vec2 texPosition;
out vec4 planting;
void main(){
    position=point+shift;up=normal;woods=woodland;relativeXZ=point.xz;
    texPosition=point.xz+texOrigin;planting=field;
    gl_Position=VP*vec4(position,1.);
}
