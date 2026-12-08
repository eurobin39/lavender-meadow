#include "meadow_terrain.hpp"
#include "meadow_common.hpp"
#include "meadow_planting.hpp"
#include "meadow_sculpture.hpp"
#include <glm/gtc/type_ptr.hpp>
#include <algorithm>
#include <array>
#include <cmath>
#include <cstdint>
#include <fstream>
#include <limits>
#include <stdexcept>
#include <vector>

namespace meadow {
namespace {
constexpr double tau = 6.283185307179586;
using Cell = std::int64_t;
struct Scatter {
    int species;
    double x, z, size, angle, width, shade;
};
constexpr std::array<double, 6> stoneHeights = {.44, .38, .52, .56, .41, .61};

std::uint64_t mixBits(std::uint64_t v) {
    v ^= v >> 30;
    v *= 0xbf58476d1ce4e5b9ull;
    v ^= v >> 27;
    v *= 0x94d049bb133111ebull;
    return v ^ (v >> 31);
}
struct Random {
    std::uint64_t state;
    Random(Cell x, Cell z, unsigned seed)
        : state(mixBits(static_cast<std::uint64_t>(x)) ^ mixBits(static_cast<std::uint64_t>(z) + 725587) ^
                seed) {}
    double get() {
        state += 0x9e3779b97f4a7c15ull;
        return (mixBits(state) >> 11) * 0x1p-53;
    }
};
double smooth(double a, double b, double v) {
    v = std::clamp((v - a) / (b - a), 0., 1.);
    return v * v * (3. - 2. * v);
}
double hills(double x, double z) {
    return 5.8 * std::cos(.043 * z + .71 + .20 * std::sin(.040 * x)) +
           3.4 * std::sin(.036 * x - .014 * z + .22) + 1.5 * std::sin(.071 * x + .035 * z - .5) +
           10. * std::cos(.017 * z - .010 * x + .47) + 6.2 * std::sin(-.012 * x + .023 * z - 1.11) +
           1.3 * std::sin(.056 * z + .014 * x + .37 * std::sin(.061 * x) + 1.2) +
           .095 * std::sin(.21 * x + .17 * z) * std::sin(.24 * z - .12 * x);
}
double woodland(double x, double z) {
    double growth = .51 + .26 * std::sin(.037 * x - .061 * z + .58 * std::sin(.023 * x)) +
                    .22 * std::sin(.071 * x + .033 * z - .6) + .14 * std::sin(.026 * x + .091 * z);
    return smooth(.38, .80, growth) * (1. - .72 * lavenderField(x, z)) *
           smooth(3., 10., std::abs(x - pathX(z)));
}
constexpr double stoneCell = 6.5, treeCell = 46., laneCell = 59.;
template <typename Emit> void rocksIn(Cell ix, Cell iz, Emit emit) {
    Random r(ix, iz, 1557);
    if (r.get() > .53)
        return;
    double cx = (ix + .12 + .76 * r.get()) * stoneCell, cz = (iz + .12 + .76 * r.get()) * stoneCell;
    int count = 1 + int(4 * r.get());
    double ledge = r.get(), drift = r.get() * tau;
    for (int j = 0; j < count; ++j) {
        double off = j == 0 ? 0. : .45 + r.get() * 1.9;
        double theta = drift + (r.get() - .5) * 1.8;
        double x = cx + off * std::cos(theta), z = cz + off * std::sin(theta);
        double size = j == 0 ? (.27 + 1.50 * std::pow(ledge, 3.8)) : (.09 + .39 * std::pow(r.get(), 1.7));
        const int species = int(r.get() * 6);
        Scatter s{species, x, z, size, r.get() * tau, .81 + .35 * r.get(), .80 + .35 * r.get()};
        if (trail(x, z) < (size > .38 ? .20 : .50))
            emit(s);
    }
}
template <typename Emit> void treesIn(Cell ix, Cell iz, Emit emit) {
    Random r(ix, iz, 98751);
    const double chance = r.get();
    const double cx = (ix + .10 + .80 * r.get()) * treeCell, cz = (iz + .10 + .80 * r.get()) * treeCell;
    const double woody = woodland(cx, cz);
    if (chance > .30 + .68 * woody)
        return;
    const int count = 2 + int(2 * r.get() + 12 * woody);
    bool cypress = r.get() < .36 && woody < .61;
    for (int j = 0; j < count; ++j) {
        const double x = cx + (r.get() - .5) * (11. + 14. * woody),
                     z = cz + (r.get() - .5) * (11. + 11. * woody);
        const int species = cypress ? 6 : (r.get() < .70 ? 7 : 8);
        double size = species == 6 ? 4.5 + 5.8 * r.get() : 2.5 + 4.0 * r.get();
        Scatter s{species, x, z, size, r.get() * tau, .81 + .32 * r.get(), .82 + .30 * r.get()};
        if (std::abs(x - pathX(z)) > 5.5 && trail(x, z) < .28)
            emit(s);
    }
}
constexpr double scrubCell = 14.;
template <typename Emit> void scrubIn(Cell ix, Cell iz, Emit emit) {
    Random r(ix, iz, 74953);
    double cx = (ix + .12 + .76 * r.get()) * scrubCell, cz = (iz + .12 + .76 * r.get()) * scrubCell;
    double woody = woodland(cx, cz);
    if (r.get() > .016 + .86 * woody * woody)
        return;
    int count = 1 + int(4 * woody * r.get());
    for (int k = 0; k < count; ++k) {
        double x = cx + (r.get() - .5) * 8., z = cz + (r.get() - .5) * 7.;
        Scatter s{7, x, z, 1.15 + 1.9 * r.get(), r.get() * tau, 1.04 + .50 * r.get(), .67 + .27 * r.get()};
        if (trail(x, z) < .08 && std::abs(x - pathX(z)) > 3.5)
            emit(s);
    }
}
template <typename Emit> void treesByPath(Cell row, Emit emit) {
    Random r(179, row, 79231);
    double z = (row + .34 + .27 * r.get()) * laneCell;
    double side = r.get() < .5 ? -1. : 1.;
    int count = 2 + int(r.get() * 4);
    for (int i = 0; i < count; ++i) {
        double pz = z + double(i) * (2.2 + 1.8 * r.get());
        double px = pathX(pz) + side * (6.4 + 3.3 * r.get());
        emit(
            Scatter{6, px, pz, 4.0 + 4.4 * r.get(), r.get() * tau, .80 + .29 * r.get(), .87 + .22 * r.get()});
    }
}
struct Obstacle {
    glm::dvec2 center;
    double radius, top;
};
const std::vector<Obstacle> &obstaclesAt(double x, double z) {
    // All camera probes and character physics in a tile share immutable world geometry.
    struct Tile {
        Cell x = 0, z = 0;
        bool ready = false;
        std::vector<Obstacle> props;
    };
    static thread_local std::array<Tile, 16> cached;
    const Cell tx = Cell(std::floor(x / 8.)), tz = Cell(std::floor(z / 8.));
    Tile &tile =
        cached[(static_cast<std::uint64_t>(tx) * 5 + static_cast<std::uint64_t>(tz)) % cached.size()];
    if (tile.ready && tile.x == tx && tile.z == tz)
        return tile.props;
    tile.ready = true;
    tile.x = tx;
    tile.z = tz;
    tile.props.clear();
    const double cx = (tx + .5) * 8., cz = (tz + .5) * 8.;
    auto collect = [&](const Scatter &s) {
        if (std::abs(s.x - cx) > 7. || std::abs(s.z - cz) > 7.)
            return;
        if (s.species < 6 && s.size * stoneHeights[s.species] <= .215)
            return;
        double r = s.size * (s.species >= 6 ? (s.species == 6 ? .043 : .050) : .38);
        double h = s.size * (s.species < 6 ? stoneHeights[s.species] - .05 : 1.);
        tile.props.push_back({{s.x, s.z}, r, height(s.x, s.z) + h});
    };
    Cell sx = Cell(std::floor(cx / stoneCell)), sz = Cell(std::floor(cz / stoneCell));
    for (Cell j = sz - 2; j <= sz + 2; ++j)
        for (Cell i = sx - 2; i <= sx + 2; ++i)
            rocksIn(i, j, collect);
    Cell gx = Cell(std::floor(cx / treeCell)), gz = Cell(std::floor(cz / treeCell));
    for (Cell j = gz - 1; j <= gz + 1; ++j)
        for (Cell i = gx - 1; i <= gx + 1; ++i)
            treesIn(i, j, collect);
    Cell bx = Cell(std::floor(cx / scrubCell)), bz = Cell(std::floor(cz / scrubCell));
    for (Cell j = bz - 1; j <= bz + 1; ++j)
        for (Cell i = bx - 1; i <= bx + 1; ++i)
            scrubIn(i, j, collect);
    if (std::abs(cx - pathX(cz)) < 22.) {
        Cell row = Cell(std::floor(cz / laneCell));
        for (Cell k = row - 1; k <= row + 1; ++k)
            treesByPath(k, collect);
    }
    return tile.props;
}
struct GroundVertex {
    glm::vec3 point, normal;
    glm::vec4 field;
    float woods;
};
struct DetailVertex {
    float x, y, z, nx, ny, nz, u, v;
};
struct Instance {
    glm::vec4 pos, shape;
};
struct MeshPart {
    GLuint vao = 0, vbo = 0, ebo = 0;
    unsigned species = 0, material = 0;
    GLsizei count = 0;
};
void vector3(GLuint program, const char *name, glm::vec3 v) {
    glUniform3fv(glGetUniformLocation(program, name), 1, glm::value_ptr(v));
}
void matrix(GLuint program, const char *name, const glm::mat4 &m) {
    glUniformMatrix4fv(glGetUniformLocation(program, name), 1, GL_FALSE, glm::value_ptr(m));
}
void sampler(GLuint p, const char *name, int unit, GLuint tex) {
    glActiveTexture(GL_TEXTURE0 + unit);
    glBindTexture(GL_TEXTURE_2D, tex);
    glUniform1i(glGetUniformLocation(p, name), unit);
}
void upload(GLuint b, GLenum role, GLsizeiptr bytes, const void *source, GLenum usage) {
    glBindBuffer(role, b);
    glBufferData(role, bytes, source, usage);
}
void attribute(GLuint slot, int n, int stride, size_t offset) {
    glEnableVertexAttribArray(slot);
    glVertexAttribPointer(slot, n, GL_FLOAT, GL_FALSE, stride, reinterpret_cast<const void *>(offset));
}
struct Buffers {
    std::array<GLuint, 12> instance{};
    std::array<std::vector<Instance>, 12> batches;
};
std::vector<float> gridAxis() {
    // All rings share edge vertices. The closest two rings can interpolate
    // feet and low plant crowns to well under a millimetre on these hills.
    std::vector<float> half{0};
    for (auto [limit, step] : std::array<std::pair<int, float>, 7>{
             {{8, .30f}, {22, .72f}, {52, 1.55f}, {105, 3.f}, {215, 5.7f}, {460, 11.f}, {1180, 23.f}}})
        while (half.back() < limit)
            half.push_back(std::min(float(limit), half.back() + step));
    std::vector<float> axis;
    for (auto i = half.rbegin(); i != half.rend() - 1; ++i)
        axis.push_back(-*i);
    axis.insert(axis.end(), half.begin(), half.end());
    return axis;
}
} // namespace

double height(double x, double z) {
    static const double datum = hills(0, 0);
    return hills(x, z) - datum;
}
glm::vec3 normal(double x, double z) {
    constexpr double d = .075;
    return glm::normalize(
        glm::vec3(height(x - d, z) - height(x + d, z), 2 * d, height(x, z - d) - height(x, z + d)));
}
double pathX(double z) {
    static const double datum = .88 * std::sin(.31) + 2.6 * std::sin(-.4);
    return 4.5 * std::sin(.036 * z) + .88 * std::sin(.105 * z + .31) + 2.6 * std::sin(.014 * z - .4) - datum;
}
float trail(double x, double z) {
    double offset = x - pathX(z);
    double lane = std::round(offset / 73.);
    double d = std::abs(offset - lane * 73. - (lane == 0 ? 0. : 3.4 * std::sin(lane + .062 * z)));
    double width = .60 + .10 * std::sin(.23 * z + lane) + .06 * std::sin(.51 * z + lane) +
                   .048 * std::sin(z * 1.72 + lane);
    const double track=1.-smooth(width*.62,width+.30,d);
    const auto centre=sculptureXZ();
    const double sx=x-centre.x,sz=z-centre.y;
    // A compact gravel clearing around the stonework blends into the trail.
    const double clearing=1.-smooth(2.15,4.,sx*sx+sz*sz);
    return float(std::max(track,clearing));
}
double blockerTop(double x, double z, double radius) {
    double top = -std::numeric_limits<double>::infinity();
    const auto centre=sculptureXZ();
    const double distance=std::hypot(x-centre.x,z-centre.y);
    if(distance<.87+radius)
        top=height(centre.x,centre.y)+(distance<.555+radius?1.565:.187);
    for (const auto &obstacle : obstaclesAt(x, z)) {
        auto delta = glm::dvec2(x, z) - obstacle.center;
        double reach = obstacle.radius + radius;
        if (glm::dot(delta, delta) < reach * reach)
            top = std::max(top, obstacle.top);
    }
    return top;
}
glm::dvec2 resolveRocks(glm::dvec2 pos, double radius) {
    const auto centre=sculptureXZ();
    const auto offset=pos-centre;
    const double separation=glm::length(offset),rim=.87+radius;
    if(separation<rim)
        pos=centre+(separation>.00001 ? offset*(rim/separation) : glm::dvec2(rim,0));
    for (const auto &obstacle : obstaclesAt(pos.x, pos.y)) {
        auto delta = pos - obstacle.center;
        double d2 = glm::dot(delta, delta), limit = obstacle.radius + radius;
        if (d2 >= limit * limit)
            continue;
        double length = std::sqrt(d2);
        pos += length > 1e-8 ? delta * ((limit - length) / length) : glm::dvec2(limit, 0);
    }
    return pos;
}

struct Terrain::Impl {
    GLuint ground{}, prop{}, depth{}, skyProgram{}, groundVAO{}, groundVBO{}, groundEBO{}, skyVAO{};
    GLuint aerial{}, canopyMask{}, skyTexture{}, pasture{}, path{}, grassDetail{}, pathDetail{}, rockDetail{};
    std::array<GLuint, 7> surfaces{};
    std::vector<MeshPart> parts;
    Buffers foliage, casters;
    std::vector<float> axis = gridAxis();
    std::vector<float> elevation;
    glm::dvec2 anchor = glm::dvec2(std::numeric_limits<double>::infinity());
    int indexCount = 0;
    explicit Impl(const std::filesystem::path &root) {
        const auto dir = root / "assets" / "terrain";
        ground = program(root, "terrain_ground");
        prop = program(root, "terrain_prop");
        depth = program(root, "terrain_depth");
        skyProgram = program(root, "terrain_sky");
        aerial = texture(dir / "aerial-herbage.jpg", true);
        pasture = texture(dir / "pasture.jpg", true);
        path = texture(dir / "path.jpg", true);
        grassDetail = texture(dir / "pasture-detail.jpg", false);
        pathDetail = texture(dir / "path-detail.jpg", false);
        rockDetail = texture(dir / "limestone-detail.jpg", false);
        const char *names[] = {"limestone.jpg",     "aleppo-bark.jpg",  "needles.png",
                               "cypress-bark.jpg",  "coastal-bark.jpg", "distant-groves.png",
                               "coastal-canopy.png"};
        for (unsigned k = 0; k < surfaces.size(); ++k)
            surfaces[k] = texture(dir / names[k], true, k != 5);
        skyTexture = texture(dir / "provence-sky.jpg", false);
        glTexParameteri(GL_TEXTURE_2D, GL_TEXTURE_WRAP_T, GL_CLAMP_TO_EDGE);
        glGenTextures(1, &canopyMask);
        glBindTexture(GL_TEXTURE_2D, canopyMask);
        glTexImage2D(GL_TEXTURE_2D, 0, GL_R8, 512, 512, 0, GL_RED, GL_UNSIGNED_BYTE, nullptr);
        glTexParameteri(GL_TEXTURE_2D, GL_TEXTURE_MAG_FILTER, GL_LINEAR);
        glTexParameteri(GL_TEXTURE_2D, GL_TEXTURE_MIN_FILTER, GL_LINEAR);
        glTexParameteri(GL_TEXTURE_2D, GL_TEXTURE_WRAP_S, GL_CLAMP_TO_EDGE);
        glTexParameteri(GL_TEXTURE_2D, GL_TEXTURE_WRAP_T, GL_CLAMP_TO_EDGE);
        glGenVertexArrays(1, &groundVAO);
        glGenVertexArrays(1, &skyVAO);
        glGenBuffers(1, &groundVBO);
        glGenBuffers(1, &groundEBO);
        glBindVertexArray(groundVAO);
        glBindBuffer(GL_ARRAY_BUFFER, groundVBO);
        attribute(0, 3, sizeof(GroundVertex), offsetof(GroundVertex, point));
        attribute(1, 3, sizeof(GroundVertex), offsetof(GroundVertex, normal));
        attribute(2, 4, sizeof(GroundVertex), offsetof(GroundVertex, field));
        attribute(3, 1, sizeof(GroundVertex), offsetof(GroundVertex, woods));
        unsigned dim = unsigned(axis.size());
        std::vector<std::uint32_t> indices;
        indices.reserve((dim - 1) * (dim - 1) * 6);
        for (unsigned z = 0; z + 1 < dim; ++z)
            for (unsigned x = 0; x + 1 < dim; ++x) {
                unsigned a = z * dim + x;
                indices.insert(indices.end(), {a, a + dim, a + 1, a + 1, a + dim, a + dim + 1});
            }
        upload(groundEBO, GL_ELEMENT_ARRAY_BUFFER, indices.size() * sizeof(indices[0]), indices.data(),
               GL_STATIC_DRAW);
        indexCount = int(indices.size());
        glGenBuffers(12, foliage.instance.data());
        glGenBuffers(12, casters.instance.data());
        loadParts(dir / "outcrops.geom");
        loadParts(dir / "groves.geom");
        loadParts(dir / "coastal-bole.geom");
        loadParts(dir / "coastal-leaves.geom");
        for (unsigned k = 0; k < 3; ++k) {
            float half = std::array<float, 3>{.24f, 1.96f, 1.30f}[k] * .5f;
            std::vector<DetailVertex> vs = {{-half, 0, 0, 0, 1, 0, 0, 1},
                                            {half, 0, 0, 0, 1, 0, 1, 1},
                                            {-half, 1, 0, 0, 1, 0, 0, 0},
                                            {half, 1, 0, 0, 1, 0, 1, 0}};
            addPart(9 + k, 5, vs, {0, 1, 2, 2, 1, 3});
        }
        glBindVertexArray(0);
    }
    void addPart(unsigned species, unsigned mat, const std::vector<DetailVertex> &vs,
                 const std::vector<std::uint16_t> &ix) {
        MeshPart p;
        p.species = species;
        p.material = mat;
        p.count = GLsizei(ix.size());
        glGenVertexArrays(1, &p.vao);
        glBindVertexArray(p.vao);
        glGenBuffers(1, &p.vbo);
        glGenBuffers(1, &p.ebo);
        upload(p.vbo, GL_ARRAY_BUFFER, vs.size() * sizeof(vs[0]), vs.data(), GL_STATIC_DRAW);
        attribute(0, 3, sizeof(DetailVertex), 0);
        attribute(1, 3, sizeof(DetailVertex), 3 * sizeof(float));
        attribute(2, 2, sizeof(DetailVertex), 6 * sizeof(float));
        upload(p.ebo, GL_ELEMENT_ARRAY_BUFFER, ix.size() * sizeof(ix[0]), ix.data(), GL_STATIC_DRAW);
        parts.push_back(p);
    }
    void loadParts(const std::filesystem::path &file) {
        std::ifstream in(file, std::ios::binary);
        auto u32 = [&]() {
            std::uint32_t n = 0;
            in.read(reinterpret_cast<char *>(&n), 4);
            return n;
        };
        if (u32() != 0x3157444dU)
            throw std::runtime_error("Invalid terrain mesh " + file.string());
        unsigned n = u32();
        for (unsigned k = 0; k < n; ++k) {
            unsigned species = u32(), mat = u32(), nv = u32(), ni = u32();
            if (species >= 9 || mat >= 7 || !nv || nv > 65535 || ni > 200000)
                throw std::runtime_error("Invalid terrain mesh group");
            std::vector<DetailVertex> vs(nv);
            std::vector<std::uint16_t> is(ni);
            in.read(reinterpret_cast<char *>(vs.data()), std::streamsize(nv * sizeof(vs[0])));
            in.read(reinterpret_cast<char *>(is.data()), std::streamsize(ni * sizeof(is[0])));
            if (!in)
                throw std::runtime_error("Truncated terrain mesh " + file.string());
            addPart(species, mat, vs, is);
        }
    }
    ~Impl() {
        for (auto &p : parts) {
            glDeleteVertexArrays(1, &p.vao);
            glDeleteBuffers(1, &p.vbo);
            glDeleteBuffers(1, &p.ebo);
        }
        glDeleteBuffers(12, foliage.instance.data());
        glDeleteBuffers(12, casters.instance.data());
        glDeleteBuffers(1, &groundVBO);
        glDeleteBuffers(1, &groundEBO);
        glDeleteVertexArrays(1, &groundVAO);
        glDeleteVertexArrays(1, &skyVAO);
        glDeleteTextures(7, surfaces.data());
        for (GLuint t : {aerial, canopyMask, skyTexture, pasture, path, grassDetail, pathDetail, rockDetail})
            glDeleteTextures(1, &t);
        for (GLuint p : {ground, prop, depth, skyProgram})
            glDeleteProgram(p);
    }
    void grid() {
        const size_t n = axis.size();
        std::vector<GroundVertex> vs(n * n);
        elevation.resize(n * n);
        const double phase =
            std::floor(lavenderCross(anchor.x, anchor.y) / lavenderSpacing) * lavenderSpacing;
        for (size_t j = 0; j < n; ++j)
            for (size_t i = 0; i < n; ++i) {
                double x = anchor.x + axis[i], z = anchor.y + axis[j];
                auto &v = vs[j * n + i];
                elevation[j * n + i] = float(height(x, z));
                v.point = glm::vec3(axis[i], elevation[j * n + i], axis[j]);
                v.woods = float(woodland(x, z));
                v.field = glm::vec4(lavenderCross(x, z) - phase, lavenderField(x, z), trail(x, z),
                                    .5 + .26 * std::sin(.083 * x + .038 * z + .7 * std::sin(.057 * z)) +
                                        .21 * std::sin(.073 * z - .10 * x));
            }
        for (size_t j = 0; j < n; ++j)
            for (size_t i = 0; i < n; ++i) {
                auto dx = vs[j * n + std::min(n - 1, i + 1)].point - vs[j * n + (i ? i - 1 : i)].point;
                auto dz = vs[std::min(n - 1, j + 1) * n + i].point - vs[(j ? j - 1 : j) * n + i].point;
                vs[j * n + i].normal = glm::normalize(glm::cross(dz, dx));
            }
        upload(groundVBO, GL_ARRAY_BUFFER, vs.size() * sizeof(vs[0]), vs.data(), GL_STREAM_DRAW);
    }
    float supportHeight(double x, double z) const {
        // Match the exact diagonal and interpolation used by the drawn triangle.
        // On a far hillside its coarse vertices can differ from the analytic surface.
        auto index = [&](double v) {
            return size_t(std::upper_bound(axis.begin(), axis.end(), float(v)) - axis.begin() - 1);
        };
        const size_t i = index(x), j = index(z), n = axis.size(), at = j * n + i;
        float u = float((x - axis[i]) / (axis[i + 1] - axis[i])),
              v = float((z - axis[j]) / (axis[j + 1] - axis[j]));
        float a = elevation[at], b = elevation[at + 1], c = elevation[at + n], d = elevation[at + n + 1];
        return u + v <= 1.f ? a + u * (b - a) + v * (c - a) : d + (1.f - u) * (c - d) + (1.f - v) * (b - d);
    }
    void scatter(glm::vec3 sun) {
        for (auto &b : foliage.batches)
            b.clear();
        for (auto &b : casters.batches)
            b.clear();
        // Long-range trees use a terrain-projected penumbra even outside the camera's
        // near shadow map. Sub-metre rock shadows are handled by the real shadow pass.
        std::vector<unsigned char> shadows(512 * 512, 0);
        auto shadeCanopy = [&](double x, double z, double rx, double rz, int intensity) {
            double px = x + 255.5, pz = z + 255.5;
            for (int j = std::max(0, int(std::floor(pz - rz))); j <= std::min(511, int(pz + rz)); ++j)
                for (int i = std::max(0, int(std::floor(px - rx))); i <= std::min(511, int(px + rx)); ++i) {
                    double u = (i - px) / rx, v = (j - pz) / rz;
                    double shadow = 1. - u * u - v * v;
                    if (shadow > 0)
                        shadows[j * 512 + i] =
                            std::max(shadows[j * 512 + i], static_cast<unsigned char>(intensity * shadow));
                }
        };
        auto emit = [&](const Scatter &s) {
            double dx = s.x - anchor.x, dz = s.z - anchor.y, d2 = dx * dx + dz * dz;
            if ((s.species < 6 && (d2 > 49 * 49 || (s.size < .16 && d2 > 26 * 26))) || d2 > 435 * 435)
                return;
            if (s.species >= 6 && std::abs(dx) < 266. && std::abs(dz) < 266.) {
                double h = s.size, spread = (s.species == 6 ? .13 : .49) * h;
                shadeCanopy(dx, dz, .85 + .14 * h, .85 + .14 * h, 96);
                for (double frac : {.38, .58, .77})
                    shadeCanopy(dx - sun.x / sun.y * h * frac, dz - sun.z / sun.y * h * frac, spread + .45,
                                spread + .45, 168);
            }
            unsigned species = s.species;
            float y = supportHeight(dx, dz) - float(s.species < 6 ? .065 * s.size : .045);
            Instance instance{glm::vec4(dx, y, dz, s.size),
                              glm::vec4(std::cos(s.angle), std::sin(s.angle), s.width, s.shade)};
            bool shrub = species == 7 && s.size < 3.2;
            double nearLimit = shrub ? 45. : 90., farStart = shrub ? 10. : 46.;
            if (species < 6 || d2 < nearLimit * nearLimit)
                foliage.batches[species].push_back(instance);
            if (species >= 6 && d2 > farStart * farStart)
                foliage.batches[species + 3].push_back(instance);
            if (d2 < 31 * 31)
                casters.batches[species].push_back(instance);
        };
        auto cells = [&](double cell, double radius, auto visit) {
            Cell x0 = Cell(std::floor((anchor.x - radius) / cell)),
                 x1 = Cell(std::floor((anchor.x + radius) / cell));
            Cell z0 = Cell(std::floor((anchor.y - radius) / cell)),
                 z1 = Cell(std::floor((anchor.y + radius) / cell));
            for (Cell j = z0; j <= z1; ++j)
                for (Cell i = x0; i <= x1; ++i)
                    visit(i, j, emit);
        };
        cells(stoneCell, 52., [](Cell i, Cell j, auto cb) { rocksIn(i, j, cb); });
        cells(scrubCell, 335., [](Cell i, Cell j, auto cb) { scrubIn(i, j, cb); });
        cells(treeCell, 445., [](Cell i, Cell j, auto cb) { treesIn(i, j, cb); });
        if (std::abs(anchor.x) < 455.)
            for (Cell j = Cell(std::floor((anchor.y - 448.) / laneCell));
                 j <= Cell(std::floor((anchor.y + 448.) / laneCell)); ++j)
                treesByPath(j, emit);
        glBindTexture(GL_TEXTURE_2D, canopyMask);
        glTexSubImage2D(GL_TEXTURE_2D, 0, 0, 0, 512, 512, GL_RED, GL_UNSIGNED_BYTE, shadows.data());
        for (auto *bs : {&foliage, &casters})
            for (unsigned i = 0; i < 12; ++i) {
                const auto &group = bs->batches[i];
                upload(bs->instance[i], GL_ARRAY_BUFFER, group.size() * sizeof(Instance), group.data(),
                       GL_STREAM_DRAW);
            }
    }
    void props(const Frame &f, bool shadows) {
        GLuint p = shadows ? depth : prop;
        auto &buffers = shadows ? casters : foliage;
        glUseProgram(p);
        matrix(p, "VP", shadows ? f.lightVP : f.vp);
        vector3(p, "eye", shadows ? f.actor + f.sun * 400.f : f.eye);
        vector3(p, "shift", glm::vec3(anchor.x - f.origin.x, 0, anchor.y - f.origin.y));
        if (!shadows) {
            vector3(p, "sun", f.sun);
            matrix(p, "lightVP", f.lightVP);
            sampler(p, "shadowMap", 2, f.shadowMap);
            sampler(p, "rockNormals", 1, rockDetail);
        }
        glDisable(GL_CULL_FACE);
        for (const auto &part : parts) {
            auto count = buffers.batches[part.species].size();
            if (!count)
                continue;
            glUniform1i(glGetUniformLocation(p, "material"), int(part.material));
            glUniform1i(glGetUniformLocation(p, "species"), int(part.species));
            glUniform1i(glGetUniformLocation(p, "treeColumn"), std::max(0, int(part.species) - 9));
            sampler(p, "surface", 0, surfaces[part.material]);
            glBindVertexArray(part.vao);
            glBindBuffer(GL_ARRAY_BUFFER, buffers.instance[part.species]);
            attribute(3, 4, sizeof(Instance), 0);
            attribute(4, 4, sizeof(Instance), sizeof(glm::vec4));
            glVertexAttribDivisor(3, 1);
            glVertexAttribDivisor(4, 1);
            glDrawElementsInstanced(GL_TRIANGLES, part.count, GL_UNSIGNED_SHORT, nullptr, GLsizei(count));
        }
        glBindVertexArray(0);
        glActiveTexture(GL_TEXTURE0);
    }
};

Terrain::Terrain(const std::filesystem::path &root) : impl(std::make_unique<Impl>(root)) {}
Terrain::~Terrain() = default;
void Terrain::update(const Frame &f) {
    auto next = glm::floor(glm::dvec2(f.actorWorld.x, f.actorWorld.z) / 8. + .5) * 8.;
    if (impl->anchor == next)
        return;
    impl->anchor = next;
    impl->grid();
    impl->scatter(f.sun);
}
void Terrain::sky(const Frame &f) {
    auto &t = *impl;
    GLuint p = t.skyProgram;
    glUseProgram(p);
    matrix(p, "invVP", glm::inverse(f.vp));
    vector3(p, "eye", f.eye);
    vector3(p, "sun", f.sun);
    sampler(p, "panorama", 0, t.skyTexture);
    glBindVertexArray(t.skyVAO);
    glDrawArrays(GL_TRIANGLES, 0, 3);
    glBindVertexArray(0);
}
void Terrain::shadow(const Frame &f) {
    impl->props(f, true);
}
void Terrain::draw(const Frame &f) {
    auto &t = *impl;
    GLuint p = t.ground;
    glUseProgram(p);
    bindSculptureLight(p,f);
    matrix(p, "VP", f.vp);
    matrix(p, "lightVP", f.lightVP);
    vector3(p, "eye", f.eye);
    vector3(p, "sun", f.sun);
    vector3(p, "actor", f.actor);
    vector3(p, "shift", glm::vec3(t.anchor.x - f.origin.x, 0, t.anchor.y - f.origin.y));
    auto texOrigin = glm::vec2(std::fmod(t.anchor.x, 512.), std::fmod(t.anchor.y, 512.));
    glUniform2fv(glGetUniformLocation(p, "texOrigin"), 1, glm::value_ptr(texOrigin));
    sampler(p, "pasture", 0, t.pasture);
    sampler(p, "pathTex", 1, t.path);
    sampler(p, "shadowMap", 2, f.shadowMap);
    sampler(p, "grassDetail", 3, t.grassDetail);
    sampler(p, "pathDetail", 4, t.pathDetail);
    sampler(p, "canopyMask", 5, t.canopyMask);
    sampler(p, "aerial", 6, t.aerial);
    glDisable(GL_CULL_FACE);
    glBindVertexArray(t.groundVAO);
    glDrawElements(GL_TRIANGLES, t.indexCount, GL_UNSIGNED_INT, nullptr);
    t.props(f, false);
}
} // namespace meadow
