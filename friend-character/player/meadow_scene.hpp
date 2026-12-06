#pragma once
#include "meadow_common.hpp"
#include <functional>
#include <memory>

namespace meadow {
class Scene {
  public:
    explicit Scene(const std::filesystem::path &root);
    ~Scene();
    Frame frame(const glm::dvec3 &body, const glm::dvec3 &eye, const glm::dvec3 &target, double seconds,
                float aspect) const;
    void render(const Frame &f, GLuint target, int width, int height,
                const std::function<void(bool)> &drawCharacter);

  private:
    struct Contents;
    std::unique_ptr<Contents> contents;
};
} // namespace meadow
