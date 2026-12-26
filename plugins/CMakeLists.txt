cmake_minimum_required(VERSION 3.22)
project(TuneTrackPlugins VERSION 0.1.0 LANGUAGES C CXX)

# TuneTrack's own audio plugins (VST3), built with JUCE like the engine in ../engine.
#   cmake -S plugins -B plugins/build -A x64
#   cmake --build plugins/build --config Release --parallel

set(CMAKE_CXX_STANDARD 20)
set(CMAKE_CXX_STANDARD_REQUIRED ON)

if(DEFINED ENV{JUCE_DIR} AND NOT JUCE_SOURCE_DIR)
    set(JUCE_SOURCE_DIR "$ENV{JUCE_DIR}")
endif()
set(JUCE_SOURCE_DIR "C:/Program Files (x86)/JUCE" CACHE PATH "JUCE source checkout")
add_subdirectory("${JUCE_SOURCE_DIR}" juce EXCLUDE_FROM_ALL)

set(TT_PLUGIN_DEFINITIONS
    JUCE_WEB_BROWSER=0
    JUCE_USE_CURL=0
    JUCE_VST3_CAN_REPLACE_VST2=0
    JUCE_REPORT_APP_USAGE=0
    _CRT_SECURE_NO_WARNINGS=1
    NOMINMAX=1)

add_subdirectory(tape)
