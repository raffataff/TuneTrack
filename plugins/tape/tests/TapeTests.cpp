// TT Tape measurement suite.
//   tt-tape-tests            run every check, print the numbers, exit 1 if any fails
//   tt-tape-tests tune k=v.. print gain/THD tables for a voicing (hScale, kClean, kDirty, cClean, cDirty, relax)

#include "dsp/TapeEngine.h"


#include <chrono>
#include <cstdarg>
#include <cstdlib>
#include <cmath>
#include <cstdio>
#include <functional>
#include <map>
#include <string>
#include <vector>

using namespace tt::tape;

namespace
{
using Signal = std::vector<float>;
constexpr double kPi = 3.14159265358979323846;

int failures = 0;

void check (bool ok, const std::string& what)
{
    std::printf ("  [%s] %s\n", ok ? "PASS" : "FAIL", what.c_str());
    if (! ok)
        ++failures;
}

std::string fmt (const char* f, ...)
{
    char buf[512];
    va_list ap;
    va_start (ap, f);
    std::vsnprintf (buf, sizeof (buf), f, ap);
    va_end (ap);
    return buf;
}

double db (double g) { return 20.0 * std::log10 (std::max (g, 1.0e-12)); }

TapeParams cleanParams()
{
    TapeParams p;
    p.wowPct = 0.0f;
    p.flutterPct = 0.0f;
    p.noiseDb = -90.0f;
    return p;
}

Signal sine (double f, double fs, int n, double peak)
{
    Signal s ((size_t) n);
    for (int i = 0; i < n; ++i)
        s[(size_t) i] = (float) (peak * std::sin (2.0 * kPi * f * i / fs));
    return s;
}

// Runs a mono signal through both channels; returns channel 1 (and channel 2 in *right).
Signal run (TapeEngine& e, const Signal& in, int block = 512, Signal* right = nullptr)
{
    Signal l = in, r = in;
    for (size_t off = 0; off < in.size(); off += (size_t) block)
    {
        const int n = (int) std::min ((size_t) block, in.size() - off);
        float* ch[2] = { l.data() + off, r.data() + off };
        e.process (ch, 2, n);
    }
    if (right)
        *right = r;
    return l;
}

struct Tone
{
    double amp, phase;
};

Tone tone (const float* y, int n, double f, double fs)
{
    double ss = 0, sc = 0;
    for (int i = 0; i < n; ++i)
    {
        const double ph = 2.0 * kPi * f * i / fs;
        ss += y[i] * std::sin (ph);
        sc += y[i] * std::cos (ph);
    }
    return { 2.0 / n * std::sqrt (ss * ss + sc * sc), std::atan2 (sc, ss) };
}

struct Distortion
{
    double fundamental, thd, h2, h3, residual; // residual: everything that is not DC or a harmonic (aliasing, noise)
};

// y must hold an integer number of cycles of f (use integer f and a 1 s window).
Distortion distortion (const float* y, int n, double f, double fs)
{
    Distortion d {};
    double ms = 0, dc = 0;
    for (int i = 0; i < n; ++i)
    {
        ms += (double) y[i] * y[i];
        dc += y[i];
    }
    ms /= n;
    dc /= n;
    double harmonicPower = dc * dc, hp = 0;
    for (int k = 1; k * f < fs * 0.5; ++k)
    {
        const double a = tone (y, n, k * f, fs).amp;
        harmonicPower += a * a * 0.5;
        if (k == 1)
            d.fundamental = a;
        else
            hp += a * a;
        if (k == 2)
            d.h2 = a;
        if (k == 3)
            d.h3 = a;
    }
    d.thd = std::sqrt (hp) / std::max (d.fundamental, 1e-12);
    d.residual = std::sqrt (std::max (ms - harmonicPower, 0.0)) / std::max (d.fundamental, 1e-12);
    return d;
}

std::unique_ptr<TapeEngine> makeEngine (double fs, const TapeParams& p, const TapeVoicing* v = nullptr, int ch = 2)
{
    auto e = std::make_unique<TapeEngine>();
    if (v)
        e->setVoicing (*v);
    e->setParams (p);
    e->prepare (fs, ch);
    return e;
}

// 1 kHz sine at a given RMS level through the whole chain: gain (dB) and distortion.
Distortion measureLevel (const TapeParams& p, double rmsDb, double fs = 48000, double f = 1000, const TapeVoicing* v = nullptr)
{
    auto e = makeEngine (fs, p, v);
    const double peak = std::pow (10.0, rmsDb / 20.0) * std::sqrt (2.0);
    const int n = (int) fs;
    auto y = run (*e, sine (f, fs, n + (int) (fs * 0.3), peak));
    auto d = distortion (y.data() + (int) (fs * 0.3), n, f, fs);
    d.fundamental /= peak;
    return d;
}

// ------------------------------------------------------------------------------------------------------------

void testDryPaths()
{
    std::printf ("\nDry paths (mix 0, bypass) are the input delayed by the reported latency\n");
    const double fs = 48000;
    juce::Random rnd (7);
    Signal in (48000);
    for (auto& s : in)
        s = rnd.nextFloat() * 2.0f - 1.0f;

    for (int mode = 0; mode < 2; ++mode)
    {
        auto p = cleanParams();
        p.inputDb = 18.0f;
        p.wowPct = 0.5f;
        p.noiseDb = -40.0f;
        if (mode == 0)
            p.mix = 0.0f;
        else
            p.bypass = true;
        auto e = makeEngine (fs, p);
        const int L = e->latencySamples();
        auto y = run (*e, in, 333);
        double err = 0;
        for (size_t i = (size_t) L; i < in.size(); ++i)
            err = std::max (err, (double) std::abs (y[i] - in[i - (size_t) L]));
        check (err == 0.0, fmt ("%s: max error %.3g (latency %d samples)",
                                                    mode == 0 ? "mix 0%" : "bypass", err, L));
    }
}

void testLatency()
{
    std::printf ("\nWet path lines up with the reported latency at every quality and sample rate\n");
    for (double fs : { 44100.0, 48000.0, 96000.0, 192000.0 })
        for (int q = 0; q < 3; ++q)
        {
            auto p = cleanParams();
            p.quality = q;
            p.bump = 0.0f;
            auto e = makeEngine (fs, p);
            if (q > e->maxQuality())
                continue;
            juce::Random rnd (3);
            Signal in ((size_t) fs);
            for (auto& s : in)
                s = (rnd.nextFloat() * 2.0f - 1.0f) * 0.05f;
            auto y = run (*e, in);
            const int L = e->latencySamples();
            int best = 0;
            double bestV = -1;
            for (int lag = 0; lag < L + 64; ++lag)
            {
                double s = 0;
                for (size_t i = (size_t) (fs * 0.2); i < in.size(); ++i)
                    s += (double) y[i] * in[i - (size_t) lag];
                if (s > bestV)
                {
                    bestV = s;
                    best = lag;
                }
            }
            check (std::abs (best - L) <= std::max (1, (int) std::lround (fs * 1.2e-5)), fmt ("%.1f kHz, %dx: latency %d, measured %d",
                                                                    fs / 1000, 2 << q, L, best));
        }
}

void testBlockSizes()
{
    std::printf ("\nOutput does not depend on the host's block size\n");
    auto p = cleanParams();
    p.inputDb = 12.0f;
    p.wowPct = 0.3f;
    p.flutterPct = 0.1f;
    auto in = sine (220, 48000, 48000, 0.5);
    auto a = run (*makeEngine (48000, p), in, 512);
    double worst = 0;
    for (int b : { 1, 17, 64, 100, 4096 })
    {
        auto y = run (*makeEngine (48000, p), in, b);
        for (size_t i = 0; i < in.size(); ++i)
            worst = std::max (worst, (double) std::abs (y[i] - a[i]));
    }
    check (worst < 1.0e-6, fmt ("blocks 1/17/64/100/4096 vs 512: max difference %.3g", worst));
}

void testLevels()
{
    std::printf ("\nGain and distortion at 1 kHz against level (input 0 dB, auto gain on)\n");
    std::printf ("   level |  bias 0%%: gain   THD   |  bias 50%%: gain   THD  |  bias 100%%: gain   THD\n");
    std::map<std::pair<int, int>, Distortion> got;
    for (int lvl : { -40, -30, -18, -12, -6, 0, 6 })
    {
        std::printf ("  %4d dB", lvl);
        for (int b : { 0, 50, 100 })
        {
            auto p = cleanParams();
            p.bias = (float) b / 100.0f;
            auto d = measureLevel (p, lvl);
            got[{ lvl, b }] = d;
            std::printf (" |   %+6.2f dB %6.2f%%", db (d.fundamental), d.thd * 100);
        }
        std::printf ("\n");
    }
    const auto& ref = got[{ -18, 50 }];
    check (std::abs (db (ref.fundamental)) < 0.6, "0 VU (-18 dBFS) passes at unity gain (bias 50%)");
    check (ref.thd < 0.01, "0 VU distortion under 1% (bias 50%)");
    check (got[{ 0, 50 }].thd > 0.01 && got[{ 0, 50 }].thd < 0.12, "0 dBFS saturates audibly but not harshly (1-12% THD)");
    check (got[{ -40, 50 }].thd < 0.01, "quiet signals stay clean (-40 dBFS, bias 50%)");
    check (got[{ 6, 50 }].fundamental < got[{ -18, 50 }].fundamental, "hot signals are compressed, not expanded");
    check (got[{ 0, 0 }].thd > got[{ 0, 100 }].thd, "low bias distorts more than high bias");
}

void testAliasing()
{
    std::printf ("\nAliasing: 7001 Hz at -6 dBFS RMS, input +12 dB (everything that is not a true harmonic)\n");
    double prev = 1e9;
    for (int q = 0; q < 3; ++q)
    {
        auto p = cleanParams();
        p.inputDb = 12.0f;
        p.quality = q;
        auto d = measureLevel (p, -6, 48000, 7001);
        std::printf ("  %dx: THD %.2f%%, alias+noise residual %.1f dB below the fundamental\n", 2 << q, d.thd * 100,
                     -db (d.residual));
        check (db (d.residual) < (q == 0 ? -30 : -65), fmt ("%dx residual under %d dB", 2 << q, q == 0 ? -30 : -65));
        prev = std::min (prev, d.residual);
    }
}

void testResponse()
{
    std::printf ("\nFrequency response at -30 dBFS RMS, bias 50%%, bump 50%% (dB relative to 1 kHz)\n");
    const double freqs[] = { 20, 30, 40, 50, 60, 80, 100, 150, 200, 500, 1000, 3000, 6000, 10000, 15000, 18000, 20000 };
    std::printf ("  speed  ");
    for (double f : freqs)
        std::printf ("%6.0f", f);
    std::printf ("\n");
    for (int s = 0; s < 3; ++s)
    {
        std::vector<double> g;
        for (double f : freqs)
        {
            auto p = cleanParams();
            p.speed = s;
            g.push_back (db (measureLevel (p, -30, 48000, f).fundamental));
        }
        const double g1k = g[10];
        std::printf ("  %-7s", s == 0 ? "7.5" : s == 1 ? "15" : "30");
        for (double v : g)
            std::printf ("%+6.1f", v - g1k);
        std::printf ("\n");
        double bumpPeak = -99;
        for (int i = 0; i < 9; ++i)
            bumpPeak = std::max (bumpPeak, g[(size_t) i] - g1k);
        check (bumpPeak > 0.8 && bumpPeak < 5.0, fmt ("head bump present (%.1f dB)", bumpPeak));
        check (std::abs (g[11] - g1k) < 1.5, "midrange flat within 1.5 dB at 3 kHz");
    }
}

void testRobustness()
{
    std::printf ("\nTorture: full-scale noise, DC, Nyquist square, at +24 dB input, bias 0, every quality\n");
    for (int q = 0; q < 3; ++q)
    {
        auto p = cleanParams();
        p.inputDb = 24.0f;
        p.bias = 0.0f;
        p.quality = q;
        auto e = makeEngine (48000, p);
        juce::Random rnd (11);
        Signal in (48000 * 3);
        for (size_t i = 0; i < in.size(); ++i)
        {
            if (i < 48000)
                in[i] = rnd.nextFloat() * 2.0f - 1.0f;
            else if (i < 96000)
                in[i] = 1.0f;
            else
                in[i] = (i & 1) ? 1.0f : -1.0f;
        }
        auto y = run (*e, in);
        bool finite = true;
        double peak = 0;
        for (float v : y)
        {
            finite = finite && std::isfinite (v);
            peak = std::max (peak, (double) std::abs (v));
        }
        check (finite && peak < 4.0, fmt ("%dx: finite, peak %.2f", 2 << q, peak));
    }
}

void testSilenceAfterBurst()
{
    std::printf ("\nNo remanent thump: 100 Hz burst at +12 dB input, then silence\n");
    for (int b : { 0, 50 })
    {
        auto p = cleanParams();
        p.inputDb = 12.0f;
        p.bias = b / 100.0f;
        auto e = makeEngine (48000, p);
        Signal in = sine (100, 48000, 48000, 0.7);
        in.resize (48000 * 2, 0.0f); // abrupt stop at a non-zero phase is the worst case
        auto y = run (*e, in);
        double ms = 0;
        for (size_t i = 48000 + 4800; i < 48000 + 14400; ++i)
            ms += (double) y[i] * y[i];
        const double rmsDb = 10 * std::log10 (ms / 9600 + 1e-20);
        check (rmsDb < -80, fmt ("bias %d%%: 100-300 ms after the stop: %.1f dBFS", b, rmsDb));
    }
}

void testWowFlutter()
{
    std::printf ("\nWow and flutter: measured peak speed deviation of a 3 kHz tone\n");
    const double fs = 48000;
    struct Case
    {
        float wow, flutter;
    };
    for (auto c : { Case { -1.0f, 0.0f }, Case { 0.0f, 0.0f }, Case { 0.1f, 0.0f }, Case { 0.5f, 0.0f }, Case { 1.0f, 0.0f }, Case { 0.0f, 0.1f }, Case { 0.0f, 0.3f } })
    {
        auto p = cleanParams();
        p.inputDb = -12.0f;
        p.wowPct = std::max (c.wow, 0.0f);
        p.flutterPct = c.flutter;
        if (c.wow < 0)
            p.mix = 0.0f; // measurement floor: the dry path is a pure delay
        auto e = makeEngine (fs, p);
        const int n = (int) (fs * 12);
        auto y = run (*e, sine (3000, fs, n, 0.3));
        // Zero crossings -> period -> deviation from nominal, smoothed over 4 periods to drop sinc ripple.
        std::vector<double> t;
        for (int i = (int) fs; i < n - 1; ++i)
            if (y[(size_t) i] <= 0 && y[(size_t) i + 1] > 0)
                t.push_back ((double) i + (double) y[(size_t) i] / ((double) y[(size_t) i] - (double) y[(size_t) i + 1]));
        double dev = 0;
        for (size_t i = 4; i < t.size(); ++i)
            dev = std::max (dev, std::abs (4.0 * fs / (t[i] - t[i - 4]) / 3000.0 - 1.0));
        if (c.wow < 0)
        {
            std::printf ("  measurement floor (dry path): %.4f%%\n", dev * 100);
            continue;
        }
        const double want = (c.wow + c.flutter) / 100.0;
        const bool ok = want == 0 ? dev < 1.0e-6 : (dev > want * 0.6 && dev < want * 1.4);
        check (ok, fmt ("wow %.2f%% flutter %.2f%%: measured %.3f%%", c.wow, c.flutter, dev * 100));
    }
}

void testNoise()
{
    std::printf ("\nHiss level matches the knob\n");
    for (float n : { -70.0f, -50.0f, -35.0f })
    {
        auto p = cleanParams();
        p.noiseDb = n;
        auto e = makeEngine (48000, p);
        auto y = run (*e, Signal (48000 * 2, 0.0f));
        double ms = 0;
        for (size_t i = 24000; i < y.size(); ++i)
            ms += (double) y[i] * y[i];
        const double got = 10 * std::log10 (ms / (y.size() - 24000));
        check (std::abs (got - n) < 1.5, fmt ("knob %.0f dB: measured %.1f dBFS RMS", n, got));
    }
}

void testSampleRates()
{
    std::printf ("\nSample rates: 0 VU gain and latency\n");
    for (double fs : { 44100.0, 48000.0, 88200.0, 96000.0, 176400.0, 192000.0 })
    {
        auto p = cleanParams();
        auto e = makeEngine (fs, p);
        auto d = measureLevel (p, -18, fs);
        check (std::abs (db (d.fundamental)) < 0.6 && d.thd < 0.01,
               fmt ("%.1f kHz: gain %+.2f dB, THD %.2f%%, latency %d (%.2f ms), quality cap %dx", fs / 1000,
                                        db (d.fundamental), d.thd * 100, e->latencySamples(), 1000.0 * e->latencySamples() / fs,
                                        2 << e->maxQuality()));
    }
}

void testMono()
{
    std::printf ("\nMono\n");
    auto p = cleanParams();
    auto e = makeEngine (48000, p, nullptr, 1);
    Signal in = sine (1000, 48000, 48000, 0.25);
    float* ch[1] = { in.data() };
    e->process (ch, 1, (int) in.size());
    double pk = 0;
    for (float v : in)
        pk = std::max (pk, (double) std::abs (v));
    check (pk > 0.2 && pk < 0.3, fmt ("mono engine runs (peak %.3f)", pk));
}

void testZipper()
{
    std::printf ("\nKnob jumps do not click: input -18 -> +24 dB and bias 0 -> 100 mid-tone\n");
    auto p = cleanParams();
    auto e = makeEngine (48000, p);
    Signal in = sine (200, 48000, 48000, 0.2);
    Signal l = in, r = in;
    double worst = 0, steady = 0;
    for (size_t off = 0; off < in.size(); off += 256)
    {
        if (off == 24064)
        {
            p.inputDb = 24.0f;
            p.bias = 1.0f;
            e->setParams (p);
        }
        float* ch[2] = { l.data() + off, r.data() + off };
        e->process (ch, 2, (int) std::min ((size_t) 256, in.size() - off));
    }
    // second difference: a click shows as a spike far above the tone's own curvature
    for (size_t i = 2; i < l.size(); ++i)
    {
        const double d2 = std::abs (l[i] - 2 * l[i - 1] + l[i - 2]);
        if (i < 24000)
            steady = std::max (steady, d2);
        else
            worst = std::max (worst, d2);
    }
    check (worst < steady * 40.0, fmt ("curvature after the jump %.4f vs steady %.4f", worst, steady));
}

void testCpu()
{
    std::printf ("\nCPU: 10 s of stereo at 48 kHz (single core)\n");
    for (int q = 0; q < 3; ++q)
    {
        auto p = cleanParams();
        p.quality = q;
        p.wowPct = 0.1f;
        p.flutterPct = 0.05f;
        p.noiseDb = -60.0f;
        auto e = makeEngine (48000, p);
        auto in = sine (440, 48000, 480000, 0.3);
        const auto t0 = std::chrono::steady_clock::now();
        run (*e, in, 512);
        const double s = std::chrono::duration<double> (std::chrono::steady_clock::now() - t0).count();
        std::printf ("  %dx: %.3f s for 10 s audio = %.1f%% of one core, %.0fx real time\n", 2 << q, s, s * 10, 10.0 / s);
        check (s < (q == 2 ? 2.5 : 1.0), fmt ("%dx fast enough", 2 << q));
    }
}

int runAll (const std::string& only)
{
    auto want = [&] (const char* name) { return only.empty() || only == name; };
    if (want ("drypaths")) { testDryPaths(); std::fflush (stdout); }
    if (want ("latency")) { testLatency(); std::fflush (stdout); }
    if (want ("blocksizes")) { testBlockSizes(); std::fflush (stdout); }
    if (want ("levels")) { testLevels(); std::fflush (stdout); }
    if (want ("aliasing")) { testAliasing(); std::fflush (stdout); }
    if (want ("response")) { testResponse(); std::fflush (stdout); }
    if (want ("robustness")) { testRobustness(); std::fflush (stdout); }
    if (want ("silenceafterburst")) { testSilenceAfterBurst(); std::fflush (stdout); }
    if (want ("wowflutter")) { testWowFlutter(); std::fflush (stdout); }
    if (want ("noise")) { testNoise(); std::fflush (stdout); }
    if (want ("samplerates")) { testSampleRates(); std::fflush (stdout); }
    if (want ("mono")) { testMono(); std::fflush (stdout); }
    if (want ("zipper")) { testZipper(); std::fflush (stdout); }
    if (want ("cpu")) { testCpu(); std::fflush (stdout); }
    std::printf ("\n%s: %d failure(s)\n", failures ? "FAILED" : "ALL PASSED", failures);
    return failures ? 1 : 0;
}

// Writes the wet output of a 3 kHz tone (wow/flutter 0) as raw float32 for offline analysis.
int runDump (const char* path, int quality, float bias)
{
    auto p = cleanParams();
    p.inputDb = -12.0f;
    p.quality = quality;
    p.bias = bias;
    auto e = makeEngine (48000, p);
    auto y = run (*e, sine (3000, 48000, 48000 * 12, 0.3));
    if (FILE* f = std::fopen (path, "wb"))
    {
        std::fwrite (y.data(), sizeof (float), y.size(), f);
        std::fclose (f);
    }
    return 0;
}

int runTune (int argc, char** argv)
{
    TapeVoicing v;
    for (int i = 2; i < argc; ++i)
    {
        std::string a = argv[i];
        auto eq = a.find ('=');
        if (eq == std::string::npos)
            continue;
        const auto k = a.substr (0, eq);
        const double x = std::stod (a.substr (eq + 1));
        if (k == "hScale") v.hScale = x;
        else if (k == "kClean") v.kClean = x;
        else if (k == "kDirty") v.kDirty = x;
        else if (k == "cClean") v.cClean = x;
        else if (k == "cDirty") v.cDirty = x;
        else if (k == "relax") v.relaxSeconds = x;
        else if (k == "a") v.a = x;
        else if (k == "alpha") v.alpha = x;
    }
    std::printf ("hScale=%g a=%g alpha=%g k=%g..%g c=%g..%g relax=%g\n", v.hScale, v.a, v.alpha, v.kDirty, v.kClean, v.cDirty,
                 v.cClean, v.relaxSeconds);
    std::printf ("  level ");
    for (int b : { 0, 25, 50, 75, 100 })
        std::printf ("| bias %3d: gain   THD   h2/h3  ", b);
    std::printf ("\n");
    for (int lvl : { -50, -40, -30, -18, -12, -6, 0, 6, 12 })
    {
        std::printf ("  %4d ", lvl);
        for (int b : { 0, 25, 50, 75, 100 })
        {
            auto p = cleanParams();
            p.bias = b / 100.0f;
            auto d = measureLevel (p, lvl, 48000, 1000, &v);
            std::printf ("| %+6.2f %6.2f%% %6.2f ", db (d.fundamental), d.thd * 100, d.h2 / std::max (d.h3, 1e-12));
        }
        std::printf ("\n");
    }
    return 0;
}

} // namespace

int main (int argc, char** argv)
{
    const std::string mode = argc > 1 ? argv[1] : "all";
    if (mode == "dump")
        return runDump (argv[2], std::atoi (argv[3]), (float) std::atof (argv[4]));
    if (mode == "tune")
        return runTune (argc, argv);
    return runAll (mode == "all" ? std::string() : mode);
}
