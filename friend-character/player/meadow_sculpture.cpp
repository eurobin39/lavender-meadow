#include "meadow_sculpture.hpp"
#include "meadow_terrain.hpp"
#include <glm/gtc/matrix_transform.hpp>
#include <glm/gtc/type_ptr.hpp>
#include <algorithm>
#include <cmath>
#include <cstddef>
#include <stdexcept>
#include <vector>

namespace meadow {
glm::dvec2 sculptureXZ() {
    static const glm::dvec2 centre(pathX(-76.5)+1.08,-75.05);
    return centre;
}
glm::vec3 sculptureOrigin(const Frame &f) {
    const auto c=sculptureXZ();
    static const double base=height(c.x,c.y);
    return {float(c.x-f.origin.x),float(base),float(c.y-f.origin.y)};
}
void bindSculptureLight(GLuint shader,const Frame &f) {
    const glm::vec3 centre=sculptureOrigin(f);
    glUniform3fv(glGetUniformLocation(shader,"sculptureOrigin"),1,glm::value_ptr(centre));
    glUniform1i(glGetUniformLocation(shader,"softSun"),f.softShadows);
}
namespace {
struct Vertex {glm::vec3 p,n;float part;};
constexpr double tau=6.283185307179586;
constexpr int sides=96,probeSize=512;
void bindTexture(GLuint shader,const char *name,int unit,GLenum kind,GLuint tex) {
    glActiveTexture(GL_TEXTURE0+unit);glBindTexture(kind,tex);
    glUniform1i(glGetUniformLocation(shader,name),unit);
}
void setMat(GLuint shader,const char *name,const glm::mat4 &m) {
    glUniformMatrix4fv(glGetUniformLocation(shader,name),1,GL_FALSE,glm::value_ptr(m));
}
}
struct Sculpture::Impl {
    GLuint shader{},mesh{},vertices{},elements{},stone{},probe{},colour{},depth{};
    bool captured=false, capturedSoft=false;
    GLsizei count{};
    explicit Impl(const std::filesystem::path &root) {
        shader=program(root,"meadow_mirror");
        stone=texture(root/"assets"/"terrain"/"limestone.jpg",true);
        std::vector<Vertex> vs;std::vector<unsigned> indices;
        auto ring=[&](float radius,float y,float nxz,float ny,int part) {
            unsigned first=unsigned(vs.size());
            for(int j=0;j<=sides;++j){
                float ca=float(std::cos(tau*j/sides)),sa=float(std::sin(tau*j/sides));
                vs.push_back({{radius*ca,y,radius*sa},{nxz*ca,ny,nxz*sa},float(part)});
            }
            return first;
        };
        auto connect=[&](unsigned a,unsigned b) {
            for(int j=0;j<sides;++j){
                unsigned i=unsigned(j);
                indices.insert(indices.end(),{a+i,b+i,b+i+1,a+i,b+i+1,a+i+1});
            }
        };
        unsigned last=0;
        for(int i=0;i<=56;++i) {
            float angle=float((i/56.-.5)*tau*.5);
            float ca=std::cos(angle),sa=std::sin(angle);
            unsigned row=ring(.555f*ca,1.01f+.555f*sa,ca,sa,0);
            if(i)connect(last,row);
            last=row;
        }
        // Revolved stonework with a small bevel catches the afternoon light.
        auto drum=[&](float r,float bottom,float top,float bevel,int part) {
            unsigned a=ring(r-bevel,bottom,0,-1,part),b=ring(r,bottom+bevel,.7071f,-.7071f,part);
            connect(a,b);
            a=ring(r,bottom+bevel,1,0,part);b=ring(r,top-bevel,1,0,part);connect(a,b);
            a=ring(r,top-bevel,.7071f,.7071f,part);b=ring(r-bevel,top,.7071f,.7071f,part);connect(a,b);
            a=ring(r-bevel,top,0,1,part);b=ring(0,top,0,1,part);connect(a,b);
        };
        drum(.87f,-.33f,.115f,.018f,1);
        drum(.66f,.112f,.187f,.014f,2);
        drum(.255f,.185f,.409f,.014f,3);
        drum(.265f,.406f,.473f,.009f,4);
        count=GLsizei(indices.size());
        glGenVertexArrays(1,&mesh);glBindVertexArray(mesh);
        glGenBuffers(1,&vertices);glBindBuffer(GL_ARRAY_BUFFER,vertices);
        glBufferData(GL_ARRAY_BUFFER,GLsizeiptr(vs.size()*sizeof(Vertex)),vs.data(),GL_STATIC_DRAW);
        for(unsigned k=0;k<3;++k) {
            size_t offset=k==0?offsetof(Vertex,p):k==1?offsetof(Vertex,n):offsetof(Vertex,part);
            glEnableVertexAttribArray(k);
            glVertexAttribPointer(k,k==2?1:3,GL_FLOAT,GL_FALSE,sizeof(Vertex),reinterpret_cast<void*>(offset));
        }
        glGenBuffers(1,&elements);glBindBuffer(GL_ELEMENT_ARRAY_BUFFER,elements);
        glBufferData(GL_ELEMENT_ARRAY_BUFFER,GLsizeiptr(indices.size()*sizeof(unsigned)),indices.data(),GL_STATIC_DRAW);
        glBindVertexArray(0);
        auto cube=[&](GLuint &tex,bool distance) {
            glGenTextures(1,&tex);glBindTexture(GL_TEXTURE_CUBE_MAP,tex);
            for(GLuint i=0;i<6;++i)
                glTexImage2D(GL_TEXTURE_CUBE_MAP_POSITIVE_X+i,0,distance?GL_DEPTH_COMPONENT24:GL_RGBA8,
                              probeSize,probeSize,0,distance?GL_DEPTH_COMPONENT:GL_RGBA,
                              distance?GL_UNSIGNED_INT:GL_UNSIGNED_BYTE,nullptr);
            glTexParameteri(GL_TEXTURE_CUBE_MAP,GL_TEXTURE_MAG_FILTER,distance?GL_NEAREST:GL_LINEAR);
            glTexParameteri(GL_TEXTURE_CUBE_MAP,GL_TEXTURE_MIN_FILTER,distance?GL_NEAREST:GL_LINEAR);
            for(GLenum coord:{GL_TEXTURE_WRAP_S,GL_TEXTURE_WRAP_T,GL_TEXTURE_WRAP_R})
                glTexParameteri(GL_TEXTURE_CUBE_MAP,coord,GL_CLAMP_TO_EDGE);
        };
        cube(colour,false);cube(depth,true);glGenFramebuffers(1,&probe);
        glBindTexture(GL_TEXTURE_CUBE_MAP,0);
    }
    ~Impl() {
        glDeleteTextures(1,&colour);glDeleteTextures(1,&depth);glDeleteTextures(1,&stone);
        glDeleteFramebuffers(1,&probe);glDeleteBuffers(1,&vertices);glDeleteBuffers(1,&elements);
        glDeleteVertexArrays(1,&mesh);glDeleteProgram(shader);
    }
};
Sculpture::Sculpture(const std::filesystem::path &p):impl(std::make_unique<Impl>(p)) {}
Sculpture::~Sculpture()=default;
void Sculpture::capture(const Frame &f,const std::function<void(const Frame &)> &landscape) {
    auto &s=*impl;
    const auto site=sculptureXZ();
    if((s.captured && s.capturedSoft == f.softShadows) || std::hypot(f.actorWorld.x-site.x,f.actorWorld.z-site.y)>84.)return;
    static const glm::vec3 faces[]={{1,0,0},{-1,0,0},{0,1,0},{0,-1,0},{0,0,1},{0,0,-1}};
    static const glm::vec3 up[]={{0,-1,0},{0,-1,0},{0,0,1},{0,0,-1},{0,-1,0},{0,-1,0}};
    Frame view=f;
    view.eye=sculptureOrigin(f)+glm::vec3(0,1.01f,0);
    view.eyeWorld={site.x,view.eye.y,site.y};
    view.actorWorld=glm::dvec3(site.x,height(site.x,site.y),site.y);
    view.actor=sculptureOrigin(f);
    view.aspect=1;
    view.projection=glm::perspective(glm::radians(90.f),1.f,.045f,1100.f);
    glBindFramebuffer(GL_FRAMEBUFFER,s.probe);glDrawBuffer(GL_COLOR_ATTACHMENT0);glReadBuffer(GL_COLOR_ATTACHMENT0);
    glViewport(0,0,probeSize,probeSize);glEnable(GL_TEXTURE_CUBE_MAP_SEAMLESS);
    for(GLuint i=0;i<6;++i) {
        glFramebufferTexture2D(GL_FRAMEBUFFER,GL_COLOR_ATTACHMENT0,GL_TEXTURE_CUBE_MAP_POSITIVE_X+i,s.colour,0);
        glFramebufferTexture2D(GL_FRAMEBUFFER,GL_DEPTH_ATTACHMENT,GL_TEXTURE_CUBE_MAP_POSITIVE_X+i,s.depth,0);
        if(glCheckFramebufferStatus(GL_FRAMEBUFFER)!=GL_FRAMEBUFFER_COMPLETE)
            throw std::runtime_error("Incomplete meadow ray field framebuffer");
        glDepthMask(GL_TRUE);glColorMask(GL_TRUE,GL_TRUE,GL_TRUE,GL_TRUE);
        glClearColor(.47f,.70f,.85f,1);
        glClear(GL_COLOR_BUFFER_BIT|GL_DEPTH_BUFFER_BIT);
        view.view=glm::lookAt(view.eye,view.eye+faces[i],up[i]);view.vp=view.projection*view.view;
        landscape(view);
    }
    s.captured=true;
    s.capturedSoft=f.softShadows;
}
void Sculpture::draw(const Frame &f) {
    auto &s=*impl;
    const glm::vec3 centre=sculptureOrigin(f);
    if(glm::length(centre-f.eye)>85.f)return;
    const GLuint p=s.shader;
    glUseProgram(p);bindSculptureLight(p,f);
    setMat(p,"vp",f.vp);setMat(p,"lightVP",f.lightVP);
    glUniform3fv(glGetUniformLocation(p,"eye"),1,glm::value_ptr(f.eye));
    glUniform3fv(glGetUniformLocation(p,"sun"),1,glm::value_ptr(f.sun));
    glUniform1i(glGetUniformLocation(p,"mirrorOn"),s.captured && f.reflections);
    bindTexture(p,"fieldColor",0,GL_TEXTURE_CUBE_MAP,s.colour);
    bindTexture(p,"fieldDepth",1,GL_TEXTURE_CUBE_MAP,s.depth);
    bindTexture(p,"shadowMap",2,GL_TEXTURE_2D,f.shadowMap);
    bindTexture(p,"stone",3,GL_TEXTURE_2D,s.stone);
    bindAvatarRay(p,f);
    glActiveTexture(GL_TEXTURE0);glDisable(GL_BLEND);glDisable(GL_CULL_FACE);glDepthMask(GL_TRUE);
    glBindVertexArray(s.mesh);glDrawElements(GL_TRIANGLES,s.count,GL_UNSIGNED_INT,nullptr);glBindVertexArray(0);
}
}
