#version 330 core
#include "lighting.glsl"
in vec2 screenPos;
out vec4 fragColor;
uniform mat4 inverseVP;
uniform vec3 eye;
uniform float modelHeight;
uniform vec3 feet;
float floorVisibility(vec3 hit, float radius) {
    vec4 projected = lightVP * vec4(hit, 1);
    vec3 p = projected.xyz / projected.w * .5 + .5;
    if (any(lessThanEqual(p, vec3(0))) || any(greaterThanEqual(p, vec3(1))))
        return 1.;
    float value = 0.;
    for (int i = 0; i < 24; i++) {
        float f = float(i) + .5;
        float a = f * 2.399963;
        vec2 tap = vec2(cos(a), sin(a)) * sqrt(f / 24.) * radius;
        value += texture(shadowMap, vec3(p.xy + tap, p.z - .00065));
    }
    return value / 24.;
}
void main() {
    vec4 end = inverseVP * vec4(screenPos, 1, 1);
    vec3 ray = normalize(end.xyz / end.w - eye);
    float glow = exp(-dot(screenPos - vec2(-.15, .22), screenPos - vec2(-.15, .22)) * 1.15);
    vec3 backdrop = mix(vec3(.13, .135, .18), vec3(.28, .28, .34), glow);
    if (ray.y < -.00001) {
        float distance = (feet.y - eye.y) / ray.y;
        if (distance > 0.) {
            vec3 hit = eye + ray * distance;
            vec2 floorUV = (hit.xz - feet.xz) / modelHeight;
            float contact = exp(-dot(floorUV * vec2(4., 6.), floorUV * vec2(4., 6.)));
            float shadow = 1. - floorVisibility(hit, .002 + .025 * min(length(floorUV), 1.));
            float floorMix = 1. - smoothstep(2., 11., length(floorUV));
            vec3 floorColor = mix(vec3(.19, .18, .22), vec3(.23, .222, .255), glow);
            floorColor *= 1. - .285 * shadow - .20 * contact;
            backdrop = mix(backdrop, floorColor, floorMix);
        }
    }
    fragColor = vec4(toDisplay(backdrop), 1.);
}
