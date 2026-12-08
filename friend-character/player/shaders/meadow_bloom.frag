#version 330 core
in vec2 uv;
out vec4 color;
uniform sampler2D source;
uniform int stage;
vec3 highlight(vec2 p) {
    vec3 encoded = texture(source,p).rgb;
    vec3 light = mix(encoded/12.92, pow(max((encoded+.055)/1.055,0.),vec3(2.4)), step(.04045,encoded));
    float luma = dot(light,vec3(.2126,.7152,.0722));
    return light * smoothstep(.44,.94,luma);
}
void main() {
    vec2 pixel = 1./vec2(textureSize(source,0));
    if (stage==0) {
        vec3 sum = highlight(uv+pixel*vec2(-1,-1))+highlight(uv+pixel*vec2(1,-1))
                 + highlight(uv+pixel*vec2(-1,1))+highlight(uv+pixel*vec2(1,1));
        color=vec4(sum*.25,1.);
    } else {
        vec2 axis = (stage==1 ? vec2(pixel.x,0.) : vec2(0.,pixel.y))*1.6;
        vec3 sum=texture(source,uv).rgb*.227027;
        sum+=(texture(source,uv+axis*1.384615).rgb+texture(source,uv-axis*1.384615).rgb)*.316216;
        sum+=(texture(source,uv+axis*3.230769).rgb+texture(source,uv-axis*3.230769).rgb)*.070270;
        color=vec4(sum,1.);
    }
}
