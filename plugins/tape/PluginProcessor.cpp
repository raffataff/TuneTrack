#include "PluginProcessor.h"
#include "PluginEditor.h"

namespace tt::tape
{

namespace
{
struct Preset
{
    const char* name;
    int speed;
    float input, bias, bump, wow, flutter, noise, mix;
};

// bias, bump and mix in percent; wow and flutter in percent speed deviation; noise in dBFS (-90 = off)
constexpr Preset presets[] = {
    { "Default 15 ips",   1,  0.0f, 50.0f,  50.0f, 0.04f, 0.03f, -90.0f, 100.0f },
    { "Mix Bus Glue",     2,  3.0f, 60.0f,  35.0f, 0.02f, 0.015f, -90.0f, 100.0f },
    { "Hot 15",           1,  9.0f, 45.0f,  55.0f, 0.04f, 0.03f, -90.0f, 100.0f },
    { "Drum Smash",       1, 14.0f, 40.0f,  60.0f, 0.03f, 0.03f, -90.0f,  70.0f },
    { "Bass Weight",      1,  5.0f, 55.0f, 100.0f, 0.03f, 0.02f, -90.0f, 100.0f },
    { "Warm Keys",        0,  4.0f, 55.0f,  50.0f, 0.08f, 0.05f, -90.0f, 100.0f },
    { "Worn Cassette",    0,  6.0f, 30.0f,  40.0f, 0.45f, 0.15f, -58.0f, 100.0f },
    { "Seasick Warble",   0,  2.0f, 50.0f,  45.0f, 1.00f, 0.20f, -64.0f, 100.0f },
    { "Clean Print",      2,  0.0f, 75.0f,  25.0f, 0.01f, 0.01f, -90.0f, 100.0f },
};
constexpr int numPresets = (int) (sizeof (presets) / sizeof (presets[0]));

juce::String dbText (float v, int) { return juce::String (v, 1) + " dB"; }
juce::String pctText (float v, int) { return juce::String (juce::roundToInt (v)) + " %"; }
juce::String devText (float v, int) { return juce::String (v, v < 0.1f ? 3 : 2) + " %"; }
juce::String noiseText (float v, int) { return v <= -89.9f ? juce::String ("Off") : juce::String (v, 0) + " dB"; }

using Float = juce::AudioParameterFloat;
using Attr = juce::AudioParameterFloatAttributes;
} // namespace

juce::AudioProcessorValueTreeState::ParameterLayout TapeProcessor::createLayout()
{
    juce::AudioProcessorValueTreeState::ParameterLayout layout;
    auto pid = [] (const char* id) { return juce::ParameterID { id, 1 }; };

    layout.add (std::make_unique<Float> (pid (ids::input), "Input", juce::NormalisableRange<float> (-18.0f, 24.0f, 0.1f), 0.0f,
                                         Attr().withLabel ("dB").withStringFromValueFunction (dbText)));
    layout.add (std::make_unique<Float> (pid (ids::bias), "Bias", juce::NormalisableRange<float> (0.0f, 100.0f, 0.1f), 50.0f,
                                         Attr().withLabel ("%").withStringFromValueFunction (pctText)));
    layout.add (std::make_unique<juce::AudioParameterChoice> (pid (ids::speed), "Speed",
                                                              juce::StringArray { "7.5 ips", "15 ips", "30 ips" }, 1));
    layout.add (std::make_unique<Float> (pid (ids::bump), "Head Bump", juce::NormalisableRange<float> (0.0f, 100.0f, 0.1f), 50.0f,
                                         Attr().withLabel ("%").withStringFromValueFunction (pctText)));
    layout.add (std::make_unique<Float> (pid (ids::wow), "Wow", juce::NormalisableRange<float> (0.0f, 1.0f, 0.001f, 0.4f), 0.04f,
                                         Attr().withLabel ("%").withStringFromValueFunction (devText)));
    layout.add (std::make_unique<Float> (pid (ids::flutter), "Flutter", juce::NormalisableRange<float> (0.0f, 0.3f, 0.001f, 0.45f), 0.03f,
                                         Attr().withLabel ("%").withStringFromValueFunction (devText)));
    layout.add (std::make_unique<Float> (pid (ids::noise), "Noise", juce::NormalisableRange<float> (-90.0f, -30.0f, 0.5f), -90.0f,
                                         Attr().withLabel ("dB").withStringFromValueFunction (noiseText)));
    layout.add (std::make_unique<Float> (pid (ids::output), "Output", juce::NormalisableRange<float> (-24.0f, 12.0f, 0.1f), 0.0f,
                                         Attr().withLabel ("dB").withStringFromValueFunction (dbText)));
    layout.add (std::make_unique<Float> (pid (ids::mix), "Mix", juce::NormalisableRange<float> (0.0f, 100.0f, 0.1f), 100.0f,
                                         Attr().withLabel ("%").withStringFromValueFunction (pctText)));
    layout.add (std::make_unique<juce::AudioParameterBool> (pid (ids::autoGain), "Auto Gain", true));
    layout.add (std::make_unique<juce::AudioParameterChoice> (pid (ids::quality), "Quality",
                                                              juce::StringArray { "Eco (2x)", "Studio (4x)", "Master (8x)" }, 1));
    layout.add (std::make_unique<juce::AudioParameterBool> (pid (ids::bypass), "Bypass", false));
    return layout;
}

TapeProcessor::TapeProcessor()
    : AudioProcessor (BusesProperties()
                          .withInput ("Input", juce::AudioChannelSet::stereo(), true)
                          .withOutput ("Output", juce::AudioChannelSet::stereo(), true)),
      apvts (*this, nullptr, "TTTape", createLayout())
{
    pInput = apvts.getRawParameterValue (ids::input);
    pBias = apvts.getRawParameterValue (ids::bias);
    pSpeed = apvts.getRawParameterValue (ids::speed);
    pBump = apvts.getRawParameterValue (ids::bump);
    pWow = apvts.getRawParameterValue (ids::wow);
    pFlutter = apvts.getRawParameterValue (ids::flutter);
    pNoise = apvts.getRawParameterValue (ids::noise);
    pOutput = apvts.getRawParameterValue (ids::output);
    pMix = apvts.getRawParameterValue (ids::mix);
    pAutoGain = apvts.getRawParameterValue (ids::autoGain);
    pQuality = apvts.getRawParameterValue (ids::quality);
    pBypass = apvts.getRawParameterValue (ids::bypass);
}

TapeProcessor::~TapeProcessor() = default;

bool TapeProcessor::isBusesLayoutSupported (const BusesLayout& layouts) const
{
    const auto out = layouts.getMainOutputChannelSet();
    if (out != juce::AudioChannelSet::mono() && out != juce::AudioChannelSet::stereo())
        return false;
    return layouts.getMainInputChannelSet() == out;
}

TapeParams TapeProcessor::readParams (bool forceBypass) const
{
    TapeParams p;
    p.inputDb = pInput->load();
    p.bias = pBias->load() * 0.01f;
    p.speed = juce::roundToInt (pSpeed->load());
    p.bump = pBump->load() * 0.01f;
    p.wowPct = pWow->load();
    p.flutterPct = pFlutter->load();
    p.noiseDb = pNoise->load();
    p.outputDb = pOutput->load();
    p.mix = pMix->load() * 0.01f;
    p.autoGain = pAutoGain->load() > 0.5f;
    p.quality = juce::roundToInt (pQuality->load());
    p.bypass = forceBypass || pBypass->load() > 0.5f;
    return p;
}

void TapeProcessor::prepareToPlay (double sampleRate, int)
{
    eng.setParams (readParams (false));
    eng.prepare (sampleRate, std::max (getTotalNumInputChannels(), getTotalNumOutputChannels()));
    setLatencySamples (eng.latencySamples());
}

void TapeProcessor::run (juce::AudioBuffer<float>& buffer, bool forceBypass)
{
    juce::ScopedNoDenormals noDenormals;
    const int numIn = getTotalNumInputChannels();
    for (int c = numIn; c < buffer.getNumChannels(); ++c)
        buffer.clear (c, 0, buffer.getNumSamples());

    if (auto* ph = getPlayHead())
        if (auto pos = ph->getPosition())
            rolling.store (pos->getIsPlaying(), std::memory_order_relaxed);

    eng.setParams (readParams (forceBypass));
    eng.process (buffer.getArrayOfWritePointers(), std::min (numIn, buffer.getNumChannels()), buffer.getNumSamples());
}

void TapeProcessor::processBlock (juce::AudioBuffer<float>& buffer, juce::MidiBuffer&) { run (buffer, false); }

void TapeProcessor::processBlockBypassed (juce::AudioBuffer<float>& buffer, juce::MidiBuffer&) { run (buffer, true); }

juce::AudioProcessorParameter* TapeProcessor::getBypassParameter() const { return apvts.getParameter (ids::bypass); }

int TapeProcessor::getNumPrograms() { return numPresets; }

const juce::String TapeProcessor::getProgramName (int index)
{
    return juce::isPositiveAndBelow (index, numPresets) ? juce::String (presets[index].name) : juce::String();
}

void TapeProcessor::setCurrentProgram (int index)
{
    if (! juce::isPositiveAndBelow (index, numPresets))
        return;
    currentProgram = index;
    const auto& pr = presets[index];
    auto set = [this] (const char* id, float value)
    {
        if (auto* prm = apvts.getParameter (id))
            prm->setValueNotifyingHost (prm->convertTo0to1 (value));
    };
    set (ids::speed, (float) pr.speed);
    set (ids::input, pr.input);
    set (ids::bias, pr.bias);
    set (ids::bump, pr.bump);
    set (ids::wow, pr.wow);
    set (ids::flutter, pr.flutter);
    set (ids::noise, pr.noise);
    set (ids::mix, pr.mix);
    set (ids::output, 0.0f);
    set (ids::autoGain, 1.0f);
}

void TapeProcessor::getStateInformation (juce::MemoryBlock& destData)
{
    auto st = apvts.copyState();
    st.setProperty ("program", currentProgram, nullptr);
    if (auto xml = st.createXml())
        copyXmlToBinary (*xml, destData);
}

void TapeProcessor::setStateInformation (const void* data, int sizeInBytes)
{
    if (auto xml = getXmlFromBinary (data, sizeInBytes))
        if (xml->hasTagName (apvts.state.getType()))
        {
            auto st = juce::ValueTree::fromXml (*xml);
            currentProgram = (int) st.getProperty ("program", 0);
            apvts.replaceState (st);
        }
}

juce::AudioProcessorEditor* TapeProcessor::createEditor() { return new TapeEditor (*this); }

} // namespace tt::tape

juce::AudioProcessor* JUCE_CALLTYPE createPluginFilter() { return new tt::tape::TapeProcessor(); }
