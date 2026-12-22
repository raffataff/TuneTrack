#pragma once
// TT Tape signal chain, independent of any plugin format:
//   input gain -> record emphasis -> [oversampled: magnetic hysteresis] -> playback de-emphasis
//   -> bias tilt, head bump, low and high roll-off -> auto gain -> wow/flutter -> hiss -> mix -> output

#include "Filters.h"
#include "Hysteresis.h"
#include "Transport.h"

#include <juce_audio_basics/juce_audio_basics.h>
#include <juce_dsp/juce_dsp.h>

#include <array>
#include <atomic>
#include <memory>
#include <vector>

namespace tt::tape
{

struct TapeParams
{
    float inputDb = 0.0f;     // how hard the tape is hit (-18..+24)
    float bias = 0.5f;        // 0 = under-biased, gritty and bright; 1 = over-biased, clean and dark
    int speed = 1;            // 0 = 7.5 ips, 1 = 15 ips, 2 = 30 ips
    float bump = 0.5f;        // head bump amount 0..1
    float wowPct = 0.04f;     // peak speed deviation in percent (0..1)
    float flutterPct = 0.03f; // peak speed deviation in percent (0..0.3)
    float noiseDb = -90.0f;   // hiss RMS in dBFS, -90 = off
    float outputDb = 0.0f;
    float mix = 1.0f;
    bool autoGain = true;
    int quality = 1;          // 0 = 2x, 1 = 4x, 2 = 8x oversampling
    bool bypass = false;
};

// Tuning constants (the tests sweep these).
struct TapeVoicing
{
    double hScale = 0.45;          // input sample to field strength H
    double Ms = 1.0, a = 1.0 / 3.0, alpha = 1.6e-3;
    double kClean = 0.002, kDirty = 0.025; // pinning at bias 1 and 0
    double cClean = 0.97, cDirty = 0.5;    // reversibility at bias 1 and 0
    double asym = 0.02;                    // record/playback electronics: a little 2nd harmonic
    double relaxSeconds = 0.005;
    double refPeak = 0.177828;     // 0 VU: a sine at -18 dBFS RMS (-15 dBFS peak)
};

struct SpeedVoicing
{
    double emphasisHz;  // record pre-emphasis corner (NAB/CCIR time constant)
    double bumpHz;      // playback head bump
    double hfHz;        // high-frequency roll-off
    double noiseHz;     // hiss colour
    double flutterRate; // capstan turns faster at higher speed
};

const SpeedVoicing& speedVoicing (int speed);
Hysteresis::Shape shapeForBias (const TapeVoicing& v, double bias);
// Gain of the hysteresis at the reference level (1 kHz), measured by running it.
double measureHysteresisGain (const TapeVoicing& v, double bias, double peak, double freqHz = 1000.0);

class TapeEngine
{
public:
    static constexpr int maxChannels = 2;
    static constexpr int chunk = 64;
    static constexpr int numQualities = 3;

    TapeEngine();
    ~TapeEngine();

    void setVoicing (const TapeVoicing& v);   // call before prepare
    const TapeVoicing& voicing() const noexcept { return voice; }

    void prepare (double sampleRate, int numChannels);
    void reset();
    void setParams (const TapeParams& p) noexcept { target = p; }
    void process (float* const* channels, int numChannels, int numSamples) noexcept;

    int latencySamples() const noexcept { return latency; }
    int activeQuality() const noexcept { return activeQ; }
    int maxQuality() const noexcept { return maxQ; }

    // Meters, written by the audio thread, read by the editor.
    struct Meters
    {
        std::atomic<float> inPeakDb { -100.0f }, outPeakDb { -100.0f };
        std::atomic<float> tapeRmsDb { -100.0f }; // level reaching the tape (0 VU = -18)
        std::atomic<float> satDb { 0.0f };        // level change across the tape itself (negative = compressing)
    };
    const Meters& meters() const noexcept { return meter; }

    // Transfer-curve scope: (input, output) pairs of channel 1 at the tape. Single reader (the editor).
    int readScope (float* x, float* y, int maxPoints) noexcept;

private:
    void processChunk (float* const* ch, int nc, int off, int n) noexcept;
    void applySpeed (int speed);
    void applyShape (double bias);
    void applyPost (double bias, double bump);
    double normForBias (double bias) const noexcept;

    TapeVoicing voice;
    TapeParams target;
    double fs = 48000.0;
    int numCh = 2;

    std::array<std::unique_ptr<juce::dsp::Oversampling<float>>, numQualities> os;
    std::array<int, numQualities> osLatency {};
    int activeQ = 1, maxQ = 2, latency = 0, baseDelay = 0;

    std::array<Hysteresis, maxChannels> hyst;
    std::vector<double> biasNorm; // 1 / (hScale * gain) across bias 0..1
    double norm = 1.0;

    std::array<Shelf1, maxChannels> preEmph, deEmph;
    std::array<Svf, maxChannels> tilt, bumpBell, bumpDip, lowCut, highCut;
    std::array<FracDelay, maxChannels> wowLine, dryLine;
    WowFlutter wf;

    // Hiss
    std::array<uint32_t, maxChannels> rng { 0x12345678u, 0x9abcdef1u };
    std::array<double, maxChannels> hissLp {}, hissHp {};
    double hissP = 0.5, hissNorm = 1.0, hissHpCoef = 0.0;

    // Smoothing
    juce::SmoothedValue<float> inGain, outGain, mixS, hissGain, bypassS;
    double biasS = 0.5, bumpS = 0.5, chunkCoef = 0.0;
    double lastBias = -1.0, lastBump = -1.0;
    int lastSpeed = -1;

    // Scratch
    std::array<std::array<float, chunk>, maxChannels> dry {};
    std::array<float, chunk> gIn {}, gHiss {}, gMix {}, gOut {}, gByp {};
    std::array<double, chunk> delayMod {};
    int maxOsLatency = 0;

    // Meters and scope
    Meters meter;
    double tapeMs = 0.0, satIn = 1.0e-12, satOut = 1.0e-12, vuCoef = 0.0;
    static constexpr int scopeSize = 4096;
    juce::AbstractFifo scopeFifo { scopeSize };
    std::array<float, scopeSize> scopeX {}, scopeY {};
    int scopeCounter = 0, scopeDecim = 8;
};

} // namespace tt::tape
