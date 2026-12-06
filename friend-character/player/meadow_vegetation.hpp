#pragma once
#include <filesystem>
#include <memory>

namespace meadow {
struct Frame;
class Vegetation {
  public:
    explicit Vegetation(const std::filesystem::path &root);
    ~Vegetation();
    void update(const Frame &frame);
    void shadow(const Frame &frame);
    void draw(const Frame &frame);

  private:
    struct Impl;
    std::unique_ptr<Impl> impl;
};
} // namespace meadow
