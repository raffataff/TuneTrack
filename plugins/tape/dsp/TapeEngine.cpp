#include "TapeEngine.h"

#include <algorithm>
#include <cmath>

namespace tt::tape
{

namespace
{
constexpr double maxWowFraction = 0.01;     // knob top: 1 % peak
constexpr double maxFlutterFraction = 0.003; // knob top: 0.3 % peak
constexpr double maxOversampledRate = 400000.0;
constexpr int biasTablePoints = 65;

inline float dbToGain (float db) noexcept { return std::pow (10.0f, db * 0.05f); }
inline float gainToDb (double g) noexcept { return (float) (20.0 * std::log10 (std::max (g, 1.0e-6))); }

inline float noiseSample (uint32_t& s) noexcept
{
    // Irwin-Hall: four uniforms make a near-Gaussian with unit variance after scaling.
    float sum = 0.0f;
    for (int i = 0; i < 4; ++i)
    {
        s ^= s << 13;
        s ^= s >> 17;
        s ^= s << 5;
        sum += (float) s * (1.0f / 4294967296.0f);
    }
    return (sum - 2.0f) * 1.7320508f;
}
} // namespace

const SpeedVoicing& speedVoicing (int speed)
{
    // Emphasis corners from the 90, 50 and 17.5 microsecond time constants.
    static const SpeedVoicing table[3] = {
        { 1768.4, 38.0, 14000.0, 5000.0, 0.5 },   // 7.5 ips
        { 3183.1, 58.0, 19500.0, 7500.0, 1.0 },   // 15 ips
        { 9094.6, 108.0, 25000.0, 11000.0, 2.0 }, // 30 ips
    };
    return table[std::clamp (speed, 0, 2)];
}

Hysteresis::Shape shapeForBias (const TapeVoicing& v, double bias)
{
    bias = std::clamp (bias, 0.0, 1.0);
    Hysteresis::Shape s;
    s.Ms = v.Ms;
    s.a = v.a;
    s.alpha = v.alpha;
    // Pinning falls geometrically and reversibility rises steeply with bias, so the hysteresis "dead zone"
    // (a low-level expander that real AC bias removes) only takes hold near the bottom of the range.
    const double u = 1.0 - bias;
    s.k = v.kClean * std::pow (v.kDirty / v.kClean, u);
    s.c = v.cClean - (v.cClean - v.cDirty) * u * u * u;
    return s;
}

double measureHysteresisGain (const TapeVoicing& v, double bias, double peak, double freqHz)
{
    constexpr double fsCal = 192000.0;
    Hysteresis h;
    h.setSampleRate (fsCal);
    h.setRelaxSeconds (v.relaxSeconds);
    h.setShape (shapeForBias (v, bias));
    h.reset();

    const double amp = peak * v.hScale;
    const int period = (int) std::lround (fsCal / freqHz);
    const int warm = period * 6, meas = period * 8;
    double ss = 0.0, sc = 0.0;
    for (int i = 0; i < warm + meas; ++i)
    {
        const double ph = 2.0 * pi * (double) i / (double) period;
        const double m = h.process (amp * std::sin (ph));
        if (i >= warm)
        {
            ss += m * std::sin (ph);
            sc += m * std::cos (ph);
        }
    }
    const double out = 2.0 / meas * std::sqrt (ss * ss + sc * sc);
    return out / amp;
}

TapeEngine::TapeEngine() = default;
TapeEngine::~TapeEngine() = default;

void TapeEngine::setVoicing (const TapeVoicing& v)
{
    voice = v;
    biasNorm.clear();
}

double TapeEngine::normForBias (double bias) const noexcept
{
    const double x = std::clamp (bias, 0.0, 1.0) * (biasTablePoints - 1);
    const int i = std::min ((int) x, biasTablePoints - 2);
    const double f = x - i;
    return biasNorm[(size_t) i] + (biasNorm[(size_t) i + 1] - biasNorm[(size_t) i]) * f;
}

void TapeEngine::prepare (double sampleRate, int numChannels)
{
    fs = sampleRate;
    numCh = std::clamp (numChannels, 1, maxChannels);

    if (biasNorm.empty())
    {
        biasNorm.resize (biasTablePoints);
        for (int i = 0; i < biasTablePoints; ++i)
        {
            const double b = (double) i / (biasTablePoints - 1);
            biasNorm[(size_t) i] = 1.0 / (voice.hScale * measureHysteresisGain (voice, b, voice.refPeak));
        }
    }

    maxQ = 0;
    for (int q = 1; q < numQualities; ++q)
        if (fs * (double) (2 << q) <= maxOversampledRate)
            maxQ = q;

    maxOsLatency = 0;
    for (int q = 0; q < numQualities; ++q)
    {
        if (q > maxQ)
        {
            os[(size_t) q].reset();
            osLatency[(size_t) q] = 0;
            continue;
        }
        os[(size_t) q] = std::make_unique<juce::dsp::Oversampling<float>> (
            (size_t) numCh, (size_t) (q + 1), juce::dsp::Oversampling<float>::filterHalfBandFIREquiripple, true, true);
        os[(size_t) q]->initProcessing ((size_t) chunk);
        osLatency[(size_t) q] = (int) std::lround (os[(size_t) q]->getLatencyInSamples());
        maxOsLatency = std::max (maxOsLatency, osLatency[(size_t) q]);
    }

    const double maxMod = WowFlutter::maxOffsetSeconds (maxWowFraction, maxFlutterFraction, 0.5) * fs;
    baseDelay = (int) std::ceil (maxMod) + SincTable::half + 2;
    latency = maxOsLatency + baseDelay;

    for (int c = 0; c < maxChannels; ++c)
    {
        wowLine[(size_t) c].prepare (baseDelay + maxOsLatency + (int) std::ceil (maxMod) + SincTable::taps);
        dryLine[(size_t) c].prepare (latency + 4);
    }
    wf.prepare (fs);

    chunkCoef = 1.0 - std::exp (-(double) chunk / (0.03 * fs));
    vuCoef = 1.0 - std::exp (-(double) chunk / (0.08 * fs));
    hissHpCoef = 1.0 - std::exp (-2.0 * pi * 30.0 / fs);

    inGain.reset (fs, 0.05);
    outGain.reset (fs, 0.05);
    mixS.reset (fs, 0.05);
    hissGain.reset (fs, 0.05);
    bypassS.reset (fs, 0.02);

    activeQ = std::clamp (target.quality, 0, maxQ);
    reset();
}

void TapeEngine::reset()
{
    for (int c = 0; c < maxChannels; ++c)
    {
        auto i = (size_t) c;
        hyst[i].setSampleRate (fs * (double) (2 << activeQ));
        hyst[i].setRelaxSeconds (voice.relaxSeconds);
        hyst[i].reset();
        preEmph[i].reset();
        deEmph[i].reset();
        tilt[i].reset();
        bumpBell[i].reset();
        bumpDip[i].reset();
        lowCut[i].reset();
        highCut[i].reset();
        wowLine[i].reset();
        dryLine[i].reset();
        hissLp[i] = hissHp[i] = 0.0;
    }
    for (auto& o : os)
        if (o)
            o->reset();
    wf.reset();

    const auto& p = target;
    inGain.setCurrentAndTargetValue (dbToGain (p.inputDb));
    outGain.setCurrentAndTargetValue (dbToGain (p.outputDb));
    mixS.setCurrentAndTargetValue (p.mix);
    hissGain.setCurrentAndTargetValue (p.noiseDb <= -89.9f ? 0.0f : dbToGain (p.noiseDb));
    bypassS.setCurrentAndTargetValue (p.bypass ? 1.0f : 0.0f);
    biasS = p.bias;
    bumpS = p.bump;
    lastSpeed = -1;
    lastBias = lastBump = -1.0;
    tapeMs = 0.0;
    scopeDecim = (2 << activeQ) * 4;
}

void TapeEngine::applySpeed (int speed)
{
    lastSpeed = std::clamp (speed, 0, 2);
    const auto& sv = speedVoicing (lastSpeed);
    for (int c = 0; c < maxChannels; ++c)
    {
        preEmph[(size_t) c].setup (fs, sv.emphasisHz, sv.emphasisHz * 3.1623);
        deEmph[(size_t) c].setup (fs, sv.emphasisHz * 3.1623, sv.emphasisHz);
    }
    hissP = std::exp (-2.0 * pi * sv.noiseHz / fs);
    hissNorm = std::sqrt ((1.0 + hissP) / (1.0 - hissP));
}

void TapeEngine::applyShape (double bias)
{
    const auto s = shapeForBias (voice, bias);
    for (auto& h : hyst)
        h.setShape (s);
    norm = normForBias (bias);
}

void TapeEngine::applyPost (double bias, double bump)
{
    const auto& sv = speedVoicing (lastSpeed);
    const double tiltDb = (0.5 - bias) * 4.0;
    const double bumpDb = bump * 4.5;
    const double lowHz = 8.0 + (sv.bumpHz * 0.38 - 8.0) * bump;
    for (int c = 0; c < maxChannels; ++c)
    {
        auto i = (size_t) c;
        tilt[i].setup (Svf::Mode::highShelf, fs, 9000.0, 0.707, tiltDb);
        bumpBell[i].setup (Svf::Mode::bell, fs, sv.bumpHz, 1.2, bumpDb);
        bumpDip[i].setup (Svf::Mode::bell, fs, sv.bumpHz * 2.2, 1.0, -0.35 * bumpDb);
        lowCut[i].setup (Svf::Mode::highpass, fs, lowHz, 0.6);
        highCut[i].setup (Svf::Mode::lowpass, fs, std::min (sv.hfHz, 0.45 * fs), 0.707);
    }
}

void TapeEngine::process (float* const* channels, int numChannels, int numSamples) noexcept
{
    const int nc = std::min (numChannels, numCh);
    if (nc <= 0)
        return;
    for (int off = 0; off < numSamples; off += chunk)
        processChunk (channels, nc, off, std::min (chunk, numSamples - off));
}

void TapeEngine::processChunk (float* const* ch, int nc, int off, int n) noexcept
{
    const auto p = target;

    // --- settings for this chunk
    const int q = std::clamp (p.quality, 0, maxQ);
    if (q != activeQ)
    {
        activeQ = q;
        for (auto& h : hyst)
        {
            h.setSampleRate (fs * (double) (2 << q));
            h.reset();
        }
        os[(size_t) q]->reset();
        scopeDecim = (2 << q) * 4;
    }
    if (p.speed != lastSpeed)
    {
        applySpeed (p.speed);
        lastBias = lastBump = -1.0;
    }
    biasS += ((double) p.bias - biasS) * chunkCoef;
    bumpS += ((double) p.bump - bumpS) * chunkCoef;
    if (std::abs (biasS - lastBias) > 1.0e-6)
        applyShape (biasS);
    if (std::abs (biasS - lastBias) > 1.0e-6 || std::abs (bumpS - lastBump) > 1.0e-6)
        applyPost (biasS, bumpS);
    lastBias = biasS;
    lastBump = bumpS;

    wf.set (p.wowPct * 0.01, p.flutterPct * 0.01, speedVoicing (lastSpeed).flutterRate);
    inGain.setTargetValue (dbToGain (p.inputDb));
    outGain.setTargetValue (dbToGain (p.outputDb));
    mixS.setTargetValue (std::clamp (p.mix, 0.0f, 1.0f));
    hissGain.setTargetValue (p.noiseDb <= -89.9f ? 0.0f : dbToGain (p.noiseDb));
    bypassS.setTargetValue (p.bypass ? 1.0f : 0.0f);

    for (int i = 0; i < n; ++i)
    {
        gIn[(size_t) i] = inGain.getNextValue();
        gOut[(size_t) i] = outGain.getNextValue();
        gMix[(size_t) i] = mixS.getNextValue();
        gHiss[(size_t) i] = hissGain.getNextValue();
        gByp[(size_t) i] = bypassS.getNextValue();
        delayMod[(size_t) i] = wf.next();
    }

    // --- input, record emphasis
    float inPk = 0.0f;
    double ms = 0.0;
    for (int c = 0; c < nc; ++c)
    {
        float* x = ch[c] + off;
        auto& d = dry[(size_t) c];
        for (int i = 0; i < n; ++i)
        {
            d[(size_t) i] = x[i];
            inPk = std::max (inPk, std::abs (x[i]));
            const double v = (double) x[i] * gIn[(size_t) i];
            ms += v * v;
            x[i] = (float) preEmph[(size_t) c].process (v);
        }
    }

    // --- tape, oversampled
    float* ptrs[maxChannels] = { ch[0] + off, nc > 1 ? ch[1] + off : nullptr };
    juce::dsp::AudioBlock<float> block (ptrs, (size_t) nc, (size_t) n);
    auto& sampler = *os[(size_t) q];
    auto up = sampler.processSamplesUp (block);
    const double hs = voice.hScale, asym = voice.asym;
    double sIn = 0.0, sOut = 0.0;
    const int nUp = (int) up.getNumSamples();
    for (int c = 0; c < nc; ++c)
    {
        float* u = up.getChannelPointer ((size_t) c);
        auto& h = hyst[(size_t) c];
        for (int i = 0; i < nUp; ++i)
        {
            const double x = u[i];
            double y = h.process (x * hs) * norm;
            y += asym * y * y;
            u[i] = (float) y;
            sIn += x * x;
            sOut += y * y;
            if (c == 0 && ++scopeCounter >= scopeDecim)
            {
                scopeCounter = 0;
                int s1, n1, s2, n2;
                scopeFifo.prepareToWrite (1, s1, n1, s2, n2);
                if (n1 > 0)
                {
                    scopeX[(size_t) s1] = (float) x;
                    scopeY[(size_t) s1] = (float) y;
                    scopeFifo.finishedWrite (1);
                }
            }
        }
    }
    sampler.processSamplesDown (block);

    // --- playback head, transport, hiss, mix
    const int bq = baseDelay + (maxOsLatency - osLatency[(size_t) q]);
    float outPk = 0.0f;
    for (int c = 0; c < nc; ++c)
    {
        auto i0 = (size_t) c;
        float* x = ch[c] + off;
        for (int i = 0; i < n; ++i)
        {
            auto ii = (size_t) i;
            double y = deEmph[i0].process (x[i]);
            y = tilt[i0].process (y);
            y = bumpBell[i0].process (y);
            y = bumpDip[i0].process (y);
            y = lowCut[i0].process (y);
            y = highCut[i0].process (y);
            if (p.autoGain)
                y /= gIn[ii];

            wowLine[i0].push ((float) y);
            y = wowLine[i0].read ((double) bq + delayMod[ii]);

            if (gHiss[ii] > 0.0f)
            {
                const double w = noiseSample (rng[i0]);
                hissLp[i0] = (1.0 - hissP) * w + hissP * hissLp[i0];
                const double v = hissLp[i0] * hissNorm;
                hissHp[i0] += (v - hissHp[i0]) * hissHpCoef;
                y += (v - hissHp[i0]) * gHiss[ii];
            }

            dryLine[i0].push (dry[i0][ii]);
            const float d = dryLine[i0].readInt (latency);
            const float wet = (d + ((float) y - d) * gMix[ii]) * gOut[ii];
            const float out = wet + (d - wet) * gByp[ii];
            x[i] = out;
            outPk = std::max (outPk, std::abs (out));
        }
    }

    // --- meters
    const float decay = 24.0f * (float) n / (float) fs; // dB per chunk
    meter.inPeakDb.store (std::max (gainToDb (inPk), meter.inPeakDb.load (std::memory_order_relaxed) - decay),
                          std::memory_order_relaxed);
    meter.outPeakDb.store (std::max (gainToDb (outPk), meter.outPeakDb.load (std::memory_order_relaxed) - decay),
                           std::memory_order_relaxed);
    tapeMs += (ms / (double) (n * nc) - tapeMs) * vuCoef;
    meter.tapeRmsDb.store ((float) (10.0 * std::log10 (tapeMs + 1.0e-12)), std::memory_order_relaxed);
    satIn += (sIn - satIn) * vuCoef;
    satOut += (sOut - satOut) * vuCoef;
    meter.satDb.store (satIn > 1.0e-9 ? (float) (10.0 * std::log10 ((satOut + 1.0e-12) / satIn)) : 0.0f,
                       std::memory_order_relaxed);
}

int TapeEngine::readScope (float* x, float* y, int maxPoints) noexcept
{
    const int ready = std::min (scopeFifo.getNumReady(), maxPoints);
    int s1, n1, s2, n2;
    scopeFifo.prepareToRead (ready, s1, n1, s2, n2);
    for (int i = 0; i < n1; ++i)
    {
        x[i] = scopeX[(size_t) (s1 + i)];
        y[i] = scopeY[(size_t) (s1 + i)];
    }
    for (int i = 0; i < n2; ++i)
    {
        x[n1 + i] = scopeX[(size_t) (s2 + i)];
        y[n1 + i] = scopeY[(size_t) (s2 + i)];
    }
    scopeFifo.finishedRead (n1 + n2);
    return n1 + n2;
}

} // namespace tt::tape
