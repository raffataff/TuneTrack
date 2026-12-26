#pragma once
// Small filters that stay well behaved while their settings move.

#include <algorithm>
#include <cmath>

namespace tt::tape
{

constexpr double pi = 3.14159265358979323846;

// Topology-preserving state variable filter (A. Simper, Cytomic): safe to modulate.
class Svf
{
public:
    enum class Mode { lowpass, highpass, bell, highShelf, lowShelf };

    void setup (Mode mode, double fs, double fc, double q, double gainDb = 0.0) noexcept
    {
        fc = std::clamp (fc, 1.0, 0.49 * fs);
        const double A = std::pow (10.0, gainDb / 40.0);
        double g = std::tan (pi * fc / fs);
        double k = 1.0 / q;

        switch (mode)
        {
            case Mode::lowpass:   m0 = 0; m1 = 0; m2 = 1; break;
            case Mode::highpass:  m0 = 1; m1 = -k; m2 = -1; break;
            case Mode::bell:      k = 1.0 / (q * A); m0 = 1; m1 = k * (A * A - 1.0); m2 = 0; break;
            case Mode::highShelf: g *= std::sqrt (A); m0 = A * A; m1 = k * (1.0 - A) * A; m2 = 1.0 - A * A; break;
            case Mode::lowShelf:  g /= std::sqrt (A); m0 = 1; m1 = k * (A - 1.0); m2 = A * A - 1.0; break;
        }

        a1 = 1.0 / (1.0 + g * (g + k));
        a2 = g * a1;
        a3 = g * a2;
    }

    void reset() noexcept { ic1 = ic2 = 0.0; }

    double process (double v0) noexcept
    {
        const double v3 = v0 - ic2;
        const double v1 = a1 * ic1 + a2 * v3;
        const double v2 = ic2 + a2 * ic1 + a3 * v3;
        ic1 = 2.0 * v1 - ic1;
        ic2 = 2.0 * v2 - ic2;
        return m0 * v0 + m1 * v1 + m2 * v2;
    }

private:
    double a1 = 0, a2 = 0, a3 = 0, m0 = 1, m1 = 0, m2 = 0;
    double ic1 = 0, ic2 = 0;
};

// First-order shelf (1 + s/wz) / (1 + s/wp), bilinear with both corners prewarped.
// setup(fs, fz, fp) and setup(fs, fp, fz) are exact inverses, so record emphasis followed by
// playback de-emphasis cancels to the last bit for small signals.
class Shelf1
{
public:
    void setup (double fs, double fz, double fp) noexcept
    {
        const double tz = 1.0 / std::tan (pi * std::min (fz, 0.49 * fs) / fs);
        const double tp = 1.0 / std::tan (pi * std::min (fp, 0.49 * fs) / fs);
        const double a0 = 1.0 + tp;
        b0 = (1.0 + tz) / a0;
        b1 = (1.0 - tz) / a0;
        a1 = (1.0 - tp) / a0;
    }

    void reset() noexcept { s = 0.0; }

    double process (double x) noexcept
    {
        const double y = b0 * x + s;
        s = b1 * x - a1 * y;
        return y;
    }

private:
    double b0 = 1, b1 = 0, a1 = 0, s = 0;
};

} // namespace tt::tape
