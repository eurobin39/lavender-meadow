// The skinned vertex and bounds buffers hold this frame's pose in model space.
uniform samplerBuffer avatarNodes, avatarPositions, avatarUVs;
uniform usamplerBuffer avatarTriangles;
uniform sampler2D avatarBaseMap;
uniform int avatarNodeCount;
uniform mat4 avatarToLocal;
uniform vec4 avatarBaseColor;
uniform float avatarAlphaCutoff;

bool traceAvatar(vec3 ro, vec3 rd, inout float closestT, out vec3 avatarAlbedo, out vec3 avatarNormal) {
    vec3 orig = (avatarToLocal * vec4(ro, 1.)).xyz;
    vec3 dir = mat3(avatarToLocal) * rd; // Unnormalised, so t is still world-space distance.
    vec3 inv = mix(vec3(-1.), vec3(1.), greaterThanEqual(dir, vec3(0.))) / max(abs(dir), vec3(1e-10));
    bool found = false;
    int i = 0;
    while (i < avatarNodeCount) {
        vec4 lower = texelFetch(avatarNodes, i * 2), upper = texelFetch(avatarNodes, i * 2 + 1);
        vec3 t0 = (lower.xyz - orig) * inv, t1 = (upper.xyz - orig) * inv;
        vec3 nearT = min(t0, t1), farT = max(t0, t1);
        int start = int(lower.w), countOrEscape = int(upper.w);
        float enter = max(max(nearT.x, nearT.y), max(nearT.z, .001));
        float leave = min(min(farT.x, farT.y), min(farT.z, closestT));
        if (enter > leave) {
            i = start < 0 ? countOrEscape : i + 1;
            continue;
        }
        ++i;
        if (start < 0) continue;
        for (int j = 0; j < countOrEscape; ++j) {
            ivec3 ix = ivec3(texelFetch(avatarTriangles, start + j).xyz);
            vec3 a = texelFetch(avatarPositions, ix.x).xyz;
            vec3 e1 = texelFetch(avatarPositions, ix.y).xyz - a;
            vec3 e2 = texelFetch(avatarPositions, ix.z).xyz - a;
            vec3 p = cross(dir, e2);
            float det = dot(e1, p);
            if (abs(det) < 1e-10) continue;
            vec3 s = orig - a;
            float u = dot(s, p) / det;
            if (u < 0. || u > 1.) continue;
            vec3 q = cross(s, e1);
            float v = dot(dir, q) / det;
            if (v < 0. || u + v > 1.) continue;
            float hit = dot(e2, q) / det;
            if (hit <= .001 || hit >= closestT) continue;
            vec2 uv = (1. - u - v) * texelFetch(avatarUVs, ix.x).rg
                       + u * texelFetch(avatarUVs, ix.y).rg + v * texelFetch(avatarUVs, ix.z).rg;
            vec4 paint = textureLod(avatarBaseMap, uv, 1.) * avatarBaseColor;
            if (paint.a < avatarAlphaCutoff) continue;
            closestT = hit;
            avatarAlbedo = paint.rgb;
            vec3 n = normalize(transpose(mat3(avatarToLocal)) * cross(e1, e2));
            avatarNormal = dot(n, rd) > 0. ? -n : n;
            found = true;
        }
    }
    return found;
}
