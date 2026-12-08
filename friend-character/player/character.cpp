/* Character player, based on the course Lab 4 GLTF keyframe and linear blend
 * skinning implementation (lab4_character.cpp). The skin palette is streamed
 * as a GL 3.3 texture buffer to support the complete imported skeleton.
 */
#define GLFW_INCLUDE_NONE
#include <glad/gl.h>
#include <GLFW/glfw3.h>
#include <glm/glm.hpp>
#include <glm/gtc/matrix_transform.hpp>
#include <glm/gtc/type_ptr.hpp>
#include <glm/gtc/quaternion.hpp>
#define TINYGLTF_IMPLEMENTATION
#define STB_IMAGE_IMPLEMENTATION
#define STB_IMAGE_WRITE_IMPLEMENTATION
#include <tiny_gltf.h>
#include <render/shader.h>
#include <algorithm>
#include <array>
#include <cmath>
#include <cctype>
#include <cstdint>
#include <cstdio>
#include <cstring>
#include <fstream>
#include <functional>
#include <iomanip>
#include <iostream>
#include <limits>
#include <numeric>
#include <sstream>
#include <stdexcept>
#include <string>
#include <vector>
#include <filesystem>
#include <memory>
#include <utility>
#include "meadow_scene.hpp"
#include "meadow_bloom.hpp"
#include "meadow_replay.hpp"
#include "meadow_controller.hpp"
namespace fs = std::filesystem;
using glm::mat4;
using glm::quat;
using glm::vec3;
using glm::vec4;
static void require(bool condition, const std::string &message) {
    if (!condition)
        throw std::runtime_error(message);
}
static fs::path resourceRoot;
static std::string readText(const fs::path &path) {
    std::ifstream in(path);
    require(bool(in), "Missing resource: " + path.string());
    std::ostringstream result;
    result << in.rdbuf();
    return result.str();
}
static GLuint shaderProgram(const std::string &name, const std::string &vertexName = "") {
    auto shader = resourceRoot / "shaders";
    std::string fragment = readText(shader / (name + ".frag"));
    std::string token = "#include \"lighting.glsl\"";
    size_t index = fragment.find(token);
    if (index != std::string::npos)
        fragment.replace(index, token.size(), readText(shader / "lighting.glsl"));
    GLuint result = LoadShadersFromString(
        readText(shader / ((vertexName.empty() ? name : vertexName) + ".vert")), fragment);
    require(result != 0, "Shader compilation failed for " + name);
    return result;
}
static quat quaternion(vec4 xyzw) {
    quat q(xyzw.w, xyzw.x, xyzw.y, xyzw.z);
    require(glm::length(q) > 1e-8f, "Zero quaternion");
    return glm::normalize(q);
}
static vec4 xyzw(quat q) { return vec4(q.x, q.y, q.z, q.w); }
static quat shortestSlerp(quat a, quat b, float t) {
    if (glm::dot(a, b) < 0)
        b = -b;
    return glm::normalize(glm::slerp(a, b, t));
}

// Read strided base data and optionally overlay glTF sparse replacements.
// Blender commonly exports eyelid deltas as sparse VEC3 accessors.
static const unsigned char *span(const tinygltf::Model &model, int index, size_t offset, size_t count,
                                 size_t stride, size_t element) {
    const auto &view = model.bufferViews.at(index);
    const auto &bytes = model.buffers.at(view.buffer).data;
    require(view.byteOffset <= bytes.size() && view.byteLength <= bytes.size() - view.byteOffset,
            "Invalid buffer view");
    require(offset <= view.byteLength && stride >= element && stride > 0,
            "Invalid accessor stride or offset");
    size_t available = view.byteLength - offset;
    require(!count || (available >= element && count - 1 <= (available - element) / stride),
            "Accessor exceeds buffer view");
    return bytes.data() + view.byteOffset + offset;
}
struct Access {
    const tinygltf::Accessor &a;
    int components, componentSize;
    size_t stride, element;
    const unsigned char *data = nullptr;
    std::vector<unsigned char> expanded;
    Access(const Access &) = delete;
    Access(const tinygltf::Model &model, int index) : a(model.accessors.at(index)) {
        components = tinygltf::GetNumComponentsInType(a.type);
        componentSize = tinygltf::GetComponentSizeInBytes(a.componentType);
        require(components > 0 && componentSize > 0, "Invalid accessor type");
        element = size_t(components) * componentSize;
        stride = element;
        if (a.bufferView >= 0) {
            int n = a.ByteStride(model.bufferViews.at(a.bufferView));
            require(n > 0, "Invalid buffer stride");
            stride = n;
            data = span(model, a.bufferView, a.byteOffset, a.count, stride, element);
        }
        if (a.bufferView >= 0 && !a.sparse.isSparse)
            return;
        require(a.count <= std::numeric_limits<size_t>::max() / element, "Invalid accessor size");
        expanded.assign(a.count * element, 0);
        if (data)
            for (size_t i = 0; i < a.count; ++i)
                std::memcpy(expanded.data() + i * element, data + i * stride, element);
        if (a.sparse.isSparse) {
            const auto &sparse = a.sparse;
            require(sparse.count >= 0 && size_t(sparse.count) <= a.count, "Invalid sparse size");
            int type = sparse.indices.componentType;
            require(type == GL_UNSIGNED_BYTE || type == GL_UNSIGNED_SHORT || type == GL_UNSIGNED_INT,
                    "Invalid sparse index type");
            size_t width = tinygltf::GetComponentSizeInBytes(type);
            const auto *indices =
                span(model, sparse.indices.bufferView, sparse.indices.byteOffset, sparse.count, width, width);
            const auto *values = span(model, sparse.values.bufferView, sparse.values.byteOffset, sparse.count,
                                      element, element);
            for (int i = 0; i < sparse.count; ++i) {
                uint32_t item = 0;
                std::memcpy(&item, indices + i * width, width);
                require(item < a.count, "Invalid sparse index");
                std::memcpy(expanded.data() + item * element, values + i * element, element);
            }
        }
        data = expanded.data();
        stride = element;
    }
    double number(size_t i, int c = 0) const {
        require(i < a.count && c >= 0 && c < components, "Accessor element out of range");
        const unsigned char *p = data + i * stride + c * componentSize;
        switch (a.componentType) {
        case TINYGLTF_COMPONENT_TYPE_FLOAT: {
            float v;
            std::memcpy(&v, p, 4);
            require(std::isfinite(v), "Non-finite accessor value");
            return v;
        }
        case TINYGLTF_COMPONENT_TYPE_UNSIGNED_BYTE: {
            uint8_t v;
            std::memcpy(&v, p, 1);
            return a.normalized ? double(v) / 255 : v;
        }
        case TINYGLTF_COMPONENT_TYPE_BYTE: {
            int8_t v;
            std::memcpy(&v, p, 1);
            return a.normalized ? std::max(-1.0, double(v) / 127) : v;
        }
        case TINYGLTF_COMPONENT_TYPE_UNSIGNED_SHORT: {
            uint16_t v;
            std::memcpy(&v, p, 2);
            return a.normalized ? double(v) / 65535 : v;
        }
        case TINYGLTF_COMPONENT_TYPE_SHORT: {
            int16_t v;
            std::memcpy(&v, p, 2);
            return a.normalized ? std::max(-1.0, double(v) / 32767) : v;
        }
        case TINYGLTF_COMPONENT_TYPE_UNSIGNED_INT: {
            uint32_t v;
            std::memcpy(&v, p, 4);
            return v;
        }
        default:
            throw std::runtime_error("Unsupported accessor component type");
        }
    }
    vec4 vector(size_t i) const {
        vec4 v(0);
        require(components <= 4, "Vector accessor has more than four components");
        for (int c = 0; c < components; c++)
            v[c] = float(number(i, c));
        return v;
    }
    mat4 matrix(size_t i) const {
        require(a.type == TINYGLTF_TYPE_MAT4 && a.componentType == TINYGLTF_COMPONENT_TYPE_FLOAT,
                "Inverse bind accessor must contain float MAT4");
        mat4 m(1);
        for (int c = 0; c < 4; c++)
            for (int r = 0; r < 4; r++)
                m[c][r] = float(number(i, c * 4 + r));
        return m;
    }
};
struct Bounds {
    vec3 low = vec3(std::numeric_limits<float>::max()), high = vec3(-std::numeric_limits<float>::max());
    void add(vec3 p) {
        require(std::isfinite(p.x) && std::isfinite(p.y) && std::isfinite(p.z),
                "Non-finite rendered position");
        low = glm::min(low, p);
        high = glm::max(high, p);
    }
    vec3 center() const { return (low + high) * .5f; }
    float height() const { return std::max(.001f, high.y - low.y); }
};
struct LocalState {
    vec3 translation = vec3(0), scale = vec3(1);
    quat rotation = quat(1, 0, 0, 0);
    mat4 matrix = mat4(1);
    bool matrixNode = false;
    std::vector<float> morphWeights;
};
struct Sampler {
    std::vector<float> times;
    std::vector<vec4> values;
    std::string interpolation;
    size_t lanes = 1;
};
struct Clip {
    std::vector<Sampler> samplers;
    float start = std::numeric_limits<float>::max(), end = -std::numeric_limits<float>::max();
    double speedMps = 0, rightStrike = .5, stance = 0;
    double duration() const { return double(end) - start; }
};
struct Skin {
    std::vector<mat4> inverseBind;
};
struct MorphDelta {
    std::vector<vec3> position, normal;
};
struct MorphVertex {
    vec3 position, normal;
};
struct Primitive {
    GLuint vao = 0;
    int node = -1, material = -1, mode = GL_TRIANGLES, indexType = 0;
    GLsizei count = 0;
    size_t offset = 0;
    bool indexed = false, hasColor = false;
    vec3 center = vec3(0);
    GLuint morphBuffer = 0;
    std::vector<uint32_t> rayIndices;
    std::vector<glm::vec2> rayUV;
    std::vector<vec3> restNormals;
    std::vector<MorphDelta> targets;
    std::vector<float> lastWeights;
    std::vector<MorphVertex> morphed;
    std::vector<vec3> positions;
    std::vector<vec4> weights;
    std::vector<std::array<unsigned, 4>> joints;
};

