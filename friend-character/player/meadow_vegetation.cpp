#include "meadow_vegetation.hpp"
#include "meadow_common.hpp"
#include "meadow_sculpture.hpp"
#include "meadow_planting.hpp"
#include "meadow_terrain.hpp"
#include <glm/gtc/type_ptr.hpp>
#include <algorithm>
#include <array>
#include <cmath>
#include <chrono>
#include <future>
#include <cstdint>
#include <fstream>
#include <limits>
#include <stdexcept>
#include <vector>

namespace meadow {
namespace {
constexpr int speciesCount = 10;
constexpr int native = 0, impostor = 1, shadows = 2;
constexpr double tau = 6.283185307179586;
struct Instance {
    float x, y, z, scale, sine, cosine, tint, seed, slopeX, slopeZ;
};
struct Specimen {
    GLuint texture{}, vertices{}, indices{};
    std::array<GLuint, 3> vao{}, streams{};
    std::array<std::vector<Instance>, 3> locations;
    int indexCount{}, visibleNatives{};
    float low{}, high{}, radius{};
    float nativeStart{}, nativeEnd{}, range{};
};

uint64_t mixBits(uint64_t a) {
    a ^= a >> 30;
    a *= UINT64_C(0xbf58476d1ce4e5b9);
    a ^= a >> 27;
    a *= UINT64_C(0x94d049bb133111eb);
    return a ^ (a >> 31);
}
uint64_t cellKey(int64_t x, int64_t z, int salt) {
    return mixBits(uint64_t(x) * UINT64_C(0x9e3779b97f4a7c15) ^ uint64_t(z) * UINT64_C(0x632be59bd9b4e019) ^
                   uint64_t(salt));
}
float unit(uint64_t key, int sample) {
    return float(mixBits(key + uint64_t(sample) * UINT64_C(0x9e3779b97f4a7c15)) >> 40) / 16777216.f;
}
void attribute(GLuint slot, int size, GLenum type, bool normalized, int stride, int offset, int divisor = 0) {
    glEnableVertexAttribArray(slot);
    glVertexAttribPointer(slot, size, type, normalized ? GL_TRUE : GL_FALSE, stride,
                          reinterpret_cast<const void *>(static_cast<intptr_t>(offset)));
    glVertexAttribDivisor(slot, divisor);
}
template <class T> void readFile(std::istream &source, T *out, std::size_t count) {
    source.read(reinterpret_cast<char *>(out), static_cast<std::streamsize>(count * sizeof(T)));
    if (!source)
        throw std::runtime_error("Incomplete vegetation mesh pack");
}
struct Rect {
    double x0, x1, z0, z1;
};

struct Range {
    float start, end, far;
};
Range rangeFor(int type) {
    if (type < 3)
        return {2.45f, 3.75f, 58.f};
    if ((type >= 3 && type <= 5) || type == 9)
        return {3.2f, 5.f, 15.f};
    return {2.9f, 4.15f, 24.f};
}
using Groups = std::array<std::vector<Instance>, 3>;
struct Sowing {
    glm::dvec2 base, actor, eye;
    std::array<Groups, speciesCount> locations;
};
// Placement and ground queries have no graphics state. A worker prepares the
// next overlapping patch while the render thread keeps using the present one.
struct Sower {
    glm::dvec2 lastActor, lastEye, base;
    std::array<Groups, speciesCount> locations;
    std::vector<glm::vec2> slopeCache;
    long long slopeX{}, slopeZ{};
    int slopeWidth{};
    double distance(double x, double z) const {
        return std::min(std::hypot(x - lastEye.x, z - lastEye.y),
                        std::hypot(x - lastActor.x, z - lastActor.y));
    }
    void plant(int type, double x, double z, float scale, uint64_t key) {
        const Range limits = rangeFor(type);
        const float d = static_cast<float>(distance(x, z));
        if (d > limits.far + 2.f)
            return;
        const double a = tau * unit(key, 11);
        const float ground = static_cast<float>(height(x, z));
        const auto cx = static_cast<long long>(std::floor(x / 2)),
                   cz = static_cast<long long>(std::floor(z / 2));
        auto &gradient = slopeCache[static_cast<std::size_t>((cz - slopeZ) * slopeWidth + (cx - slopeX))];
        if (!std::isfinite(gradient.x)) {
            const auto n = normal(2. * cx + 1., 2. * cz + 1.);
            gradient = glm::vec2(-n.x / n.y, -n.z / n.y);
        }
        Instance p{
            float(x - base.x),  ground - .011f * scale, float(z - base.y), scale,      float(std::sin(a)),
            float(std::cos(a)), unit(key, 12),          unit(key, 13),     gradient.x, gradient.y};
        if (d < limits.end + 1.6f)
            locations[type][native].push_back(p);
        if (d > limits.start - 1.6f)
            locations[type][impostor].push_back(p);
        if (type < 3 && std::hypot(x - lastActor.x, z - lastActor.y) < 14.)
            locations[type][shadows].push_back(p);
    }
    Rect region(double radius) const {
        return {std::min(lastActor.x, lastEye.x) - radius, std::max(lastActor.x, lastEye.x) + radius,
                std::min(lastActor.y, lastEye.y) - radius, std::max(lastActor.y, lastEye.y) + radius};
    }
    void lavender() {
        auto area = region(60);
        // Stands share the terrain's curved contour coordinates. Jitter remains
        // inside each row, keeping a visible sunlit furrow between neighboring rows.
        constexpr double along = .388;
        for (int64_t j = int64_t(std::floor(area.z0 / along)); j <= int64_t(std::ceil(area.z1 / along));
             ++j) {
            const double z0 = j * along, warp = lavenderWarp(z0);
            const int64_t first = int64_t(std::floor((area.x0 + warp) / lavenderSpacing)) - 1;
            const int64_t last = int64_t(std::ceil((area.x1 + warp) / lavenderSpacing)) + 1;
            for (int64_t row = first; row <= last; ++row) {
                const auto key = cellKey(row, j, 140);
                const double z = z0 + along * (unit(cellKey(row, 0, 4), 2) + .32 * (unit(key, 1) - .5));
                const double x = (row + .5) * lavenderSpacing - lavenderWarp(z) + .095 * (unit(key, 2) - .5);
                if (distance(x, z) > 60.)
                    continue;
                const float parcel = lavenderField(x, z);
                if (unit(key, 3) > .978 * parcel)
                    continue;
                const float path = trail(x, z);
                if (path > .42f || unit(key, 4) < lavenderSmooth(.015, .42, path))
                    continue;
                // Cultivar mostly follows its planted row, with small intergrowth.
                int type = int(unit(cellKey(row, 0, 78), 1) * 3);
                if (unit(key, 5) < .22)
                    type = int(3 * unit(key, 6));
                float scale = (.82f + .36f * unit(key, 7)) * (.85f + .15f * parcel);
                plant(type, x, z, scale, key);
            }
        }
    }
    void grasses() {
        const auto area = region(17);
        constexpr double spacing = .223;
        for (int64_t i = int64_t(std::floor(area.x0 / spacing)); i <= int64_t(std::ceil(area.x1 / spacing));
             ++i)
            for (int64_t j = int64_t(std::floor(area.z0 / spacing));
                 j <= int64_t(std::ceil(area.z1 / spacing)); ++j) {
                const auto key = cellKey(i, j, 243);
                const double x = (i + unit(key, 1)) * spacing, z = (j + unit(key, 2)) * spacing;
                const double d = distance(x, z);
                if (d > 17.)
                    continue;
                float path = trail(x, z), rows = lavenderRows(x, z);
                float occupation = (1.f - lavenderSmooth(.08, .84, path)) * (1.f - .52f * rows);
                if (unit(key, 3) > occupation)
                    continue;
                const float patch = float(.5 + .5 * std::sin(.73 * x + .4 * std::sin(z * .69) + .59 * z));
                float pick = unit(key, 4);
                const int type = pick < .25f ? 9 : pick < .57 ? 3 : pick < .87f + .07f * patch ? 4 : 5;
                float scale = (.72f + .61f * unit(key, 5)) * (.76f + .27f * patch) * (1.f - .51f * path);
                plant(type, x, z, scale, key);
            }
    }
    void flowers() {
        const auto area = region(26);
        constexpr double width = 2.15;
        for (int64_t i = int64_t(std::floor(area.x0 / width)); i <= int64_t(std::ceil(area.x1 / width)); ++i)
            for (int64_t j = int64_t(std::floor(area.z0 / width)); j <= int64_t(std::ceil(area.z1 / width));
                 ++j) {
                const auto island = cellKey(i, j, 426);
                const double cx = (i + unit(island, 1)) * width, cz = (j + unit(island, 2)) * width;
                const float parcel = lavenderField(cx, cz), path = trail(cx, cz);
                const float threshold = .48f - .11f * parcel + .16f * lavenderSmooth(.02, .4, path);
                if (unit(island, 3) > threshold)
                    continue;
                const float pick = unit(island, 4);
                const int type = pick < .49 ? 6 : pick < .86 ? 7 : 8;
                const int n = 3 + int(unit(island, 5) * 11);
                const double axis = tau * unit(island, 6);
                for (int k = 0; k < n; ++k) {
                    const auto key = mixBits(island + uint64_t(k));
                    const double theta = tau * unit(key, 1);
                    const double a = .65 * std::sqrt(unit(key, 2)) * std::cos(theta),
                                 b = .38 * std::sqrt(unit(key, 2)) * std::sin(theta);
                    const double x = cx + a * std::cos(axis) - b * std::sin(axis),
                                 z = cz + a * std::sin(axis) + b * std::cos(axis);
                    if (distance(x, z) > 26 || trail(x, z) > .5 || unit(key, 3) < lavenderRows(x, z) * .89)
                        continue;
                    plant(type, x, z, (type == 7 ? 1.13f : .84f) * (.75f + .54f * unit(key, 4)), key);
                }
            }
    }
    void verges() {
        // Small perennial seed colonies gather together along the loose soil
        // of the track margin. Neighboring stretches alternate between bare,
        // mostly white and mostly ochre, preserving long quieter intervals.
        const auto area = region(26);
        for (int side : {-1, 1})
            for (long long i = static_cast<long long>(std::floor(area.z0 / 2.1));
                 i <= static_cast<long long>(std::ceil(area.z1 / 2.1)); ++i) {
                const auto patch = cellKey(side, i, 3353);
                if (unit(patch, 1) < .34f)
                    continue;
                const double patchZ = (i + unit(patch, 2)) * 2.1;
                double outer = .80;
                while (outer < 4.2 && trail(pathX(patchZ) + side * outer, patchZ) > .20f)
                    outer += .16;
                int n = 6 + int(unit(patch, 4) * 10);
                const int type = unit(patch, 5) < .51 ? 6 : 7;
                for (int j = 0; j < n; ++j) {
                    auto k = mixBits(patch + uint64_t(j));
                    double z = patchZ + (unit(k, 1) - .5) * 1.12,
                           x = pathX(z) + side * (outer + .1 + .44 * unit(k, 2));
                    if (distance(x, z) > 25. || trail(x, z) > .43 || unit(k, 3) < lavenderRows(x, z) * .64)
                        continue;
                    plant(type, x, z, (type == 7 ? 1.24f : .89f) * (.72f + .49f * unit(k, 4)), k);
                }
            }
    }
    Sowing generate(glm::dvec2 a, glm::dvec2 e) {
        lastActor = a;
        lastEye = e;
        base = glm::floor(a);
        auto area = region(62);
        slopeX = static_cast<long long>(std::floor(area.x0 / 2));
        slopeZ = static_cast<long long>(std::floor(area.z0 / 2));
        slopeWidth = static_cast<int>(std::ceil(area.x1 / 2) - slopeX) + 1;
        const int rows = static_cast<int>(std::ceil(area.z1 / 2) - slopeZ) + 1;
        slopeCache.assign(std::size_t(rows) * slopeWidth,
                          glm::vec2(std::numeric_limits<float>::quiet_NaN(), 0));
        lavender();
        grasses();
        flowers();
        verges();
        return {base, lastActor, lastEye, std::move(locations)};
    }
};

} // namespace

struct Vegetation::Impl {
    std::array<Specimen, speciesCount> plants;
    GLuint shader{}, atlas{}, white{}, dummyDepth{}, quad{}, quadIndices{};

