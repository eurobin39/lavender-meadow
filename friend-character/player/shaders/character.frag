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
uniform bool outdoors;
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
        vec3 viewDirection = normalize(eye - worldPosition);
        vec3 halfVector = normalize(keyDirection + viewDirection);
        float exponent = mix(112., 10., roughness);
        float highlight = pow(max(dot(N, halfVector), 0.), exponent) * visibility * incidence;
        vec3 gloss = mix(vec3(.028) * (1. - roughness), paint.rgb * .62, metallic);
        // A broad back light separates light hair and cloth from the cyclorama.
        float silhouette = pow(1. - max(dot(N, viewDirection), 0.), 2.4);
        float backLight = max(dot(N, normalize(vec3(.82, .67, -.66))), 0.);
        vec3 rim = vec3(.125, .105, .135) * silhouette * backLight;
        if (outdoors) {
            vec3 hemisphere = mix(vec3(.30, .30, .23), vec3(.52, .57, .68), N.y * .5 + .5);
            diffuse = hemisphere + vec3(.76, .64, .48) * incidence * visibility;
            rim = vec3(.11, .084, .048) * silhouette * incidence * visibility;
        }
        color = paint.rgb * (diffuse + rim) + gloss * highlight;
    }
    fragColor = vec4(toDisplay(color), alphaMode == 2 ? paint.a : 1.);
}
