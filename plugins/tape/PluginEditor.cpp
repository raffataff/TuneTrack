#include "PluginEditor.h"

#include <cmath>

namespace tt::tape
{

namespace
{
using namespace tt::ui;
using juce::Colour;
using juce::Point;
using juce::Rectangle;

constexpr float designW = 780.0f, designH = 460.0f;
constexpr float twoPi = juce::MathConstants<float>::twoPi;

// Design-space geometry (780 x 460).
constexpr float headerH = 54.0f;
const Rectangle<float> plateArea { 14.0f, 62.0f, 752.0f, 184.0f };
const Point<float> supplyCentre { 104.0f, 147.0f }, takeupCentre { 676.0f, 147.0f };
constexpr float reelR = 74.0f;
constexpr float tapeY = 229.0f;
const Point<float> rollerL { 188.0f, 234.0f }, rollerR { 592.0f, 234.0f };
const Point<float> capstan { 498.0f, 225.5f };

const Rectangle<float> vuArea { 194.0f, 72.0f, 220.0f, 140.0f };
const Rectangle<float> scopeArea { 426.0f, 72.0f, 160.0f, 140.0f };

// Controls
constexpr float groupTop = 254.0f;
constexpr float labelY = 278.0f;
constexpr float knobY = 294.0f, knobH = 98.0f;
constexpr float colW = 82.0f;
constexpr float bottomY = 410.0f, bottomH = 28.0f;
constexpr float tapeX0 = 18.0f, transX0 = 302.0f, outX0 = 552.0f, groupsX1 = 762.0f;
constexpr float knobX[] = { 44.0f, 126.0f, 208.0f, 306.0f, 388.0f, 470.0f, 560.0f, 642.0f };
const Rectangle<float> inMeterArea { 28.0f, 300.0f, 10.0f, 80.0f };
const Rectangle<float> outMeterArea { 730.0f, 300.0f, 10.0f, 80.0f };

const char* const knobNames[] = { "Input", "Bias", "Head Bump", "Wow", "Flutter", "Noise", "Mix", "Output" };
const char* const knobIds[] = { ids::input, ids::bias, ids::bump, ids::wow, ids::flutter, ids::noise, ids::mix, ids::output };
const char* const knobTips[] = {
    "How hard the signal hits the tape. Auto Gain keeps the level steady so you hear the saturation, not the volume.",
    "Low: gritty, brighter, more distortion. High: cleaner, smoother, a little darker.",
    "Low-end lift from the playback head; its frequency follows the tape speed.",
    "Slow pitch drift from the reels (percent speed deviation).",
    "Fast pitch wobble from the capstan and rollers.",
    "Tape hiss level. Off by default.",
    "Blend the tape with the dry signal (latency compensated).",
    "Final level.",
};
const char* const speedTip =
    "7.5 ips: darker, bigger low bump, more wobble. 15 ips: the classic. 30 ips: clean, extended highs, tighter bump.";
const char* const qualityTip = "Oversampling. Higher is cleaner when driven hard and costs more CPU.";

// Tangent point on circle (c, r) as seen from p; `side` picks which of the two.
Point<float> tangentPoint (Point<float> c, float r, Point<float> p, float side)
{
    const auto d = p - c;
    const float dist = d.getDistanceFromOrigin();
    const float a = std::atan2 (d.y, d.x);
    const float b = std::acos (juce::jlimit (-1.0f, 1.0f, r / dist));
    const float t = a + side * b;
    return { c.x + r * std::cos (t), c.y + r * std::sin (t) };
}

void drawChromeRoller (juce::Graphics& g, Point<float> c, float r)
{
    g.setColour (juce::Colours::black.withAlpha (0.5f));
    g.fillEllipse (Rectangle<float> (r * 2.4f, r * 2.4f).withCentre (c.translated (0.0f, r * 0.25f)));
    g.setGradientFill (juce::ColourGradient (colours::metalLight, c.x - r, c.y - r, colours::metalDark.darker (0.4f), c.x + r,
                                             c.y + r, false));
    g.fillEllipse (Rectangle<float> (r * 2.0f, r * 2.0f).withCentre (c));
    g.setColour (juce::Colour (0xff2a2826));
    g.fillEllipse (Rectangle<float> (r * 0.7f, r * 0.7f).withCentre (c));
    g.setColour (juce::Colours::white.withAlpha (0.35f));
    g.fillEllipse (Rectangle<float> (r * 0.3f, r * 0.3f).withCentre (c.translated (-r * 0.05f, -r * 0.08f)));
}

// Inset dark bezel used by the VU and the scope.
Rectangle<float> drawBezel (juce::Graphics& g, Rectangle<float> r)
{
    const float corner = r.getHeight() * 0.06f;
    g.setColour (juce::Colours::black.withAlpha (0.55f));
    g.fillRoundedRectangle (r.translated (0.0f, r.getHeight() * 0.012f), corner);
    g.setGradientFill (juce::ColourGradient (Colour (0xff3a3632), 0.0f, r.getY(), Colour (0xff141210), 0.0f, r.getBottom(), false));
    g.fillRoundedRectangle (r, corner);
    g.setColour (juce::Colours::white.withAlpha (0.12f));
    g.drawRoundedRectangle (r.reduced (0.5f), corner, 0.8f);
    const auto inner = r.reduced (r.getHeight() * 0.05f);
    g.setColour (juce::Colours::black);
    g.fillRoundedRectangle (inner.expanded (1.0f), corner * 0.6f);
    return inner;
}
} // namespace

//======================================================================================================================
namespace gui
{

void Reel::setAngle (float a)
{
    if (std::abs (a - angle) > 1.0e-4f)
    {
        angle = a;
        repaint();
    }
}

void Reel::paint (juce::Graphics& g)
{
    const auto c = getLocalBounds().toFloat().getCentre();
    const float R = reelRadius();
    const float rp = packRadius();
    const float rh = R * 0.36f;
    auto circle = [c] (float r) { return Rectangle<float> (r * 2.0f, r * 2.0f).withCentre (c); };

    // shadow and smoked flange
    {
        const auto sc = c.translated (0.0f, R * 0.05f);
        juce::ColourGradient sh (juce::Colours::black.withAlpha (0.6f), sc.x, sc.y, juce::Colours::black.withAlpha (0.0f),
                                 sc.x + R * 1.08f, sc.y, true);
        sh.addColour (0.85, juce::Colours::black.withAlpha (0.45f));
        g.setGradientFill (sh);
        g.fillEllipse (circle (R * 1.08f).translated (0.0f, R * 0.05f));
    }
    g.setGradientFill (juce::ColourGradient (Colour (0x30d8d2c8), c.x, c.y - R, Colour (0x14d8d2c8), c.x, c.y + R, false));
    g.fillEllipse (circle (R));
    g.setColour (Colour (0x40e8e2d8));
    g.drawEllipse (circle (R).reduced (0.5f), 1.0f);
    g.setColour (juce::Colours::black.withAlpha (0.4f));
    g.drawEllipse (circle (R * 0.985f), 0.8f);

    // tape pack
    {
        juce::ColourGradient pk (Colour (0xff2e241d), c.x, c.y, Colour (0xff120e0b), c.x + rp, c.y, true);
        pk.addColour (0.6, Colour (0xff221a14));
        g.setGradientFill (pk);
        g.fillEllipse (circle (rp));
        for (int i = 0; i < 9; ++i)
        {
            const float rr = rh + (rp - rh) * ((float) i + 0.5f) / 9.0f;
            g.setColour (juce::Colours::white.withAlpha (i % 2 ? 0.018f : 0.035f));
            g.drawEllipse (circle (rr), 0.6f);
        }
        // fixed light sheen across the pack (light from the top left)
        juce::Path sheen;
        sheen.addPieSegment (circle (rp), -1.25f, -0.25f, rh / rp);
        sheen.addPieSegment (circle (rp), 1.9f, 2.9f, rh / rp);
        g.setColour (Colour (0x16f3d9b8));
        g.fillPath (sheen);
        g.setColour (Colour (0x6a5a4636));
        g.drawEllipse (circle (rp), 1.0f);
    }

    // NAB hub with three cut-outs
    g.setColour (Colour (0xff0e0d0c));
    g.fillEllipse (circle (rh));
    {
        juce::Path hub;
        hub.addEllipse (circle (rh));
        for (int i = 0; i < 3; ++i)
        {
            const float a0 = angle + (float) i * twoPi / 3.0f + 0.28f;
            hub.addPieSegment (circle (rh * 0.84f), a0, a0 + 1.5f, 0.52f);
        }
        hub.setUsingNonZeroWinding (false);
        juce::ColourGradient al (Colour (0xffeeece6), c.x - rh * 0.6f, c.y - rh * 0.7f, Colour (0xff85827b), c.x + rh * 0.7f,
                                 c.y + rh * 0.9f, false);
        al.addColour (0.5, Colour (0xffc4c1b9));
        g.setGradientFill (al);
        g.fillPath (hub);
        g.setColour (juce::Colours::black.withAlpha (0.55f));
        g.strokePath (hub, juce::PathStrokeType (0.8f));
        // little screws between the cut-outs
        for (int i = 0; i < 3; ++i)
        {
            const float a = angle + (float) i * twoPi / 3.0f + 0.28f - 0.27f;
            const Point<float> p (c.x + rh * 0.72f * std::sin (a), c.y - rh * 0.72f * std::cos (a));
            g.setColour (Colour (0xff5d5a54));
            g.fillEllipse (Rectangle<float> (rh * 0.13f, rh * 0.13f).withCentre (p));
        }
    }
    // spindle with three locking tabs
    {
        const float rs = rh * 0.3f;
        g.setColour (Colour (0xff1a1917));
        g.fillEllipse (circle (rs * 1.15f));
        juce::Path tabs;
        for (int i = 0; i < 3; ++i)
            tabs.addRoundedRectangle (-rs * 0.22f, -rs * 1.35f, rs * 0.44f, rs * 0.7f, rs * 0.1f);
        juce::Path t3;
        for (int i = 0; i < 3; ++i)
            t3.addPath (tabs, juce::AffineTransform::rotation (angle + (float) i * twoPi / 3.0f));
        g.setGradientFill (juce::ColourGradient (colours::metalLight, c.x, c.y - rs, colours::metalDark, c.x, c.y + rs, false));
        g.fillPath (t3, juce::AffineTransform::translation (c));
        g.setGradientFill (juce::ColourGradient (Colour (0xfff4f2ec), c.x - rs * 0.4f, c.y - rs * 0.5f, Colour (0xff6f6c66),
                                                 c.x + rs * 0.5f, c.y + rs * 0.7f, true));
        g.fillEllipse (circle (rs * 0.72f));
        g.setColour (juce::Colours::black.withAlpha (0.6f));
        g.drawEllipse (circle (rs * 0.72f), 0.7f);
    }
}

//----------------------------------------------------------------------------------------------------------------------
float VuMeter::toPos (float vuDb) noexcept
{
    const float v = std::pow (10.0f, vuDb / 20.0f);
    return (v - 0.1f) / (1.41254f - 0.1f);
}

void VuMeter::tick (float dt)
{
    // Second-order needle: ~300 ms to settle with a hint of overshoot, like a real VU movement.
    constexpr float wn = 13.5f, zeta = 0.78f;
    const float target = juce::jlimit (-0.05f, 1.08f, toPos (targetVu));
    const float before = pos;
    constexpr int steps = 6;
    const float h = dt / (float) steps;
    for (int i = 0; i < steps; ++i)
    {
        const float acc = wn * wn * (target - pos) - 2.0f * zeta * wn * vel;
        vel += acc * h;
        pos += vel * h;
        if (pos < -0.04f) { pos = -0.04f; vel = juce::jmax (0.0f, vel); }
        if (pos > 1.07f) { pos = 1.07f; vel = juce::jmin (0.0f, vel); }
    }
    if (std::abs (pos - before) > 2.0e-4f)
        repaint();
}

void VuMeter::paint (juce::Graphics& g)
{
    const auto face = drawBezel (g, getLocalBounds().toFloat());
    const float fw = face.getWidth(), fh = face.getHeight();
    const float corner = fh * 0.035f;

    juce::Graphics::ScopedSaveState save (g);
    juce::Path faceShape;
    faceShape.addRoundedRectangle (face, corner);
    g.reduceClipRegion (faceShape);

    // backlit cream face
    {
        const Point<float> glowC (face.getCentreX(), face.getY() + fh * 0.62f);
        juce::ColourGradient gr (Colour (0xfffff4d6), glowC.x, glowC.y, Colour (0xffd9bf86), face.getX(), face.getY(), true);
        gr.addColour (0.55, colours::vuFace);
        g.setGradientFill (gr);
        g.fillRect (face);
    }

    const Point<float> pivot (face.getCentreX(), face.getBottom() + fh * 0.26f);
    const float rs = fh * 0.96f;
    constexpr float span = 0.72f; // radians either side of vertical
    auto angleFor = [] (float p) { return -span + p * 2.0f * span; };
    auto at = [&] (float a, float r) { return Point<float> (pivot.x + r * std::sin (a), pivot.y - r * std::cos (a)); };
    const float p0 = toPos (0.0f);
    const auto ink = Colour (0xff2a2520);

    // scale arcs: black up to 0 VU, red band from 0 to +3
    {
        juce::Path arc;
        arc.addCentredArc (pivot.x, pivot.y, rs, rs, 0.0f, angleFor (0.0f), angleFor (p0), true);
        g.setColour (ink);
        g.strokePath (arc, juce::PathStrokeType (fh * 0.012f));
        juce::Path red;
        red.addCentredArc (pivot.x, pivot.y, rs + fh * 0.022f, rs + fh * 0.022f, 0.0f, angleFor (p0), angleFor (1.0f), true);
        g.setColour (colours::red);
        g.strokePath (red, juce::PathStrokeType (fh * 0.05f));
        juce::Path thin;
        thin.addCentredArc (pivot.x, pivot.y, rs, rs, 0.0f, angleFor (p0), angleFor (1.0f), true);
        g.strokePath (thin, juce::PathStrokeType (fh * 0.012f));
    }

    struct Mark { float db; const char* label; };
    static constexpr Mark marks[] = { { -20.0f, "20" }, { -10.0f, "10" }, { -7.0f, "7" }, { -5.0f, "5" }, { -3.0f, "3" },
                                      { -2.0f, "2" },   { -1.0f, "1" },   { 0.0f, "0" },  { 1.0f, "1" },  { 2.0f, "2" },
                                      { 3.0f, "3" } };
    static constexpr float minors[] = { -15.0f, -8.5f, -6.0f, -4.0f, -2.5f, -1.5f, -0.5f, 0.5f, 1.5f, 2.5f };
    g.setFont (font (fh * 0.095f, true));
    for (const auto& m : marks)
    {
        const float a = angleFor (toPos (m.db));
        const bool hot = m.db > 0.0f;
        g.setColour (hot ? colours::red : ink);
        juce::Path t;
        t.startNewSubPath (at (a, rs - fh * 0.005f));
        t.lineTo (at (a, rs + fh * 0.075f));
        g.strokePath (t, juce::PathStrokeType (fh * 0.014f));
        const auto lp = at (a, rs + fh * 0.15f);
        g.drawText (m.label, Rectangle<float> (fh * 0.22f, fh * 0.12f).withCentre (lp), juce::Justification::centred, false);
    }
    g.setColour (ink.withAlpha (0.8f));
    for (const float db : minors)
    {
        const float a = angleFor (toPos (db));
        juce::Path t;
        t.startNewSubPath (at (a, rs));
        t.lineTo (at (a, rs + fh * 0.04f));
        g.strokePath (t, juce::PathStrokeType (fh * 0.009f));
    }
    // - and + signs at the ends of the scale
    g.setFont (font (fh * 0.11f, true));
    g.drawText (juce::String::fromUTF8 ("\xe2\x88\x92"), Rectangle<float> (fh * 0.15f, fh * 0.12f).withCentre (at (angleFor (0.03f), rs - fh * 0.12f)),
                juce::Justification::centred, false);
    g.setColour (colours::red);
    g.drawText ("+", Rectangle<float> (fh * 0.15f, fh * 0.12f).withCentre (at (angleFor (0.97f), rs - fh * 0.12f)),
                juce::Justification::centred, false);

    // legend
    g.setColour (ink);
    g.setFont (font (fh * 0.17f, true, 0.05f));
    g.drawText ("VU", Rectangle<float> (fw * 0.4f, fh * 0.2f).withCentre ({ face.getCentreX(), face.getY() + fh * 0.62f }),
                juce::Justification::centred, false);
    g.setColour (ink.withAlpha (0.6f));
    g.setFont (font (fh * 0.068f));
    g.drawText (juce::String::fromUTF8 ("0 VU = \xe2\x88\x92" "18 dBFS"),
                Rectangle<float> (face.getRight() - fw * 0.36f, face.getBottom() - fh * 0.13f, fw * 0.33f, fh * 0.1f),
                juce::Justification::centredRight, false);
    g.drawText ("TT TAPE", Rectangle<float> (face.getX() + fw * 0.03f, face.getBottom() - fh * 0.13f, fw * 0.33f, fh * 0.1f),
                juce::Justification::centredLeft, false);

    // needle with a soft shadow on the face
    {
        const float a = angleFor (pos);
        juce::Path needle;
        needle.startNewSubPath (at (a, fh * 0.32f));
        needle.lineTo (at (a, rs + fh * 0.1f));
        g.setColour (juce::Colours::black.withAlpha (0.14f));
        g.strokePath (needle, juce::PathStrokeType (fh * 0.018f), juce::AffineTransform::translation (fh * 0.025f, fh * 0.03f));
        g.setColour (Colour (0xff1a1714));
        g.strokePath (needle, juce::PathStrokeType (fh * 0.014f, juce::PathStrokeType::curved, juce::PathStrokeType::rounded));
    }

    // pivot housing
    {
        const float hr = fh * 0.40f;
        g.setGradientFill (juce::ColourGradient (Colour (0xff3b3631), pivot.x, pivot.y - hr, Colour (0xff181512), pivot.x,
                                                 face.getBottom(), false));
        g.fillEllipse (Rectangle<float> (hr * 2.0f, hr * 2.0f).withCentre (pivot));
        g.setColour (juce::Colours::white.withAlpha (0.15f));
        g.drawEllipse (Rectangle<float> (hr * 2.0f, hr * 2.0f).withCentre (pivot), 0.8f);
    }

    // glass: inner shadow along the top, reflection
    g.setGradientFill (juce::ColourGradient (juce::Colours::black.withAlpha (0.28f), 0.0f, face.getY(),
                                             juce::Colours::black.withAlpha (0.0f), 0.0f, face.getY() + fh * 0.08f, false));
    g.fillRect (face.withHeight (fh * 0.08f));
    juce::Path refl;
    refl.startNewSubPath (face.getX(), face.getY());
    refl.lineTo (face.getX() + fw * 0.62f, face.getY());
    refl.lineTo (face.getX() + fw * 0.38f, face.getY() + fh * 0.55f);
    refl.lineTo (face.getX(), face.getY() + fh * 0.55f);
    refl.closeSubPath();
    g.setGradientFill (juce::ColourGradient (juce::Colours::white.withAlpha (0.16f), face.getX(), face.getY(),
                                             juce::Colours::white.withAlpha (0.0f), face.getX() + fw * 0.35f,
                                             face.getY() + fh * 0.5f, false));
    g.fillPath (refl);
}

//----------------------------------------------------------------------------------------------------------------------
void TransferScope::push (const float* x, const float* y, int n) noexcept
{
    float newPeak = 0.0f;
    for (int i = 0; i < n; ++i)
    {
        xs[(size_t) write] = x[i];
        ys[(size_t) write] = y[i];
        write = (write + 1) % numPoints;
        newPeak = juce::jmax (newPeak, std::abs (x[i]), std::abs (y[i]));
    }
    count = juce::jmin (numPoints, count + n);
    peak = juce::jmax (peak, newPeak);
    if (n > 0)
        dirty = true;
}

void TransferScope::tick()
{
    // Auto scale: jumps up to a new peak, relaxes slowly so the trace fills the panel at any level.
    const float before = range;
    if (peak > range)
        range += (peak - range) * 0.6f;
    else
        range = juce::jmax (peak, range * 0.985f);
    range = juce::jmax (range, 1.0e-3f);
    peak = 0.0f;
    if (dirty || std::abs (range - before) > before * 0.002f)
        repaint();
    dirty = false;
}

void TransferScope::paint (juce::Graphics& g)
{
    const auto glassR = drawBezel (g, getLocalBounds().toFloat());
    const float corner = glassR.getHeight() * 0.035f;
    {
        juce::ColourGradient gr (Colour (0xff1c140b), glassR.getCentreX(), glassR.getCentreY(), Colour (0xff070605),
                                 glassR.getX(), glassR.getY(), true);
        g.setGradientFill (gr);
        g.fillRoundedRectangle (glassR, corner);
    }
    const auto plot = glassR.reduced (glassR.getWidth() * 0.07f, glassR.getHeight() * 0.07f);
    const auto c = plot.getCentre();
    const float half = juce::jmin (plot.getWidth(), plot.getHeight()) * 0.5f;
    const auto sq = Rectangle<float> (half * 2.0f, half * 2.0f).withCentre (c);

    // graticule
    g.setColour (colours::accent.withAlpha (0.07f));
    for (int i = 1; i < 4; ++i)
    {
        const float f = (float) i / 4.0f;
        g.drawLine (sq.getX() + sq.getWidth() * f, sq.getY(), sq.getX() + sq.getWidth() * f, sq.getBottom(), 0.6f);
        g.drawLine (sq.getX(), sq.getY() + sq.getHeight() * f, sq.getRight(), sq.getY() + sq.getHeight() * f, 0.6f);
    }
    g.setColour (colours::accent.withAlpha (0.16f));
    g.drawLine (sq.getX(), c.y, sq.getRight(), c.y, 0.8f);
    g.drawLine (c.x, sq.getY(), c.x, sq.getBottom(), 0.8f);
    {
        juce::Path diag;
        diag.startNewSubPath (sq.getBottomLeft());
        diag.lineTo (sq.getTopRight());
        const float dashes[] = { 3.0f, 3.0f };
        juce::Path dashed;
        juce::PathStrokeType (0.8f).createDashedStroke (dashed, diag, dashes, 2);
        g.setColour (colours::accent.withAlpha (0.14f));
        g.fillPath (dashed);
    }

    // trace: oldest points faint, newest bright, with a phosphor glow
    if (count > 1)
    {
        const float k = 0.92f * half / range;
        auto pt = [&] (int idx) {
            const auto i = (size_t) idx;
            return Point<float> (c.x + juce::jlimit (-1.2f, 1.2f, xs[i] * k / half) * half,
                                 c.y - juce::jlimit (-1.2f, 1.2f, ys[i] * k / half) * half);
        };
        const int start = (write - count + numPoints) % numPoints;
        constexpr int segments = 8;
        const int perSeg = (count + segments - 1) / segments;
        juce::Graphics::ScopedSaveState save (g);
        g.reduceClipRegion (glassR.toNearestInt());
        for (int s = 0; s < segments; ++s)
        {
            const int a = s * perSeg, b = juce::jmin (count - 1, (s + 1) * perSeg);
            if (b <= a)
                continue;
            juce::Path p;
            p.preallocateSpace ((b - a + 1) * 3);
            p.startNewSubPath (pt ((start + a) % numPoints));
            for (int i = a + 1; i <= b; ++i)
                p.lineTo (pt ((start + i) % numPoints));
            const float alpha = std::pow ((float) (s + 1) / (float) segments, 1.6f);
            g.setColour (colours::accent.withAlpha (0.10f * alpha));
            g.strokePath (p, juce::PathStrokeType (half * 0.07f, juce::PathStrokeType::curved, juce::PathStrokeType::rounded));
            g.setColour (Colour (0xffffc778).withAlpha (0.9f * alpha));
            g.strokePath (p, juce::PathStrokeType (juce::jmax (1.0f, half * 0.018f), juce::PathStrokeType::curved,
                                                   juce::PathStrokeType::rounded));
        }
    }

    // captions
    const float fh = glassR.getHeight();
    g.setFont (font (fh * 0.075f, true, 0.18f));
    g.setColour (colours::accent.withAlpha (0.6f));
    g.drawText ("TRANSFER", Rectangle<float> (glassR.getX() + fh * 0.05f, glassR.getY() + fh * 0.03f, glassR.getWidth(), fh * 0.1f),
                juce::Justification::centredLeft, false);
    g.setFont (font (fh * 0.062f, true, 0.1f));
    g.setColour (colours::accent.withAlpha (0.35f));
    g.drawText ("IN", Rectangle<float> (glassR.getRight() - fh * 0.2f, c.y + fh * 0.01f, fh * 0.17f, fh * 0.08f),
                juce::Justification::centredRight, false);
    g.drawText ("OUT", Rectangle<float> (c.x + fh * 0.02f, glassR.getY() + fh * 0.03f, fh * 0.3f, fh * 0.08f),
                juce::Justification::centredLeft, false);

    // glass reflection
    g.setGradientFill (juce::ColourGradient (juce::Colours::white.withAlpha (0.07f), glassR.getX(), glassR.getY(),
                                             juce::Colours::white.withAlpha (0.0f), glassR.getX(), glassR.getCentreY(), false));
    g.fillRoundedRectangle (glassR.withHeight (glassR.getHeight() * 0.5f), corner);
}

//----------------------------------------------------------------------------------------------------------------------
namespace
{
constexpr int numSegments = 18;              // -48..+6 dB in 3 dB steps
float segmentFloor (int i) { return -48.0f + 3.0f * (float) i; }
} // namespace

void LedMeter::setLevel (float db)
{
    level = juce::jmax (db, level - 1.2f); // ~36 dB/s fall at 30 Hz
    int n = 0;
    while (n < numSegments && level > segmentFloor (n))
        ++n;
    if (n != lit)
    {
        lit = n;
        repaint();
    }
}

void LedMeter::paint (juce::Graphics& g)
{
    auto r = getLocalBounds().toFloat();
    g.setColour (juce::Colours::white.withAlpha (0.05f));
    g.fillRoundedRectangle (r.translated (0.0f, 1.0f), 2.0f);
    g.setColour (Colour (0xff0b0a09));
    g.fillRoundedRectangle (r, 2.0f);
    r = r.reduced (r.getWidth() * 0.2f);
    const float gap = juce::jmax (1.0f, r.getHeight() * 0.012f);
    const float segH = (r.getHeight() - gap * (float) (numSegments - 1)) / (float) numSegments;
    for (int i = 0; i < numSegments; ++i)
    {
        const auto seg = Rectangle<float> (r.getX(), r.getBottom() - (float) (i + 1) * segH - (float) i * gap, r.getWidth(), segH);
        const bool hot = segmentFloor (i) >= 0.0f;
        const auto col = hot ? colours::red : colours::accent;
        g.setColour (i < lit ? col : col.withAlpha (0.12f));
        g.fillRect (seg);
    }
}

void SatLamp::setAmount (float a)
{
    a = juce::jlimit (0.0f, 1.0f, a);
    if (std::abs (a - amount) > 0.01f)
    {
        amount = a;
        repaint();
    }
}

void SatLamp::paint (juce::Graphics& g)
{
    const auto r = getLocalBounds().toFloat();
    tt::ui::TTLookAndFeel::drawLed (g, r.getCentre(), juce::jmin (r.getWidth(), r.getHeight()) * 0.34f, amount);
}

void PowerButton::paintButton (juce::Graphics& g, bool over, bool down)
{
    const bool active = ! getToggleState(); // the parameter is "bypass"
    const auto r = getLocalBounds().toFloat().reduced (1.0f);
    const float d = juce::jmin (r.getWidth(), r.getHeight());
    const auto c = r.getCentre();
    auto circle = [c] (float dd) { return Rectangle<float> (dd, dd).withCentre (c); };

    g.setColour (juce::Colours::black.withAlpha (0.35f));
    g.fillEllipse (circle (d).translated (0.0f, d * 0.04f));
    g.setGradientFill (juce::ColourGradient (Colour (0xfff2f0ea), c.x, c.y - d * 0.5f, Colour (0xff77746d), c.x, c.y + d * 0.5f, false));
    g.fillEllipse (circle (d));
    g.setGradientFill (juce::ColourGradient (Colour (down ? 0xff141210 : 0xff2a2724), c.x, c.y - d * 0.4f, Colour (0xff100f0e), c.x,
                                             c.y + d * 0.4f, false));
    g.fillEllipse (circle (d * 0.8f));

    const auto col = active ? colours::accent : colours::textDim.withAlpha (over ? 0.9f : 0.6f);
    if (active)
    {
        juce::ColourGradient glow (colours::accent.withAlpha (0.35f), c.x, c.y, colours::accent.withAlpha (0.0f), c.x + d * 0.4f,
                                   c.y, true);
        g.setGradientFill (glow);
        g.fillEllipse (circle (d * 0.8f));
    }
    const float ir = d * 0.2f;
    juce::Path icon;
    icon.addCentredArc (c.x, c.y + ir * 0.08f, ir, ir, 0.0f, 0.6f, twoPi - 0.6f, true);
    icon.startNewSubPath (c.x, c.y - ir * 1.2f);
    icon.lineTo (c.x, c.y - ir * 0.15f);
    g.setColour (col);
    g.strokePath (icon, juce::PathStrokeType (d * 0.065f, juce::PathStrokeType::curved, juce::PathStrokeType::rounded));
}

} // namespace gui

//======================================================================================================================
TapeEditor::TapeEditor (TapeProcessor& p) : AudioProcessorEditor (p), proc (p)
{
    setLookAndFeel (&lnf);
    auto& st = proc.state();

    for (int i = 0; i < numKnobs; ++i)
    {
        auto& k = knobs[(size_t) i];
        k.setSliderStyle (juce::Slider::RotaryHorizontalVerticalDrag);
        k.setRotaryParameters (juce::MathConstants<float>::pi * 1.25f, juce::MathConstants<float>::pi * 2.75f, true);
        k.setTextBoxStyle (juce::Slider::TextBoxBelow, false, 76, 18);
        k.setName (knobNames[i]);
        k.setTitle (knobNames[i]);
        k.setTooltip (knobTips[i]);
        k.setMouseDragSensitivity (220);
        addAndMakeVisible (k);
        knobAttach[(size_t) i] = std::make_unique<SliderAttachment> (st, knobIds[i], k);
        if (auto* prm = st.getParameter (knobIds[i]))
            k.setDoubleClickReturnValue (true, (double) prm->convertFrom0to1 (prm->getDefaultValue()));
    }
    // Gain knobs draw their value arc from 0 dB.
    if (auto* prm = st.getParameter (ids::input))
        knobs[kInput].getProperties().set ("tt_origin", (double) prm->convertTo0to1 (0.0f));
    if (auto* prm = st.getParameter (ids::output))
        knobs[kOutput].getProperties().set ("tt_origin", (double) prm->convertTo0to1 (0.0f));

    // Presets (programs)
    for (int i = 0; i < proc.getNumPrograms(); ++i)
        presetBox.addItem (proc.getProgramName (i), i + 1);
    presetBox.setSelectedId (proc.getCurrentProgram() + 1, juce::dontSendNotification);
    presetBox.setTitle ("Preset");
    presetBox.setTooltip ("Factory presets");
    presetBox.onChange = [this] {
        const int idx = presetBox.getSelectedId() - 1;
        if (idx >= 0 && idx != proc.getCurrentProgram())
            proc.setCurrentProgram (idx);
    };
    addAndMakeVisible (presetBox);

    // Quality
    qualityBox.addItemList ({ "Eco (2x)", "Studio (4x)", "Master (8x)" }, 1);
    qualityBox.setTitle ("Quality");
    qualityBox.setTooltip (qualityTip);
    addAndMakeVisible (qualityBox);
    qualityAttach = std::make_unique<ComboBoxAttachment> (st, ids::quality, qualityBox);

    // Auto gain
    autoGain.setTitle ("Auto Gain");
    autoGain.setTooltip ("Keeps the level steady as you drive the input, so you hear the saturation, not the volume.");
    addAndMakeVisible (autoGain);
    autoGainAttach = std::make_unique<ButtonAttachment> (st, ids::autoGain, autoGain);

    // Power (bypass)
    power.setTitle ("Power");
    power.setTooltip ("Power: turn off to bypass the tape (latency stays the same).");
    addAndMakeVisible (power);
    powerAttach = std::make_unique<ButtonAttachment> (st, ids::bypass, power);

    // Speed: three-way segmented switch driving the choice parameter
    const char* speedLabels[] = { "7.5", "15", "30" };
    for (int i = 0; i < 3; ++i)
    {
        auto& b = speedButtons[(size_t) i];
        b.setButtonText (juce::String (speedLabels[i]) + " ips");
        b.setTitle (juce::String ("Speed ") + speedLabels[i] + " ips");
        b.setTooltip (speedTip);
        b.setClickingTogglesState (false);
        b.setConnectedEdges ((i > 0 ? juce::Button::ConnectedOnLeft : 0) | (i < 2 ? juce::Button::ConnectedOnRight : 0));
        b.onClick = [this, i] {
            if (speedAttach)
                speedAttach->setValueAsCompleteGesture ((float) i);
        };
        addAndMakeVisible (b);
    }
    if (auto* prm = st.getParameter (ids::speed))
    {
        speedAttach = std::make_unique<juce::ParameterAttachment> (*prm, [this] (float v) {
            speedIndex = juce::jlimit (0, 2, juce::roundToInt (v));
            for (int i = 0; i < 3; ++i)
                speedButtons[(size_t) i].setToggleState (i == speedIndex, juce::dontSendNotification);
        });
        speedAttach->sendInitialUpdate();
    }

    for (juce::Component* c : { (juce::Component*) &supply, (juce::Component*) &takeup, (juce::Component*) &vu,
                                (juce::Component*) &scope, (juce::Component*) &inMeter, (juce::Component*) &outMeter,
                                (juce::Component*) &satLamp })
        addAndMakeVisible (c);
    satLamp.setTooltip ("Lights up as the tape compresses (up to 3 dB of saturation).");
    satLamp.setInterceptsMouseClicks (true, false);

    setResizable (true, true);
    setResizeLimits (juce::roundToInt (designW * 0.75f), juce::roundToInt (designH * 0.75f), juce::roundToInt (designW * 1.75f),
                     juce::roundToInt (designH * 1.75f));
    if (auto* cons = getConstrainer())
        cons->setFixedAspectRatio ((double) designW / (double) designH);
    setSize ((int) designW, (int) designH);

    lastTick = juce::Time::getMillisecondCounterHiRes();
    startTimerHz (30);
}

TapeEditor::~TapeEditor()
{
    stopTimer();
    setLookAndFeel (nullptr);
}

juce::Rectangle<float> TapeEditor::boxF (float x, float y, float w, float h) const
{
    const float s = (float) getWidth() / designW;
    return { x * s, y * s, w * s, h * s };
}

juce::Rectangle<int> TapeEditor::box (float x, float y, float w, float h) const { return boxF (x, y, w, h).toNearestInt(); }

void TapeEditor::resized()
{
    const float s = (float) getWidth() / designW;
    lnf.scale = s;
    background = {};

    presetBox.setBounds (box (470.0f, 13.0f, 206.0f, 28.0f));
    power.setBounds (box (722.0f, 9.0f, 36.0f, 36.0f));

    auto reelBox = [this] (Point<float> c) {
        const float d = reelR * 2.0f / 0.92f;
        return box (c.x - d * 0.5f, c.y - d * 0.5f, d, d);
    };
    supply.setBounds (reelBox (supplyCentre));
    takeup.setBounds (reelBox (takeupCentre));
    vu.setBounds (box (vuArea.getX(), vuArea.getY(), vuArea.getWidth(), vuArea.getHeight()));
    scope.setBounds (box (scopeArea.getX(), scopeArea.getY(), scopeArea.getWidth(), scopeArea.getHeight()));

    for (int i = 0; i < numKnobs; ++i)
    {
        auto& k = knobs[(size_t) i];
        k.setTextBoxStyle (juce::Slider::TextBoxBelow, false, juce::roundToInt (76.0f * s), juce::roundToInt (18.0f * s));
        k.setBounds (box (knobX[i], knobY, colW, knobH));
    }
    inMeter.setBounds (box (inMeterArea.getX(), inMeterArea.getY(), inMeterArea.getWidth(), inMeterArea.getHeight()));
    outMeter.setBounds (box (outMeterArea.getX(), outMeterArea.getY(), outMeterArea.getWidth(), outMeterArea.getHeight()));

    // bottom row
    satLamp.setBounds (box (knobX[kInput] + 8.0f, bottomY, bottomH, bottomH));
    autoGain.setBounds (box (knobX[kBias] + 8.0f, bottomY, colW * 2.0f - 16.0f, bottomH));
    const float speedX = knobX[kWow] + 58.0f, speedW = knobX[kNoise] + colW - speedX - 4.0f;
    for (int i = 0; i < 3; ++i)
        speedButtons[(size_t) i].setBounds (box (speedX + speedW * (float) i / 3.0f, bottomY, speedW / 3.0f, bottomH));
    qualityBox.setBounds (box (knobX[kMix] + 66.0f, bottomY, outMeterArea.getRight() - knobX[kMix] - 66.0f, bottomH));
}

void TapeEditor::paint (juce::Graphics& g)
{
    const float pf = g.getInternalContext().getPhysicalPixelScaleFactor();
    const int iw = juce::roundToInt ((float) getWidth() * pf), ih = juce::roundToInt ((float) getHeight() * pf);
    if (background.isNull() || background.getWidth() != iw || background.getHeight() != ih || pf != backgroundScale)
    {
        // Rebuilt only after a resize or a display scale change; every other repaint just blits it.
        background = juce::Image (juce::Image::RGB, juce::jmax (1, iw), juce::jmax (1, ih), true);
        backgroundScale = pf;
        juce::Graphics bg (background);
        bg.addTransform (juce::AffineTransform::scale ((float) iw / designW, (float) ih / designH));
        renderBackground (bg);
    }
    g.drawImage (background, getLocalBounds().toFloat());
}

void TapeEditor::renderBackground (juce::Graphics& g)
{
    // Everything here is in design units (780 x 460); the caller scales.
    using namespace colours;
    const Rectangle<float> all (0.0f, 0.0f, designW, designH);

    // body
    g.setGradientFill (juce::ColourGradient (bodyTop, 0.0f, headerH, bodyBottom, 0.0f, designH, false));
    g.fillRect (all);
    {
        // very fine vertical grain on the body
        juce::Random rng (0x1b19);
        for (float x = 0.0f; x < designW; x += 1.5f)
        {
            g.setColour (juce::Colours::white.withAlpha (0.006f + 0.01f * rng.nextFloat()));
            g.fillRect (x, headerH, 0.5f, designH - headerH);
        }
    }

    // header
    const auto header = all.withHeight (headerH);
    drawBrushedMetal (g, header, 0.75f);
    g.setGradientFill (juce::ColourGradient (juce::Colours::black.withAlpha (0.55f), 0.0f, headerH, juce::Colours::black.withAlpha (0.0f),
                                             0.0f, headerH + 10.0f, false));
    g.fillRect (0.0f, headerH, designW, 10.0f);
    drawScrew (g, { 9.0f, 9.0f }, 3.0f, 0.5f);
    drawScrew (g, { 9.0f, headerH - 9.0f }, 3.0f, 1.9f);
    drawScrew (g, { designW - 9.0f, 9.0f }, 3.0f, 2.4f);
    drawScrew (g, { designW - 9.0f, headerH - 9.0f }, 3.0f, 0.9f);

    {
        // wordmark: amber TT badge + engraved TAPE
        const auto badge = Rectangle<float> (24.0f, 13.0f, 38.0f, 28.0f);
        g.setColour (juce::Colours::white.withAlpha (0.5f));
        g.fillRoundedRectangle (badge.translated (0.0f, 1.0f), 4.0f);
        g.setGradientFill (juce::ColourGradient (accent.brighter (0.15f), 0.0f, badge.getY(), accent.darker (0.3f), 0.0f,
                                                 badge.getBottom(), false));
        g.fillRoundedRectangle (badge, 4.0f);
        g.setColour (juce::Colours::black.withAlpha (0.45f));
        g.drawRoundedRectangle (badge, 4.0f, 0.8f);
        g.setFont (font (19.0f, true, 0.04f));
        g.setColour (Colour (0xff201c18));
        g.drawText ("TT", badge.translated (0.5f, 0.0f), juce::Justification::centred, false);

        const auto word = Rectangle<float> (72.0f, 9.0f, 160.0f, 26.0f);
        g.setFont (font (23.0f, true, 0.32f));
        g.setColour (juce::Colours::white.withAlpha (0.55f));
        g.drawText ("TAPE", word.translated (0.0f, 1.0f), juce::Justification::centredLeft, false);
        g.setColour (Colour (0xff2a2622));
        g.drawText ("TAPE", word, juce::Justification::centredLeft, false);

        g.setFont (font (10.5f, false, 0.12f));
        g.setColour (Colour (0xff57524b));
        g.drawText ("TuneTrack", Rectangle<float> (73.0f, 32.0f, 120.0f, 13.0f), juce::Justification::centredLeft, false);

        // model plate text in the middle of the strip
        g.setFont (font (10.0f, true, 0.22f));
        g.setColour (juce::Colours::white.withAlpha (0.5f));
        g.drawText ("MAGNETIC RECORDER", Rectangle<float> (196.0f, 21.0f, 180.0f, 13.0f).translated (0.0f, 0.8f),
                    juce::Justification::centredLeft, false);
        g.setColour (Colour (0xff6d675f));
        g.drawText ("MAGNETIC RECORDER", Rectangle<float> (196.0f, 21.0f, 180.0f, 13.0f), juce::Justification::centredLeft, false);
        g.setColour (juce::Colours::black.withAlpha (0.25f));
        g.fillRect (184.0f, 15.0f, 0.8f, 24.0f);
        g.setColour (juce::Colours::white.withAlpha (0.5f));
        g.fillRect (184.8f, 15.0f, 0.8f, 24.0f);

        g.setFont (font (10.0f, true, 0.22f));
        g.setColour (juce::Colours::white.withAlpha (0.5f));
        g.drawText ("PRESET", Rectangle<float> (404.0f, 20.0f, 60.0f, 14.0f).translated (0.0f, 0.8f), juce::Justification::centredRight,
                    false);
        g.setColour (Colour (0xff4d4842));
        g.drawText ("PRESET", Rectangle<float> (404.0f, 20.0f, 60.0f, 14.0f), juce::Justification::centredRight, false);
    }

    // transport plate
    {
        const float corner = 8.0f;
        g.setColour (juce::Colours::white.withAlpha (0.05f));
        g.fillRoundedRectangle (plateArea.translated (0.0f, 1.0f), corner);
        g.setGradientFill (juce::ColourGradient (Colour (0xff0f0e0d), 0.0f, plateArea.getY(), Colour (0xff1a1816), 0.0f,
                                                 plateArea.getBottom(), false));
        g.fillRoundedRectangle (plateArea, corner);
        g.setGradientFill (juce::ColourGradient (juce::Colours::black.withAlpha (0.6f), 0.0f, plateArea.getY(),
                                                 juce::Colours::black.withAlpha (0.0f), 0.0f, plateArea.getY() + 8.0f, false));
        g.fillRoundedRectangle (plateArea.withHeight (10.0f), corner);
        g.setColour (juce::Colours::black);
        g.drawRoundedRectangle (plateArea, corner, 1.0f);
        const float m = 9.0f;
        drawScrew (g, { plateArea.getX() + m, plateArea.getY() + m }, 3.2f, 0.3f);
        drawScrew (g, { plateArea.getRight() - m, plateArea.getY() + m }, 3.2f, 1.2f);
        drawScrew (g, { plateArea.getX() + m, plateArea.getBottom() - m }, 3.2f, 2.1f);
        drawScrew (g, { plateArea.getRight() - m, plateArea.getBottom() - m }, 3.2f, 0.8f);
    }

    // reel spindle wells
    for (const auto c : { supplyCentre, takeupCentre })
    {
        g.setGradientFill (juce::ColourGradient (Colour (0xff070606), c.x, c.y, Colour (0x00070606), c.x + reelR * 1.12f, c.y, true));
        g.fillEllipse (Rectangle<float> (reelR * 2.24f, reelR * 2.24f).withCentre (c));
    }

    // heads, guides, tape, capstan
    {
        const auto block = Rectangle<float> (322.0f, 222.0f, 136.0f, 19.0f);
        g.setGradientFill (juce::ColourGradient (Colour (0xff35312d), 0.0f, block.getY(), Colour (0xff1b1917), 0.0f, block.getBottom(), false));
        g.fillRoundedRectangle (block, 3.0f);
        g.setColour (juce::Colours::black);
        g.drawRoundedRectangle (block, 3.0f, 0.8f);
        const float headX[] = { 350.0f, 390.0f, 430.0f };
        const char* headLabel[] = { "E", "R", "P" };
        for (int i = 0; i < 3; ++i)
        {
            const auto h = Rectangle<float> (14.0f, 11.0f).withCentre ({ headX[i], tapeY + 5.5f });
            g.setGradientFill (juce::ColourGradient (metalLight, h.getX(), h.getY(), metalDark.darker (0.5f), h.getRight(), h.getBottom(), false));
            g.fillRoundedRectangle (h, 2.5f);
            g.setColour (Colour (0xff2a2826));
            g.fillRect (h.getCentreX() - 0.4f, h.getY(), 0.8f, h.getHeight() * 0.55f);
            g.setFont (font (7.0f, true));
            g.setColour (textDim);
            g.drawText (headLabel[i], Rectangle<float> (h.getRight() + 1.0f, h.getY() + 1.0f, 9.0f, 9.0f), juce::Justification::centred, false);
        }

        drawChromeRoller (g, rollerL, 5.5f);
        drawChromeRoller (g, rollerR, 5.5f);

        const auto ts = tangentPoint (supplyCentre, reelR * gui::supplyPack, { rollerL.x - 5.0f, tapeY }, 1.0f);
        const auto tt = tangentPoint (takeupCentre, reelR * gui::takeupPack, { rollerR.x + 5.0f, tapeY }, -1.0f);
        juce::Path tape;
        tape.startNewSubPath (ts);
        tape.lineTo (rollerL.x - 5.0f, tapeY);
        tape.lineTo (rollerR.x + 5.0f, tapeY);
        tape.lineTo (tt);
        const auto rounded = tape.createPathWithRoundedCorners (6.0f);
        g.setColour (juce::Colours::black.withAlpha (0.5f));
        g.strokePath (rounded, juce::PathStrokeType (2.6f), juce::AffineTransform::translation (0.0f, 1.2f));
        g.setColour (Colour (0xff4a3526));
        g.strokePath (rounded, juce::PathStrokeType (1.8f));
        g.setColour (Colour (0x30f0c090));
        g.strokePath (rounded, juce::PathStrokeType (0.5f), juce::AffineTransform::translation (0.0f, -0.6f));

        // capstan above the tape, pinch roller below
        g.setColour (Colour (0xff0b0a09));
        g.fillEllipse (Rectangle<float> (13.0f, 13.0f).withCentre ({ capstan.x, tapeY + 6.6f }));
        g.setColour (Colour (0xff2a2725));
        g.drawEllipse (Rectangle<float> (13.0f, 13.0f).withCentre ({ capstan.x, tapeY + 6.6f }), 1.0f);
        g.setGradientFill (juce::ColourGradient (metalLight, capstan.x - 3.0f, capstan.y - 3.0f, metalDark, capstan.x + 3.0f, capstan.y + 3.0f, false));
        g.fillEllipse (Rectangle<float> (6.0f, 6.0f).withCentre (capstan));
    }

    // controls: section captions with engraved rules, dividers
    struct Group { float x0, x1; const char* name; };
    const Group groups[] = { { tapeX0, transX0, "TAPE" }, { transX0, outX0, "TRANSPORT" }, { outX0, groupsX1, "OUTPUT" } };
    for (const auto& gr : groups)
    {
        const float x0 = gr.x0 + 10.0f, x1 = gr.x1 - 10.0f;
        const auto f = font (10.5f, true, 0.3f);
        g.setFont (f);
        const float tw = juce::GlyphArrangement::getStringWidth (f, gr.name) + 14.0f;
        const float cx = (x0 + x1) * 0.5f;
        auto rule = [&g] (float a, float b) {
            g.setColour (juce::Colours::black.withAlpha (0.7f));
            g.fillRect (a, groupTop + 6.5f, b - a, 0.8f);
            g.setColour (juce::Colours::white.withAlpha (0.06f));
            g.fillRect (a, groupTop + 7.3f, b - a, 0.8f);
        };
        rule (x0, cx - tw * 0.5f);
        rule (cx + tw * 0.5f, x1);
        drawEngravedText (g, gr.name, Rectangle<float> (cx - tw * 0.5f, groupTop, tw, 14.0f), juce::Justification::centred, textDim);
    }
    for (const float x : { transX0, outX0 })
    {
        g.setColour (juce::Colours::black.withAlpha (0.65f));
        g.fillRect (x - 0.8f, groupTop + 24.0f, 0.8f, 168.0f);
        g.setColour (juce::Colours::white.withAlpha (0.05f));
        g.fillRect (x, groupTop + 24.0f, 0.8f, 168.0f);
    }

    // knob labels
    const char* labels[] = { "INPUT", "BIAS", "HEAD BUMP", "WOW", "FLUTTER", "NOISE", "MIX", "OUTPUT" };
    g.setFont (font (11.0f, true, 0.16f));
    for (int i = 0; i < numKnobs; ++i)
        drawEngravedText (g, labels[i], Rectangle<float> (knobX[i] - 6.0f, labelY, colW + 12.0f, 14.0f), juce::Justification::centred, text);

    // meter scale marks next to the LED meters
    g.setFont (font (7.5f));
    for (const auto& m : { std::pair<Rectangle<float>, bool> { inMeterArea, false }, { outMeterArea, true } })
    {
        const auto r = m.first;
        const float inner = r.reduced (r.getWidth() * 0.2f).getHeight();
        auto yFor = [&] (float db) { return r.getBottom() - r.getWidth() * 0.2f - inner * (db + 48.0f) / 54.0f; };
        for (const float db : { 0.0f, -12.0f, -24.0f, -48.0f })
        {
            const float y = yFor (db);
            const auto tr = m.second ? Rectangle<float> (r.getRight() + 2.0f, y - 5.0f, 16.0f, 10.0f)
                                     : Rectangle<float> (r.getX() - 18.0f, y - 5.0f, 16.0f, 10.0f);
            g.setColour (db == 0.0f ? red.withAlpha (0.8f) : engraved);
            g.drawText (juce::String (juce::roundToInt (std::abs (db))), tr,
                        m.second ? juce::Justification::centredLeft : juce::Justification::centredRight, false);
        }
    }

    // bottom-row captions
    g.setFont (font (10.0f, true, 0.22f));
    drawEngravedText (g, "SAT", Rectangle<float> (knobX[kInput] + 8.0f + bottomH, bottomY, 40.0f, bottomH),
                      juce::Justification::centredLeft, textDim);
    drawEngravedText (g, "SPEED", Rectangle<float> (knobX[kWow] + 6.0f, bottomY, 50.0f, bottomH), juce::Justification::centredLeft, textDim);
    drawEngravedText (g, "QUALITY", Rectangle<float> (knobX[kMix] + 6.0f, bottomY, 60.0f, bottomH), juce::Justification::centredLeft, textDim);
}

void TapeEditor::timerCallback()
{
    const double now = juce::Time::getMillisecondCounterHiRes();
    const float dt = juce::jlimit (0.001f, 0.1f, (float) ((now - lastTick) * 0.001));
    lastTick = now;

    const auto& m = proc.engine().meters();
    const float inDb = m.inPeakDb.load (std::memory_order_relaxed);
    const float outDb = m.outPeakDb.load (std::memory_order_relaxed);
    const float rmsDb = m.tapeRmsDb.load (std::memory_order_relaxed);
    const float satDb = m.satDb.load (std::memory_order_relaxed);

    // reels: spin up and down with some inertia, angular speed follows tape speed and pack size
    const bool moving = proc.rolling.load() || inDb > -60.0f || outDb > -60.0f;
    const float speedMult = speedIndex == 0 ? 1.0f : (speedIndex == 1 ? 2.0f : 4.0f);
    reelSpeed += ((moving ? speedMult : 0.0f) - reelSpeed) * (1.0f - std::exp (-dt / 0.4f));
    float wow = 0.0f;
    if (auto* w = proc.state().getRawParameterValue (ids::wow))
        wow = w->load();
    wobblePhase = std::fmod (wobblePhase + dt * twoPi * 0.6f, twoPi);
    const float wobble = 1.0f + juce::jmin (0.5f, wow * 0.5f) * std::sin (wobblePhase);
    const float v = 38.0f * reelSpeed * wobble; // design units of tape per second
    reelAngleS = std::fmod (reelAngleS - v / (reelR * gui::supplyPack) * dt, twoPi);
    reelAngleT = std::fmod (reelAngleT - v / (reelR * gui::takeupPack) * dt, twoPi);
    supply.setAngle (reelAngleS);
    takeup.setAngle (reelAngleT);

    vu.setTargetVu (rmsDb + 18.0f);
    vu.tick (dt);

    const int n = proc.engine().readScope (scopeX.data(), scopeY.data(), (int) scopeX.size());
    if (n > 0)
    {
        const int keep = juce::jmin (n, gui::TransferScope::numPoints);
        scope.push (scopeX.data() + (n - keep), scopeY.data() + (n - keep), keep);
    }
    scope.tick();

    inMeter.setLevel (inDb);
    outMeter.setLevel (outDb);
    satSmooth += (juce::jlimit (0.0f, 1.0f, -satDb / 3.0f) - satSmooth) * (1.0f - std::exp (-dt / 0.08f));
    satLamp.setAmount (satSmooth);

    if (presetBox.getSelectedId() != proc.getCurrentProgram() + 1)
        presetBox.setSelectedId (proc.getCurrentProgram() + 1, juce::dontSendNotification);
}

} // namespace tt::tape
