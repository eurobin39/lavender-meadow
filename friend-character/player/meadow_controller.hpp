#pragma once

#include "meadow_terrain.hpp"
#include <algorithm>
#include <cmath>

namespace meadow {

struct Input {
    double forward = 0;
    double right = 0;
    bool sprint = false;
};

class Controller {
  public:
    static constexpr double tick = 1.0 / 120.0;
    glm::dvec3 actorWorld{0.0}, eyeWorld{0.0}, targetWorld{0.0};
    double yaw = 0, phase = 0, runBlend = 0, movingWeight = 0;
    double speed = 0, travelled = 0;

    void configureGaits(double bodyHeight, double walkSpeed, double walkSeconds, double runSpeed,
                        double runSeconds, double walkRightStrike = .5) {
        size = std::max(.05, bodyHeight);
        walk = std::max(.01, walkSpeed);
        run = std::max(walk, runSpeed);
        walkPeriod = std::max(.1, walkSeconds);
        runPeriod = std::max(.1, runSeconds);
        rightStrike = std::clamp(walkRightStrike, .3, .7);
    }

    void reset(glm::dvec2 xz = glm::dvec2(0), double heading = 0, bool scenicDemo = false) {
        xz = resolveRocks(xz, .12 * size);
        actorWorld = {xz.x, height(xz.x, xz.y), xz.y};
        yaw = heading;
        phase = supportPhase(false);
        runBlend = movingWeight = speed = travelled = 0;
        drive = turnRate = remainderTime = clock = brakeDuration = 0;
        viewYaw = wantedViewYaw = heading + (scenicDemo ? 2.58 : .10);
        elevation = wantedElevation = scenicDemo ? .095 : .14;
        boom = wantedBoom = scenicDemo ? 2.60 : 2.45;
        clearanceLift = 0;
        freeBoom = 1.;
        anchor = actorWorld + glm::dvec3(0, .56 * size, 0);
        anchorVelocity = glm::dvec3(0);
        placeCamera(0);
    }

    // Optical heading points from the camera toward the character. Positive
    // yaw turns the view from +Z to +X; positive elevation raises the eye.
    void orbit(double deltaYaw, double deltaElevation) {
        wantedViewYaw = wrap(wantedViewYaw + deltaYaw);
        wantedElevation = std::clamp(wantedElevation + deltaElevation, -.18, .99);
    }

    void setView(double heading, double inclination) {
        viewYaw = wantedViewYaw = wrap(heading);
        elevation = wantedElevation = std::clamp(inclination, -.18, .99);
        clearanceLift = 0;
        freeBoom = 1.;
        placeCamera(0);
    }

    void zoom(double wheelSteps) {
        wantedBoom = std::clamp(wantedBoom * std::exp(-.105 * wheelSteps), 1.12, 4.9);
    }

    void step(double seconds, const Input &input) { advance(seconds, input, false); }
    void stepDemo(double seconds) { advance(seconds, {}, true); }

  private:
    static constexpr double tau = 6.2831853071795864769;
    double size = 1, walk = .65748, run = 1.6408, walkPeriod = 1.125, runPeriod = 19.0 / 24;
    double rightStrike = .5, drive = 0, turnRate = 0, remainderTime = 0, clock = 0;
    double viewYaw = 0, wantedViewYaw = 0, elevation = .14, wantedElevation = .14;
    double boom = 2.45, wantedBoom = 2.45, clearanceLift = 0, freeBoom = 1.;
    glm::dvec3 anchor{0.0}, anchorVelocity{0.0};

    double brakeDuration = 0, brakeTime = 0, brakeSpeed = 0, brakeWeight = 0;
    double brakeRun = 0, brakePhase = 0, brakeAdvance = 0;

    static double wrap(double angle) { return std::remainder(angle, tau); }
    static double unit(double phase) { return phase - std::floor(phase); }
    static double smooth(double value) {
        const double u = std::clamp(value, 0., 1.);
        return u * u * (3. - 2. * u);
    }
    static double response(double a, double b, double rate) {
        return a + (b - a) * (-std::expm1(-rate * tick));
    }
    static glm::dvec2 forward(double heading) { return {std::sin(heading), std::cos(heading)}; }
    static glm::dvec2 screenRight(glm::dvec2 f) { return {-f.y, f.x}; }

    double stride() const { return (1. - runBlend) * walk * walkPeriod + runBlend * run * runPeriod; }
    double supportPhase(bool right) const {
        // Rest just after heel contact, while the other toe still bears load.
        const double interval = right ? rightStrike : 1. - rightStrike;
        return (right ? .5 : 0.) + std::clamp(.4 * (.60 - interval), .025, .065);
    }

