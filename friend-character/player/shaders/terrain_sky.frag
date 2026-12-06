#version 330 core
in vec2 screen;
out vec4 color;
uniform mat4 invVP;
uniform vec3 eye,sun;
uniform sampler2D panorama;
void main(){
    vec4 farPoint=invVP*vec4(screen,.95,1.);
    vec3 ray=normalize(farPoint.xyz/farPoint.w-eye);
    float u=.595+(atan(ray.z,ray.x)-atan(sun.z,sun.x))/6.28318530718;
    float elevation=degrees(asin(clamp(ray.y,-1.,1.)));
    float solarAltitude=degrees(asin(clamp(sun.y,-1.,1.)));
    float cloudWarp=smoothstep(9.,max(10.,solarAltitude),elevation)*(1.-smoothstep(66.,88.,elevation));
    float v=(85.-elevation-(48.-solarAltitude)*cloudWarp)/100.;
    vec2 coords=vec2(u,clamp(v,.001,.999));
    vec2 dx=dFdx(coords),dy=dFdy(coords);
    dx.x-=round(dx.x);dy.x-=round(dy.x);
    color=vec4(textureGrad(panorama,coords,dx,dy).rgb,1.);
}
