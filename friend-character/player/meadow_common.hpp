#pragma once
#include <glad/gl.h>
#include <glm/glm.hpp>
#include <filesystem>
#include <string>

namespace meadow {
// World queries use doubles. Draw calls use a common floating origin on X/Z;
// Y remains elevation above the landscape's fixed datum.
struct AvatarRayBindings {
    GLuint nodes = 0, triangles = 0, positions = 0, uvs = 0, baseMap = 0;
    GLint nodeCount = 0;
    glm::mat4 toLocal{1.f};
    glm::vec4 baseColor{1.f};
    float alphaCutoff = 0;
};
struct Frame {
    glm::mat4 view, projection, vp, lightVP;
    glm::dvec2 origin;
    glm::dvec3 actorWorld, eyeWorld;
    glm::vec3 eye, actor, sun;
    float time, aspect;
    GLuint shadowMap;
    AvatarRayBindings avatarRay;
    bool reflections = true, softShadows = true;
};
void bindAvatarRay(GLuint shader, const Frame &frame);
GLuint program(const std::filesystem::path &root, const std::string &base);
GLuint texture(const std::filesystem::path &file, bool srgb, bool repeat = true);
} // namespace meadow
