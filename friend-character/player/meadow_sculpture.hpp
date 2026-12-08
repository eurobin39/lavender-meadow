#pragma once

#include "meadow_common.hpp"
#include <functional>
#include <memory>

namespace meadow {
// A wayside sculpture stands beside the main walk. X/Z use the same metre grid as terrain.
glm::dvec2 sculptureXZ();
glm::vec3 sculptureOrigin(const Frame &f);
void bindSculptureLight(GLuint shader, const Frame &f);

class Sculpture {
public:
    explicit Sculpture(const std::filesystem::path &root);
    ~Sculpture();
    void capture(const Frame &f, const std::function<void(const Frame &)> &landscape);
    void draw(const Frame &f);
private:
    struct Impl;
    std::unique_ptr<Impl> impl;
};
}
