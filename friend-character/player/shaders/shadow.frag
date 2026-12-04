#version 330 core
in vec2 texcoord;
in vec4 vertexColor;
uniform vec4 baseColor;
uniform sampler2D baseColorMap;
uniform int alphaMode;
uniform float alphaCutoff;
void main() {
    if (alphaMode > 0) {
        float alpha = baseColor.a * vertexColor.a * texture(baseColorMap, texcoord).a;
        if (alpha < (alphaMode == 1 ? alphaCutoff : .5))
            discard;
    }
}
