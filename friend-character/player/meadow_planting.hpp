#pragma once
#include <algorithm>
#include <cmath>

namespace meadow {
inline constexpr double lavenderSpacing = 1.20;
inline double lavenderWarp(double z) {
    return .22 * z + 1.55 * std::sin(.080 * z + .55) + .47 * std::sin(.18 * z - .48);
}
inline double lavenderCross(double x, double z) {
    return x + lavenderWarp(z);
}
inline float lavenderSmooth(double a, double b, double x) {
    double t = std::clamp((x - a) / (b - a), 0.0, 1.0);
    return float(t * t * (3.0 - 2.0 * t));
}
inline float lavenderField(double x, double z) {
    const double growth = .57 + .23 * std::cos(.054 * x + .030 * z + .45) +
                          .22 * std::sin(.078 * z + .021 * x + .55) +
                          .13 * std::sin(.127 * x - .064 * z + .70);
    const double u = (x + .17 * z + 3.4 * std::sin(.041 * z + .32)) / 47. + .47;
    const double v = (z - .16 * x + 4.8 * std::sin(.037 * x - .74)) / 66. + .55;
    const double i = std::floor(u), j = std::floor(v);
    double code = std::fmod(13. * i + 31. * j + 7. * i * j + 5. * i * i + 3. * j * j + 34., 89.);
    if (code < 0)
        code += 89.;
    const bool flowering = (i == 0. && j == 0.) || code < 49.;
    if (!flowering)
        return 0.f;
    const double edge = std::min(47. * std::min(u - i, 1. - u + i), 66. * std::min(v - j, 1. - v + j));
    return lavenderSmooth(.20, 1.8, edge) * lavenderSmooth(.23, .72, growth);
}
inline float lavenderRows(double x, double z) {
    const double u = lavenderCross(x, z) / lavenderSpacing;
    const double distance = std::abs(u - std::floor(u) - .5) * lavenderSpacing;
    return lavenderField(x, z) * (1.f - lavenderSmooth(.16, .43, distance));
}
} // namespace meadow
