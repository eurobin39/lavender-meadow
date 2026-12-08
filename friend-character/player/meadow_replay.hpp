#pragma once
#include "meadow_controller.hpp"
#include <filesystem>
#include <fstream>
#include <sstream>
#include <stdexcept>
#include <vector>

namespace meadow {
// A timed control track runs through the interactive controller. Direction
// changes at row boundaries do not depend on the capture frame rate.
class Replay {
    struct Row {
        double seconds{}, yawRate{}, pitchRate{};
        Input keys;
    };
    std::vector<Row> rows;
    size_t index = 0;
    double used = 0;

  public:
    explicit Replay(const std::filesystem::path &path) {
        std::ifstream in(path);
        if (!in) throw std::runtime_error("Cannot open input track: "+path.string());
        std::string line;
        int lineNumber=0;
        while (std::getline(in,line)) {
            ++lineNumber;
            line=line.substr(0,line.find('#'));
            std::istringstream input(line);
            input >> std::ws;
            if (input.eof()) continue;
            Row row;
            int sprint;
            std::string trailing;
            if (!(input>>row.seconds>>row.keys.forward>>row.keys.right>>sprint>>row.yawRate>>row.pitchRate) ||
                (input>>trailing) || !std::isfinite(row.seconds) || row.seconds<=0 ||
                !std::isfinite(row.keys.forward) || std::abs(row.keys.forward)>1 ||
                !std::isfinite(row.keys.right) || std::abs(row.keys.right)>1 ||
                (sprint!=0 && sprint!=1) || !std::isfinite(row.yawRate) || !std::isfinite(row.pitchRate))
                throw std::runtime_error("Invalid control track at line "+std::to_string(lineNumber));
            row.keys.sprint=sprint!=0;
            rows.push_back(row);
        }
        if (rows.empty()) throw std::runtime_error("Empty input track");
    }
    void reset() { index=0; used=0; }
    void advance(Controller &driver,double seconds) {
        while (seconds>1.e-10 && index<rows.size()) {
            const auto &row=rows[index];
            const double step=std::min({seconds,row.seconds-used,1./120.});
            driver.orbit(glm::radians(row.yawRate)*step,glm::radians(row.pitchRate)*step);
            driver.step(step,row.keys);
            used+=step; seconds-=step;
            if (used+1.e-10>=row.seconds) { ++index; used=0; }
        }
        if (seconds>0.) driver.step(seconds,{});
    }
};
}
