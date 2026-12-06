#pragma once

// Included after the player's character sampler and bind-pose outsole points.
class MeadowFooting {
    struct Leg {
        int thigh = -1, shin = -1, ankle = -1;
        bool planted = false;
        double endOfStance = 0, lastPhase = 0, releaseTime = .25, releaseDuration = .20;
        glm::dvec2 offset{0.}, releaseOffset{0.};
        double releaseLift = 0;
    };
    const FootContact &soles;
    Leg legs[2];
    double bodyHeight, walkStance, runStance, walkStrike, runStrike;
    bool previous = false;
    glm::dvec3 lastRoot{0.};
    std::vector<vec3> lastSoles;
    double pelvisDrop = 0;

    static double blend(double x) {
        x = std::clamp(x, 0., 1.);
        return x * x * (3. - 2. * x);
    }
    static double cycle(double x) { return x - std::floor(x); }
    static quat between(vec3 from, vec3 to) {
        const float cosine = std::clamp(glm::dot(from, to), -1.f, 1.f);
        if (cosine < -.9999f) {
            vec3 axis = glm::cross(from, std::abs(from.x) < .8f ? vec3(1, 0, 0) : vec3(0, 1, 0));
            return glm::angleAxis(3.14159265f, glm::normalize(axis));
        }
        const vec3 axis = glm::cross(from, to);
        return glm::normalize(quat(1.f + cosine, axis.x, axis.y, axis.z));
    }
    static mat4 rotateAtJoint(mat4 joint, quat r) {
        const vec4 origin = joint[3];
        joint = glm::mat4_cast(r) * joint;
        joint[3] = origin;
        return joint;
    }

    static void alignLeg(Character &c, const Leg &leg, vec3 target) {
        auto hip = c.global[leg.thigh], knee = c.global[leg.shin], ankle = c.global[leg.ankle];
        const vec3 h(hip[3]), k(knee[3]), a(ankle[3]);
        const float upper = glm::length(k - h), lower = glm::length(a - k);
        if (upper < 1.e-5f || lower < 1.e-5f || glm::length(target - h) < 1.e-5f)
            return;
        const vec3 ray = glm::normalize(target - h), oldRay = glm::normalize(a - h);
        const float reach =
            std::clamp(glm::length(target - h), std::abs(upper - lower) + .0001f, upper + lower - .00001f);
        vec3 bend = k - h - oldRay * glm::dot(k - h, oldRay);
        if (glm::length(bend) < .002f * (upper + lower))
            bend = vec3(0, 0, 1) - oldRay * oldRay.z;
        if (glm::length(bend) < .00001f)
            bend = vec3(1, 0, 0) - oldRay * oldRay.x;
        bend = between(oldRay, ray) * glm::normalize(bend);
        const float along = (upper * upper - lower * lower + reach * reach) / (2.f * reach);
        const vec3 desiredKnee =
            h + ray * along + bend * std::sqrt(std::max(0.f, upper * upper - along * along));
        hip = rotateAtJoint(hip, between(glm::normalize(k - h), glm::normalize(desiredKnee - h)));
        knee = hip * c.local[leg.shin];
        const mat4 rotatedAnkle = knee * c.local[leg.ankle];
        const vec3 joint(knee[3]), end(rotatedAnkle[3]);
        knee = rotateAtJoint(knee,
                             between(glm::normalize(end - joint), glm::normalize(h + ray * reach - joint)));
        // Keep the captured pitch about the shoe: the heel can roll onto the
        // toe even while the load-bearing point stays in one place.
        ankle[3] = (knee * c.local[leg.ankle])[3];
        c.local[leg.thigh] = glm::inverse(c.global[c.parents[leg.thigh]]) * hip;
        c.local[leg.shin] = glm::inverse(hip) * knee;
        c.local[leg.ankle] = glm::inverse(knee) * ankle;
    }