    void startBrake() {
        brakeSpeed = speed;
        brakeWeight = movingWeight;
        brakeRun = runBlend;
        brakePhase = phase;
        brakeTime = 0;
        // Continue to the nearer upcoming double support. Walking another full
        // half-stride for a tiny key tap would feel like a delayed input.
        const double minimum = std::min(.16, .16 * speed / run);
        auto until = [&](bool right) {
            double gap = unit(supportPhase(right) - phase);
            return gap < minimum ? gap + 1. : gap;
        };
        brakeAdvance = std::min(until(false), until(true));
        if (brakeWeight < .18) {
            // A tap can end while the rear foot is still planted. Return a
            // fraction of a cycle to that support instead of swapping legs.
            const double left = std::remainder(supportPhase(false) - phase, 1.);
            const double right = std::remainder(supportPhase(true) - phase, 1.);
            brakeAdvance = std::abs(left) < std::abs(right) ? left : right;
        }
        double cadence = std::max(.65 / walkPeriod, speed / (stride() * std::max(.06, movingWeight)));
        brakeDuration = std::clamp(std::abs(brakeAdvance) / cadence, .18 + .10 * brakeRun, .59);
        if (brakeWeight < .12)
            brakeDuration = std::min(brakeDuration, .15);
    }

    // Position, traveled distance and animation all use the same resolved step.
    double translate(double metres) {
        if (metres <= 0) {
            speed = 0;
            return 0;
        }
        const glm::dvec2 old(actorWorld.x, actorWorld.z);
        glm::dvec2 step = forward(yaw) * metres;
        const double slope = (height(old.x + step.x, old.y + step.y) - actorWorld.y) / metres;
        step /= std::sqrt(1. + slope * slope);
        const glm::dvec2 next = resolveRocks(old + step, .12 * size);
        glm::dvec3 p(next.x, height(next.x, next.y), next.y);
        const double distance = glm::length(p - actorWorld);
        actorWorld = p;
        travelled += distance;
        speed = distance / tick;
        return distance;
    }

    void move(const Input &input) {
        const glm::dvec2 f = forward(viewYaw);
        const glm::dvec2 command = f * input.forward + screenRight(f) * input.right;
        const double magnitude = glm::length(command);
        if (magnitude < .008) {
            turnRate = response(turnRate, 0, 20.);
            if (brakeDuration == 0 && (speed > .00001 || movingWeight > .0001))
                startBrake();
            if (brakeDuration <= 0) {
                drive = speed = movingWeight = runBlend = 0;
                return;
            }
            brakeTime = std::min(brakeTime + tick, brakeDuration);
            const double u = brakeTime / brakeDuration;
            const double remaining = 1. - smooth(u);
            drive = brakeSpeed * remaining;
            translate(drive * tick);
            runBlend = brakeRun * remaining;
            movingWeight = brakeWeight * remaining;
            phase = unit(brakePhase + brakeAdvance * (u + .5 * u * u * (1. - u)));
            if (u >= 1.) {
                brakeDuration = drive = speed = runBlend = movingWeight = 0;
            }
            return;
        }
        brakeDuration = 0;
        const double desired = std::atan2(command.x, command.y);
        const double error = wrap(desired - yaw);
        turnRate = response(turnRate, std::clamp(error * 11., -7.5, 7.5), 19.);
        double rotation = turnRate * tick;
        if (rotation * error > 0 && std::abs(rotation) > std::abs(error)) {
            rotation = error;
            turnRate = 0;
        }
        yaw = wrap(yaw + rotation);
        // Keep the body on its turning arc and yield momentum on a reversal.
        const double alignment = smooth((std::cos(desired - yaw) + .08) / .99);
        const double goal = (input.sprint ? run : walk) * std::min(1., magnitude) * alignment;
        drive = response(drive, goal, goal > drive ? 8.5 : 12.);
        const double distance = translate(drive * tick);
        const double pace = (speed - walk) / std::max(.001, run - walk);
        const double wantedRun = smooth((pace - .04) / .92);
        runBlend = response(runBlend, wantedRun, 12.);
        if (std::abs(runBlend - wantedRun) < 1e-8)
            runBlend = wantedRun;
        const double pivot = (1. - smooth(speed / walk)) * smooth((std::abs(turnRate) - .6) / 4.3);
        movingWeight = std::clamp(std::max(speed / walk, .42 * pivot), 0., 1.);
        // At launch the shortened stride is blended with the resting stance.
        // At full stride, the distance under a planted foot equals root travel.
        const double stepLength = stride() * std::max(.11, movingWeight);
        const double rotationalTravel = std::abs(rotation) * .075 * size * pivot;
        const double maxCadence = 1.18 * ((1. - runBlend) / walkPeriod + runBlend / runPeriod);
        phase = unit(phase + std::min((distance + rotationalTravel) / stepLength, maxCadence * tick));
    }