struct Character {
    tinygltf::Model model;
    std::vector<LocalState> rest;
    std::vector<mat4> local, global;
    std::vector<int> parents, roots;
    std::vector<Skin> skins;
    std::vector<Clip> clips;
    std::vector<GLuint> buffers, textures;
    std::vector<Primitive> primitives;
    GLuint program = 0, depthProgram = 0, whiteTexture = 0, paletteTexture = 0, paletteBuffer = 0;
    int activeClip = 0, paletteCapacity = 0;
    mat4 compose(const LocalState &s) const {
        return s.matrixNode ? s.matrix
                            : glm::translate(mat4(1), s.translation) * glm::mat4_cast(s.rotation) *
                                  glm::scale(mat4(1), s.scale);
    }
    void computeLocalNodeTransform() {
        local.resize(rest.size());
        for (size_t i = 0; i < rest.size(); i++)
            local[i] = compose(rest[i]);
    }
    void computeGlobalNodeTransform() {
        global.assign(model.nodes.size(), mat4(1));
        std::vector<unsigned char> visited(model.nodes.size(), 0);
        std::function<void(int, const mat4 &)> walk = [&](int n, const mat4 &parent) {
            require(visited.at(n) == 0, "Cycle or repeated parent in node hierarchy");
            visited[n] = 1;
            global[n] = parent * local[n];
            for (int child : model.nodes[n].children)
                walk(child, global[n]);
            visited[n] = 2;
        };
        for (int root : roots)
            walk(root, mat4(1));
        for (unsigned char v : visited)
            require(v == 2, "Node hierarchy contains a cycle");
    }
    void prepareNodes() {
        rest.resize(model.nodes.size());
        parents.assign(model.nodes.size(), -1);
        for (size_t i = 0; i < model.nodes.size(); i++) {
            const auto &n = model.nodes[i];
            auto &s = rest[i];
            if (n.mesh >= 0) {
                const auto &mesh = model.meshes.at(n.mesh);
                const auto &defaults = n.weights.empty() ? mesh.weights : n.weights;
                size_t count = mesh.primitives.empty() ? 0 : mesh.primitives.front().targets.size();
                if (defaults.empty())
                    s.morphWeights.assign(count, 0);
                else {
                    require(defaults.size() == count, "Wrong number of default morph weights");
                    s.morphWeights.assign(defaults.begin(), defaults.end());
                }
            }
            if (n.matrix.size() == 16) {
                s.matrixNode = true;
                for (int c = 0; c < 4; c++)
                    for (int r = 0; r < 4; r++)
                        s.matrix[c][r] = float(n.matrix[c * 4 + r]);
            } else {
                if (n.translation.size() == 3)
                    s.translation = vec3(n.translation[0], n.translation[1], n.translation[2]);
                if (n.scale.size() == 3)
                    s.scale = vec3(n.scale[0], n.scale[1], n.scale[2]);
                if (n.rotation.size() == 4)
                    s.rotation = quaternion(vec4(n.rotation[0], n.rotation[1], n.rotation[2], n.rotation[3]));
            }
            for (int child : n.children) {
                require(child >= 0 && child < int(model.nodes.size()) && parents[child] < 0,
                        "Invalid node parent");
                parents[child] = int(i);
            }
        }
        for (size_t i = 0; i < parents.size(); i++)
            if (parents[i] < 0)
                roots.push_back(int(i));
        computeLocalNodeTransform();
        computeGlobalNodeTransform();
    }
    void prepareSkinning() {
        for (const auto &skin : model.skins) {
            require(!skin.joints.empty() && skin.joints.size() <= size_t(paletteCapacity),
                    "Skin has " + std::to_string(skin.joints.size()) + " joints; this driver supports " +
                        std::to_string(paletteCapacity) + " palette matrices");
            Skin s;
            s.inverseBind.assign(skin.joints.size(), mat4(1));
            for (int node : skin.joints)
                require(node >= 0 && node < int(model.nodes.size()), "Invalid joint node");
            if (skin.inverseBindMatrices >= 0) {
                Access a(model, skin.inverseBindMatrices);
                require(a.a.count == skin.joints.size(), "Inverse bind count mismatch");
                for (size_t j = 0; j < skin.joints.size(); j++)
                    s.inverseBind[j] = a.matrix(j);
            }
            skins.push_back(s);
        }
    }
    void prepareAnimation() {
        for (const auto &animation : model.animations) {
            Clip clip;
            if (animation.extras.Has("speedMps")) {
                const auto &speed = animation.extras.Get("speedMps");
                require(speed.IsNumber(), "Expected numeric locomotion speed");
                clip.speedMps = speed.GetNumberAsDouble();
                require(std::isfinite(clip.speedMps) && clip.speedMps >= 0, "Invalid locomotion speed");
            }
            if (animation.extras.Has("rightStrike") && animation.extras.Has("stance")) {
                const auto &strike = animation.extras.Get("rightStrike");
                const auto &stance = animation.extras.Get("stance");
                require(strike.IsNumber() && stance.IsNumber(), "Expected numeric foot contact times");
                clip.rightStrike = strike.GetNumberAsDouble();
                clip.stance = stance.GetNumberAsDouble();
                require(clip.rightStrike > 0 && clip.rightStrike < 1 && clip.stance > 0 && clip.stance < 1,
                        "Foot contacts must lie inside a stride");
            }
            for (const auto &source : animation.samplers) {
                Sampler s;
                s.interpolation = source.interpolation.empty() ? "LINEAR" : source.interpolation;
                require(s.interpolation == "LINEAR" || s.interpolation == "STEP" ||
                            s.interpolation == "CUBICSPLINE",
                        "Unsupported interpolation");
                Access input(model, source.input), output(model, source.output);
                require(input.a.type == TINYGLTF_TYPE_SCALAR &&
                            input.a.componentType == TINYGLTF_COMPONENT_TYPE_FLOAT && input.a.count > 0,
                        "Invalid keyframe times");
                require(output.a.componentType == TINYGLTF_COMPONENT_TYPE_FLOAT &&
                            (output.components == 1 || output.components == 3 || output.components == 4),
                        "Unsupported animation output type");
                for (size_t i = 0; i < input.a.count; i++) {
                    float t = float(input.number(i));
                    require(i == 0 || t > s.times.back(), "Animation key times must increase");
                    s.times.push_back(t);
                }
                const size_t multiplier = s.interpolation == "CUBICSPLINE" ? 3 : 1;
                const size_t groups = input.a.count * multiplier;
                if (output.components == 1)
                    s.lanes = output.a.count / groups;
                require(s.lanes > 0 && output.a.count == groups * s.lanes, "Animation sample count mismatch");
                for (size_t i = 0; i < output.a.count; i++)
                    s.values.push_back(output.vector(i));
                clip.start = std::min(clip.start, s.times.front());
                clip.end = std::max(clip.end, s.times.back());
                clip.samplers.push_back(s);
            }
            for (const auto &channel : animation.channels) {
                require(channel.target_node >= 0 && channel.target_node < int(rest.size()) &&
                            channel.sampler >= 0 && channel.sampler < int(clip.samplers.size()),
                        "Invalid animation channel");
                if (channel.target_path == "weights") {
                    const auto &weights = rest[channel.target_node].morphWeights;
                    require(!weights.empty() && weights.size() == clip.samplers[channel.sampler].lanes &&
                                model.accessors.at(animation.samplers[channel.sampler].output).type ==
                                    TINYGLTF_TYPE_SCALAR,
                            "Morph animation has incorrect number of weights");
                    continue;
                }
                require(!rest[channel.target_node].matrixNode,
                        "glTF prohibits TRS animation of a matrix node");
                require(channel.target_path == "translation" || channel.target_path == "rotation" ||
                            channel.target_path == "scale",
                        "Unknown animation target");
                Access output(model, animation.samplers[channel.sampler].output);
                require(output.components == (channel.target_path == "rotation" ? 4 : 3),
                        "Channel output shape mismatch");
            }
            require(!clip.samplers.empty(), "Empty animation");
            clips.push_back(clip);
        }
        // Static meshes and a rig without animation are valid inspection inputs.
    }
    int findKeyframeIndex(const std::vector<float> &times, float t) const {
        if (t <= times.front())
            return 0;
        if (t >= times.back())
            return int(times.size()) - 1;
        return int(std::upper_bound(times.begin(), times.end(), t) - times.begin()) - 1;
    }
    vec4 sample(const Sampler &s, float t, bool rotation, size_t lane = 0) const {
        int first = findKeyframeIndex(s.times, t);
        int last = std::min(first + 1, int(s.times.size()) - 1);
        int mult = s.interpolation == "CUBICSPLINE" ? 3 : 1;
        int valueOffset = mult == 3 ? 1 : 0;
        vec4 a = s.values[(first * mult + valueOffset) * s.lanes + lane],
             b = s.values[(last * mult + valueOffset) * s.lanes + lane];
        if (first == last || t <= s.times.front() || s.interpolation == "STEP")
            return rotation ? xyzw(quaternion(a)) : a;
        float duration = s.times[last] - s.times[first],
              u = std::max(0.0f, std::min(1.0f, (t - s.times[first]) / duration));
        if (s.interpolation == "CUBICSPLINE") {
            float u2 = u * u, u3 = u2 * u;
            vec4 out = s.values[(first * 3 + 2) * s.lanes + lane] * duration,
                 in = s.values[(last * 3) * s.lanes + lane] * duration;
            vec4 v =
                (2 * u3 - 3 * u2 + 1) * a + (u3 - 2 * u2 + u) * out + (-2 * u3 + 3 * u2) * b + (u3 - u2) * in;
            return rotation ? xyzw(quaternion(v))
                            : v; // glTF cubic quaternion interpolation is component-wise.
        }
        return rotation ? xyzw(shortestSlerp(quaternion(a), quaternion(b), u)) : glm::mix(a, b, u);
    }
    float clipTime(double elapsed, int clip) const {
        const auto &c = clips.at(clip);
        double length = double(c.end) - c.start;
        if (length <= 0)
            return c.start;
        double phase = std::fmod(elapsed, length);
        if (phase < 0)
            phase += length;
        return c.start + float(phase);
    }
    int namedClip(const std::string &name) const {
        for (size_t i = 0; i < model.animations.size(); ++i)
            if (model.animations[i].name == name)
                return int(i);
        return -1;
    }
    std::vector<LocalState> samplePose(int index, float t) const {
        std::vector<LocalState> state = rest;
        const auto &clip = clips.at(index);
        for (const auto &channel : model.animations.at(index).channels) {
            auto &target = state[channel.target_node];
            const auto &keys = clip.samplers[channel.sampler];
            if (channel.target_path == "weights") {
                for (size_t lane = 0; lane < target.morphWeights.size(); ++lane)
                    target.morphWeights[lane] = sample(keys, t, false, lane).x;
            } else {
                vec4 value = sample(keys, t, channel.target_path == "rotation");
                if (channel.target_path == "translation")
                    target.translation = vec3(value);
                else if (channel.target_path == "scale")
                    target.scale = vec3(value);
                else
                    target.rotation = quaternion(value);
            }
        }
        return state;
    }
    void applyPose(const std::vector<LocalState> &state) {
        local.resize(state.size());
        for (size_t i = 0; i < state.size(); i++)
            local[i] = compose(state[i]);
        for (auto &primitive : primitives)
            updateMorphs(primitive, state[primitive.node].morphWeights);
        computeGlobalNodeTransform();
    }
    void updateAnimation(double elapsed, bool bindPose = false, bool atEndKey = false) {
        if (bindPose || clips.empty())
            return applyPose(rest);
        applyPose(samplePose(activeClip, atEndKey ? clips[activeClip].end : clipTime(elapsed, activeClip)));
    }
    static void mixPose(std::vector<LocalState> &target, const std::vector<LocalState> &source, float weight) {
        for (size_t i = 0; i < target.size(); ++i) {
            target[i].translation = glm::mix(source[i].translation, target[i].translation, weight);
            target[i].scale = glm::mix(source[i].scale, target[i].scale, weight);
            target[i].rotation = shortestSlerp(source[i].rotation, target[i].rotation, weight);
            for (size_t k = 0; k < target[i].morphWeights.size(); ++k)
                target[i].morphWeights[k] = glm::mix(source[i].morphWeights[k], target[i].morphWeights[k], weight);
        }
    }
    void showPhase(double phase, int from, float weight, bool bindPose,
                   const std::vector<LocalState> *idle = nullptr, float moving = 1) {
        if (idle && moving <= .0001f) return applyPose(*idle);
        if (bindPose || clips.empty())
            return applyPose(rest);
        phase -= std::floor(phase);
        const double strike = (1 - weight)*clips[from].rightStrike + weight*clips[activeClip].rightStrike;
        auto atPhase = [&](int index) {
            const auto &c = clips.at(index);
            // Keep both right-foot strikes aligned, including for asymmetric walks.
            const double arc = std::sin(3.141592653589793 * phase);
            const double aligned = phase + (c.rightStrike-strike)*arc*arc;
            return samplePose(index, c.start + float(aligned * c.duration()));
        };
        auto target = atPhase(weight <= 0 ? from : activeClip);
        if (weight > 0 && weight < 1.f && from != activeClip) {
            auto source = atPhase(from);
            mixPose(target, source, weight);
        }
        if (idle && moving < 1.f) mixPose(target, *idle, moving);
        applyPose(target);
    }
    std::vector<mat4> updateSkinning(int meshNode) const {
        int skinIndex = model.nodes.at(meshNode).skin;
        if (skinIndex < 0)
            return {};
        const auto &skin = model.skins.at(skinIndex);
        std::vector<mat4> palette(skin.joints.size());
        mat4 inverseMesh = glm::inverse(global[meshNode]);
        for (size_t j = 0; j < palette.size(); j++)
            palette[j] = inverseMesh * global[skin.joints[j]] * skins[skinIndex].inverseBind[j];
        return palette;
    }
    void prepareTextures() {
        // glTF base-colour factors are linear. Only image RGB is decoded from
        // sRGB by the texture unit; alpha remains linear coverage.
        glGenTextures(1, &whiteTexture);
        glBindTexture(GL_TEXTURE_2D, whiteTexture);
        const unsigned char white[] = {255, 255, 255, 255};
        glTexImage2D(GL_TEXTURE_2D, 0, GL_SRGB8_ALPHA8, 1, 1, 0, GL_RGBA, GL_UNSIGNED_BYTE, white);
        glTexParameteri(GL_TEXTURE_2D, GL_TEXTURE_MIN_FILTER, GL_LINEAR);
        glTexParameteri(GL_TEXTURE_2D, GL_TEXTURE_MAG_FILTER, GL_LINEAR);
        textures.resize(model.textures.size(), 0);
        glPixelStorei(GL_UNPACK_ALIGNMENT, 1);
        for (size_t t = 0; t < model.textures.size(); t++) {
            const auto &texture = model.textures[t];
            require(texture.source >= 0 && texture.source < int(model.images.size()),
                    "Texture has no decoded image");
            const auto &image = model.images[texture.source];
            require(image.width > 0 && image.height > 0 && image.component >= 1 && image.component <= 4 &&
                        image.bits == 8,
                    "Base-colour texture must be an 8-bit decoded PNG/JPEG image");
            size_t count = size_t(image.width) * image.height;
            require(image.image.size() >= count * image.component, "Texture pixel data is truncated");
            std::vector<unsigned char> rgba(count * 4);
            for (size_t i = 0; i < count; i++) {
                const unsigned char *source = image.image.data() + i * image.component;
                rgba[i * 4] = source[0];
                rgba[i * 4 + 1] = image.component >= 3 ? source[1] : source[0];
                rgba[i * 4 + 2] = image.component >= 3 ? source[2] : source[0];
                rgba[i * 4 + 3] = image.component == 2 ? source[1] : (image.component == 4 ? source[3] : 255);
            }
            glGenTextures(1, &textures[t]);
            glBindTexture(GL_TEXTURE_2D, textures[t]);
            glTexImage2D(GL_TEXTURE_2D, 0, GL_SRGB8_ALPHA8, image.width, image.height, 0, GL_RGBA,
                         GL_UNSIGNED_BYTE, rgba.data());
            int minFilter = GL_LINEAR_MIPMAP_LINEAR, magFilter = GL_LINEAR, wrapS = GL_REPEAT,
                wrapT = GL_REPEAT;
            if (texture.sampler >= 0) {
                const auto &sampler = model.samplers.at(texture.sampler);
                if (sampler.minFilter >= 0)
                    minFilter = sampler.minFilter;
                if (sampler.magFilter >= 0)
                    magFilter = sampler.magFilter;
                wrapS = sampler.wrapS;
                wrapT = sampler.wrapT;
            }
            glTexParameteri(GL_TEXTURE_2D, GL_TEXTURE_MIN_FILTER, minFilter);
            glTexParameteri(GL_TEXTURE_2D, GL_TEXTURE_MAG_FILTER, magFilter);
            glTexParameteri(GL_TEXTURE_2D, GL_TEXTURE_WRAP_S, wrapS);
            glTexParameteri(GL_TEXTURE_2D, GL_TEXTURE_WRAP_T, wrapT);
            glGenerateMipmap(GL_TEXTURE_2D);
        }
    }
    void bindMorphs(Primitive &p, const tinygltf::Primitive &source) {
        if (source.targets.empty())
            return;
        require(source.targets.size() == rest[p.node].morphWeights.size(), "Inconsistent morph count");
        Access normals(model, source.attributes.at("NORMAL"));
        for (size_t i = 0; i < p.positions.size(); ++i)
            p.restNormals.push_back(vec3(normals.vector(i)));
        auto readDelta = [&](const std::map<std::string, int> &target, const char *name) {
            std::vector<vec3> values;
            if (auto it = target.find(name); it != target.end()) {
                Access a(model, it->second);
                require(a.components == 3 && a.a.count == p.positions.size(), "Invalid morph delta shape");
                for (size_t i = 0; i < a.a.count; ++i)
                    values.push_back(vec3(a.vector(i)));
            }
            return values;
        };
        for (const auto &target : source.targets)
            p.targets.push_back({readDelta(target, "POSITION"), readDelta(target, "NORMAL")});
        p.morphed.resize(p.positions.size());
        glGenBuffers(1, &p.morphBuffer);
        glBindBuffer(GL_ARRAY_BUFFER, p.morphBuffer);
        glBufferData(GL_ARRAY_BUFFER, p.morphed.size() * sizeof(MorphVertex), nullptr, GL_DYNAMIC_DRAW);
        glVertexAttribPointer(0, 3, GL_FLOAT, GL_FALSE, sizeof(MorphVertex), nullptr);
        glVertexAttribPointer(1, 3, GL_FLOAT, GL_FALSE, sizeof(MorphVertex),
                              reinterpret_cast<void *>(offsetof(MorphVertex, normal)));
    }
    void updateMorphs(Primitive &p, const std::vector<float> &weights) {
        if (!p.morphBuffer || p.lastWeights == weights)
            return;
        for (size_t i = 0; i < p.morphed.size(); ++i)
            p.morphed[i] = {p.positions[i], p.restNormals[i]};
        for (size_t j = 0; j < weights.size(); ++j) {
            if (weights[j] == 0)
                continue;
            const auto &target = p.targets[j];
            for (size_t i = 0; i < target.position.size(); ++i)
                p.morphed[i].position += weights[j] * target.position[i];
            for (size_t i = 0; i < target.normal.size(); ++i)
                p.morphed[i].normal += weights[j] * target.normal[i];
        }
        glBindBuffer(GL_ARRAY_BUFFER, p.morphBuffer);
        glBufferSubData(GL_ARRAY_BUFFER, 0, p.morphed.size() * sizeof(MorphVertex), p.morphed.data());
        p.lastWeights = weights;
    }
    void bindAccessor(GLenum target, const Access &a) {
        if (a.expanded.empty())
            glBindBuffer(target, buffers.at(a.a.bufferView));
        else {
            GLuint buffer = 0;
            glGenBuffers(1, &buffer);
            buffers.push_back(buffer);
            glBindBuffer(target, buffer);
            glBufferData(target, a.expanded.size(), a.expanded.data(), GL_STATIC_DRAW);
        }
    }
    void bindModel() {
        buffers.resize(model.bufferViews.size());
        if (!buffers.empty())
            glGenBuffers(GLsizei(buffers.size()), buffers.data());
        for (size_t i = 0; i < model.bufferViews.size(); i++) {
            const auto &view = model.bufferViews[i];
            const auto &bytes = model.buffers.at(view.buffer).data;
            require(view.byteOffset <= bytes.size() && view.byteLength <= bytes.size() - view.byteOffset,
                    "Invalid buffer view");
            glBindBuffer(GL_ARRAY_BUFFER, buffers[i]);
            glBufferData(GL_ARRAY_BUFFER, GLsizeiptr(view.byteLength), bytes.data() + view.byteOffset,
                         GL_STATIC_DRAW);
        }
        int scene = model.defaultScene >= 0 ? model.defaultScene : 0;
        require(model.scenes.empty() || scene < int(model.scenes.size()), "Invalid default glTF scene");
        std::function<void(int)> visit = [&](int node) {
            const auto &n = model.nodes.at(node);
            if (n.mesh >= 0)
                for (const auto &source : model.meshes.at(n.mesh).primitives) {
                    Primitive p;
                    p.node = node;
                    p.material = source.material;
                    p.mode = source.mode < 0 ? GL_TRIANGLES : source.mode;
                    require(!source.attributes.count("JOINTS_1") && !source.attributes.count("WEIGHTS_1"),
                            "Export at most four joint influences per vertex for this Lab 4 renderer");
                    if (p.material >= 0) {
                        const auto &texture =
                            model.materials.at(p.material).pbrMetallicRoughness.baseColorTexture;
                        if (texture.index >= 0) {
                            require(texture.index < int(textures.size()),
                                    "Material texture index is invalid");
                            require(texture.texCoord == 0 && source.attributes.count("TEXCOORD_0"),
                                    "Base-colour textures require TEXCOORD_0");
                        }
                    }
                    glGenVertexArrays(1, &p.vao);
                    glBindVertexArray(p.vao);
                    require(source.attributes.count("POSITION") > 0, "Primitive missing positions");
                    Access position(model, source.attributes.at("POSITION"));
                    require(position.components == 3, "POSITION must have three components");
                    p.count = GLsizei(position.a.count);
                    for (const auto &attribute : source.attributes) {
                        int location = -1;
                        if (attribute.first == "POSITION")
                            location = 0;
                        else if (attribute.first == "NORMAL")
                            location = 1;
                        else if (attribute.first == "TEXCOORD_0")
                            location = 2;
                        else if (attribute.first == "JOINTS_0")
                            location = 3;
                        else if (attribute.first == "WEIGHTS_0")
                            location = 4;
                        else if (attribute.first == "COLOR_0") {
                            location = 5;
                            p.hasColor = true;
                        } else
                            continue;
                        Access a(model, attribute.second);
                        require(a.a.count == position.a.count, "Attribute vertex counts differ");
                        if (location == 2) {
                            p.rayUV.reserve(position.a.count);
                            for (size_t i = 0; i < position.a.count; ++i)
                                p.rayUV.emplace_back(a.vector(i));
                        }
                        bindAccessor(GL_ARRAY_BUFFER, a);
                        glEnableVertexAttribArray(GLuint(location));
                        const void *offset =
                            reinterpret_cast<const void *>(a.expanded.empty() ? a.a.byteOffset : 0);
                        if (location == 3) {
                            require((a.a.componentType == GL_UNSIGNED_BYTE ||
                                     a.a.componentType == GL_UNSIGNED_SHORT) &&
                                        a.components == 4 && !a.a.normalized,
                                    "JOINTS_0 must be unsigned integer VEC4");
                            glVertexAttribIPointer(3, 4, a.a.componentType, GLsizei(a.stride), offset);
                        } else
                            glVertexAttribPointer(GLuint(location), a.components, a.a.componentType,
                                                  a.a.normalized ? GL_TRUE : GL_FALSE, GLsizei(a.stride),
                                                  offset);
                    }
                    require(source.attributes.count("NORMAL") > 0, "The supplied character requires NORMAL");
                    Bounds extent;
                    for (size_t i = 0; i < position.a.count; i++) {
                        vec3 v = vec3(position.vector(i));
                        p.positions.push_back(v);
                        extent.add(v);
                    }
                    p.center = extent.center();
                    if (n.skin >= 0) {
                        require(source.attributes.count("JOINTS_0") && source.attributes.count("WEIGHTS_0"),
                                "Skinned primitive missing joint attributes");
                        Access j(model, source.attributes.at("JOINTS_0")),
                            w(model, source.attributes.at("WEIGHTS_0"));
                        require(w.components == 4, "WEIGHTS_0 must have four components");
                        for (size_t i = 0; i < position.a.count; i++) {
                            vec4 weights = w.vector(i);
                            float sum = weights.x + weights.y + weights.z + weights.w;
                            require(sum > 1e-8f, "Zero vertex weight sum");
                            std::array<unsigned, 4> indices;
                            for (int k = 0; k < 4; k++) {
                                require(weights[k] >= 0, "Negative skin weight");
                                indices[k] = unsigned(j.number(i, k));
                                require(indices[k] < model.skins.at(n.skin).joints.size(),
                                        "Joint palette index out of range");
                            }
                            p.weights.push_back(weights / sum);
                            p.joints.push_back(indices);
                        }
                    }
                    if (source.indices >= 0) {
                        Access a(model, source.indices);
                        require(a.components == 1 && (a.a.componentType == GL_UNSIGNED_BYTE ||
                                                      a.a.componentType == GL_UNSIGNED_SHORT ||
                                                      a.a.componentType == GL_UNSIGNED_INT),
                                "Invalid index accessor");
                        require(a.stride == a.element, "OpenGL index accessors must be tightly packed");
                        p.rayIndices.reserve(a.a.count);
                        for (size_t i = 0; i < a.a.count; i++) {
                            const auto index = uint32_t(a.number(i));
                            require(index < position.a.count, "Mesh index out of range");
                            p.rayIndices.push_back(index);
                        }
                        p.indexed = true;
                        p.count = GLsizei(a.a.count);
                        p.indexType = a.a.componentType;
                        p.offset = a.expanded.empty() ? a.a.byteOffset : 0;
                        bindAccessor(GL_ELEMENT_ARRAY_BUFFER, a);
                    }
                    bindMorphs(p, source);
                    primitives.push_back(std::move(p));
                    glBindVertexArray(0);
                }
            for (int child : n.children)
                visit(child);
        };
        if (model.scenes.empty()) {
            for (int node : roots)
                visit(node);
        } else
            for (int node : model.scenes[scene].nodes)
                visit(node);
        require(!primitives.empty(), "Model has no drawable mesh primitives");
    }
    vec3 cpuVertex(const Primitive &p, size_t i, const std::vector<mat4> &palette) const {
        vec4 value(p.morphed.empty() ? p.positions[i] : p.morphed[i].position, 1);
        if (!palette.empty()) {
            vec4 blend(0);
            for (int j = 0; j < 4; j++)
                blend += p.weights[i][j] * (palette[p.joints[i][j]] * value);
            value = blend;
        }
        return vec3(global[p.node] * value);
    }
    std::vector<vec3> cpuPositions(const Primitive &p) const {
        std::vector<vec3> result;
        result.reserve(p.positions.size());
        const auto palette = updateSkinning(p.node);
        for (size_t i = 0; i < p.positions.size(); i++)
            result.push_back(cpuVertex(p, i, palette));
        return result;
    }