    double horizontalLock(int side, const meadow::Controller &d, double dt, glm::dvec2 delta) {
        Leg &leg = legs[side];
        const double strike = walkStrike + (runStrike - walkStrike) * d.runBlend;
        const double p = cycle(d.phase - (side == 1 ? strike : 0.));
        const double stance = walkStance + (runStance - walkStance) * d.runBlend;
        const bool still = d.movingWeight < .0001;
        const bool wrapped = p + .45 < leg.lastPhase;
        // After the new heel takes weight during braking, lift and gather a
        // far trailing foot instead of dragging it into the standing stance.
        const bool gather = d.movingWeight < .46 && p > .37 && p < .72 &&
                            cycle(d.phase - (side == 0 ? strike : 0.)) < .19 &&
                            glm::length(leg.offset) > .085 * bodyHeight;
        if (leg.planted && (gather || (!still && (wrapped || p >= leg.endOfStance)))) {
            leg.planted = false;
            leg.releaseTime = 0;
            leg.releaseOffset = leg.offset;
            leg.releaseDuration = std::clamp(.15 + .50 * glm::length(leg.offset) / bodyHeight, .15, .25);
            leg.releaseLift = std::min(.045 * bodyHeight, .32 * glm::length(leg.offset));
        }
        const bool settling = still && leg.releaseTime >= leg.releaseDuration;
        const bool touchdown =
            !still && p < stance && (wrapped || !previous || leg.lastPhase < 0. || p < .045);
        if (!leg.planted && (settling || touchdown)) {
            leg.planted = true;
            leg.endOfStance = stance;
            if (previous)
                leg.offset -= delta;
        } else if (leg.planted && previous) {
            leg.offset -= delta;
        }
        if (!leg.planted) {
            constexpr double toeRoll = .032;
            // Keep the material point fixed through the first part of toe-off;
            // begin advancing the trailing shoe after it has left the floor.
            if (previous && leg.releaseTime < toeRoll) {
                leg.offset -= delta;
                leg.releaseOffset = leg.offset;
            }
            leg.releaseTime = std::min(leg.releaseDuration, leg.releaseTime + dt);
            const double u = std::max(0., leg.releaseTime - toeRoll) / (leg.releaseDuration - toeRoll);
            leg.offset = leg.releaseOffset * (1. - blend(u));
        }
        const double maxOffset = .245 * bodyHeight, length = glm::length(leg.offset);
        if (length > maxOffset)
            leg.offset *= maxOffset / length;
        leg.lastPhase = p;
        if (leg.planted)
            return 0.;
        const double u = std::clamp((p - leg.endOfStance) / (1. - leg.endOfStance), 0., 1.);
        const double transition = blend(d.movingWeight / .11) * (1. - blend((d.movingWeight - .82) / .18));
        const double swing = .070 * bodyHeight * std::sin(3.14159265359 * u) * transition;
        const double release =
            leg.releaseLift * std::pow(std::sin(3.14159265359 * leg.releaseTime / leg.releaseDuration), 2.);
        const double toeClearance = .014 * bodyHeight * transition * blend(leg.releaseTime / .032) *
                                    (1. - blend((leg.releaseTime - .035) / .10));
        return std::max({swing, release, toeClearance});
    }

  public:
    MeadowFooting(const Character &c, const FootContact &points, double height, double walk, double run)
        : soles(points), bodyHeight(height), walkStance(walk), runStance(run),
          walkStrike(c.clips[c.namedClip("Walk")].rightStrike),
          runStrike(c.clips[c.namedClip("Run")].rightStrike) {
        const char *names[][3] = {{"LeftUpLeg", "LeftLeg", "LeftFoot"},
                                  {"RightUpLeg", "RightLeg", "RightFoot"}};
        for (int s = 0; s < 2; s++) {
            int chain[3] = {-1, -1, -1};
            for (size_t n = 0; n < c.model.nodes.size(); ++n) {
                const auto &full = c.model.nodes[n].name;
                const auto colon = full.rfind(':');
                const auto name = full.substr(colon == std::string::npos ? 0 : colon + 1);
                for (int j = 0; j < 3; j++)
                    if (name == names[s][j])
                        chain[j] = int(n);
            }
            if (chain[0] >= 0 && chain[1] >= 0 && chain[2] >= 0 && c.parents[chain[0]] >= 0 &&
                c.parents[chain[1]] == chain[0] && c.parents[chain[2]] == chain[1]) {
                legs[s].thigh = chain[0];
                legs[s].shin = chain[1];
                legs[s].ankle = chain[2];
            }
        }
    }

    void reset() {
        previous = false;
        lastSoles.clear();
        pelvisDrop = 0;
        for (auto &leg : legs) {
            leg.planted = false;
            leg.offset = leg.releaseOffset = glm::dvec2(0.);
            leg.releaseTime = leg.releaseDuration = .20;
            leg.releaseLift = 0;
            leg.lastPhase = -1.;
        }
    }

