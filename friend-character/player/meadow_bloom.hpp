#pragma once
#include "meadow_common.hpp"
#include <stdexcept>

namespace meadow {
// A quarter-size linear HDR buffer keeps the wide highlight filter affordable.
class Bloom {
    GLuint shader, fbo[2]{}, image[2]{};
    int width, height;

  public:
    Bloom(int w, int h, GLuint program)
        : shader(program), width(std::max(1, (w+3)/4)), height(std::max(1, (h+3)/4)) {
        glGenFramebuffers(2, fbo);
        glGenTextures(2, image);
        for (int i=0; i<2; ++i) {
            glBindFramebuffer(GL_FRAMEBUFFER, fbo[i]);
            glBindTexture(GL_TEXTURE_2D, image[i]);
            glTexImage2D(GL_TEXTURE_2D, 0, GL_RGBA16F, width, height, 0, GL_RGBA, GL_FLOAT, nullptr);
            glTexParameteri(GL_TEXTURE_2D, GL_TEXTURE_MIN_FILTER, GL_LINEAR);
            glTexParameteri(GL_TEXTURE_2D, GL_TEXTURE_MAG_FILTER, GL_LINEAR);
            glTexParameteri(GL_TEXTURE_2D, GL_TEXTURE_WRAP_S, GL_CLAMP_TO_EDGE);
            glTexParameteri(GL_TEXTURE_2D, GL_TEXTURE_WRAP_T, GL_CLAMP_TO_EDGE);
            glFramebufferTexture2D(GL_FRAMEBUFFER, GL_COLOR_ATTACHMENT0, GL_TEXTURE_2D, image[i], 0);
            if (glCheckFramebufferStatus(GL_FRAMEBUFFER) != GL_FRAMEBUFFER_COMPLETE)
                throw std::runtime_error("Incomplete highlight framebuffer");
        }
    }
    Bloom(const Bloom&) = delete;
    Bloom& operator=(const Bloom&) = delete;
    ~Bloom() {
        glDeleteTextures(2, image);
        glDeleteFramebuffers(2, fbo);
    }
    GLuint filter(GLuint scene, GLuint vao) const {
        glViewport(0,0,width,height);
        glUseProgram(shader);
        glBindVertexArray(vao);
        glActiveTexture(GL_TEXTURE0);
        GLint stage = glGetUniformLocation(shader, "stage");
        for (int pass=0; pass<3; ++pass) {
            glBindFramebuffer(GL_FRAMEBUFFER, fbo[pass%2]);
            glBindTexture(GL_TEXTURE_2D, pass==0 ? scene : image[(pass-1)%2]);
            glUniform1i(stage,pass);
            glDrawArrays(GL_TRIANGLES,0,3);
        }
        return image[0];
    }
};
}
