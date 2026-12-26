#pragma once
// The tape transport: wow and flutter as a modulated delay read with a windowed-sinc interpolator.

#include "Filters.h"
#include <array>
#include <cmath>
#include <cstdint>
#include <vector>

namespace tt::tape
{

// 16-tap Kaiser-windowed sinc, 512 fractional phases, linear blend between phases.
class SincTable
{
public:
    static constexpr int taps = 16;
    static constexpr int half = 8;
    static constexpr int phases = 512;

    static const SincTable& get()
    {
        static const SincTable t;
        return t;
    }

    const float* row (int phase) const noexcept { return h[(size_t) phase].data(); }

private:
    SincTable()
    {
        constexpr double fc = 0.94, beta = 7.0;
        const double i0b = besselI0 (beta);
        for (int p = 0; p <= phases; ++p)
        {
            const double frac = (double) p / phases;
            double sum = 0.0;
            std::array<double, taps> w {};
            for (int j = 0; j < taps; ++j)
            {
                const double t = (double) (j - (half - 1)) - frac; // taps sit at offsets -7..+8
                const double x = fc * t;
                const double sinc = std::abs (x) < 1.0e-12 ? 1.0 : std::sin (pi * x) / (pi * x);
                const double r = t / (double) half;
                const double win = std::abs (r) >= 1.0 ? 0.0 : besselI0 (beta * std::sqrt (1.0 - r * r)) / i0b;
                w[(size_t) j] = fc * sinc * win;
                sum += w[(size_t) j];
            }
            for (int j = 0; j < taps; ++j)
                h[(size_t) p][(size_t) j] = (float) (w[(size_t) j] / sum);
        }
    }

    static double besselI0 (double x)
    {
        double sum = 1.0, term = 1.0;
        for (int k = 1; k < 40; ++k)
        {
            term *= (x / (2.0 * k)) * (x / (2.0 * k));
            sum += term;
        }
        return sum;
    }

    std::array<std::array<float, taps>, phases + 1> h {};
};

// A delay line read at a fractional, moving delay (in samples, at least SincTable::half).
class FracDelay
{
public:
    void prepare (int maxDelay)
    {
        size = 1;
        while (size < maxDelay + SincTable::taps + 4)
            size <<= 1;
        buf.assign ((size_t) size * 2, 0.0f);
        mask = size - 1;
        w = 0;
    }

    void reset() { std::fill (buf.begin(), buf.end(), 0.0f); w = 0; }

    void push (float x) noexcept
    {
        w = (w + 1) & mask;
        buf[(size_t) w] = x;
        buf[(size_t) (w + size)] = x; // mirror: a read never wraps
    }

    // delay = 0 reads the sample just pushed.
    float read (double delay) const noexcept
    {
        const double pos = (double) w - delay; // fractional position of the wanted sample
        const double fl = std::floor (pos);
        const double frac = pos - fl;
        // Taps cover fl-7 .. fl+8; table phase frac means "frac past fl".
        int base = ((int) fl - (SincTable::half - 1)) & mask;
        const double ph = frac * SincTable::phases;
        const int p0 = (int) ph;
        const float blend = (float) (ph - p0);
        const auto& tab = SincTable::get();
        const float* r0 = tab.row (p0);
        const float* r1 = tab.row (p0 + 1);
        const float* x = buf.data() + base;
        float a = 0.0f, b = 0.0f;
        for (int j = 0; j < SincTable::taps; ++j)
        {
            a += r0[j] * x[j];
            b += r1[j] * x[j];
        }
        return a + (b - a) * blend;
    }

    // Integer delay without interpolation (for the dry path).
    float readInt (int delay) const noexcept { return buf[(size_t) ((w - delay) & mask)]; }

private:
    std::vector<float> buf;
    int size = 0, mask = 0, w = 0;
};

// Slow random wander in [-1, 1]: a new target now and then, approached smoothly.
class Wander
{
public:
    void prepare (double fs, uint32_t seed, double minHold, double maxHold, double smoothSeconds)
    {
        rng = seed ? seed : 0x9e3779b9u;
        sr = fs;
        lo = minHold;
        hi = maxHold;
        coef = 1.0 - std::exp (-1.0 / (smoothSeconds * fs));
        value = target = uniform() * 2.0 - 1.0;
        left = holdSamples();
    }

