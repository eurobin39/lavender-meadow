#include "meadow_common.hpp"
#define GLFW_INCLUDE_NONE
#include <GLFW/glfw3.h>
#include <glm/gtc/type_ptr.hpp>
#include <render/shader.h>
#include <algorithm>
#include <stb_image.h>
#include <fstream>
#include <sstream>
#include <stdexcept>
#include <vector>

namespace meadow {
namespace fs = std::filesystem;
static std::string source(const fs::path &file, std::vector<fs::path> &parents) {
    for (const auto &parent : parents)
        if (parent == file)
            throw std::runtime_error("Shader include cycle at " + file.string());
    std::ifstream input(file);
    if (!input)
        throw std::runtime_error("Missing shader " + file.string());
    parents.push_back(file);
    std::ostringstream result;
    std::string line;
    while (std::getline(input, line)) {
        auto begin = line.find_first_not_of(" \t");
        if (begin != std::string::npos && line.compare(begin, 8, "#include") == 0) {
            auto a = line.find('"', begin + 8), b = a == std::string::npos ? a : line.find('"', a + 1);
            if (b == std::string::npos)
                throw std::runtime_error("Malformed include in " + file.string());
            result << source(file.parent_path() / line.substr(a + 1, b - a - 1), parents);
        } else
            result << line << '\n';
    }
    parents.pop_back();
    return result.str();
}
void bindAvatarRay(GLuint shader, const Frame &frame) {
    const auto &a = frame.avatarRay;
    const auto uniform = [&](const char *name) { return glGetUniformLocation(shader, name); };
    const char *names[] = {"avatarNodes", "avatarTriangles", "avatarPositions", "avatarUVs", "avatarBaseMap"};
    const GLuint textures[] = {a.nodes, a.triangles, a.positions, a.uvs, a.baseMap};
    for (int i = 0; i < 5; ++i) {
        glActiveTexture(GL_TEXTURE8 + i);
        glBindTexture(i < 4 ? GL_TEXTURE_BUFFER : GL_TEXTURE_2D, textures[i]);
        glUniform1i(uniform(names[i]), 8 + i);
    }
    glUniform1i(uniform("avatarNodeCount"), a.nodeCount);
    glUniformMatrix4fv(uniform("avatarToLocal"), 1, GL_FALSE, glm::value_ptr(a.toLocal));
    glUniform4fv(uniform("avatarBaseColor"), 1, glm::value_ptr(a.baseColor));
    glUniform1f(uniform("avatarAlphaCutoff"), a.alphaCutoff);
    glActiveTexture(GL_TEXTURE0);
}
GLuint program(const fs::path &root, const std::string &base) {
    std::vector<fs::path> parents;
    auto vert = source(root / "shaders" / (base + ".vert"), parents);
    auto frag = source(root / "shaders" / (base + ".frag"), parents);
    GLuint id = LoadShadersFromString(vert, frag);
    if (!id)
        throw std::runtime_error("Meadow shader failed: " + base);
    return id;
}
GLuint texture(const fs::path &file, bool srgb, bool repeat) {
    int width = 0, height = 0, channels = 0;
    auto *data = stbi_load(file.string().c_str(), &width, &height, &channels, 4);
    if (!data)
        throw std::runtime_error("Could not load " + file.string());
    GLuint image;
    glGenTextures(1, &image);
    glBindTexture(GL_TEXTURE_2D, image);
    glTexImage2D(GL_TEXTURE_2D, 0, srgb ? GL_SRGB8_ALPHA8 : GL_RGBA8, width, height, 0, GL_RGBA,
                 GL_UNSIGNED_BYTE, data);
    stbi_image_free(data);
    glGenerateMipmap(GL_TEXTURE_2D);
    glTexParameteri(GL_TEXTURE_2D, GL_TEXTURE_MIN_FILTER, GL_LINEAR_MIPMAP_LINEAR);
    glTexParameteri(GL_TEXTURE_2D, GL_TEXTURE_MAG_FILTER, GL_LINEAR);
    glTexParameteri(GL_TEXTURE_2D, GL_TEXTURE_WRAP_S, repeat ? GL_REPEAT : GL_CLAMP_TO_EDGE);
    glTexParameteri(GL_TEXTURE_2D, GL_TEXTURE_WRAP_T, repeat ? GL_REPEAT : GL_CLAMP_TO_EDGE);
    const char *renderer = reinterpret_cast<const char *>(glGetString(GL_RENDERER));
    const std::string rendererName = renderer ? renderer : "";
    const bool softwareMesa = rendererName.find("llvmpipe") != std::string::npos ||
                              rendererName.find("softpipe") != std::string::npos;
    // Keep trilinear mipmapping on CPU Mesa, where extra anisotropic taps are CPU work.
    if (!softwareMesa && glfwExtensionSupported("GL_EXT_texture_filter_anisotropic")) {
        constexpr GLenum maxAnisotropy = 0x84FF, anisotropy = 0x84FE;
        GLfloat maxLevel = 1;
        glGetFloatv(maxAnisotropy, &maxLevel);
        glTexParameterf(GL_TEXTURE_2D, anisotropy, std::min(8.f, maxLevel));
    }
    return image;
}
} // namespace meadow