    Bounds meshBounds() const {
        Bounds bounds;
        for (const auto &primitive : primitives)
            for (const auto &p : cpuPositions(primitive))
                bounds.add(p);
        return bounds;
    }
    Bounds playbackBounds() {
        updateAnimation(0);
        Bounds bounds = meshBounds();
        if (clips.empty())
            return bounds;
        // A shared fit keeps framing and the ground plane fixed when switching gaits.
        const int chosen = activeClip;
        for (size_t i = 0; i < clips.size(); ++i) {
            activeClip = int(i);
            for (int sample = 0; sample < 32; ++sample) {
                updateAnimation(clips[i].duration() * sample / 32);
                Bounds pose = meshBounds();
                bounds.add(pose.low);
                bounds.add(pose.high);
            }
        }
        activeClip = chosen;
        updateAnimation(0);
        return bounds;
    }
    void initialize(const fs::path &path, int clip) {
        tinygltf::TinyGLTF loader;
        std::string errors, warnings;
        require(fs::is_regular_file(path), "Character file missing: " + path.string());
        bool ok = loader.LoadBinaryFromFile(&model, &errors, &warnings, path.string());
        if (!warnings.empty())
            std::cerr << warnings << "\n";
        require(ok, "Could not load " + path.string() + ": " + errors);
        GLint texels = 0;
        glGetIntegerv(GL_MAX_TEXTURE_BUFFER_SIZE, &texels);
        paletteCapacity = texels / 4;
        prepareNodes();
        prepareSkinning();
        prepareAnimation();
        if (clip == -1)
            clip = std::max(0, namedClip("Walk"));
        require(clip >= 0 && (clips.empty() ? clip == 0 : clip < int(clips.size())),
                "Unknown animation clip");
        activeClip = clip;
        prepareTextures();
        bindModel();
        glGenTextures(1, &paletteTexture);
        glGenBuffers(1, &paletteBuffer);
        glBindBuffer(GL_TEXTURE_BUFFER, paletteBuffer);
        size_t maxJoints = 1;
        for (const auto &skin : model.skins)
            maxJoints = std::max(maxJoints, skin.joints.size());
        glBufferData(GL_TEXTURE_BUFFER, static_cast<GLsizeiptr>(maxJoints * sizeof(mat4)), nullptr,
                     GL_DYNAMIC_DRAW);
        glBindTexture(GL_TEXTURE_BUFFER, paletteTexture);
        glTexBuffer(GL_TEXTURE_BUFFER, GL_RGBA32F, paletteBuffer);
        program = shaderProgram("character");
        depthProgram = shaderProgram("shadow", "character");
        std::cerr << path.filename() << ": " << model.meshes.size() << " meshes, " << primitives.size()
                  << " primitives, " << skins.size() << " skins, " << maxJoints
                  << " joints in largest palette, " << textures.size() << " embedded textures, "
                  << clips.size() << " clips.\n";
        for (size_t i = 0; i < clips.size(); ++i)
            std::cerr << "  [" << i << "] " << model.animations[i].name << "  "
                      << clips[i].duration() << " seconds, " << clips[i].speedMps << " m/s\n";
    }

