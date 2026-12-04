#version 330 core
out vec2 screenPos;
void main() {
    vec2 xy = vec2((gl_VertexID << 1) & 2, gl_VertexID & 2) * 2. - 1.;
    screenPos = xy;
    gl_Position = vec4(xy, 0, 1);
}
