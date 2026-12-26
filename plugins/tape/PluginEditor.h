#pragma once
// TT Tape editor: brushed-metal header, a tape transport with spinning reels, VU meter and transfer scope, and a row of
// machined knobs. Everything is vector-drawn and laid out from proportions of the 780 x 460 design size.

#include "PluginProcessor.h"
#include "TTLookAndFeel.h"

#include <array>
#include <memory>

namespace tt::tape
{

namespace gui
{
// Tape pack radius as a proportion of the reel radius (take-up a bit fuller).
inline constexpr float supplyPack = 0.70f;
inline constexpr float takeupPack = 0.82f;

class Reel final : public juce::Component
{
public:
    explicit Reel (float packProportion) : pack (packProportion) { setInterceptsMouseClicks (false, false); }
    void setAngle (float a);
    float reelRadius() const noexcept { return (float) getWidth() * 0.46f; }
    float packRadius() const noexcept { return reelRadius() * pack; }
    void paint (juce::Graphics&) override;

private:
    float pack, angle = 0.0f;
};

class VuMeter final : public juce::Component
{
public:
    VuMeter() { setInterceptsMouseClicks (false, false); }
    void setTargetVu (float vu) noexcept { targetVu = vu; }
    void tick (float dt); // spring-damped needle; repaints when it moves
    void paint (juce::Graphics&) override;

private:
    static float toPos (float vu) noexcept; // VU scale is linear in voltage
    float targetVu = -40.0f, pos = 0.0f, vel = 0.0f;
};

class TransferScope final : public juce::Component
{
public:
    static constexpr int numPoints = 600;
    TransferScope() { setInterceptsMouseClicks (false, false); }
    void push (const float* x, const float* y, int n) noexcept;
    void tick(); // decays the auto scale; repaints when anything changed
    void paint (juce::Graphics&) override;

private:
    std::array<float, numPoints> xs {}, ys {};
    int write = 0, count = 0;
    float range = 0.05f, peak = 0.0f;
    bool dirty = true;
};

class LedMeter final : public juce::Component
{
public:
    LedMeter() { setInterceptsMouseClicks (false, false); }
    void setLevel (float db);
    void paint (juce::Graphics&) override;

private:
    float level = -100.0f;
    int lit = -1;
};

class SatLamp final : public juce::Component, public juce::SettableTooltipClient
{
public:
    SatLamp() { setInterceptsMouseClicks (false, false); }
    void setAmount (float a);
    void paint (juce::Graphics&) override;

private:
    float amount = 0.0f;
};

class PowerButton final : public juce::ToggleButton
{
public:
    PowerButton() : juce::ToggleButton ("Power") {}
    void paintButton (juce::Graphics&, bool over, bool down) override; // lit while NOT bypassed
};
} // namespace gui

class TapeEditor final : public juce::AudioProcessorEditor, private juce::Timer
{
public:
    explicit TapeEditor (TapeProcessor&);
    ~TapeEditor() override;

    void paint (juce::Graphics&) override;
    void resized() override;

private:
    void timerCallback() override;
    void renderBackground (juce::Graphics&);
    juce::Rectangle<int> box (float x, float y, float w, float h) const;
    juce::Rectangle<float> boxF (float x, float y, float w, float h) const;

    using SliderAttachment = juce::AudioProcessorValueTreeState::SliderAttachment;
    using ButtonAttachment = juce::AudioProcessorValueTreeState::ButtonAttachment;
    using ComboBoxAttachment = juce::AudioProcessorValueTreeState::ComboBoxAttachment;

    enum Knob { kInput, kBias, kBump, kWow, kFlutter, kNoise, kMix, kOutput, numKnobs };

    TapeProcessor& proc;
    tt::ui::TTLookAndFeel lnf;
    juce::TooltipWindow tooltips { this, 650 };

    std::array<juce::Slider, numKnobs> knobs;
    std::array<std::unique_ptr<SliderAttachment>, numKnobs> knobAttach;

    juce::ComboBox presetBox, qualityBox;
    std::unique_ptr<ComboBoxAttachment> qualityAttach;
    juce::ToggleButton autoGain { "AUTO GAIN" };
    std::unique_ptr<ButtonAttachment> autoGainAttach;
    gui::PowerButton power;
    std::unique_ptr<ButtonAttachment> powerAttach;
    std::array<juce::TextButton, 3> speedButtons;
    std::unique_ptr<juce::ParameterAttachment> speedAttach;
    int speedIndex = 1;

    gui::Reel supply { gui::supplyPack }, takeup { gui::takeupPack };
    gui::VuMeter vu;
    gui::TransferScope scope;
    gui::LedMeter inMeter, outMeter;
    gui::SatLamp satLamp;

    juce::Image background;
    float backgroundScale = 0.0f;

    // reel motion
    float reelAngleS = 0.0f, reelAngleT = 0.0f, reelSpeed = 0.0f, wobblePhase = 0.0f, satSmooth = 0.0f;
    double lastTick = 0.0;
    std::array<float, 1024> scopeX {}, scopeY {};

    JUCE_DECLARE_NON_COPYABLE_WITH_LEAK_DETECTOR (TapeEditor)
};

} // namespace tt::tape