    void checkMotion() {
        updateAnimation(0);
        std::vector<vec3> initial;
        for (const auto &p : primitives) {
            auto v = cpuPositions(p);
            initial.insert(initial.end(), v.begin(), v.end());
        }
        require(!initial.empty(), "No vertex positions");
        if (clips.empty()) {
            std::cerr << "Static mesh bounds validated.\n";
            return;
        }
        const float span = clips[activeClip].end - clips[activeClip].start;
        require(span > 0, "Empty clip duration");
        auto maximumChange = [&]() {
            size_t cursor = 0;
            float maximum = 0;
            for (const auto &p : primitives)
                for (const auto &v : cpuPositions(p)) {
                    const float distance = glm::length(v - initial[cursor++]);
                    require(std::isfinite(distance), "Non-finite animated vertex");
                    maximum = std::max(maximum, distance);
                }
            return maximum;
        };
        float movement = 0;
        for (int frame = 1; frame < 24; ++frame) {
            updateAnimation(double(span) * frame / 24);
            movement = std::max(movement, maximumChange());
        }
        // Sample the authored last key directly: looping would return the first pose here.
        updateAnimation(span, false, true);
        const float closure = maximumChange();
        require(closure < 1e-4f * std::max(1.f, meshBounds().height()), "First and last poses differ");
        require(movement > 1e-5f, "Clip did not deform any rendered vertices");
        std::cerr << model.animations[activeClip].name << " QA: " << initial.size() << " vertices, sampled travel " << movement
                  << ", loop error " << closure << "\n";
    }
    void render(const mat4 &vp, const mat4 &lightVP, const mat4 &actor, vec3 key, vec3 eye, bool depthOnly, bool outdoors = false) {
        const GLuint pass = depthOnly ? depthProgram : program;
        glUseProgram(pass);
        auto loc = [&](const char *n) { return glGetUniformLocation(pass, n); };
        glUniformMatrix4fv(loc("viewProjection"), 1, GL_FALSE, glm::value_ptr(vp));
        glUniformMatrix4fv(loc("lightVP"), 1, GL_FALSE, glm::value_ptr(lightVP));
        glUniform3fv(loc("eye"), 1, glm::value_ptr(eye));
        glUniform3fv(loc("keyDirection"), 1, glm::value_ptr(key));
        glUniform1i(loc("outdoors"), outdoors);
        glUniform1i(loc("baseColorMap"), 0);
        glUniform1i(loc("palette"), 1);
        glUniform1i(loc("shadowMap"), 2);
        glActiveTexture(GL_TEXTURE1);
        glBindTexture(GL_TEXTURE_BUFFER, paletteTexture);
        glActiveTexture(GL_TEXTURE0);
        std::vector<const Primitive *> transparent;
        auto draw = [&](const Primitive &p) {
            auto palette = updateSkinning(p.node);
            glUniform1i(loc("skinned"), !palette.empty());
            if (!palette.empty()) {
                glBindBuffer(GL_TEXTURE_BUFFER, paletteBuffer);
                glBufferSubData(GL_TEXTURE_BUFFER, 0, static_cast<GLsizeiptr>(palette.size() * sizeof(mat4)),
                                palette.data());
            }
            const mat4 modelToWorld = actor * global[p.node];
            glUniformMatrix4fv(loc("meshModel"), 1, GL_FALSE, glm::value_ptr(modelToWorld));
            vec4 baseColor(1);
            int mode = 0;
            GLuint tex = whiteTexture;
            float cutoff = .5f, metal = 0, rough = 1;
            bool unlit = false, doubleSided = false;
            if (p.material >= 0) {
                const auto &m = model.materials.at(p.material);
                const auto &pbr = m.pbrMetallicRoughness;
                for (size_t i = 0; i < std::min<size_t>(4, pbr.baseColorFactor.size()); ++i)
                    baseColor[int(i)] = pbr.baseColorFactor[i];
                if (pbr.baseColorTexture.index >= 0)
                    tex = textures.at(pbr.baseColorTexture.index);
                mode = m.alphaMode == "BLEND" ? 2 : (m.alphaMode == "MASK" ? 1 : 0);
                cutoff = m.alphaCutoff;
                rough = pbr.roughnessFactor;
                metal = pbr.metallicFactor;
                unlit = m.extensions.count("KHR_materials_unlit") != 0;
                doubleSided = m.doubleSided;
            }
            glBindTexture(GL_TEXTURE_2D, tex);
            glUniform4fv(loc("baseColor"), 1, glm::value_ptr(baseColor));
            glUniform1i(loc("alphaMode"), mode);
            glUniform1f(loc("alphaCutoff"), cutoff);
            glUniform1i(loc("hasVertexColor"), p.hasColor);
            glUniform1f(loc("roughness"), rough);
            glUniform1f(loc("metallic"), metal);
            glUniform1i(loc("unlit"), unlit);
            if (doubleSided)
                glDisable(GL_CULL_FACE);
            else
                glEnable(GL_CULL_FACE);
            glFrontFace(glm::determinant(glm::mat3(global[p.node])) < 0 ? GL_CW : GL_CCW);
            glBindVertexArray(p.vao);
            if (p.indexed)
                glDrawElements(p.mode, p.count, p.indexType, reinterpret_cast<const void *>(p.offset));
            else
                glDrawArrays(p.mode, 0, p.count);
        };
        glDisable(GL_BLEND);
        glDepthMask(GL_TRUE);
        for (const auto &p : primitives) {
            if (!depthOnly && p.material >= 0 && model.materials[p.material].alphaMode == "BLEND")
                transparent.push_back(&p);
            else
                draw(p);
        }
        if (!transparent.empty()) {
            auto dist = [&](const Primitive *p) {
                return glm::length(vec3(actor * global[p->node] * vec4(p->center, 1)) - eye);
            };
            std::stable_sort(transparent.begin(), transparent.end(),
                             [&](auto a, auto b) { return dist(a) > dist(b); });
            glEnable(GL_BLEND);
            glBlendFunc(GL_SRC_ALPHA, GL_ONE_MINUS_SRC_ALPHA);
            glDepthMask(GL_FALSE);
            for (auto p : transparent)
                draw(*p);
            glDepthMask(GL_TRUE);
            glDisable(GL_BLEND);
        }
        glBindVertexArray(0);
        glFrontFace(GL_CCW);
    }
    void cleanup() {
        for (auto &p : primitives) {
            glDeleteVertexArrays(1, &p.vao);
            if (p.morphBuffer)
                glDeleteBuffers(1, &p.morphBuffer);
        }
        if (!buffers.empty())
            glDeleteBuffers(GLsizei(buffers.size()), buffers.data());
        if (!textures.empty())
            glDeleteTextures(GLsizei(textures.size()), textures.data());
        glDeleteTextures(1, &whiteTexture);
        glDeleteTextures(1, &paletteTexture);
        glDeleteBuffers(1, &paletteBuffer);
        glDeleteProgram(program);
        glDeleteProgram(depthProgram);
    }
};
struct CaptureTarget {
    GLuint msaa = 0, color = 0, depth = 0, resolve = 0, resolved = 0;
    GLuint gradeProgram = 0, hdrFbo = 0, hdrTexture = 0, resolvedDepth = 0, screenVao = 0;
    int width, height;
    std::unique_ptr<meadow::Bloom> bloom;
    bool bloomEnabled = true, aoEnabled = true;
    CaptureTarget(int w, int h, GLuint grade = 0, GLuint bloomProgram = 0) : gradeProgram(grade), width(w), height(h) {
        glGenFramebuffers(1, &msaa);
        glBindFramebuffer(GL_FRAMEBUFFER, msaa);
        glGenRenderbuffers(1, &color);
        glBindRenderbuffer(GL_RENDERBUFFER, color);
        glRenderbufferStorageMultisample(GL_RENDERBUFFER, 4, grade ? GL_RGBA16F : GL_RGBA8, w, h);
        glFramebufferRenderbuffer(GL_FRAMEBUFFER, GL_COLOR_ATTACHMENT0, GL_RENDERBUFFER, color);
        glGenRenderbuffers(1, &depth);
        glBindRenderbuffer(GL_RENDERBUFFER, depth);
        glRenderbufferStorageMultisample(GL_RENDERBUFFER, 4, GL_DEPTH_COMPONENT24, w, h);
        glFramebufferRenderbuffer(GL_FRAMEBUFFER, GL_DEPTH_ATTACHMENT, GL_RENDERBUFFER, depth);
        require(glCheckFramebufferStatus(GL_FRAMEBUFFER) == GL_FRAMEBUFFER_COMPLETE,
                "MSAA capture framebuffer incomplete");
        glGenFramebuffers(1, &resolve);
        glBindFramebuffer(GL_FRAMEBUFFER, resolve);
        glGenRenderbuffers(1, &resolved);
        glBindRenderbuffer(GL_RENDERBUFFER, resolved);
        glRenderbufferStorage(GL_RENDERBUFFER, GL_RGBA8, w, h);
        glFramebufferRenderbuffer(GL_FRAMEBUFFER, GL_COLOR_ATTACHMENT0, GL_RENDERBUFFER, resolved);
        require(glCheckFramebufferStatus(GL_FRAMEBUFFER) == GL_FRAMEBUFFER_COMPLETE,
                "Resolve framebuffer incomplete");
        if (gradeProgram) {
            glGenVertexArrays(1, &screenVao);
            glGenFramebuffers(1, &hdrFbo);
            glBindFramebuffer(GL_FRAMEBUFFER, hdrFbo);
            glGenTextures(1, &hdrTexture);
            glBindTexture(GL_TEXTURE_2D, hdrTexture);
            glTexImage2D(GL_TEXTURE_2D, 0, GL_RGBA16F, w, h, 0, GL_RGBA, GL_FLOAT, nullptr);
            glTexParameteri(GL_TEXTURE_2D, GL_TEXTURE_MIN_FILTER, GL_LINEAR);
            glTexParameteri(GL_TEXTURE_2D, GL_TEXTURE_MAG_FILTER, GL_LINEAR);
            glTexParameteri(GL_TEXTURE_2D, GL_TEXTURE_WRAP_S, GL_CLAMP_TO_EDGE);
            glTexParameteri(GL_TEXTURE_2D, GL_TEXTURE_WRAP_T, GL_CLAMP_TO_EDGE);
            glFramebufferTexture2D(GL_FRAMEBUFFER, GL_COLOR_ATTACHMENT0, GL_TEXTURE_2D, hdrTexture, 0);
            glGenTextures(1, &resolvedDepth);
            glBindTexture(GL_TEXTURE_2D, resolvedDepth);
            glTexImage2D(GL_TEXTURE_2D, 0, GL_DEPTH_COMPONENT24, w, h, 0, GL_DEPTH_COMPONENT, GL_UNSIGNED_INT, nullptr);
            glTexParameteri(GL_TEXTURE_2D, GL_TEXTURE_MIN_FILTER, GL_NEAREST);
            glTexParameteri(GL_TEXTURE_2D, GL_TEXTURE_MAG_FILTER, GL_NEAREST);
            glTexParameteri(GL_TEXTURE_2D, GL_TEXTURE_WRAP_S, GL_CLAMP_TO_EDGE);
            glTexParameteri(GL_TEXTURE_2D, GL_TEXTURE_WRAP_T, GL_CLAMP_TO_EDGE);
            glFramebufferTexture2D(GL_FRAMEBUFFER, GL_DEPTH_ATTACHMENT, GL_TEXTURE_2D, resolvedDepth, 0);
            require(glCheckFramebufferStatus(GL_FRAMEBUFFER) == GL_FRAMEBUFFER_COMPLETE,
                    "Meadow high-dynamic-range framebuffer incomplete");
            if (bloomProgram) bloom = std::make_unique<meadow::Bloom>(w,h,bloomProgram);
        }
    }
    void resolveImage() const {
        glBindFramebuffer(GL_READ_FRAMEBUFFER, msaa);
        glBindFramebuffer(GL_DRAW_FRAMEBUFFER, gradeProgram ? hdrFbo : resolve);
        glBlitFramebuffer(0, 0, width, height, 0, 0, width, height,
                          GL_COLOR_BUFFER_BIT | (gradeProgram ? GL_DEPTH_BUFFER_BIT : 0), GL_NEAREST);
        if (gradeProgram) {
            glDisable(GL_CULL_FACE);
            glDisable(GL_DEPTH_TEST);
            glDisable(GL_BLEND);
            const GLuint highlights = bloomEnabled && bloom ? bloom->filter(hdrTexture,screenVao) : 0;
            glBindFramebuffer(GL_FRAMEBUFFER, resolve);
            glViewport(0, 0, width, height);
            glActiveTexture(GL_TEXTURE3);
            // Keep a complete texture bound even when the pass is disabled.
            glBindTexture(GL_TEXTURE_2D, highlights ? highlights : hdrTexture);
            glActiveTexture(GL_TEXTURE0);
            glBindTexture(GL_TEXTURE_2D, hdrTexture);
            glActiveTexture(GL_TEXTURE1);
            glBindTexture(GL_TEXTURE_2D, resolvedDepth);
            glActiveTexture(GL_TEXTURE0);
            glUseProgram(gradeProgram);
            glUniform1i(glGetUniformLocation(gradeProgram, "sceneDepth"), 1);
            glUniform1i(glGetUniformLocation(gradeProgram, "bloomImage"), 3);
            glUniform1i(glGetUniformLocation(gradeProgram, "useBloom"), highlights!=0);
            glUniform1i(glGetUniformLocation(gradeProgram, "useAO"), aoEnabled);
            glBindVertexArray(screenVao);
            glDrawArrays(GL_TRIANGLES, 0, 3);
            glBindVertexArray(0);
            glEnable(GL_DEPTH_TEST);
        }
        glBindFramebuffer(GL_READ_FRAMEBUFFER, resolve);
        glReadBuffer(GL_COLOR_ATTACHMENT0);
        glPixelStorei(GL_PACK_ALIGNMENT, 1);
    }
    void completeFrame() const {
        resolveImage();
        unsigned char pixel[4]{};
        glReadPixels(width / 2, height / 2, 1, 1, GL_RGBA, GL_UNSIGNED_BYTE, pixel);
    }
    std::vector<unsigned char> read() {
        resolveImage();
        std::vector<unsigned char> pixels(size_t(width) * height * 3), top(pixels.size());
        glReadPixels(0, 0, width, height, GL_RGB, GL_UNSIGNED_BYTE, pixels.data());
        size_t row = size_t(width) * 3;
        for (int y = 0; y < height; y++)
            std::copy(pixels.begin() + (height - 1 - y) * row, pixels.begin() + (height - y) * row,
                      top.begin() + y * row);
        return top;
    }
    void cleanup() {
        if (gradeProgram) {
            glDeleteVertexArrays(1, &screenVao);
            glDeleteFramebuffers(1, &hdrFbo);
            glDeleteTextures(1, &hdrTexture);
            glDeleteTextures(1, &resolvedDepth);
        }
        glDeleteFramebuffers(1, &msaa);
        glDeleteFramebuffers(1, &resolve);
        glDeleteRenderbuffers(1, &color);
        glDeleteRenderbuffers(1, &depth);
        glDeleteRenderbuffers(1, &resolved);
    }
};
struct Studio {
    GLuint shadowFbo = 0, depthTexture = 0, screenVao = 0, background = 0;
    static constexpr int shadowSize = 2048;
    Studio() {
        background = shaderProgram("studio");
        glGenVertexArrays(1, &screenVao);
        glGenTextures(1, &depthTexture);
        glBindTexture(GL_TEXTURE_2D, depthTexture);
        glTexImage2D(GL_TEXTURE_2D, 0, GL_DEPTH_COMPONENT24, shadowSize, shadowSize, 0, GL_DEPTH_COMPONENT,
                     GL_UNSIGNED_INT, nullptr);
        glTexParameteri(GL_TEXTURE_2D, GL_TEXTURE_MIN_FILTER, GL_LINEAR);
        glTexParameteri(GL_TEXTURE_2D, GL_TEXTURE_MAG_FILTER, GL_LINEAR);
        glTexParameteri(GL_TEXTURE_2D, GL_TEXTURE_WRAP_S, GL_CLAMP_TO_EDGE);
        glTexParameteri(GL_TEXTURE_2D, GL_TEXTURE_WRAP_T, GL_CLAMP_TO_EDGE);
        glTexParameteri(GL_TEXTURE_2D, GL_TEXTURE_COMPARE_MODE, GL_COMPARE_REF_TO_TEXTURE);
        glTexParameteri(GL_TEXTURE_2D, GL_TEXTURE_COMPARE_FUNC, GL_LEQUAL);
        glGenFramebuffers(1, &shadowFbo);
        glBindFramebuffer(GL_FRAMEBUFFER, shadowFbo);
        glFramebufferTexture2D(GL_FRAMEBUFFER, GL_DEPTH_ATTACHMENT, GL_TEXTURE_2D, depthTexture, 0);
        glDrawBuffer(GL_NONE);
        glReadBuffer(GL_NONE);
        require(glCheckFramebufferStatus(GL_FRAMEBUFFER) == GL_FRAMEBUFFER_COMPLETE,
                "Shadow target incomplete");
        glBindFramebuffer(GL_FRAMEBUFFER, 0);
    }
    void render(Character &character, const Bounds &bounds, const mat4 &vp, vec3 eye, GLuint target,
                int width, int height, vec3 actorPosition) {
        float h = bounds.height();
        const mat4 actor = glm::translate(mat4(1), actorPosition);
        vec3 center = actorPosition + bounds.center();
        vec3 feet(center.x, bounds.low.y - .0003f * h, center.z);
        vec3 key = glm::normalize(vec3(1.24f, 1.15f, .22f));
        mat4 lightVP = glm::ortho(-1.05f * h, 1.05f * h, -1.05f * h, 1.05f * h, .1f * h, 4.0f * h) *
                       glm::lookAt(center + 2.0f * h * key, center, vec3(0, 1, 0));
        glActiveTexture(GL_TEXTURE2);
        glBindTexture(GL_TEXTURE_2D, 0);
        glBindFramebuffer(GL_FRAMEBUFFER, shadowFbo);
        glViewport(0, 0, shadowSize, shadowSize);
        glClear(GL_DEPTH_BUFFER_BIT);
        glEnable(GL_DEPTH_TEST);
        glEnable(GL_POLYGON_OFFSET_FILL);
        glPolygonOffset(1.0f, 1.5f);
        character.render(lightVP, lightVP, actor, key, eye, true);
        glDisable(GL_POLYGON_OFFSET_FILL);
        glBindFramebuffer(GL_FRAMEBUFFER, target);
        glViewport(0, 0, width, height);
        glActiveTexture(GL_TEXTURE2);
        glBindTexture(GL_TEXTURE_2D, depthTexture);
        glActiveTexture(GL_TEXTURE0);
        glClear(GL_DEPTH_BUFFER_BIT);
        glDisable(GL_DEPTH_TEST);
        glDisable(GL_CULL_FACE);
        glUseProgram(background);
        auto loc = [&](const char *n) { return glGetUniformLocation(background, n); };
        mat4 inverseVP = glm::inverse(vp);
        glUniformMatrix4fv(loc("inverseVP"), 1, GL_FALSE, glm::value_ptr(inverseVP));
        glUniformMatrix4fv(loc("lightVP"), 1, GL_FALSE, glm::value_ptr(lightVP));
        glUniform3fv(loc("feet"), 1, glm::value_ptr(feet));
        glUniform3fv(loc("eye"), 1, glm::value_ptr(eye));
        glUniform1f(loc("modelHeight"), h);
        glUniform1i(loc("shadowMap"), 2);
        glBindVertexArray(screenVao);
        glDrawArrays(GL_TRIANGLES, 0, 3);
        glEnable(GL_DEPTH_TEST);
        character.render(vp, lightVP, actor, key, eye, false);
    }
    void cleanup() {
        glDeleteFramebuffers(1, &shadowFbo);
        glDeleteTextures(1, &depthTexture);
        glDeleteVertexArrays(1, &screenVao);
        glDeleteProgram(background);
    }
};
struct Options {
    int width = 900, height = 780, frames = 1, clip = -1;
    float yaw = 53.f, pitch = 5.f;
    double fps = 24, time = 0, switchAt = -1;
    bool check = false, sequence = false, travelShot = false, directed = true;
    bool meadow = false, demo = false, showcase = false;
    bool bloom = true, ao = true, reflections = true, softShadows = true;
    glm::dvec2 spawn{meadow::pathX(-79.), -79.};
    fs::path model, screenshot, framesDir, rawFrames, replay;
};
Options options(int argc, char **argv) {
    Options o;
    o.meadow = argc == 1;
    bool sizedX = false, sizedY = false;
    for (int i = 1; i < argc; ++i) {
        std::string a = argv[i];
        auto value = [&]() {
            require(i + 1 < argc, "Missing value after " + a);
            return std::string(argv[++i]);
        };
        if (a.compare(0,5,"-psn_")==0) o.meadow = true;
        else if (a == "--meadow") o.meadow = true;
        else if (a == "--studio") o.meadow = false;
        else if (a == "--demo") o.meadow = o.demo = true;
        else if (a == "--replay") { o.meadow=true; o.replay=value(); }
        else if (a == "--showcase") o.meadow = o.showcase = true;
        else if (a == "--no-bloom") { o.meadow = true; o.bloom = false; }
        else if (a == "--no-ao") { o.meadow = true; o.ao = false; }
        else if (a == "--no-reflections") { o.meadow = true; o.reflections = false; }
        else if (a == "--no-soft-shadows") { o.meadow = true; o.softShadows = false; }
        else if (a == "--spawn") {
            o.spawn.x = std::stod(value());
            o.spawn.y = std::stod(value());
        } else if (a == "--width") { o.width = std::stoi(value()); sizedX = true; }
        else if (a == "--height") { o.height = std::stoi(value()); sizedY = true; }
        else if (a == "--frames") {
            o.frames = std::stoi(value());
            o.sequence = true;
        } else if (a == "--fps")
            o.fps = std::stod(value());
        else if (a == "--time")
            o.time = std::stod(value());
        else if (a == "--switch-at")
            o.switchAt = std::stod(value());
        else if (a == "--clip")
            o.clip = std::stoi(value());
        else if (a == "--yaw" || a == "--pitch") {
            (a == "--yaw" ? o.yaw : o.pitch) = std::stof(value());
            o.directed = false;
        } else if (a == "--directed")
            o.directed = true;
        else if (a == "--model")
            o.model = value();
        else if (a == "--rgb24") {
            o.rawFrames = value();
            o.sequence = true;
            o.meadow = true;
        } else if (a == "--frames-dir") {
            o.framesDir = value();
            o.sequence = true;
        } else if (a == "--screenshot")
            o.screenshot = value();
        else if (a == "--travel-shot")
            o.travelShot = true;
        else if (a == "--check")
            o.check = true;
        else if (a == "--help") {
            std::cout
                << "Meadow (default): WASD move, Shift run, drag to orbit, wheel zoom, R return, Esc exit. --demo for guided walk.\n"
                << "Effects: B bloom, O ambient occlusion, M mirror reflection, H ray shadows, F optical showcase.\n"
                << "--replay verification/controls.txt for a repeatable forward, reverse, turn and run exercise.\n"
                << "--showcase --no-bloom --no-ao --no-reflections --no-soft-shadows\n"
                << "Studio (--studio): Drag or arrows to orbit, wheel or W/S to dolly, A/D to turn, Q/E to shift focus up/down, "
                   "1 to walk, 2 to run, C for tracking camera, Space to pause, B for rest pose, R to reset, Esc to exit.\n"
                << "Capture: --screenshot out.png --time 2 --width 960 --height 1200\n"
                << "Loop: --frames-dir output --frames 120 --fps 24 (meadow RGB video stream: --rgb24 file)\n"
                << "Options: --model file.glb --clip 0 --yaw 53 --pitch 5 --switch-at 5 --directed --travel-shot --check\n";
            std::exit(0);
        } else
            throw std::runtime_error("Unknown option: " + a);
    }
    require(o.replay.empty() || (o.meadow && !o.demo), "--replay requires manual meadow controls");
    require(o.rawFrames.empty() || o.meadow, "--rgb24 records the meadow scene");
    if (o.meadow && !sizedX) o.width = 1280;
    if (o.meadow && !sizedY) o.height = 760;
    require(std::isfinite(o.spawn.x) && std::isfinite(o.spawn.y), "Invalid spawn");
    require(o.width >= 64 && o.width <= 7680 && o.height >= 64 && o.height <= 4320 && o.frames > 0 &&
                std::isfinite(o.fps) && o.fps > 0 && o.fps <= 240 && std::isfinite(o.time) &&
                std::isfinite(o.yaw) && std::isfinite(o.pitch) && std::isfinite(o.switchAt),
            "Invalid capture dimensions or timeline");
    return o;
}
// Keep left and right steps in phase while mixing pose, cadence and ground speed.
struct Playback {
    Character &character;
    int from;
    double phase = 0, travel = 0, blend = 1;
    explicit Playback(Character &c, double time) : character(c), from(c.activeClip) {
        if (!c.clips.empty()) {
            const auto &clip = c.clips[c.activeClip];
            phase = clip.duration() > 0 ? time / clip.duration() : 0;
            travel = time * clip.speedMps;
        }
    }
    void select(int clip) {
        if (clip < 0 || clip == character.activeClip)
            return;
        if (clip == from && blend < 1)
            blend = 1 - blend;
        else
            blend = 0;
        from = character.activeClip;
        character.activeClip = clip;
    }
    double weight() const { return blend * blend * (3 - 2 * blend); }
    void advance(double dt) {
        if (character.clips.empty() || dt <= 0)
            return;
        const auto &a = character.clips[from];
        const auto &b = character.clips[character.activeClip];
        const double fadeSeconds = a.duration() > 0 && b.duration() > 0
            ? 2 * a.duration() * b.duration() / (a.duration() + b.duration()) : .36;
        const double before = blend;
        blend = std::min(1., before + dt / fadeSeconds);
        // Integral of smoothstep gives the same timing and travel at any refresh rate.
        auto integral = [](double x) { return x * x * x * (1. - .5 * x); };
        const double bTime = fadeSeconds * (integral(blend) - integral(before))
                             + std::max(0., dt - fadeSeconds * (blend - before));
        const double aTime = dt - bTime;
        phase += (a.duration() > 0 ? aTime / a.duration() : 0)
               + (b.duration() > 0 ? bTime / b.duration() : 0);
        phase -= std::floor(phase);
        travel += a.speedMps * aTime + b.speedMps * bTime;
    }
};
// A crossfade between two valid planted poses can move the sole between them.
// Track the actual material points near the floor while the gait is changing.
struct FootContact {
    struct Point { size_t primitive, vertex; int side; };
    std::vector<Point> points;
    std::vector<vec3> last;
    glm::dvec2 offset{0.0};
    double lastDistance = 0;