    double next() noexcept
    {
        if (--left <= 0)
        {
            target = uniform() * 2.0 - 1.0;
            left = holdSamples();
        }
        value += (target - value) * coef;
        return value;
    }

private:
    double uniform() noexcept
    {
        rng ^= rng << 13;
        rng ^= rng >> 17;
        rng ^= rng << 5;
        return (double) rng / 4294967296.0;
    }
    int holdSamples() noexcept { return (int) ((lo + (hi - lo) * uniform()) * sr); }

    uint32_t rng = 1;
    double sr = 48000, lo = 0.5, hi = 2.0, coef = 0.0, value = 0.0, target = 0.0;
    int left = 1;
};

// Wow (slow, reel and eccentricity) and flutter (capstan and rollers), shared by both channels like a real
// transport. Each component is a sine whose rate and depth wander a little, so it never loops audibly.
// The knob values are peak speed deviations (0.01 = 1 %); the output is a delay offset in samples.
class WowFlutter
{
public:
    static constexpr int numWow = 2, numFlutter = 3;

    void prepare (double fs)
    {
        sr = fs;
        epsCoef = 1.0 - std::exp (-1.0 / (0.05 * fs));
        for (int i = 0; i < num; ++i)
        {
            rate[i].prepare (fs, 0x1234567u + 7919u * (uint32_t) i, 0.8, 2.6, 0.9);
            depth[i].prepare (fs, 0xabcdef1u + 104729u * (uint32_t) i, 0.6, 2.0, 0.7);
            phase[i] = 0.37 * i;
        }
    }

    void reset()
    {
        for (int i = 0; i < num; ++i)
            phase[i] = 0.37 * i;
        wowNow = flutNow = 0.0;
    }

    void set (double wowFraction, double flutterFraction, double flutterRateScale) noexcept
    {
        wowTarget = wowFraction;
        flutTarget = flutterFraction;
        flutScale = flutterRateScale;
    }

    // Largest offset, in seconds, the knobs can ever ask for (for sizing the base delay).
    static double maxOffsetSeconds (double maxWow, double maxFlutter, double minFlutterScale)
    {
        double s = 0.0;
        for (int i = 0; i < numWow; ++i)
            s += maxWow * weight[i] / (2.0 * pi * freq[i] * (1.0 - rateSwing));
        for (int i = numWow; i < num; ++i)
            s += maxFlutter * weight[i] / (2.0 * pi * freq[i] * minFlutterScale * (1.0 - rateSwing));
        return s;
    }

    double next() noexcept
    {
        wowNow += (wowTarget - wowNow) * epsCoef;
        flutNow += (flutTarget - flutNow) * epsCoef;
        double d = 0.0;
        for (int i = 0; i < num; ++i)
        {
            const bool isWow = i < numWow;
            const double f = freq[i] * (isWow ? 1.0 : flutScale) * (1.0 + rateSwing * rate[i].next());
            phase[i] += 2.0 * pi * f / sr;
            if (phase[i] > 2.0 * pi)
                phase[i] -= 2.0 * pi;
            const double eps = isWow ? wowNow : flutNow;
            const double amp = weight[i] * eps / (2.0 * pi * f) * (0.8 + 0.2 * depth[i].next());
            d += amp * std::sin (phase[i]);
        }
        return d * sr;
    }

private:
    static constexpr int num = numWow + numFlutter;
    static constexpr double rateSwing = 0.12;
    static constexpr double freq[num] = { 0.55, 0.93, 6.8, 11.3, 17.9 };
    static constexpr double weight[num] = { 0.7, 0.3, 0.5, 0.3, 0.2 };

    Wander rate[num], depth[num];
    double phase[num] {};
    double sr = 48000, epsCoef = 0.0;
    double wowTarget = 0, flutTarget = 0, wowNow = 0, flutNow = 0, flutScale = 1.0;
};

} // namespace tt::tape
