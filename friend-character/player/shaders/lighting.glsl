// Inputs are linear. The default GLFW backbuffer stores display-encoded RGB.
vec3 toDisplay(vec3 light) {
    vec3 v = max(light, vec3(0));
    return mix(12.92 * v, 1.055 * pow(v, vec3(1. / 2.4)) - .055, step(vec3(.0031308), v));
}
uniform sampler2DShadow shadowMap;
uniform mat4 lightVP;
float shadowVisibility(vec3 position, float bias) {
    vec4 projected = lightVP * vec4(position, 1);
    vec3 p = projected.xyz / projected.w * .5 + .5;
    if (any(lessThanEqual(p, vec3(0))) || any(greaterThanEqual(p, vec3(1))))
        return 1.;
    vec2 stepSize = 1.5 / vec2(textureSize(shadowMap, 0));
    float result = 0.;
    for (int y = -1; y <= 1; ++y)
        for (int x = -1; x <= 1; ++x)
            result += texture(shadowMap, vec3(p.xy + vec2(x, y) * stepSize, p.z - bias));
    return result / 9.;
}