    mat4 place(Character &c, const meadow::Frame &f, const meadow::Controller &d, double dt) {
        if (previous && (glm::length(d.actorWorld - lastRoot) > bodyHeight || dt > .30))
            reset();
        const vec3 ground = meadow::normal(d.actorWorld.x, d.actorWorld.z);
        const vec3 up = glm::normalize(glm::mix(vec3(0, 1, 0), ground, float(.10 + .11 * d.movingWeight)));
        const vec3 heading(std::sin(d.yaw), 0, std::cos(d.yaw));
        const vec3 right = glm::normalize(glm::cross(up, heading));
        const glm::mat3 body(right, up, glm::cross(right, up)), inverse = glm::transpose(body);
        mat4 actor(body);
        actor[3] = vec4(f.actor, 1);
        const bool hasLegs = legs[0].ankle >= 0 && legs[1].ankle >= 0;
        if (hasLegs) {
            for (const auto &leg : legs) {
                const vec3 a = body * vec3(c.global[leg.ankle][3]);
                const vec3 n = inverse * meadow::normal(d.actorWorld.x + a.x, d.actorWorld.z + a.z);
                quat tilt = shortestSlerp(quat(1, 0, 0, 0), between(vec3(0, 1, 0), glm::normalize(n)), .80f);
                const mat4 foot = rotateAtJoint(c.global[leg.ankle], tilt);
                c.local[leg.ankle] = glm::inverse(c.global[leg.shin]) * foot;
            }
            c.computeGlobalNodeTransform();
        }
        vec3 neutralShift[2]{};
        for (int s = 0; s < 2; s++) {
            const float width = float((s == 0 ? 1. : -1.) * (1. - d.movingWeight) * bodyHeight);
            if (hasLegs)
                neutralShift[s] = body * vec3(.022f * width, 0, .017f * width);
        }
        std::vector<vec3> points;
        points.reserve(soles.points.size());
        float minY[2] = {1.e6f, 1.e6f}, plane[2] = {1.e6f, 1.e6f};
        std::vector<mat4> palette;
        size_t previousPrim = c.primitives.size();
        for (const auto &v : soles.points) {
            const auto &prim = c.primitives[v.primitive];
            if (previousPrim != v.primitive) {
                previousPrim = v.primitive;
                palette = c.updateSkinning(prim.node);
            }
            const vec3 local = c.cpuVertex(prim, v.vertex, palette);
            const vec3 p = body * local + neutralShift[v.side];
            minY[v.side] = std::min(minY[v.side], local.y);
            plane[v.side] = std::min(plane[v.side], glm::dot(p, ground) / ground.y);
            points.push_back(p);
        }
        if (points.empty())
            return actor;
        if (!hasLegs) {
            actor[3].y += -std::min(plane[0], plane[1]) +
                          float(d.movingWeight) * std::max(0.f, std::min(minY[0], minY[1]));
            return actor;
        }
        glm::dvec2 delta[2]{glm::dvec2(0), glm::dvec2(0)};
        int counts[2]{};
        if (previous)
            for (size_t i = 0; i < points.size(); ++i) {
                int side = soles.points[i].side;
                if (glm::dot(points[i], ground) / ground.y > plane[side] + .0014 * bodyHeight)
                    continue;
                const auto diff = points[i] - lastSoles[i];
                delta[side] += glm::dvec2(diff.x, diff.z);
                ++counts[side];
            }
        glm::vec3 ankleDelta[2]{};
        double drop = 0;
        for (int s = 0; s < 2; s++) {
            auto &leg = legs[s];
            if (counts[s])
                delta[s] = delta[s] / double(counts[s]) +
                           glm::dvec2(d.actorWorld.x - lastRoot.x, d.actorWorld.z - lastRoot.z);
            const double lift = horizontalLock(s, d, dt, delta[s]);
            const auto off = leg.offset;
            const double translatedPlane = plane[s] + (off.x * ground.x + off.y * ground.z) / ground.y;
            const double clearance = std::max(0.f, minY[s]) * d.movingWeight + lift;
            ankleDelta[s] = neutralShift[s] + vec3(off.x, clearance - translatedPlane, off.y);
            const vec3 h = body * vec3(c.global[leg.thigh][3]), k = body * vec3(c.global[leg.shin][3]),
                       a = body * vec3(c.global[leg.ankle][3]);
            const double reach = (glm::length(h - k) + glm::length(k - a)) * .997;
            const auto dest = a + ankleDelta[s] - h;
            const double horizontal = std::hypot(dest.x, dest.z);
            if (dest.y < 0 && horizontal < reach)
                drop = std::min(drop, double(dest.y) +
                                          std::sqrt(std::max(0., reach * reach - horizontal * horizontal)));
        }
        drop = std::max(drop, -.080 * bodyHeight);
        pelvisDrop = std::min(drop, pelvisDrop * std::exp(-12. * dt));
        for (int s = 0; s < 2; s++) {
            const auto &leg = legs[s];
            const vec3 a(c.global[leg.ankle][3]);
            alignLeg(c, leg, a + inverse * (ankleDelta[s] - vec3(0, pelvisDrop, 0)));
        }
        c.computeGlobalNodeTransform();
        actor[3].y += float(pelvisDrop);
        lastSoles = std::move(points);
        lastRoot = d.actorWorld;
        previous = true;
        return actor;
    }
};
