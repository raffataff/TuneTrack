set(TAPE_DSP_SOURCES ${CMAKE_CURRENT_SOURCE_DIR}/dsp/TapeEngine.cpp)
set(TAPE_PLUGIN_SOURCES
    ${CMAKE_CURRENT_SOURCE_DIR}/PluginProcessor.cpp
    ${CMAKE_CURRENT_SOURCE_DIR}/PluginEditor.cpp)

juce_add_plugin(TTTape
    COMPANY_NAME "TuneTrack"
    PLUGIN_MANUFACTURER_CODE Tntk
    PLUGIN_CODE Tape
    FORMATS VST3
    PRODUCT_NAME "TT Tape"
    IS_SYNTH FALSE
    NEEDS_MIDI_INPUT FALSE
    NEEDS_MIDI_OUTPUT FALSE
    IS_MIDI_EFFECT FALSE
    VST3_CATEGORIES Fx Distortion
    COPY_PLUGIN_AFTER_BUILD FALSE
    NEEDS_WEB_BROWSER FALSE
    NEEDS_CURL FALSE)

target_sources(TTTape PRIVATE ${TAPE_DSP_SOURCES} ${TAPE_PLUGIN_SOURCES})
target_include_directories(TTTape PRIVATE ${CMAKE_CURRENT_SOURCE_DIR} ${CMAKE_CURRENT_SOURCE_DIR}/../common)
target_compile_definitions(TTTape PUBLIC ${TT_PLUGIN_DEFINITIONS})
target_link_libraries(TTTape
    PRIVATE
        juce::juce_audio_utils
        juce::juce_dsp
    PUBLIC
        juce::juce_recommended_config_flags
        juce::juce_recommended_lto_flags
        juce::juce_recommended_warning_flags)

# Measurement suite (DSP only): tt-tape-tests [all | tune k=v ...]
juce_add_console_app(tt-tape-tests PRODUCT_NAME "tt-tape-tests")
target_sources(tt-tape-tests PRIVATE tests/TapeTests.cpp ${TAPE_DSP_SOURCES})
target_include_directories(tt-tape-tests PRIVATE ${CMAKE_CURRENT_SOURCE_DIR})
target_compile_definitions(tt-tape-tests PRIVATE ${TT_PLUGIN_DEFINITIONS} JUCE_STANDALONE_APPLICATION=1)
target_link_libraries(tt-tape-tests
    PRIVATE
        juce::juce_audio_basics
        juce::juce_dsp
    PUBLIC
        juce::juce_recommended_config_flags)

# Editor snapshot without a host or audio device: tt-tape-snapshot <out.png> [scale]
juce_add_console_app(tt-tape-snapshot PRODUCT_NAME "tt-tape-snapshot")
target_sources(tt-tape-snapshot PRIVATE tests/Snapshot.cpp ${TAPE_DSP_SOURCES} ${TAPE_PLUGIN_SOURCES})
target_include_directories(tt-tape-snapshot PRIVATE ${CMAKE_CURRENT_SOURCE_DIR} ${CMAKE_CURRENT_SOURCE_DIR}/../common)
target_compile_definitions(tt-tape-snapshot PRIVATE ${TT_PLUGIN_DEFINITIONS} JUCE_STANDALONE_APPLICATION=1
    JUCE_MODAL_LOOPS_PERMITTED=1)
target_link_libraries(tt-tape-snapshot
    PRIVATE
        juce::juce_audio_utils
        juce::juce_dsp
    PUBLIC
        juce::juce_recommended_config_flags)
