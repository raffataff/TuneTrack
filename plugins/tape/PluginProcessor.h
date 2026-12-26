#pragma once

#include "dsp/TapeEngine.h"

#include <juce_audio_processors/juce_audio_processors.h>

namespace tt::tape
{

namespace ids
{
inline constexpr const char* input = "input";
inline constexpr const char* bias = "bias";
inline constexpr const char* speed = "speed";
inline constexpr const char* bump = "bump";
inline constexpr const char* wow = "wow";
inline constexpr const char* flutter = "flutter";
inline constexpr const char* noise = "noise";
inline constexpr const char* output = "output";
inline constexpr const char* mix = "mix";
inline constexpr const char* autoGain = "autogain";
inline constexpr const char* quality = "quality";
inline constexpr const char* bypass = "bypass";
} // namespace ids

class TapeProcessor final : public juce::AudioProcessor
{
public:
    TapeProcessor();
    ~TapeProcessor() override;

    void prepareToPlay (double sampleRate, int samplesPerBlock) override;
    void releaseResources() override {}
    bool isBusesLayoutSupported (const BusesLayout& layouts) const override;

    void processBlock (juce::AudioBuffer<float>&, juce::MidiBuffer&) override;
    void processBlockBypassed (juce::AudioBuffer<float>&, juce::MidiBuffer&) override;
    using AudioProcessor::processBlock;

    juce::AudioProcessorEditor* createEditor() override;
    bool hasEditor() const override { return true; }

    const juce::String getName() const override { return "TT Tape"; }
    bool acceptsMidi() const override { return false; }
    bool producesMidi() const override { return false; }
    bool isMidiEffect() const override { return false; }
    double getTailLengthSeconds() const override { return 0.0; }
    juce::AudioProcessorParameter* getBypassParameter() const override;

    int getNumPrograms() override;
    int getCurrentProgram() override { return currentProgram; }
    void setCurrentProgram (int index) override;
    const juce::String getProgramName (int index) override;
    void changeProgramName (int, const juce::String&) override {}

    void getStateInformation (juce::MemoryBlock& destData) override;
    void setStateInformation (const void* data, int sizeInBytes) override;

    juce::AudioProcessorValueTreeState& state() noexcept { return apvts; }
    TapeEngine& engine() noexcept { return eng; }
    const TapeEngine& engine() const noexcept { return eng; }

    // True while the host transport is playing (the editor spins the reels).
    std::atomic<bool> rolling { false };

    static juce::AudioProcessorValueTreeState::ParameterLayout createLayout();

private:
    TapeParams readParams (bool forceBypass) const;
    void run (juce::AudioBuffer<float>& buffer, bool forceBypass);

    juce::AudioProcessorValueTreeState apvts;
    TapeEngine eng;
    int currentProgram = 0;

    std::atomic<float>* pInput = nullptr;
    std::atomic<float>* pBias = nullptr;
    std::atomic<float>* pSpeed = nullptr;
    std::atomic<float>* pBump = nullptr;
    std::atomic<float>* pWow = nullptr;
    std::atomic<float>* pFlutter = nullptr;
    std::atomic<float>* pNoise = nullptr;
    std::atomic<float>* pOutput = nullptr;
    std::atomic<float>* pMix = nullptr;
    std::atomic<float>* pAutoGain = nullptr;
    std::atomic<float>* pQuality = nullptr;
    std::atomic<float>* pBypass = nullptr;

    JUCE_DECLARE_NON_COPYABLE_WITH_LEAK_DETECTOR (TapeProcessor)
};

} // namespace tt::tape
