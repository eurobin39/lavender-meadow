#version 330 core
in vec2 uv;
out vec4 color;
uniform sampler2D sceneColor, sceneDepth;

vec3 linearLight(vec3 displayColor) {
    return mix(displayColor / 12.92, pow(max((displayColor + .055) / 1.055, 0.), vec3(2.4)),
               step(.04045, displayColor));
}
vec3 displayLight(vec3 light) {
    return mix(12.92 * light, 1.055 * pow(max(light, 0.), vec3(1./2.4)) - .055,
               step(.0031308, light));
}
const vec3 luminance = vec3(.2126, .7152, .0722);
// Reconstruct eye-space samples with the landscape camera projection.
vec3 viewPosition(vec2 coord, vec2 size) {
    float depth = texture(sceneDepth, coord).r;
    float distance = (.055*1100.) / (1100. - depth*(1100.-.055));
    vec2 ray = (2.*coord - 1.) * vec2(size.x/size.y, 1.) * .455726;
    return vec3(ray*distance, -distance);
}
float contactLight(vec3 center, vec2 size) {
    vec2 pixel = 1./size;
    vec3 left = center-viewPosition(uv-vec2(pixel.x,0),size);
    vec3 right = viewPosition(uv+vec2(pixel.x,0),size)-center;
    vec3 down = center-viewPosition(uv-vec2(0,pixel.y),size);
    vec3 up = viewPosition(uv+vec2(0,pixel.y),size)-center;
    vec3 n = normalize(cross(abs(left.z)<abs(right.z) ? left : right,
                             abs(down.z)<abs(up.z) ? down : up));
    // Keep grounding confined to the actual shape of shoes, leaves and rock.
    float occlusion = 0.;
    const vec2 ring[8] = vec2[8](vec2(.31,.95),vec2(-.45,.89),vec2(-.95,.31),vec2(-.89,-.45),
                                 vec2(-.31,-.95),vec2(.45,-.89),vec2(.95,-.31),vec2(.89,.45));
    float reach = clamp(.15*size.y/(-center.z*.91145),3.,41.);
    for (int i=0; i<8; ++i) {
        float disk = (i%2==0) ? .44 : 1.;
        vec3 delta = viewPosition(uv+ring[i]*pixel*reach*disk,size)-center;
        float len = length(delta);
        float horizon = max(0.,dot(n,delta)/max(len,.0002)-.14);
        occlusion += horizon * (1.-smoothstep(.05,.35,len)) * smoothstep(.002,.011,len);
    }
    return 1.-min(.29,.64*occlusion/8.);
}
void main() {
    vec2 pixel = 1. / vec2(textureSize(sceneColor, 0));
    vec3 base = linearLight(texture(sceneColor, uv).rgb);
    vec2 size = vec2(textureSize(sceneColor, 0));
    vec3 center = viewPosition(uv, size);
    if (-center.z < 24.) base *= mix(contactLight(center, size),1.,smoothstep(12.,24.,-center.z));
    // A small lens diffusion kernel picks up sunlit hair, limestone and petals.
    vec3 glow = vec3(0);
    const vec2 taps[8] = vec2[8](vec2(1,0),vec2(.707,.707),vec2(0,1),vec2(-.707,.707),
                                  vec2(-1,0),vec2(-.707,-.707),vec2(0,-1),vec2(.707,-.707));
    for (int i=0; i<8; ++i) {
        vec3 sampleLight = linearLight(texture(sceneColor, uv + taps[i] * pixel * 3.2).rgb);
        glow += sampleLight * smoothstep(.66, 1.18, dot(sampleLight, luminance));
    }
    vec3 light = base * vec3(1.038,1.012,.985) + (.038/8.)*glow;
    float y = dot(light, luminance);
    float shoulder = y < .69 ? y : .69 + .34 * (1.-exp(-max(0., y-.69)/.34));
    light *= shoulder / max(y, .00001);
    vec3 display = displayLight(light);
    float luma = dot(display,luminance);
    float contrast = .145 * (luma-.49) * (1.-pow(clamp(2.*abs(luma-.5),0.,1.),2.));
    display += vec3(contrast);
    vec2 e = 2.*uv-1.;
    display *= 1. - .026 * dot(e,e);
    color = vec4(clamp(display,0.,1.), 1.);
}
