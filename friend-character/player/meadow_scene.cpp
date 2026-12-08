#include "meadow_scene.hpp"
#include "meadow_terrain.hpp"
#include "meadow_sculpture.hpp"
#include "meadow_vegetation.hpp"
#include <glm/gtc/matrix_transform.hpp>
#include <cmath>
#include <stdexcept>

namespace meadow {
struct Scene::Contents {
    Terrain land;
    Vegetation plants;
    Sculpture sculpture;
    GLuint fbo{}, depth{};
    static constexpr int shadowSize = 2048;
    explicit Contents(const std::filesystem::path &root) : land(root), plants(root), sculpture(root) {
        glGenTextures(1, &depth);
        glBindTexture(GL_TEXTURE_2D, depth);
        glTexImage2D(GL_TEXTURE_2D, 0, GL_DEPTH_COMPONENT24, shadowSize, shadowSize, 0, GL_DEPTH_COMPONENT,
                     GL_UNSIGNED_INT, nullptr);
        glTexParameteri(GL_TEXTURE_2D, GL_TEXTURE_MIN_FILTER, GL_LINEAR);
        glTexParameteri(GL_TEXTURE_2D, GL_TEXTURE_MAG_FILTER, GL_LINEAR);
        glTexParameteri(GL_TEXTURE_2D, GL_TEXTURE_WRAP_S, GL_CLAMP_TO_EDGE);
        glTexParameteri(GL_TEXTURE_2D, GL_TEXTURE_WRAP_T, GL_CLAMP_TO_EDGE);
        glTexParameteri(GL_TEXTURE_2D, GL_TEXTURE_COMPARE_MODE, GL_COMPARE_REF_TO_TEXTURE);
        glTexParameteri(GL_TEXTURE_2D, GL_TEXTURE_COMPARE_FUNC, GL_LEQUAL);
        glGenFramebuffers(1, &fbo);
        glBindFramebuffer(GL_FRAMEBUFFER, fbo);
        glFramebufferTexture2D(GL_FRAMEBUFFER, GL_DEPTH_ATTACHMENT, GL_TEXTURE_2D, depth, 0);
        glDrawBuffer(GL_NONE);
        glReadBuffer(GL_NONE);
        if (glCheckFramebufferStatus(GL_FRAMEBUFFER) != GL_FRAMEBUFFER_COMPLETE)
            throw std::runtime_error("Meadow shadow framebuffer incomplete");
        glBindFramebuffer(GL_FRAMEBUFFER, 0);
    }
    ~Contents() {
        glDeleteFramebuffers(1, &fbo);
        glDeleteTextures(1, &depth);
    }
};

Scene::Scene(const std::filesystem::path &root) : contents(new Contents(root)) {}
Scene::~Scene() = default;

Frame Scene::frame(const glm::dvec3 &body, const glm::dvec3 &eye, const glm::dvec3 &target, double seconds,
                   float aspect) const {
    Frame f{};
    f.origin = glm::dvec2(std::floor(body.x / 32.) * 32., std::floor(body.z / 32.) * 32.);
    const glm::dvec3 base(f.origin.x, 0, f.origin.y);
    f.actorWorld = body;
    f.eyeWorld = eye;
    f.actor = glm::vec3(body - base);
    f.eye = glm::vec3(eye - base);
    f.aspect = aspect;
    f.time = float(seconds);
    f.view = glm::lookAt(f.eye, glm::vec3(target - base), glm::vec3(0, 1, 0));
    f.projection = glm::perspective(glm::radians(49.f), aspect, .055f, 1100.f);
    f.vp = f.projection * f.view;
    f.sun = glm::normalize(glm::vec3(-.57f, .5079f, -.36f));
    // Keep near-field shadows stable as the camera travels over the texture.
    const float extent = 13.0f;
    glm::vec3 anchor = f.actor + glm::vec3(0, .35f, 0);
    auto lightView = glm::lookAt(anchor + 37.f * f.sun, anchor, glm::vec3(0, 1, 0));
    auto lightProjection = glm::ortho(-extent, extent, -extent, extent, .2f, 82.f);
    glm::vec4 texel =
        lightProjection * lightView *
        glm::vec4(-float(std::fmod(f.origin.x, 1024.)), 0, -float(std::fmod(f.origin.y, 1024.)), 1);
    glm::vec2 pixels = glm::vec2(texel) * float(Contents::shadowSize) * .5f;
    glm::vec2 snap = (glm::floor(pixels + .5f) - pixels) * (2.f / Contents::shadowSize);
    lightProjection[3][0] += snap.x;
    lightProjection[3][1] += snap.y;
    f.lightVP = lightProjection * lightView;
    f.shadowMap = contents->depth;
    return f;
}

void Scene::render(const Frame &f, GLuint target, int width, int height,
                   const std::function<void(bool)> &drawCharacter) {
    auto &c = *contents;
    c.land.update(f);
    c.plants.update(f);
    glBindFramebuffer(GL_FRAMEBUFFER, c.fbo);
    glViewport(0, 0, c.shadowSize, c.shadowSize);
    glDepthMask(GL_TRUE);
    glColorMask(GL_FALSE, GL_FALSE, GL_FALSE, GL_FALSE);
    glEnable(GL_DEPTH_TEST);
    glDepthFunc(GL_LESS);
    glDisable(GL_BLEND);
    glClear(GL_DEPTH_BUFFER_BIT);
    glEnable(GL_POLYGON_OFFSET_FILL);
    glPolygonOffset(1.1f, 1.8f);
    c.land.shadow(f);
    c.plants.shadow(f);
    // The survey stores static geometry only; add the live character to the
    // shadow map after capturing it, so there is no frozen character shadow.
    c.sculpture.capture(f,[&](const Frame &p) {
        glDisable(GL_POLYGON_OFFSET_FILL);
        glColorMask(GL_TRUE,GL_TRUE,GL_TRUE,GL_TRUE);
        c.land.update(p);
        c.plants.update(p);
        glDisable(GL_DEPTH_TEST);
        glDepthMask(GL_FALSE);
        glDisable(GL_CULL_FACE);
        c.land.sky(p);
        glEnable(GL_DEPTH_TEST);
        glDepthMask(GL_TRUE);
        glDepthFunc(GL_LEQUAL);
        c.land.draw(p);
        c.plants.draw(p);
    });
    c.land.update(f);
    c.plants.update(f);
    glBindFramebuffer(GL_FRAMEBUFFER,c.fbo);
    glViewport(0,0,c.shadowSize,c.shadowSize);
    glColorMask(GL_FALSE,GL_FALSE,GL_FALSE,GL_FALSE);
    glDepthMask(GL_TRUE);
    glEnable(GL_DEPTH_TEST);
    glDepthFunc(GL_LESS);
    glEnable(GL_POLYGON_OFFSET_FILL);
    drawCharacter(true);
    glDisable(GL_POLYGON_OFFSET_FILL);
    glColorMask(GL_TRUE, GL_TRUE, GL_TRUE, GL_TRUE);

    glBindFramebuffer(GL_FRAMEBUFFER, target);
    glViewport(0, 0, width, height);
    glDepthMask(GL_TRUE);
    glClearColor(.47f, .70f, .85f, 1.f);
    glClear(GL_COLOR_BUFFER_BIT | GL_DEPTH_BUFFER_BIT);
    glDisable(GL_BLEND);
    glDisable(GL_CULL_FACE);
    glDisable(GL_DEPTH_TEST);
    glDepthMask(GL_FALSE);
    c.land.sky(f);
    glEnable(GL_DEPTH_TEST);
    glDepthMask(GL_TRUE);
    glDepthFunc(GL_LEQUAL);
    c.land.draw(f);
    c.sculpture.draw(f);
    glActiveTexture(GL_TEXTURE2);
    glBindTexture(GL_TEXTURE_2D, c.depth);
    glActiveTexture(GL_TEXTURE0);
    drawCharacter(false);
    c.plants.draw(f);
    glDepthMask(GL_TRUE);
    glDisable(GL_BLEND);
    glDisable(GL_SAMPLE_ALPHA_TO_COVERAGE);
    glFrontFace(GL_CCW);
    glDepthFunc(GL_LESS);
}
} // namespace meadow