    explicit FootContact(Character &c) {
        if (std::none_of(c.clips.begin(), c.clips.end(), [](const Clip &clip){ return clip.stance > 0; }))
            return;
        c.applyPose(c.rest);
        const Bounds bind = c.meshBounds();
        for (size_t p = 0; p < c.primitives.size(); ++p) {
            const auto pos = c.cpuPositions(c.primitives[p]);
            for (size_t v = 0; v < pos.size(); ++v)
                if (pos[v].y < bind.low.y + .044f*bind.height())
                    points.push_back({p, v, pos[v].x > bind.center().x ? 0 : 1});
        }
    }

    vec3 translation(const Playback &play, float floorHeight, bool atRest) {
        float lift = 0;
        const auto &c = play.character;
        if (!atRest && play.blend < 1 && !points.empty() && c.clips[play.from].stance > 0 &&
            c.clips[c.activeClip].stance > 0) {
            const double w = play.weight();
            const auto &a = c.clips[play.from], &b = c.clips[c.activeClip];
            const double stance = (1-w)*a.stance + w*b.stance;
            const double strike = (1-w)*a.rightStrike + w*b.rightStrike;
            double pressure[2]{};
            for (int side=0; side<2; ++side) {
                double phase = play.phase - (side == 1 ? strike : 0);
                phase -= std::floor(phase);
                const double margin = std::min(phase, stance-phase);
                const double u = std::clamp(margin/.025, 0., 1.);
                pressure[side] = u*u*(3-2*u);
            }
            std::vector<vec3> current, vertices;
            float lowest[2] = {1e5f,1e5f};
            size_t primitive = c.primitives.size();
            for (const auto &point : points) {
                if (point.primitive != primitive) {
                    primitive = point.primitive;
                    vertices = c.cpuPositions(c.primitives[primitive]);
                }
                current.push_back(vertices[point.vertex]);
                lowest[point.side] = std::min(lowest[point.side], current.back().y);
            }
            const double load = std::max(pressure[0], pressure[1]);
            if (load > 0 && !last.empty()) {
                glm::dvec2 motion[2]{glm::dvec2(0),glm::dvec2(0)};
                int count[2]{};
                for (size_t i=0; i<points.size(); ++i) {
                    const int side = points[i].side;
                    if (current[i].y > lowest[side]+.0014f) continue;
                    motion[side] += glm::dvec2(current[i].x-last[i].x,
                        current[i].z-last[i].z + play.travel-lastDistance);
                    ++count[side];
                }
                for (int side=0; side<2; ++side)
                    if (count[side])
                        offset -= motion[side] * (load * pressure[side] / ((pressure[0]+pressure[1])*count[side]));
            }
            const double edge = std::clamp(std::min(play.blend,1-play.blend)/.035,0.,1.);
            const float floorCorrection = floorHeight - std::min(lowest[0],lowest[1]);
            // A blended swing can reach the floor a fraction before its predicted
            // strike. Always respect the physical floor at these intermediate poses.
            lift = floorCorrection > 0 ? floorCorrection
                : float(floorCorrection * load * edge*edge*(3-2*edge));
            last = std::move(current);
        } else {
            last.clear();
        }
        lastDistance = play.travel;
        // Rebase by whole repeats of the pavement to preserve sub-mm precision.
        return vec3(float(offset.x), lift, float(std::fmod(play.travel+offset.y, 409.6)));
    }
};

