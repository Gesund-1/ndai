cmake_minimum_required(VERSION 3.16)

project(sundai_core LANGUAGES CXX)

add_library(sundai_core SHARED
    sundai_core.cpp
)

target_compile_features(sundai_core PRIVATE cxx_std_17)

target_compile_options(sundai_core PRIVATE
    -O3
    -fvisibility=hidden
)

target_include_directories(sundai_core PUBLIC
    ${CMAKE_CURRENT_SOURCE_DIR}
)

set_target_properties(sundai_core PROPERTIES
    OUTPUT_NAME sundai_core
    CXX_VISIBILITY_PRESET default
    VISIBILITY_INLINES_HIDDEN YES
)
