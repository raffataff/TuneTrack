// Renders the TT Tape editor to a PNG after feeding the processor some audio, so the look can be checked
// without a host or an audio device:  tt-tape-snapshot <out.png> [scale]

#include "PluginEditor.h"
#include "PluginProcessor.h"

#include <juce_audio_utils/juce_audio_utils.h>

#include <cmath>
#include <cstdio>

using namespace tt::tape;

namespace
{
constexpr double kPi = 3.14159265358979323846;

int runSnapshot (const char* outPath, float scale)
{
    juce::ScopedJuceInitialiser_GUI gui;
    TapeProcessor proc;
    proc.setPlayConfigDetails (2, 2, 48000, 512);
    proc.prepareToPlay (48000, 512);
    if (auto* prm = proc.state().getParameter (ids::input))
        prm->setValueNotifyingHost (prm->convertTo0to1 (6.0f));

    std::unique_ptr<juce::AudioProcessorEditor> ed (proc.createEditorAndMakeActive());
    if (! ed)
        return 2;
    juce::AudioBuffer<float> buf (2, 512);
    juce::MidiBuffer midi;
    double ph = 0;
    for (int b = 0; b < 120; ++b)
    {
        for (int i = 0; i < 512; ++i)
        {
            const float v = (float) (0.09 * std::sin (ph) + 0.04 * std::sin (ph * 1.5) + 0.03 * std::sin (ph * 2.01));
            ph += 2.0 * kPi * 110.0 / 48000.0;
            buf.setSample (0, i, v);
            buf.setSample (1, i, v);
        }
        proc.processBlock (buf, midi);
        juce::MessageManager::getInstance()->runDispatchLoopUntil (8);
    }
    auto img = ed->createComponentSnapshot (ed->getLocalBounds(), true, scale);
    juce::File out (juce::File::getCurrentWorkingDirectory().getChildFile (outPath));
    out.deleteFile();
    juce::FileOutputStream os (out);
    juce::PNGImageFormat png;
    const bool ok = os.openedOk() && png.writeImageToStream (img, os);
    std::printf ("%s %s (%d x %d)\n", ok ? "wrote" : "could not write", out.getFullPathName().toRawUTF8(), img.getWidth(),
                 img.getHeight());
    ed.reset();
    return ok ? 0 : 1;
}

} // namespace

int main (int argc, char** argv)
{
    return runSnapshot (argc > 1 ? argv[1] : "tape-editor.png", argc > 2 ? (float) std::atof (argv[2]) : 1.0f);
}