struct Controls {
    float yaw, pitch, zoom = 1, pan = 0;
    bool dragging = false;
    double mouseX = 0, mouseY = 0;
};
void writeFrame(const fs::path &path, int w, int h, const std::vector<unsigned char> &pixels) {
    require(stbi_write_png(path.string().c_str(), w, h, 3, pixels.data(), w * 3) != 0,
            "Could not write " + path.string());
}
#include "meadow_footing.hpp"
#include "meadow_avatar_ray.hpp"

static void playMeadow(GLFWwindow *window, Character &character, const Bounds &bounds,
                       const Options &o, bool offline) {
    std::ofstream rawFrames;
    if (!o.rawFrames.empty()) {
        rawFrames.open(o.rawFrames, std::ios::binary);
        require(rawFrames.is_open(), "Could not open RGB recording " + o.rawFrames.string());
    }
    if (!o.framesDir.empty()) stbi_write_png_compression_level = 2;
    meadow::Scene scene(resourceRoot);
    MeadowAvatarRay avatar;
    const GLuint lens = meadow::program(resourceRoot,"meadow_lens");
    const GLuint bloomProgram = meadow::program(resourceRoot,"meadow_bloom");
    meadow::Controller driver;
    const int walk = character.namedClip("Walk"), run = character.namedClip("Run");
    require(walk >= 0 && run >= 0, "The meadow character needs Walk and Run clips.");
    const auto &w = character.clips[walk], &r = character.clips[run];
    driver.configureGaits(bounds.height(), w.speedMps, w.duration(), r.speedMps, r.duration(), w.rightStrike);
    auto placeShowcase = [&] {
        driver.reset(glm::dvec2(meadow::pathX(-76.5), -76.5), 0, false);
        driver.setView(0., glm::radians(12.));
    };
    driver.reset(o.spawn, 0, o.demo);
    if (o.showcase) placeShowcase();
    character.activeClip = run;
    FootContact feet(character);
    MeadowFooting footing(character,feet,bounds.height(),w.stance,r.stance);
    auto idle = character.samplePose(walk, w.start);
    Character::mixPose(idle, character.samplePose(walk, w.start + float(w.duration() * w.rightStrike)), .5f);
    // Keep the relaxed arm carriage of the walk while the standing spine
    // and gaze return toward the character artist's neutral alignment.
    for (size_t i=0; i<idle.size(); ++i) {
        const auto& full=character.model.nodes[i].name;
        const auto colon=full.rfind(':');
        const auto joint=full.substr(colon==std::string::npos?0:colon+1);
        if (joint=="Spine1" || joint=="Spine2" || joint=="Neck" || joint=="Head")
            idle[i].rotation=shortestSlerp(character.rest[i].rotation,idle[i].rotation,.45f);
    }
    glfwSetWindowUserPointer(window, &driver);
    glfwSetScrollCallback(window, [](GLFWwindow *window, double, double delta) {
        static_cast<meadow::Controller *>(glfwGetWindowUserPointer(window))->zoom(delta);
    });
    glfwSetWindowTitle(window, "Lavender Meadow   |   WASD  Move      Shift  Run      Drag  Orbit      Scroll  Zoom");
    auto down = [&](int key){ return glfwGetKey(window, key) == GLFW_PRESS; };
    std::unique_ptr<meadow::Replay> replay;
    if (!o.replay.empty()) replay=std::make_unique<meadow::Replay>(o.replay);
    auto advanceTrack = [&](double duration) {
        if (replay) replay->advance(driver,duration);
        else driver.stepDemo(duration);
    };
    double elapsed = std::max(0., o.time);
    auto sampleGait = [&] {
        character.showPhase(driver.phase, walk, float(driver.runBlend), false, &idle, float(driver.movingWeight));
    };
    if ((o.demo || replay) && elapsed > 0) {
        // A still at an arbitrary time needs the same recent heel/toe
        // contacts as continuous playback. Older poses have left support.
        const double history = std::min(elapsed, 1.5);
        advanceTrack(elapsed-history);
        meadow::Frame warmup{};
        for (double left=history; left>1.e-9; left-=1./60.) {
            const double advance=std::min(left,1./60.);
            advanceTrack(advance);
            sampleGait();
            footing.place(character,warmup,driver,advance);
        }
    }
    if (!o.directed) driver.setView(glm::radians(double(o.yaw)), glm::radians(double(o.pitch)));
    bool wasDragging = false;
    bool bloom = o.bloom, ao = o.ao, reflections = o.reflections, soft = o.softShadows;
    std::array<bool,GLFW_KEY_LAST+1> held{};
    auto pressed = [&](int key) {
        const bool current = down(key);
        const bool edge = current && !held[key];
        held[key]=current;
        return edge;
    };
    double mouseX = 0, mouseY = 0, last = glfwGetTime(), benchmarkStart = last;
    int count = 0, intervalFrames = 0;
    double fpsStart = last, recoveryTime = 0.;
    int qualityLevel = 0;
    constexpr int widthCap[] = {1600, 1152, 800};
    constexpr int heightCap[] = {1000, 720, 500};
    const bool measure = offline && o.frames > 1 && o.framesDir.empty() && o.rawFrames.empty() && o.screenshot.empty();
    std::vector<double> frameTimes;
    if (measure) frameTimes.reserve(o.frames);
    std::unique_ptr<CaptureTarget> surface;
    while (!glfwWindowShouldClose(window)) {
        glfwPollEvents();
        const double now = glfwGetTime();
        const double dt = offline ? (count == 0 ? 0. : 1./o.fps) : std::clamp(now-last, 0., .20);
        last = now;
        int fbWidth = o.width, fbHeight = o.height;
        if (!offline) {
            glfwGetFramebufferSize(window, &fbWidth, &fbHeight);
            if (fbWidth < 1 || fbHeight < 1) { glfwWaitEvents(); continue; }
            if (down(GLFW_KEY_ESCAPE)) break;
            if (pressed(GLFW_KEY_R)) { driver.reset(o.spawn, 0, o.demo); footing.reset(); if (replay) replay->reset(); }
            if (pressed(GLFW_KEY_F)) { placeShowcase(); footing.reset(); }
            if (pressed(GLFW_KEY_B)) bloom = !bloom;
            if (pressed(GLFW_KEY_O)) ao = !ao;
            if (pressed(GLFW_KEY_M)) reflections = !reflections;
            if (pressed(GLFW_KEY_H)) soft = !soft;
            double x, y;
            glfwGetCursorPos(window, &x, &y);
            const bool dragging = glfwGetMouseButton(window, GLFW_MOUSE_BUTTON_LEFT) == GLFW_PRESS;
            if (dragging && wasDragging) driver.orbit((mouseX-x)*.0042, (y-mouseY)*.0034);
            driver.orbit((down(GLFW_KEY_LEFT)-down(GLFW_KEY_RIGHT))*1.65*dt,
                         (down(GLFW_KEY_UP)-down(GLFW_KEY_DOWN))*.8*dt);
            mouseX = x; mouseY = y; wasDragging = dragging;
        }
        if (o.demo || replay) advanceTrack(dt);
        else {
            meadow::Input input;
            input.forward = down(GLFW_KEY_W)-down(GLFW_KEY_S);
            input.right = down(GLFW_KEY_D)-down(GLFW_KEY_A);
            input.sprint = down(GLFW_KEY_LEFT_SHIFT) || down(GLFW_KEY_RIGHT_SHIFT);
            driver.step(dt,input);
        }
        elapsed += dt;
        sampleGait();
        const double scale = offline ? 1. : std::min({1., double(widthCap[qualityLevel])/fbWidth, double(heightCap[qualityLevel])/fbHeight});
        const int rw = std::max(1, int(fbWidth * scale)), rh = std::max(1,int(fbHeight * scale));
        if (!surface || surface->width != rw || surface->height != rh) {
            if (surface) surface->cleanup();
            surface = std::make_unique<CaptureTarget>(rw,rh,lens,bloomProgram);
        }
        surface->bloomEnabled = bloom;
        surface->aoEnabled = ao;
        auto f = scene.frame(driver.actorWorld,driver.eyeWorld,driver.targetWorld,elapsed,float(rw)/rh);
        f.reflections = reflections;
        f.softShadows = soft;
        const mat4 actor = footing.place(character,f,driver,dt);
        avatar.update(character, actor, f);
        scene.render(f,surface->msaa,rw,rh,[&](bool depth) {
            character.render(depth ? f.lightVP : f.vp, f.lightVP, actor, f.sun, f.eye, depth, true);
        });
        if (!offline) {
            surface->resolveImage();
            glBindFramebuffer(GL_DRAW_FRAMEBUFFER, 0);
            glBlitFramebuffer(0,0,rw,rh,0,0,fbWidth,fbHeight,GL_COLOR_BUFFER_BIT,GL_LINEAR);
            glfwSwapBuffers(window);
            ++intervalFrames;
            const double wall = glfwGetTime();
            if (wall-fpsStart>=.75) {
                const double interval=wall-fpsStart;
                const double fps=intervalFrames/interval;
                // Give a slower GPU a smaller shading target, with hysteresis so
                // the buffer does not keep changing size near a threshold.
                recoveryTime = fps>42. ? recoveryTime+interval : 0.;
                if (intervalFrames>1 && fps<22. && qualityLevel<2) ++qualityLevel;
                else if (recoveryTime>8. && qualityLevel>0) { --qualityLevel; recoveryTime=0.; }
                std::ostringstream title;
                title << "Lavender Meadow  |  " << std::fixed << std::setprecision(1)
                      << fps << " FPS  " << rw << "x" << rh << "  |  "
                      << "B Bloom " << (bloom?"on":"off") << "   O AO " << (ao?"on":"off")
                      << "   M Mirror " << (reflections?"on":"off") << "   H Soft shadows " << (soft?"on":"off")
                      << "   |   F Showcase";
                glfwSetWindowTitle(window,title.str().c_str());
                intervalFrames=0;
                fpsStart=wall;
            }
        } else if (rawFrames.is_open() || !o.framesDir.empty() || (count==0 && !o.screenshot.empty())) {
            auto pixels = surface->read();
            if (rawFrames.is_open()) {
                rawFrames.write(reinterpret_cast<const char *>(pixels.data()), std::streamsize(pixels.size()));
                require(bool(rawFrames), "Could not write RGB recording");
            }
            if (count==0 && !o.screenshot.empty()) writeFrame(o.screenshot,rw,rh,pixels);
            if (!o.framesDir.empty()) {
                std::ostringstream name;
                name << "frame_" << std::setfill('0') << std::setw(4) << count+1 << ".png";
                writeFrame(o.framesDir/name.str(),rw,rh,pixels);
            }
        } else surface->completeFrame();
        const auto error = glGetError();
        require(error == GL_NO_ERROR,"Meadow OpenGL error " + std::to_string(error));
        if (measure && count >= std::min(20,o.frames/4))
            frameTimes.push_back(1000.*(glfwGetTime()-now));
        if (count==0) { glFinish(); benchmarkStart=glfwGetTime(); }
        ++count;
        if (offline && count >= o.frames) break;
    }
    if (!frameTimes.empty()) {
        const double total=std::accumulate(frameTimes.begin(),frameTimes.end(),0.);
        std::sort(frameTimes.begin(),frameTimes.end());
        const size_t p95=static_cast<size_t>(std::ceil(.95*frameTimes.size()))-1;
        std::cerr << "Benchmark " << o.width << "x" << o.height
                  << ", " << frameTimes.size() << " warmed frames, mean FPS "
                  << 1000.*frameTimes.size()/total << ", p95 frame ms " << frameTimes[p95]
                  << ", max frame ms " << frameTimes.back()
                  << "; bloom=" << bloom << " ao=" << ao << " mirror=" << reflections
                  << " soft=" << soft << "\n";
    }
    if (rawFrames.is_open()) {
        rawFrames.close();
        require(!rawFrames.fail(), "Could not finish RGB recording");
    }
    if (surface) surface->cleanup();
    glDeleteProgram(lens);
    glDeleteProgram(bloomProgram);
    if (offline) {
        std::cerr << "Meadow: " << count << " frames, actor (" << driver.actorWorld.x << ", "
                  << driver.actorWorld.y << ", " << driver.actorWorld.z << "), travelled "
                  << driver.travelled << " m";
        if (count>1) std::cerr << ", " << (count-1)/(glfwGetTime()-benchmarkStart) << " fps";
        std::cerr << "\n";
    }
    glfwSetWindowUserPointer(window,nullptr);
}

