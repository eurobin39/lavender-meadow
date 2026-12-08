#pragma once
#include "meadow_sculpture.hpp"
// The shipped character has one indexed triangle primitive and one UV material.
// Leaves keep their topology while bounds are refitted after the feet solve.
class MeadowAvatarRay {
    struct Node { int first = -1, count = 0, right = 0, escape = 0; };
    std::vector<Node> tree;
    std::vector<glm::uvec4> triangles;
    std::vector<glm::vec4> nodeTexels, positionTexels;
    GLuint buffers[4]{}, textures[4]{}, emptyBuffer{}, emptyTextures[2]{};
    bool available = true;
    static constexpr int leafSize = 8;

    int subdivide(int begin, int end, const std::vector<vec3> &v) {
        const int node = int(tree.size());
        tree.emplace_back();
        if (end - begin <= leafSize) {
            tree[node].first = begin;
            tree[node].count = end - begin;
        } else {
            auto center = [&](const glm::uvec4 &t) { return (v[t.x] + v[t.y] + v[t.z]) / 3.f; };
            vec3 low = center(triangles[begin]), high = low;
            for (int i = begin + 1; i < end; ++i) {
                const vec3 c = center(triangles[i]);
                low = glm::min(low, c);
                high = glm::max(high, c);
            }
            const vec3 span = high - low;
            int axis = span.y > span.x ? 1 : 0;
            if (span.z > span[axis]) axis = 2;
            const int mid = begin + (end - begin) / 2;
            std::nth_element(triangles.begin() + begin, triangles.begin() + mid, triangles.begin() + end,
                [&](const glm::uvec4 &a, const glm::uvec4 &b) { return center(a)[axis] < center(b)[axis]; });
            subdivide(begin, mid, v);
            const int right = subdivide(mid, end, v);
            tree[node].right = right;
        }
        tree[node].escape = int(tree.size());
        return node;
    }
    void upload(int slot, GLenum format, size_t bytes, const void *data, GLenum usage) {
        glBindBuffer(GL_TEXTURE_BUFFER, buffers[slot]);
        glBufferData(GL_TEXTURE_BUFFER, GLsizeiptr(bytes), data, usage);
        glBindTexture(GL_TEXTURE_BUFFER, textures[slot]);
        glTexBuffer(GL_TEXTURE_BUFFER, format, buffers[slot]);
    }
    void prepare(const Primitive &mesh, const std::vector<vec3> &v) {
        const size_t count = mesh.indexed ? mesh.rayIndices.size() : v.size();
        if (!count || count % 3 || mesh.mode != GL_TRIANGLES) { available = false; return; }
        for (size_t i = 0; i < count; i += 3) {
            auto index = [&](size_t j) { return mesh.indexed ? mesh.rayIndices[j] : uint32_t(j); };
            triangles.emplace_back(index(i), index(i+1), index(i+2), 0);
        }
        subdivide(0, int(triangles.size()), v);
        GLint limit = 0;
        glGetIntegerv(GL_MAX_TEXTURE_BUFFER_SIZE, &limit);
        if (std::max({tree.size()*2, triangles.size(), v.size()}) > size_t(limit)) {
            available = false;
            return;
        }
        nodeTexels.resize(tree.size()*2);
        positionTexels.resize(v.size());
        glGenBuffers(4, buffers);
        glGenTextures(4, textures);
        upload(1, GL_RGBA32UI, triangles.size()*sizeof(triangles[0]), triangles.data(), GL_STATIC_DRAW);
        std::vector<glm::vec2> defaults;
        if (mesh.rayUV.empty()) defaults.assign(v.size(), glm::vec2(0));
        const auto &uv = mesh.rayUV.empty() ? defaults : mesh.rayUV;
        upload(3, GL_RG32F, uv.size()*sizeof(uv[0]), uv.data(), GL_STATIC_DRAW);
    }
    void refit(const std::vector<vec3> &v) {
        for (size_t i = 0; i < v.size(); ++i) positionTexels[i] = vec4(v[i], 1);
        for (int i = int(tree.size())-1; i >= 0; --i) {
            const auto &n = tree[i];
            vec3 low, high;
            if (n.first < 0) {
                low = glm::min(vec3(nodeTexels[(i+1)*2]), vec3(nodeTexels[n.right*2]));
                high = glm::max(vec3(nodeTexels[(i+1)*2+1]), vec3(nodeTexels[n.right*2+1]));
            } else {
                low = high = v[triangles[n.first].x];
                for (int j = n.first; j < n.first+n.count; ++j) {
                    const auto &t = triangles[j];
                    low = glm::min(low, glm::min(v[t.x], glm::min(v[t.y], v[t.z])));
                    high = glm::max(high, glm::max(v[t.x], glm::max(v[t.y], v[t.z])));
                }
                low -= vec3(.00002f);
                high += vec3(.00002f);
            }
            nodeTexels[i*2] = vec4(low, float(n.first));
            nodeTexels[i*2+1] = vec4(high, float(n.first < 0 ? n.escape : n.count));
        }
        upload(0, GL_RGBA32F, nodeTexels.size()*sizeof(nodeTexels[0]), nodeTexels.data(), GL_STREAM_DRAW);
        upload(2, GL_RGBA32F, positionTexels.size()*sizeof(positionTexels[0]), positionTexels.data(), GL_STREAM_DRAW);
    }
public:
    MeadowAvatarRay() {
        // Drivers validate all active sampler types even with the node count at zero.
        const GLuint zero[4]{};
        glGenBuffers(1, &emptyBuffer);
        glBindBuffer(GL_TEXTURE_BUFFER, emptyBuffer);
        glBufferData(GL_TEXTURE_BUFFER, sizeof(zero), zero, GL_STATIC_DRAW);
        glGenTextures(2, emptyTextures);
        for (int i = 0; i < 2; ++i) {
            glBindTexture(GL_TEXTURE_BUFFER, emptyTextures[i]);
            glTexBuffer(GL_TEXTURE_BUFFER, i == 0 ? GL_RGBA32F : GL_RGBA32UI, emptyBuffer);
        }
    }
    ~MeadowAvatarRay() {
        glDeleteTextures(2, emptyTextures);
        glDeleteBuffers(1, &emptyBuffer);
        glDeleteTextures(4, textures);
        glDeleteBuffers(4, buffers);
    }
    void update(const Character &character, const mat4 &actor, meadow::Frame &frame) {
        auto &a = frame.avatarRay;
        a.nodes = a.positions = a.uvs = emptyTextures[0];
        a.triangles = emptyTextures[1];
        a.baseMap = character.whiteTexture;
        if (!available || !frame.reflections || character.primitives.size() != 1) return;
        const glm::dvec2 landmark = meadow::sculptureXZ();
        if (glm::distance(glm::dvec2(frame.actorWorld.x,frame.actorWorld.z), landmark) > 24.) return;
        const auto &mesh = character.primitives.front();
        auto v = character.cpuPositions(mesh);
        if (tree.empty()) prepare(mesh, v);
        if (!available) return;
        refit(v);
        a.nodes = textures[0]; a.triangles = textures[1]; a.positions = textures[2]; a.uvs = textures[3];
        a.nodeCount = GLint(tree.size());
        a.toLocal = glm::inverse(actor);
        a.baseMap = character.whiteTexture;
        if (mesh.material >= 0) {
            const auto &m = character.model.materials.at(mesh.material);
            const auto &pbr = m.pbrMetallicRoughness;
            for (size_t i = 0; i < std::min<size_t>(4, pbr.baseColorFactor.size()); ++i)
                a.baseColor[int(i)] = float(pbr.baseColorFactor[i]);
            if (pbr.baseColorTexture.index >= 0) a.baseMap = character.textures.at(pbr.baseColorTexture.index);
            if (m.alphaMode == "MASK") a.alphaCutoff = float(m.alphaCutoff);
        }
    }
};
