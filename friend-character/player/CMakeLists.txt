cmake_minimum_required(VERSION 3.16)
project(character_player LANGUAGES C CXX)

set(CMAKE_CXX_STANDARD 17)
set(CMAKE_CXX_STANDARD_REQUIRED ON)
set(CMAKE_CXX_EXTENSIONS OFF)

# Reuse the course starter's local libraries and original shader compiler.
set(LAB4_ROOT "" CACHE PATH "Optional external course Lab 4 directory")
if(NOT LAB4_ROOT)
    set(LAB4_ROOT "${CMAKE_CURRENT_BINARY_DIR}/lab4-src")
    set(source_archive "${CMAKE_CURRENT_SOURCE_DIR}/vendor/lab4-source.tar.gz")
    file(SHA256 "${source_archive}" source_hash)
    if(NOT EXISTS "${LAB4_ROOT}/${source_hash}")
        file(MAKE_DIRECTORY "${LAB4_ROOT}")
        execute_process(COMMAND "${CMAKE_COMMAND}" -E tar xzf "${source_archive}"
                        WORKING_DIRECTORY "${LAB4_ROOT}" RESULT_VARIABLE extract_status)
        if(NOT extract_status EQUAL 0)
            message(FATAL_ERROR "Could not unpack the bundled Lab 4 source libraries.")
        endif()
        file(WRITE "${LAB4_ROOT}/${source_hash}" "")
    endif()
endif()
if(CMAKE_VERSION VERSION_GREATER_EQUAL "4.0" AND NOT DEFINED CMAKE_POLICY_VERSION_MINIMUM)
    # The optional original course libraries declare an older CMake policy baseline.
    set(CMAKE_POLICY_VERSION_MINIMUM 3.5)
endif()
find_package(OpenGL REQUIRED)
add_subdirectory("${LAB4_ROOT}/external" "${CMAKE_CURRENT_BINARY_DIR}/external")
if(APPLE)
    target_compile_options(glfw PRIVATE -Wno-deprecated-declarations)
endif()
add_executable(character_player character.cpp meadow_common.cpp meadow_scene.cpp
    meadow_terrain.cpp meadow_vegetation.cpp meadow_sculpture.cpp "${LAB4_ROOT}/lab4/render/shader.cpp")
target_include_directories(character_player PRIVATE
    "${LAB4_ROOT}/external/glfw-3.1.2/include"
    "${LAB4_ROOT}/external/glm-0.9.7.1"
    "${LAB4_ROOT}/external/tinygltf-2.9.3"
    "${LAB4_ROOT}/lab4")
target_compile_definitions(character_player PRIVATE PLAYER_DIRECTORY="${CMAKE_CURRENT_SOURCE_DIR}")
target_link_libraries(character_player PRIVATE glad glfw OpenGL::GL)