    void demoCamera(double time) {
        auto cut = [time](double a, double b) { return smooth((time - a) / (b - a)); };
        // Open on the face and costume, see the gait in profile on the way
        // around, then reveal the hills beyond the runner's shoulders.
        wantedViewYaw = 2.58 - 2.21 * cut(1.1, 8.7) - .77 * cut(11., 18.) +
                        .42 * std::sin(std::max(0., time - 18.) * .19);
        wantedElevation = .095 + .06 * cut(3., 9.) - .055 * cut(11., 18.);
        wantedBoom = 2.60 + .28 * cut(3., 8.) - .24 * cut(11., 17.);
    }

    Input demoCommand(double time) const {
        if (time < 1.0 || (time >= 17.5 && time < 18.8))
            return {};
        const double look = 1.15 * size;
        const double nextZ = actorWorld.z + look;
        // The second run leaves the path to cross the rows, then rejoins it.
        const double meadowArc = 4.2 * (smooth((time - 20.) / 7.) - smooth((time - 31.) / 8.));
        glm::dvec2 course(pathX(nextZ) + meadowArc - actorWorld.x, look);
        course = glm::normalize(course);
        const auto f = forward(viewYaw);
        return {glm::dot(course, f), glm::dot(course, screenRight(f)),
                (time >= 4.4 && time < 13.8) || time >= 22.};
    }

    void placeCamera(double dt) {
        const glm::dvec2 look = forward(yaw) * (.10 * size * std::min(1., speed / run));
        const glm::dvec3 desired = actorWorld + glm::dvec3(look.x, .56 * size, look.y);
        // Exact solution of a critically damped spring with a fixed target
        // during one simulation tick. Track the actor root, never the head bob.
        const double omega = 14., decay = std::exp(-omega * dt);
        const auto displacement = anchor - desired;
        const auto impulse = (anchorVelocity + displacement * omega) * dt;
        anchor = desired + (displacement + impulse) * decay;
        anchorVelocity = (anchorVelocity - impulse * omega) * decay;
        anchor.y = std::max(anchor.y, height(anchor.x, anchor.z) + .32 * size);
        targetWorld = anchor;
        const glm::dvec2 f = forward(viewYaw);
        const double d = boom * size, horizontal = d * std::cos(elevation);
        const glm::dvec3 offset(-f.x * horizontal, d * std::sin(elevation), -f.y * horizontal);
        // Constrain the entire sight line over a crest, not only its endpoint.
        // Raise immediately to clear a ridge, then ease the boom back down.
        double requiredLift = 0;
        const int samples = std::clamp(int(std::ceil(horizontal / (.15 * size))), 8, 36);
        for (int i = 1; i <= samples; ++i) {
            const double t = double(i) / samples;
            const auto sample = anchor + t * offset;
            requiredLift = std::max(requiredLift, (height(sample.x, sample.z) + .10 * size - sample.y) / t);
        }
        clearanceLift = std::max(requiredLift, clearanceLift * std::exp(-6. * dt));
        const glm::dvec3 ray = offset + glm::dvec3(0, clearanceLift, 0);
        // A trunk can stand higher than the entire camera boom. Pull the eye
        // in front of it and gently release the compression after passing it.
        const auto obstructed = [&](double t) {
            const auto p = anchor + t * ray;
            return blockerTop(p.x, p.z, .10 * size) > p.y - .07 * size;
        };
        double allowed = 1.;
        for (int i = 1; i <= samples; ++i) {
            if (!obstructed(double(i) / samples))
                continue;
            double near = double(i - 1) / samples, far = double(i) / samples;
            for (int j = 0; j < 5; ++j) {
                const double mid = .5 * (near + far);
                if (obstructed(mid))
                    far = mid;
                else
                    near = mid;
            }
            allowed = std::max(.025, near - .035 * size / d);
            break;
        }
        freeBoom = std::min(allowed, 1. - (1. - freeBoom) * std::exp(-6. * dt));
        eyeWorld = anchor + freeBoom * ray;
    }

    void advance(double seconds, const Input &input, bool demo) {
        if (!(seconds > 0) || !std::isfinite(seconds))
            return;
        remainderTime += seconds;
        while (remainderTime + 1.e-10 >= tick) {
            const double time = clock + .5 * tick;
            if (demo)
                demoCamera(time);
            viewYaw = wrap(viewYaw + wrap(wantedViewYaw - viewYaw) * (-std::expm1(-20. * tick)));
            elevation = response(elevation, wantedElevation, 20.);
            boom = response(boom, wantedBoom, 13.);
            move(demo ? demoCommand(time) : input);
            placeCamera(tick);
            clock += tick;
            remainderTime -= tick;
        }
    }
};

} // namespace meadow