    glm::dvec2 base{0}, lastActor{1e20}, lastEye{1e20};
    glm::dvec3 culledEye{1e20}, culledActor{1e20};
    glm::vec3 culledAim{};
    float culledAspect{};
    std::vector<Instance> visible;
    std::future<Sowing> pending;
    bool hasPatch = false;
    GLint vp, light, eye, actor, sun, offset, windPhase, time, bounds, lod, species, mode, hasTexture,
        depthOnly;
    explicit Impl(const std::filesystem::path &root) {
        const auto directory = root / "assets" / "vegetation";
        shader = program(root, "meadow_plants");
        auto locate = [&](const char *name) { return glGetUniformLocation(shader, name); };
        vp = locate("vp");
        light = locate("lightVP");
        eye = locate("eye");
        actor = locate("actor");
        sun = locate("sun");
        offset = locate("originOffset");
        windPhase = locate("windPhase");
        time = locate("time");
        bounds = locate("bounds");
        lod = locate("lod");
        species = locate("species");
        mode = locate("mode");
        hasTexture = locate("hasTexture");
        depthOnly = locate("depthOnly");
        glUseProgram(shader);
        glUniform1i(locate("botanical"), 0);
        glUniform1i(locate("impostors"), 1);
        glUniform1i(locate("shadowMap"), 2);
        const uint8_t solid[]{255, 255, 255, 255};
        glGenTextures(1, &white);
        glBindTexture(GL_TEXTURE_2D, white);
        glTexImage2D(GL_TEXTURE_2D, 0, GL_RGBA8, 1, 1, 0, GL_RGBA, GL_UNSIGNED_BYTE, solid);
        glTexParameteri(GL_TEXTURE_2D, GL_TEXTURE_MIN_FILTER, GL_NEAREST);
        glGenTextures(1, &dummyDepth);
        glBindTexture(GL_TEXTURE_2D, dummyDepth);
        const float one = 1.;
        glTexImage2D(GL_TEXTURE_2D, 0, GL_DEPTH_COMPONENT24, 1, 1, 0, GL_DEPTH_COMPONENT, GL_FLOAT, &one);
        glTexParameteri(GL_TEXTURE_2D, GL_TEXTURE_MIN_FILTER, GL_NEAREST);
        glTexParameteri(GL_TEXTURE_2D, GL_TEXTURE_COMPARE_MODE, GL_COMPARE_REF_TO_TEXTURE);
        atlas = texture(directory / "botany_atlas.png", true, false);
        // Vertical cards are silhouettes rendered from the very same 3D foliage.
        const float corners[]{-.5f, 0, 0, .5f, 0, 0, -.5f, 1, 0, .5f, 1, 0};
        const unsigned order[]{0, 1, 2, 2, 1, 3};
        glGenBuffers(1, &quad);
        glBindBuffer(GL_ARRAY_BUFFER, quad);
        glBufferData(GL_ARRAY_BUFFER, sizeof(corners), corners, GL_STATIC_DRAW);
        glGenBuffers(1, &quadIndices);
        glBindBuffer(GL_ARRAY_BUFFER, quadIndices);
        glBufferData(GL_ARRAY_BUFFER, sizeof(order), order, GL_STATIC_DRAW);
        std::ifstream input(directory / "botany.mesh", std::ios::binary);
        char magic[4];
        uint32_t count;
        readFile(input, magic, 4);
        readFile(input, &count, 1);
        if (std::string(magic, 4) != "BTY2" || count != plants.size())
            throw std::runtime_error("Unknown vegetation mesh pack");
        for (int i = 0; i < speciesCount; ++i) {
            Specimen &mesh = plants[i];
            char name[24], image[32];
            uint32_t nv, ni;
            readFile(input, name, 24);
            readFile(input, image, 32);
            readFile(input, &mesh.low, 1);
            readFile(input, &mesh.high, 1);
            readFile(input, &mesh.radius, 1);
            readFile(input, &nv, 1);
            readFile(input, &ni, 1);
            if (nv > 100000 || ni > 1000000)
                throw std::runtime_error("Invalid vegetation mesh length");
            std::vector<uint8_t> v(nv * 28);
            std::vector<uint32_t> indices(ni);
            readFile(input, v.data(), v.size());
            readFile(input, indices.data(), indices.size());
            mesh.indexCount = static_cast<int>(ni);
            if (image[0])
                mesh.texture = texture(directory / std::string(image), true, false);
            const Range limits = rangeFor(i);
            mesh.nativeStart = limits.start;
            mesh.nativeEnd = limits.end;
            mesh.range = limits.far;
            glGenBuffers(1, &mesh.vertices);
            glBindBuffer(GL_ARRAY_BUFFER, mesh.vertices);
            glBufferData(GL_ARRAY_BUFFER, v.size(), v.data(), GL_STATIC_DRAW);
            glGenBuffers(1, &mesh.indices);
            glBindBuffer(GL_ARRAY_BUFFER, mesh.indices);
            glBufferData(GL_ARRAY_BUFFER, indices.size() * 4, indices.data(), GL_STATIC_DRAW);
            glGenVertexArrays(3, mesh.vao.data());
            glGenBuffers(3, mesh.streams.data());
            for (int level = 0; level < 3; ++level) {
                glBindVertexArray(mesh.vao[level]);
                glBindBuffer(GL_ARRAY_BUFFER, level == native ? mesh.vertices : quad);
                if (level == native) {
                    attribute(0, 3, GL_FLOAT, false, 28, 0);
                    attribute(1, 3, GL_SHORT, true, 28, 12);
                    attribute(2, 2, GL_UNSIGNED_SHORT, true, 28, 18);
                    attribute(3, 3, GL_UNSIGNED_BYTE, true, 28, 22);
                } else
                    attribute(0, 3, GL_FLOAT, false, 12, 0);
                glBindBuffer(GL_ELEMENT_ARRAY_BUFFER, level == native ? mesh.indices : quadIndices);
                glBindBuffer(GL_ARRAY_BUFFER, mesh.streams[level]);
                attribute(4, 4, GL_FLOAT, false, sizeof(Instance), 0, 1);
                attribute(5, 4, GL_FLOAT, false, sizeof(Instance), 16, 1);
                attribute(6, 2, GL_FLOAT, false, sizeof(Instance), 32, 1);
            }
        }
        glBindVertexArray(0);
    }
    ~Impl() {
        for (auto &m : plants) {
            glDeleteBuffers(3, m.streams.data());
            glDeleteVertexArrays(3, m.vao.data());
            glDeleteBuffers(1, &m.vertices);
            glDeleteBuffers(1, &m.indices);
            if (m.texture)
                glDeleteTextures(1, &m.texture);
        }
        glDeleteTextures(1, &atlas);
        glDeleteTextures(1, &white);
        glDeleteTextures(1, &dummyDepth);
        glDeleteBuffers(1, &quad);
        glDeleteBuffers(1, &quadIndices);
        glDeleteProgram(shader);
    }
    void cullNative(const Frame &f, bool force) {
        const glm::vec3 aim(-f.view[0][2], -f.view[1][2], -f.view[2][2]);
        if (!force && glm::length(f.eyeWorld - culledEye) < .14 &&
            glm::length(f.actorWorld - culledActor) < .14 && glm::dot(aim, culledAim) > .9994f &&
            std::abs(culledAspect - f.aspect) < .015f)
            return;
        culledEye = f.eyeWorld;
        culledActor = f.actorWorld;
        culledAim = aim;
        culledAspect = f.aspect;
        const glm::vec3 translation(float(base.x - f.origin.x), 0, float(base.y - f.origin.y));
        for (auto &m : plants) {
            visible.clear();
            for (const auto &item : m.locations[native]) {
                const glm::vec3 pos = glm::vec3(item.x, item.y, item.z) + translation;
                const auto xz = glm::vec2(pos.x, pos.z);
                if (std::min(glm::length(xz - glm::vec2(f.actor.x, f.actor.z)),
                             glm::length(xz - glm::vec2(f.eye.x, f.eye.z))) > m.nativeEnd + .20f)
                    continue;
                const float radius = item.scale * (m.radius * 1.15f + .4f * (m.high - m.low)) + .27f;
                const auto camera =
                    f.view * glm::vec4(pos + glm::vec3(0, item.scale * .5f * (m.high + m.low), 0), 1.);
                const float depth = -camera.z;
                if (depth < -radius || std::abs(camera.x) > depth / f.projection[0][0] + radius * 1.65f ||
                    std::abs(camera.y) > depth / f.projection[1][1] + radius * 1.65f)
                    continue;
                visible.push_back(item);
            }
            m.visibleNatives = static_cast<int>(visible.size());
            if (!visible.empty()) {
                glBindBuffer(GL_ARRAY_BUFFER, m.streams[native]);
                glBufferData(GL_ARRAY_BUFFER, visible.size() * sizeof(Instance), visible.data(),
                             GL_STREAM_DRAW);
            }
        }
    }
    void install(Sowing &&patch, const Frame &f) {
        base = patch.base;
        lastActor = patch.actor;
        lastEye = patch.eye;
        hasPatch = true;
        for (int i = 0; i < speciesCount; ++i)
            plants[i].locations = std::move(patch.locations[i]);
        cullNative(f, true);
        for (auto &mesh : plants)
            for (int level = impostor; level < 3; ++level) {
                const auto &items = mesh.locations[level];
                if (items.empty())
                    continue;
                glBindBuffer(GL_ARRAY_BUFFER, mesh.streams[level]);
                glBufferData(GL_ARRAY_BUFFER, items.size() * sizeof(Instance), items.data(), GL_STREAM_DRAW);
            }
    }
    void update(const Frame &f) {
        const glm::dvec2 a(f.actorWorld.x, f.actorWorld.z), e(f.eyeWorld.x, f.eyeWorld.z);
        auto offsetFromView = [&](glm::dvec2 x, glm::dvec2 z) {
            return std::max(glm::length(a - x), glm::length(e - z));
        };
        double travel = offsetFromView(lastActor, lastEye);
        if (pending.valid() && pending.wait_for(std::chrono::seconds(0)) == std::future_status::ready) {
            Sowing patch = pending.get();
            if (offsetFromView(patch.actor, patch.eye) < travel) {
                install(std::move(patch), f);
                travel = offsetFromView(lastActor, lastEye);
            }
        }
        // A teleport or a jump of the camera boom can expose an entirely new
        // area immediately. For ordinary travel the overlapping border is wide
        // enough for asynchronous generation and transfer before it appears.
        if (!hasPatch || travel > 1.55) {
            install(Sower{}.generate(a, e), f);
            return;
        }
        if (travel > .67 && !pending.valid())
            pending = std::async(std::launch::async, [a, e] { return Sower{}.generate(a, e); });
        cullNative(f, false);
    }
    void render(const Frame &f, bool onlyShadow) {
        const bool culling = glIsEnabled(GL_CULL_FACE);
        glDisable(GL_CULL_FACE);
        const bool coverage = glIsEnabled(GL_SAMPLE_ALPHA_TO_COVERAGE);
        if (!onlyShadow)
            glEnable(GL_SAMPLE_ALPHA_TO_COVERAGE);
        glUseProgram(shader);
        if (!onlyShadow) bindSculptureLight(shader,f);
        glUniformMatrix4fv(vp, 1, GL_FALSE, glm::value_ptr(onlyShadow ? f.lightVP : f.vp));
        glUniformMatrix4fv(light, 1, GL_FALSE, glm::value_ptr(f.lightVP));
        glUniform3fv(eye, 1, glm::value_ptr(f.eye));
        glUniform3fv(actor, 1, glm::value_ptr(f.actor));
        glUniform3fv(sun, 1, glm::value_ptr(f.sun));
        glUniform2f(offset, float(base.x - f.origin.x), float(base.y - f.origin.y));
        glUniform3f(windPhase, float(std::fmod(.54 * base.x + .34 * base.y, tau)),
                    float(std::fmod(1.16 * base.x - .71 * base.y, tau)), float(std::fmod(.74 * base.x, tau)));
        glUniform1f(time, f.time);
        glUniform1i(depthOnly, onlyShadow);
        glActiveTexture(GL_TEXTURE1);
        glBindTexture(GL_TEXTURE_2D, atlas);
        glActiveTexture(GL_TEXTURE2);
        glBindTexture(GL_TEXTURE_2D, onlyShadow ? dummyDepth : f.shadowMap);
        for (int i = 0; i < speciesCount; ++i) {
            auto &m = plants[i];
            glUniform1i(species, i);
            glUniform4f(bounds, m.low, m.high, m.radius, 0);
            glUniform3f(lod, m.nativeStart, m.nativeEnd, m.range);
            glActiveTexture(GL_TEXTURE0);
            glBindTexture(GL_TEXTURE_2D, m.texture ? m.texture : white);
            glUniform1i(hasTexture, m.texture != 0);
            for (int level = onlyShadow ? shadows : native; level <= (onlyShadow ? shadows : impostor);
                 ++level) {
                const int count =
                    level == native ? m.visibleNatives : static_cast<int>(m.locations[level].size());
                if (!count)
                    continue;
                glUniform1i(mode, level);
                glBindVertexArray(m.vao[level]);
                glDrawElementsInstanced(GL_TRIANGLES, level == native ? m.indexCount : 6, GL_UNSIGNED_INT,
                                        nullptr, count);
            }
        }
        glBindVertexArray(0);
        glActiveTexture(GL_TEXTURE0);
        if (culling)
            glEnable(GL_CULL_FACE);
        if (!coverage)
            glDisable(GL_SAMPLE_ALPHA_TO_COVERAGE);
    }
};
Vegetation::Vegetation(const std::filesystem::path &root) : impl(std::make_unique<Impl>(root)) {}
Vegetation::~Vegetation() = default;
void Vegetation::update(const Frame &f) {
    impl->update(f);
}
void Vegetation::shadow(const Frame &f) {
    impl->render(f, true);
}
void Vegetation::draw(const Frame &f) {
    impl->render(f, false);
}
} // namespace meadow