int main(int argc, char **argv) {
    GLFWwindow *window = nullptr;
    try {
        Options o = options(argc, argv);
        fs::path binaryRoot = fs::absolute(argv[0]).parent_path();
        resourceRoot = fs::exists(binaryRoot.parent_path() / "shaders") ? binaryRoot.parent_path()
                                                                        : fs::path(PLAYER_DIRECTORY);
        const fs::path bundle = binaryRoot.parent_path() / "Resources";
        if (fs::exists(bundle / "shaders")) resourceRoot = bundle;
        if (o.model.empty())
            o.model = (fs::exists(resourceRoot / "Character.glb") ? resourceRoot : resourceRoot.parent_path()) / "Character.glb";
        bool offline = o.check || o.sequence || !o.screenshot.empty();
        if (!o.framesDir.empty())
            fs::create_directories(o.framesDir);
        require(glfwInit() != 0, "GLFW initialization failed");
        glfwWindowHint(GLFW_CONTEXT_VERSION_MAJOR, 3);
        glfwWindowHint(GLFW_CONTEXT_VERSION_MINOR, 3);
        glfwWindowHint(GLFW_OPENGL_FORWARD_COMPAT, GL_TRUE);
        glfwWindowHint(GLFW_OPENGL_PROFILE, GLFW_OPENGL_CORE_PROFILE);
        glfwWindowHint(GLFW_SAMPLES, o.meadow ? 0 : 4);
        glfwWindowHint(GLFW_VISIBLE, offline ? GL_FALSE : GL_TRUE);
        window = glfwCreateWindow(o.width, o.height, "Character", nullptr, nullptr);
        require(window != nullptr, "Could not create OpenGL window");
        glfwMakeContextCurrent(window);
        glfwSwapInterval(offline ? 0 : 1);
        require(gladLoadGL(glfwGetProcAddress) != 0, "GLAD initialization failed");
        std::cerr << "OpenGL " << glGetString(GL_VERSION) << " / " << glGetString(GL_RENDERER) << "\n";
        glEnable(GL_DEPTH_TEST);
        glEnable(GL_MULTISAMPLE);
        Character character;
        character.initialize(o.model, o.clip);
        const int walk = character.namedClip("Walk"), run = character.namedClip("Run");
        if (o.check) {
            int chosen = character.activeClip;
            for (size_t i = 0; i < std::max<size_t>(1, character.clips.size()); ++i) {
                character.activeClip = int(i);
                character.checkMotion();
            }
            character.activeClip = chosen;
        }
        Bounds bounds = character.playbackBounds();
        if (o.meadow) {
            playMeadow(window, character, bounds, o, offline);
            character.cleanup();
            glfwDestroyWindow(window);
            glfwTerminate();
            return 0;
        }
        Studio studio;
        std::unique_ptr<CaptureTarget> capture;
        if (offline)
            capture = std::make_unique<CaptureTarget>(o.width, o.height);
        Controls controls{glm::radians(o.yaw), glm::radians(o.pitch)};
        glfwSetWindowUserPointer(window, &controls);
        glfwSetScrollCallback(window, [](GLFWwindow *w, double, double amount) {
            auto &c = *static_cast<Controls *>(glfwGetWindowUserPointer(w));
            c.zoom = std::clamp(c.zoom * float(std::exp(-.10 * amount)), .30f, 3.8f);
        });
        Playback playback(character, o.time);
        FootContact feet(character);
        bool directed = o.directed;
        double last = glfwGetTime(), titleTime = last;
        bool switchedOffline = false;
        bool playing = true, rest = false;
        int frame = 0, titleFrames = 0;
        double benchmarkStart = 0.;
        std::array<bool, GLFW_KEY_LAST + 1> held{};
        auto pressed = [&](int key) {
            bool down = glfwGetKey(window, key) == GLFW_PRESS, result = down && !held[key];
            held[key] = down;
            return result;
        };
        auto down = [&](int key) { return glfwGetKey(window, key) == GLFW_PRESS; };
        while (!glfwWindowShouldClose(window)) {
            double now = glfwGetTime(), dt = std::clamp(now - last, 0., .1);
            last = now;
            if (!offline) {
                if (pressed(GLFW_KEY_C)) {
                    directed = !directed;
                }
                if (pressed(GLFW_KEY_ESCAPE))
                    glfwSetWindowShouldClose(window, 1);
                if (pressed(GLFW_KEY_SPACE))
                    playing = !playing;
                if (pressed(GLFW_KEY_B))
                    rest = !rest;
                if (pressed(GLFW_KEY_R)) {
                    playback.select(walk);
                    playback.phase = playback.travel = 0;
                    feet.offset = glm::dvec2(0);
                    feet.last.clear();
                    directed = o.directed;
                    playback.blend = 1;
                    playing = true;
                    rest = false;
                    controls = Controls{glm::radians(o.yaw), glm::radians(o.pitch)};
                }
                if (!character.clips.empty()) {
                    int selected = -1;
                    if (pressed(GLFW_KEY_1))
                        selected = walk;
                    if (pressed(GLFW_KEY_2))
                        selected = run;
                    int change = int(pressed(GLFW_KEY_RIGHT_BRACKET)) - int(pressed(GLFW_KEY_LEFT_BRACKET));
                    if (change) {
                        int n = int(character.clips.size());
                        selected = (character.activeClip + change + n) % n;
                    }
                    if (selected >= 0) {
                        playback.select(selected);
                        if (!playing)
                            playback.blend = 1;
                        rest = false;
                    }
                }
                if (down(GLFW_KEY_RIGHT) || down(GLFW_KEY_LEFT) || down(GLFW_KEY_A) ||
                    down(GLFW_KEY_D) || down(GLFW_KEY_UP) || down(GLFW_KEY_DOWN))
                    directed = false;
                controls.yaw += float(dt) * (int(down(GLFW_KEY_RIGHT) || down(GLFW_KEY_D)) -
                                             int(down(GLFW_KEY_LEFT) || down(GLFW_KEY_A)));
                controls.pitch += float(dt) * .8f * (int(down(GLFW_KEY_UP)) - int(down(GLFW_KEY_DOWN)));
                controls.zoom *= std::exp(float(dt) * (int(down(GLFW_KEY_S)) - int(down(GLFW_KEY_W))));
                controls.pan += float(dt) * .4f * (int(down(GLFW_KEY_E)) - int(down(GLFW_KEY_Q)));
                double x, y;
                glfwGetCursorPos(window, &x, &y);
                bool drag = glfwGetMouseButton(window, GLFW_MOUSE_BUTTON_LEFT) == GLFW_PRESS;
                if (drag && controls.dragging) {
                    if (std::abs(x-controls.mouseX)+std::abs(y-controls.mouseY) > 0) directed = false;
                    controls.yaw -= float(x - controls.mouseX) * .006f;
                    controls.pitch += float(y - controls.mouseY) * .005f;
                }
                controls.dragging = drag;
                controls.mouseX = x;
                controls.mouseY = y;
                controls.pitch = std::clamp(controls.pitch, -.32f, 1.25f);
                controls.zoom = std::clamp(controls.zoom, .30f, 3.8f);
                controls.pan = std::clamp(controls.pan, -.70f, .70f);
                if (playing && !rest) {
                    playback.advance(dt);
                }
            } else {
                const double t = frame / o.fps;
                const double step = frame > 0 ? 1. / o.fps : 0.;
                if (o.switchAt >= 0 && !switchedOffline && t >= o.switchAt) {
                    const double oldStep = std::clamp(o.switchAt - (t - step), 0., step);
                    playback.advance(oldStep);
                    playback.select(character.activeClip == walk ? run : walk);
                    switchedOffline = true;
                    playback.advance(step - oldStep);
                } else
                    playback.advance(step);
            }
            character.showPhase(playback.phase, playback.from, float(playback.weight()), rest);
            int w = o.width, height = o.height;
            if (!offline)
                glfwGetFramebufferSize(window, &w, &height);
            if (w <= 0 || height <= 0) {
                glfwWaitEvents();
                continue;
            }
            const float h = bounds.height();
            const vec3 actorPosition = feet.translation(playback, bounds.low.y, rest);
            vec3 center = bounds.center() + vec3(actorPosition.x, 0, actorPosition.z);
            center.y += controls.pan * h;
            float aspect = float(w) / height;
            if (directed) {
                controls.yaw = glm::radians(-70.f);
                controls.pitch = glm::radians(7.f);
            }
            if (o.travelShot || directed) {
                // A fixed-angle dolly lets the character travel through the shot
                // without letting the camera motion obscure individual footfalls.
                float halfSpan = (directed ? .17f : .29f) * std::min(aspect, 1.65f) * h;
                float progression = float(playback.travel) / h;
                vec3 screenRight(std::cos(controls.yaw), 0.f, -std::sin(controls.yaw));
                center -= screenRight * std::sin(controls.yaw) * halfSpan *
                          std::tanh(1.2f - .38f * progression);
            }
            float verticalHalf = glm::radians(35.f) * .5f;
            float fitHalf = std::max(h * .5f, (bounds.high.x - bounds.low.x) * .5f / aspect);
            float distance = fitHalf / std::tan(verticalHalf) * 1.17f * controls.zoom;
            vec3 eye = center + distance * vec3(std::sin(controls.yaw) * std::cos(controls.pitch),
                                                std::sin(controls.pitch),
                                                std::cos(controls.yaw) * std::cos(controls.pitch));
            mat4 vp = glm::perspective(verticalHalf * 2.f, aspect, h * .014f, h * 40.f) *
                      glm::lookAt(eye, center, vec3(0, 1, 0));
            studio.render(character, bounds, vp, eye, offline ? capture->msaa : 0, w, height, actorPosition);
            if (offline && (!o.framesDir.empty() || (!o.screenshot.empty() && frame == 0))) {
                auto pixels = capture->read();
                if (!o.screenshot.empty() && frame == 0)
                    writeFrame(o.screenshot, w, height, pixels);
                if (!o.framesDir.empty()) {
                    std::ostringstream name;
                    name << "frame_" << std::setfill('0') << std::setw(4) << frame + 1 << ".png";
                    writeFrame(o.framesDir / name.str(), w, height, pixels);
                }
            } else if (offline) {
                capture->completeFrame();
            }
            if (!offline) {
                glfwSwapBuffers(window);
                ++titleFrames;
                if (now - titleTime >= .5 || frame == 0) {
                    std::ostringstream t;
                    t << "Character  |  ";
                    if (rest)
                        t << "Rest pose";
                    else if (!character.clips.empty())
                        t << character.model.animations[character.activeClip].name;
                    else
                        t << "Model";
                    if (!playing)
                        t << " (paused)";
                    if (now - titleTime > .1)
                        t << "  |  " << std::fixed << std::setprecision(0) << titleFrames / (now - titleTime)
                          << " FPS";
                    t << "  |  1 Walk   2 Run   Space Pause   Drag Orbit";
                    glfwSetWindowTitle(window, t.str().c_str());
                    titleFrames = 0;
                    titleTime = now;
                }
            }
            if (offline && o.sequence && frame == 0) {
                glFinish();
                benchmarkStart = glfwGetTime();
            }
            auto error = glGetError();
            require(error == GL_NO_ERROR, "OpenGL error " + std::to_string(error));
            glfwPollEvents();
            ++frame;
            if (offline && frame >= o.frames)
                break;
        }
        if (offline && o.sequence && frame > 1) {
            glFinish();
            double duration = glfwGetTime() - benchmarkStart;
            std::cerr << "Offscreen throughput including any requested captures: " << (frame - 1) / duration
                      << " fps at " << o.width << "x" << o.height << " (" << frame - 1 << " timed frames).\n";
        }
        if (capture)
            capture->cleanup();
        studio.cleanup();
        character.cleanup();
        glfwDestroyWindow(window);
        glfwTerminate();
        std::cerr << "Rendered " << frame << " frame(s).\n";
        return 0;
    } catch (const std::exception &e) {
        std::cerr << "Character player: " << e.what() << "\n";
        if (window)
            glfwDestroyWindow(window);
        glfwTerminate();
        return 1;
    }
}
