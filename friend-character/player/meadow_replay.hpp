#pragma once
#include "meadow_controller.hpp"
#include <filesystem>
#include <fstream>
#include <sstream>
#include <stdexcept>
#include <vector>

namespace meadow {
class Replay {
    struct Row {
        double seconds{}, yawRate{}, pitchRate{};
        Input keys;
    };
    std::vector<Row> rows;
    std::size_t rowIndex = 0;
    double elapsedInRow = 0;

    static bool readRow(std::istringstream &input, Row &row) {
        int sprint;
        if (!(input >> row.seconds >> row.keys.forward >> row.keys.right
                    >> sprint >> row.yawRate >> row.pitchRate))
            return false;

        row.keys.sprint = sprint == 1;
        std::string extra;
        return !(input >> extra) && (sprint == 0 || sprint == 1)
            && std::isfinite(row.seconds) && row.seconds > 0
            && std::abs(row.keys.forward) <= 1 && std::abs(row.keys.right) <= 1
            && std::isfinite(row.yawRate) && std::isfinite(row.pitchRate);
    }

  public:
    explicit Replay(const std::filesystem::path &path) {
        std::ifstream in(path);
        if (!in) throw std::runtime_error("Cannot open input track: " + path.string());
        std::string line;
        int lineNumber = 0;
        while (std::getline(in, line)) {
            ++lineNumber;
            std::istringstream input(line.substr(0, line.find('#')));
            if ((input >> std::ws).eof()) continue;

            Row row;
            if (!readRow(input, row))
                throw std::runtime_error("Invalid control track at line " + std::to_string(lineNumber));
            rows.push_back(row);
        }
        if (rows.empty()) throw std::runtime_error("Empty input track");
    }
    void reset() {
        rowIndex = 0;
        elapsedInRow = 0;
    }

    void advance(Controller &driver, double seconds) {
        constexpr double tolerance = 1.e-10;
        while (seconds > tolerance && rowIndex < rows.size()) {
            const auto &row = rows[rowIndex];
            // End the tick at the next input change, even between rendered frames.
            const double step = std::min({seconds, row.seconds - elapsedInRow, Controller::tick});
            driver.orbit(glm::radians(row.yawRate) * step, glm::radians(row.pitchRate) * step);
            driver.step(step, row.keys);
            elapsedInRow += step;
            seconds -= step;
            if (elapsedInRow + tolerance >= row.seconds) {
                ++rowIndex;
                elapsedInRow = 0;
            }
        }
        if (seconds > 0.) driver.step(seconds, {});
    }
};
} // namespace meadow
