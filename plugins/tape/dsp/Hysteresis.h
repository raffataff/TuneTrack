#pragma once
// Jiles-Atherton magnetic hysteresis in its decomposed form, M = (1 - c) * M_irr + c * M_an:
//   M_an  anhysteretic magnetisation, Ms * Langevin((H + alpha * M) / a)
//   M_irr irreversible (pinned) magnetisation: it only moves when the field pushes it toward M_an, and then
//         relaxes toward M_an with "field constant" k (dM_irr/dH = (M_an - M_irr) / k).
// The irreversible law is integrated exactly over each step (M_irr approaches M_an by 1 - exp(-|dH| / k)), so
// the model is unconditionally stable however small k is or however hard it is driven; an explicit RK4 solve of
// the same equation goes unstable once dH per sample exceeds a few k. A slow time-based relaxation of M_irr
// toward M_an leaves no remanent DC when a signal stops (real tape leaves the record head after microseconds).

#include <algorithm>
#include <cmath>

namespace tt::tape
{

class Hysteresis
{
public:
    struct Shape
    {
        double Ms = 1.0;        // saturation magnetisation
        double a = 1.0 / 3.0;   // anhysteretic knee
        double alpha = 1.6e-3;  // inter-domain coupling
        double k = 0.01;        // pinning: width of the loop in field units
        double c = 0.9;         // reversible fraction: high = clean (well biased)
    };

    void setSampleRate (double fs) noexcept
    {
        T = 1.0 / fs;
        relaxCoef = 1.0 - std::exp (-T / relaxSeconds);
    }

    void setRelaxSeconds (double s) noexcept
    {
        relaxSeconds = std::max (s, 1.0e-4);
        relaxCoef = 1.0 - std::exp (-T / relaxSeconds);
    }

    void setShape (const Shape& s) noexcept
    {
        sh = s;
        nc = 1.0 - s.c;
        invK = 1.0 / std::max (s.k, 1.0e-6);
        invA = 1.0 / s.a;
    }

    const Shape& shape() const noexcept { return sh; }

    void reset() noexcept { M = Mirr = Hp = 0.0; }

    // H in, magnetisation out.
    double process (double H) noexcept
    {
        const double man = sh.Ms * langevin ((H + sh.alpha * M) * invA);
        const double dH = H - Hp;
        Hp = H;

        double diff = man - Mirr;
        if ((dH > 0.0 && diff > 0.0) || (dH < 0.0 && diff < 0.0))
            Mirr += diff * -std::expm1 (-std::abs (dH) * invK);
        Mirr += (man - Mirr) * relaxCoef;

        M = nc * Mirr + sh.c * man;
        if (! std::isfinite (M))
            reset();
        return M;
    }

    // Langevin L(x) = coth(x) - 1/x.
    static double langevin (double x) noexcept
    {
        const double ax = std::abs (x);
        if (ax < 1.0e-2)
            return x * (1.0 / 3.0 - x * x * (1.0 / 45.0));
        if (ax > 30.0)
            return (x > 0 ? 1.0 : -1.0) - 1.0 / x;
        const double em1 = std::expm1 (2.0 * x);
        return (em1 + 2.0) / em1 - 1.0 / x;
    }

private:
    Shape sh;
    double nc = 0.1, invK = 100.0, invA = 3.0;
    double T = 1.0 / 192000.0;
    double relaxSeconds = 0.005, relaxCoef = 0.0;
    double M = 0.0, Mirr = 0.0, Hp = 0.0;
};

} // namespace tt::tape
