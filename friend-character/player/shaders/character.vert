#version 330 core
layout(location = 0) in vec3 position;
layout(location = 1) in vec3 normal;
layout(location = 2) in vec2 uv;
layout(location = 3) in uvec4 jointIDs;
layout(location = 4) in vec4 weights;
layout(location = 5) in vec4 color;

uniform mat4 viewProjection;
uniform mat4 meshModel;
uniform samplerBuffer palette;
uniform bool skinned;
uniform bool hasVertexColor;

out vec3 worldPosition;
out vec3 worldNormal;
out vec2 texcoord;
out vec4 vertexColor;
mat4 joint(uint index) {
    int column = int(index) * 4;
    return mat4(texelFetch(palette, column), texelFetch(palette, column + 1), texelFetch(palette, column + 2),
                texelFetch(palette, column + 3));
}
void main() {
    mat4 skin = mat4(1);
    if (skinned) {
        vec4 w = weights / max(dot(weights, vec4(1)), 1e-8);
        skin = w.x * joint(jointIDs.x) + w.y * joint(jointIDs.y) + w.z * joint(jointIDs.z) +
               w.w * joint(jointIDs.w);
    }
    mat4 deformation = meshModel * skin;
    vec4 world = deformation * vec4(position, 1);
    worldPosition = world.xyz;
    worldNormal = normalize(transpose(inverse(mat3(deformation))) * normal);
    texcoord = uv;
    vertexColor = hasVertexColor ? color : vec4(1);
    gl_Position = viewProjection * world;
}
