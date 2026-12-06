#pragma once
#include <glad/gl.h>
#include <glm/glm.hpp>
#include <filesystem>
#include <string>

namespace meadow {
// World queries use doubles. Draw calls use a common floating origin on X/Z;
// Y remains elevation above the landscape's fixed datum.
struct Frame {
    glm::mat4 view, projection, vp, lightVP;
    glm::dvec2 origin;
    glm::dvec3 actorWorld, eyeWorld;
    glm::vec3 eye, actor, sun;
    float time, aspect;
    GLuint shadowMap;
};
GLuint program(const std::filesystem::path &root, const std::string &base);
GLuint texture(const std::filesystem::path &file, bool srgb, bool repeat = true);
} // namespace meadow
