#version 330 core
#include "lighting.glsl"
in vec2 screenPos;
out vec4 fragColor;
uniform mat4 inverseVP;
uniform vec3 eye;
uniform float modelHeight;
uniform float floorTravel;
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
    float glow = exp(-dot(screenPos - vec2(-.24, .30), screenPos - vec2(-.24, .30)) * 1.15);
    vec3 backdrop = mix(vec3(.108, .085, .138), vec3(.255, .222, .29), glow);
    if (ray.y < -.00001) {
        float distance = (feet.y - eye.y) / ray.y;
        if (distance > 0.) {
            vec3 hit = eye + ray * distance;
            vec2 floorUV = (hit.xz - feet.xz) / modelHeight;
            float contact = exp(-dot(floorUV * vec2(4., 6.), floorUV * vec2(4., 6.)));
            float shadow = 1. - floorVisibility(hit, .0018 + .012 * min(length(floorUV), 1.));
            float floorMix = 1. - smoothstep(2., 11., length(floorUV));
            vec3 floorColor = mix(vec3(.19, .159, .197), vec3(.26, .225, .261), glow);
            // Matte, staggered paving gives the planted shoe a world-space reference.
            // In the tracking camera's coordinates the ground moves opposite glTF +Z.
            vec2 tile = (hit.xz + vec2(0., floorTravel)) / vec2(.48, .40);
            vec2 footprint = clamp(fwidth(tile), vec2(.0002), vec2(.25));
            tile.x += .5 * mod(floor(tile.y), 2.);
            vec2 cell = mod(floor(tile), vec2(128.));
            float tint = fract(sin(dot(cell, vec2(53.75, 35.17))) * 23451.45);
            vec2 edge = min(fract(tile), 1. - fract(tile));
            vec2 bevel = 1. - smoothstep(vec2(.002), vec2(.005) + footprint, edge);
            float joint = max(bevel.x, bevel.y);
            float detail = 1. - smoothstep(1.3, 5., length(floorUV));
            floorColor *= 1. + detail * (.03 * (tint - .5) - .115 * joint);
            floorColor *= 1. - .43 * shadow - .15 * contact;
            backdrop = mix(backdrop, floorColor, floorMix);
        }
    }
    fragColor = vec4(toDisplay(backdrop), 1.);
}
