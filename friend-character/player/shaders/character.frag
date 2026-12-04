#version 330 core
#include "lighting.glsl"
in vec3 worldPosition;
in vec3 worldNormal;
in vec2 texcoord;
in vec4 vertexColor;

uniform vec4 baseColor;
uniform sampler2D baseColorMap;
uniform vec3 keyDirection;
uniform vec3 eye;
uniform bool unlit;
uniform int alphaMode;
uniform float alphaCutoff;
uniform float roughness;
uniform float metallic;
out vec4 fragColor;

void main() {
    vec4 paint = baseColor * vertexColor * texture(baseColorMap, texcoord);
    if (alphaMode == 1 && paint.a < alphaCutoff)
        discard;
    vec3 N = normalize(worldNormal);
    if (!gl_FrontFacing)
        N = -N;
    vec3 color = paint.rgb;
    if (!unlit) {
        float incidence = max(dot(N, keyDirection), 0.);
        float visibility = shadowVisibility(worldPosition, .0006 + .0011 * (1. - incidence));
        float fill = max(dot(N, normalize(vec3(.75, .35, .55))), 0.);
        vec3 diffuse =
            vec3(.54, .55, .59) + vec3(.46, .43, .40) * incidence * visibility + vec3(.10, .10, .13) * fill;
        vec3 halfVector = normalize(keyDirection + normalize(eye - worldPosition));
        float exponent = mix(112., 10., roughness);
        float highlight = pow(max(dot(N, halfVector), 0.), exponent) * visibility * incidence;
        vec3 gloss = mix(vec3(.028) * (1. - roughness), paint.rgb * .62, metallic);
        color = paint.rgb * diffuse + gloss * highlight;
    }
    fragColor = vec4(toDisplay(color), alphaMode == 2 ? paint.a : 1.);
}
