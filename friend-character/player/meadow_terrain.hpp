#pragma once

#include <filesystem>
#include <memory>
#include <glm/glm.hpp>

namespace meadow {

struct Frame;

// All terrain queries use absolute, metre-scaled coordinates. Y is up.
double height(double x, double z);
glm::vec3 normal(double x, double z);
double pathX(double z);
float trail(double x, double z);
double blockerTop(double x, double z, double radius);
glm::dvec2 resolveRocks(glm::dvec2 proposed, double radius);

class Terrain {
  public:
    explicit Terrain(const std::filesystem::path &root);
    ~Terrain();
    Terrain(const Terrain &) = delete;
    Terrain &operator=(const Terrain &) = delete;
    void update(const Frame &frame);
    void sky(const Frame &frame);
    void shadow(const Frame &frame);
    void draw(const Frame &frame);

  private:
    struct Impl;
    std::unique_ptr<Impl> impl;
};

} // namespace meadow
