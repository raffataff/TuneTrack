#pragma once
// TuneTrack plugin look: warm charcoal body, brushed metal, amber accents, machined aluminium knobs.
// Header-only so every TuneTrack plugin can include it. Set `scale` from the editor's resized() so fonts follow the
// editor size.

#include <juce_gui_basics/juce_gui_basics.h>

#include <cmath>

namespace tt::ui
{

namespace colours
{
inline const juce::Colour bodyTop { 0xff1b1917 };
inline const juce::Colour bodyBottom { 0xff24211e };
inline const juce::Colour panel { 0xff141210 };
inline const juce::Colour glass { 0xff0c0b0a };
inline const juce::Colour accent { 0xfff0a03c };
inline const juce::Colour accentDim { 0xff5a3c18 };
inline const juce::Colour vuFace { 0xfff3e6c4 };
inline const juce::Colour text { 0xffc9c1b4 };
inline const juce::Colour textDim { 0xff8a8277 };
inline const juce::Colour engraved { 0xff6f685e };
inline const juce::Colour red { 0xffd2483c };
inline const juce::Colour metalLight { 0xffe4e2dc };
inline const juce::Colour metalMid { 0xffb9b6ae };
inline const juce::Colour metalDark { 0xff7d7a73 };
inline const juce::Colour track { 0xff0f0e0d };
} // namespace colours

inline juce::String uiTypeface()
{
#if JUCE_WINDOWS
    return "Segoe UI";
#elif JUCE_MAC
    return "Helvetica Neue";
#else
    return juce::Font::getDefaultSansSerifFontName();
#endif
}

inline juce::Font font (float height, bool bold = false, float tracking = 0.0f)
{
    return juce::Font (juce::FontOptions (uiTypeface(), height, bold ? juce::Font::bold : juce::Font::plain)
                           .withKerningFactor (tracking));
}

// Text that looks stamped into the panel: a faint highlight one pixel below, the text on top.
inline void drawEngravedText (juce::Graphics& g, const juce::String& s, juce::Rectangle<float> r, juce::Justification j,
                              juce::Colour c, float offset = 1.0f)
{
    g.setColour (juce::Colours::white.withAlpha (0.06f));
    g.drawText (s, r.translated (0.0f, offset), j, false);
    g.setColour (c);
    g.drawText (s, r, j, false);
}

// Light grey brushed metal with fine horizontal grain (deterministic, so it does not shimmer between repaints).
inline void drawBrushedMetal (juce::Graphics& g, juce::Rectangle<float> r, float lineStep = 1.0f)
{
    g.setGradientFill (juce::ColourGradient (juce::Colour (0xffd9d7d1), r.getX(), r.getY(), juce::Colour (0xffa9a69f),
                                             r.getX(), r.getBottom(), false));
    g.fillRect (r);
    juce::Random rng (0x7a9e);
    for (float y = r.getY(); y < r.getBottom(); y += lineStep)
    {
        const float a = rng.nextFloat();
        g.setColour ((a > 0.5f ? juce::Colours::white : juce::Colours::black).withAlpha (0.015f + 0.05f * std::abs (a - 0.5f)));
        const float x0 = r.getX() + rng.nextFloat() * r.getWidth() * 0.3f;
        const float x1 = r.getRight() - rng.nextFloat() * r.getWidth() * 0.3f;
        g.drawHorizontalLine ((int) y, x0, x1);
    }
    // soft horizontal sheen
    juce::ColourGradient sheen (juce::Colours::white.withAlpha (0.0f), r.getX(), r.getY(), juce::Colours::white.withAlpha (0.0f),
                                r.getRight(), r.getY(), false);
    sheen.addColour (0.35, juce::Colours::white.withAlpha (0.14f));
    sheen.addColour (0.7, juce::Colours::white.withAlpha (0.03f));
    g.setGradientFill (sheen);
    g.fillRect (r);
    g.setColour (juce::Colours::white.withAlpha (0.5f));
    g.drawHorizontalLine ((int) r.getY(), r.getX(), r.getRight());
    g.setColour (juce::Colours::black.withAlpha (0.55f));
    g.drawHorizontalLine ((int) r.getBottom() - 1, r.getX(), r.getRight());
}

// A slotted panel screw.
inline void drawScrew (juce::Graphics& g, juce::Point<float> c, float radius, float slotAngle = 0.6f)
{
    g.setColour (juce::Colours::black.withAlpha (0.5f));
    g.fillEllipse (juce::Rectangle<float> (radius * 2.3f, radius * 2.3f).withCentre (c.translated (0.0f, radius * 0.15f)));
    g.setGradientFill (juce::ColourGradient (colours::metalLight, c.x - radius, c.y - radius, colours::metalDark, c.x + radius,
                                             c.y + radius, false));
    g.fillEllipse (juce::Rectangle<float> (radius * 2.0f, radius * 2.0f).withCentre (c));
    juce::Path slot;
    slot.addRectangle (-radius * 0.8f, -radius * 0.14f, radius * 1.6f, radius * 0.28f);
    g.setColour (juce::Colour (0xff3a3835));
    g.fillPath (slot, juce::AffineTransform::rotation (slotAngle).translated (c));
}

class TTLookAndFeel : public juce::LookAndFeel_V4
{
public:
    float scale = 1.0f; // editor width / design width

    TTLookAndFeel()
    {
        using namespace colours;
        setColour (juce::ResizableWindow::backgroundColourId, bodyTop);
        setColour (juce::Slider::textBoxTextColourId, text);
        setColour (juce::Slider::textBoxBackgroundColourId, juce::Colours::transparentBlack);
        setColour (juce::Slider::textBoxOutlineColourId, juce::Colours::transparentBlack);
        setColour (juce::Slider::textBoxHighlightColourId, accent.withAlpha (0.35f));
        setColour (juce::Slider::rotarySliderFillColourId, accent);
        setColour (juce::Slider::rotarySliderOutlineColourId, track);
        setColour (juce::Label::textColourId, text);
        setColour (juce::Label::textWhenEditingColourId, text);
        setColour (juce::TextEditor::backgroundColourId, glass);
        setColour (juce::TextEditor::textColourId, text);
        setColour (juce::TextEditor::highlightColourId, accent.withAlpha (0.35f));
        setColour (juce::TextEditor::highlightedTextColourId, juce::Colours::white);
        setColour (juce::TextEditor::outlineColourId, juce::Colours::transparentBlack);
        setColour (juce::TextEditor::focusedOutlineColourId, accent.withAlpha (0.6f));
        setColour (juce::CaretComponent::caretColourId, accent);
        setColour (juce::ComboBox::backgroundColourId, panel);
        setColour (juce::ComboBox::textColourId, text);
        setColour (juce::ComboBox::outlineColourId, juce::Colours::black);
        setColour (juce::ComboBox::arrowColourId, accent);
        setColour (juce::ComboBox::focusedOutlineColourId, accent.withAlpha (0.5f));
        setColour (juce::PopupMenu::backgroundColourId, juce::Colour (0xff1e1c1a));
        setColour (juce::PopupMenu::textColourId, text);
        setColour (juce::PopupMenu::headerTextColourId, textDim);
        setColour (juce::PopupMenu::highlightedBackgroundColourId, accent.withAlpha (0.85f));
        setColour (juce::PopupMenu::highlightedTextColourId, juce::Colour (0xff1b1917));
        setColour (juce::TooltipWindow::backgroundColourId, juce::Colour (0xf01e1c1a));
        setColour (juce::TooltipWindow::textColourId, text);
        setColour (juce::TooltipWindow::outlineColourId, accent.withAlpha (0.45f));
        setColour (juce::TextButton::buttonColourId, panel);
        setColour (juce::TextButton::buttonOnColourId, accent);
        setColour (juce::TextButton::textColourOffId, textDim);
        setColour (juce::TextButton::textColourOnId, juce::Colour (0xff1b1917));
        setColour (juce::ToggleButton::textColourId, text);
        setColour (juce::ToggleButton::tickColourId, accent);
    }

    float px (float v) const noexcept { return v * scale; }

    //==================================================================================================================
    // Knobs: machined aluminium cap with knurled rim, amber pointer, value arc on a dark track, scale dots.
    // Set the slider property "tt_origin" (0..1 proportion) to start the value arc from somewhere other than the
    // minimum, e.g. 0 dB on a gain knob.
    void drawRotarySlider (juce::Graphics& g, int x, int y, int width, int height, float pos, float startAngle,
                           float endAngle, juce::Slider& slider) override
    {
        using namespace colours;
        const auto bounds = juce::Rectangle<float> ((float) x, (float) y, (float) width, (float) height);
        const float size = juce::jmin (bounds.getWidth(), bounds.getHeight());
        const auto c = bounds.getCentre();
        const float outer = size * 0.5f;
        const float arcR = outer * 0.80f;
        const float arcW = juce::jmax (1.5f, outer * 0.065f);
        const float capR = outer * 0.62f;
        const bool enabled = slider.isEnabled();
        const float angle = startAngle + pos * (endAngle - startAngle);

        // scale dots
        for (int i = 0; i <= 10; ++i)
        {
            const float a = startAngle + (float) i / 10.0f * (endAngle - startAngle);
            const float r = outer * 0.955f;
            const float d = (i == 0 || i == 5 || i == 10) ? outer * 0.07f : outer * 0.045f;
            const juce::Point<float> p (c.x + r * std::sin (a), c.y - r * std::cos (a));
            g.setColour (i == 0 || i == 5 || i == 10 ? textDim : engraved);
            g.fillEllipse (juce::Rectangle<float> (d, d).withCentre (p));
        }

        // track
        juce::Path trackArc;
        trackArc.addCentredArc (c.x, c.y, arcR, arcR, 0.0f, startAngle, endAngle, true);
        g.setColour (juce::Colours::white.withAlpha (0.04f));
        g.strokePath (trackArc, juce::PathStrokeType (arcW + 2.5f, juce::PathStrokeType::curved, juce::PathStrokeType::rounded),
                      juce::AffineTransform::translation (0.0f, 0.8f));
        g.setColour (track);
        g.strokePath (trackArc, juce::PathStrokeType (arcW + 1.5f, juce::PathStrokeType::curved, juce::PathStrokeType::rounded));

        // value arc
        const float origin = (float) (double) slider.getProperties().getWithDefault ("tt_origin", 0.0);
        const float oAngle = startAngle + origin * (endAngle - startAngle);
        if (std::abs (angle - oAngle) > 0.005f)
        {
            juce::Path valueArc;
            valueArc.addCentredArc (c.x, c.y, arcR, arcR, 0.0f, juce::jmin (oAngle, angle), juce::jmax (oAngle, angle), true);
            const auto col = enabled ? accent : textDim;
            g.setColour (col.withAlpha (0.22f));
            g.strokePath (valueArc, juce::PathStrokeType (arcW * 2.6f, juce::PathStrokeType::curved, juce::PathStrokeType::rounded));
            g.setColour (col);
            g.strokePath (valueArc, juce::PathStrokeType (arcW, juce::PathStrokeType::curved, juce::PathStrokeType::rounded));
        }

        // drop shadow
        {
            const auto sc = c.translated (0.0f, capR * 0.12f);
            juce::ColourGradient sh (juce::Colours::black.withAlpha (0.75f), sc.x, sc.y, juce::Colours::black.withAlpha (0.0f),
                                     sc.x + capR * 1.28f, sc.y, true);
            sh.addColour (0.72, juce::Colours::black.withAlpha (0.55f));
            g.setGradientFill (sh);
            g.fillEllipse (juce::Rectangle<float> (capR * 2.56f, capR * 2.56f).withCentre (sc));
        }

        // knurled skirt
        const auto capRect = juce::Rectangle<float> (capR * 2.0f, capR * 2.0f).withCentre (c);
        g.setGradientFill (juce::ColourGradient (juce::Colour (0xff8e8b84), c.x, c.y - capR, juce::Colour (0xff3e3c39), c.x,
                                                 c.y + capR, false));
        g.fillEllipse (capRect);
        {
            juce::Path knurl;
            const int n = 48;
            for (int i = 0; i < n; ++i)
            {
                const float a = angle + juce::MathConstants<float>::twoPi * (float) i / (float) n;
                const float sa = std::sin (a), ca = std::cos (a);
                knurl.startNewSubPath (c.x + capR * 0.84f * sa, c.y - capR * 0.84f * ca);
                knurl.lineTo (c.x + capR * 0.985f * sa, c.y - capR * 0.985f * ca);
            }
            g.setColour (juce::Colours::black.withAlpha (0.45f));
            g.strokePath (knurl, juce::PathStrokeType (juce::jmax (0.8f, capR * 0.035f)));
            g.setColour (juce::Colours::white.withAlpha (0.10f));
            g.strokePath (knurl, juce::PathStrokeType (juce::jmax (0.5f, capR * 0.02f)),
                          juce::AffineTransform::rotation (0.035f, c.x, c.y));
        }
        g.setColour (juce::Colours::black.withAlpha (0.8f));
        g.drawEllipse (capRect, juce::jmax (0.8f, capR * 0.025f));

        // machined top face
        const float faceR = capR * 0.80f;
        const auto faceRect = juce::Rectangle<float> (faceR * 2.0f, faceR * 2.0f).withCentre (c);
        {
            juce::ColourGradient face (juce::Colour (0xfff2f0ea), c.x - faceR * 0.45f, c.y - faceR * 0.6f,
                                       juce::Colour (0xff8f8c85), c.x + faceR * 0.5f, c.y + faceR * 1.05f, true);
            face.addColour (0.45, juce::Colour (0xffc9c6be));
            g.setGradientFill (face);
            g.fillEllipse (faceRect);
            // concentric machining rings
            for (int i = 1; i < 6; ++i)
            {
                const float rr = faceR * (float) i / 6.0f;
                g.setColour ((i % 2 ? juce::Colours::white : juce::Colours::black).withAlpha (0.05f));
                g.drawEllipse (juce::Rectangle<float> (rr * 2.0f, rr * 2.0f).withCentre (c), 0.7f);
            }
            // bevel
            g.setGradientFill (juce::ColourGradient (juce::Colours::white.withAlpha (0.7f), c.x, c.y - faceR,
                                                     juce::Colours::black.withAlpha (0.5f), c.x, c.y + faceR, false));
            g.drawEllipse (faceRect.reduced (0.5f), juce::jmax (0.8f, faceR * 0.04f));
        }

        // pointer
        {
            const float sa = std::sin (angle), ca = std::cos (angle);
            const juce::Point<float> p0 (c.x + faceR * 0.30f * sa, c.y - faceR * 0.30f * ca);
            const juce::Point<float> p1 (c.x + faceR * 0.88f * sa, c.y - faceR * 0.88f * ca);
            const float w = juce::jmax (1.6f, faceR * 0.1f);
            juce::Path groove;
            groove.startNewSubPath (p0);
            groove.lineTo (p1);
            g.setColour (juce::Colours::black.withAlpha (0.55f));
            g.strokePath (groove, juce::PathStrokeType (w + 1.6f, juce::PathStrokeType::curved, juce::PathStrokeType::rounded));
            g.setColour (enabled ? accent : textDim);
            g.strokePath (groove, juce::PathStrokeType (w, juce::PathStrokeType::curved, juce::PathStrokeType::rounded));
        }

        if (slider.hasKeyboardFocus (true))
        {
            g.setColour (accent.withAlpha (0.35f));
            g.drawEllipse (capRect.expanded (2.0f), 1.0f);
        }
    }

    juce::Font getLabelFont (juce::Label& l) override
    {
        if (dynamic_cast<juce::Slider*> (l.getParentComponent()) != nullptr)
            return font (px (11.5f));
        return l.getFont();
    }

    juce::Label* createSliderTextBox (juce::Slider& s) override
    {
        auto* l = LookAndFeel_V4::createSliderTextBox (s);
        l->setFont (font (px (11.5f)));
        l->setMinimumHorizontalScale (1.0f);
        return l;
    }

    //==================================================================================================================
    void drawComboBox (juce::Graphics& g, int width, int height, bool, int, int, int, int, juce::ComboBox& box) override
    {
        using namespace colours;
        const auto r = juce::Rectangle<float> ((float) width, (float) height).reduced (0.5f);
        const float corner = r.getHeight() * 0.22f;
        g.setColour (juce::Colours::white.withAlpha (0.06f));
        g.fillRoundedRectangle (r.translated (0.0f, 1.0f), corner);
        g.setGradientFill (juce::ColourGradient (juce::Colour (0xff100f0e), 0.0f, r.getY(), juce::Colour (0xff1d1b19), 0.0f,
                                                 r.getBottom(), false));
        g.fillRoundedRectangle (r, corner);
        g.setColour (box.hasKeyboardFocus (true) ? accent.withAlpha (0.5f) : juce::Colours::black);
        g.drawRoundedRectangle (r, corner, 1.0f);

        const float aw = r.getHeight() * 0.28f;
        const auto ac = juce::Point<float> (r.getRight() - r.getHeight() * 0.55f, r.getCentreY());
        juce::Path arrow;
        arrow.addTriangle (ac.x - aw * 0.5f, ac.y - aw * 0.25f, ac.x + aw * 0.5f, ac.y - aw * 0.25f, ac.x, ac.y + aw * 0.3f);
        g.setColour ((box.isEnabled() ? accent : textDim).withAlpha (box.isMouseOver (true) ? 1.0f : 0.8f));
        g.fillPath (arrow);
    }

    juce::Font getComboBoxFont (juce::ComboBox& box) override { return font (juce::jmin (px (12.5f), (float) box.getHeight() * 0.55f)); }

    void positionComboBoxText (juce::ComboBox& box, juce::Label& label) override
    {
        label.setBounds (juce::roundToInt (box.getHeight() * 0.3f), 1, box.getWidth() - box.getHeight(), box.getHeight() - 2);
        label.setFont (getComboBoxFont (box));
        label.setJustificationType (juce::Justification::centredLeft);
    }

    juce::Font getPopupMenuFont() override { return font (juce::jmax (13.0f, px (13.0f))); }

    void drawPopupMenuBackground (juce::Graphics& g, int width, int height) override
    {
        g.fillAll (findColour (juce::PopupMenu::backgroundColourId));
        g.setColour (colours::accent.withAlpha (0.3f));
        g.drawRect (0, 0, width, height);
    }

    //==================================================================================================================
    // Text buttons. Buttons with the property "tt_segment" draw as one cell of a segmented switch.
    void drawButtonBackground (juce::Graphics& g, juce::Button& b, const juce::Colour&, bool over, bool down) override
    {
        using namespace colours;
        auto r = b.getLocalBounds().toFloat().reduced (0.5f);
        const float corner = r.getHeight() * 0.2f;
        const bool on = b.getToggleState();
        const bool left = ! b.isConnectedOnLeft(), right = ! b.isConnectedOnRight();
        juce::Path shape;
        shape.addRoundedRectangle (r.getX(), r.getY(), r.getWidth(), r.getHeight(), corner, corner, left, right, left, right);

        if (on)
        {
            juce::ColourGradient lit (accent.brighter (0.15f), 0.0f, r.getY(), accent.darker (0.25f), 0.0f, r.getBottom(), false);
            g.setGradientFill (lit);
            g.fillPath (shape);
            g.setColour (juce::Colours::white.withAlpha (0.25f));
            g.drawHorizontalLine ((int) r.getY() + 1, r.getX() + corner, r.getRight() - corner);
        }
        else
        {
            g.setGradientFill (juce::ColourGradient (juce::Colour (0xff2c2926), 0.0f, r.getY(), juce::Colour (0xff181614), 0.0f,
                                                     r.getBottom(), false));
            g.fillPath (shape);
            g.setColour (juce::Colours::white.withAlpha (over ? 0.08f : 0.05f));
            g.drawHorizontalLine ((int) r.getY() + 1, r.getX() + corner, r.getRight() - corner);
        }
        if (down)
        {
            g.setColour (juce::Colours::black.withAlpha (0.2f));
            g.fillPath (shape);
        }
        g.setColour (juce::Colours::black);
        g.strokePath (shape, juce::PathStrokeType (1.0f));
    }

    juce::Font getTextButtonFont (juce::TextButton&, int h) override { return font (juce::jmin (px (12.0f), (float) h * 0.5f), true); }

    // Toggle buttons draw as a hardware push button with an LED.
    void drawToggleButton (juce::Graphics& g, juce::ToggleButton& b, bool over, bool down) override
    {
        using namespace colours;
        auto r = b.getLocalBounds().toFloat().reduced (0.5f);
        const float corner = r.getHeight() * 0.2f;
        const bool on = b.getToggleState();
        g.setColour (juce::Colours::white.withAlpha (0.05f));
        g.fillRoundedRectangle (r.translated (0.0f, 1.0f), corner);
        g.setGradientFill (juce::ColourGradient (juce::Colour (down ? 0xff1c1a18 : 0xff2e2b28), 0.0f, r.getY(),
                                                 juce::Colour (0xff171513), 0.0f, r.getBottom(), false));
        g.fillRoundedRectangle (r, corner);
        g.setColour (juce::Colours::white.withAlpha (over ? 0.09f : 0.06f));
        g.drawHorizontalLine ((int) r.getY() + 1, r.getX() + corner, r.getRight() - corner);
        g.setColour (juce::Colours::black);
        g.drawRoundedRectangle (r, corner, 1.0f);

        const float d = r.getHeight() * 0.3f;
        const auto ledC = juce::Point<float> (r.getX() + r.getHeight() * 0.48f, r.getCentreY());
        drawLed (g, ledC, d, on ? 1.0f : 0.0f);

        g.setFont (font (juce::jmin (px (11.5f), r.getHeight() * 0.48f), true, 0.06f));
        g.setColour (on ? text : textDim);
        g.drawText (b.getButtonText(), r.withTrimmedLeft (r.getHeight() * 0.85f).withTrimmedRight (r.getHeight() * 0.3f),
                    juce::Justification::centred, false);
    }

    // Round amber LED with glow; level 0..1.
    static void drawLed (juce::Graphics& g, juce::Point<float> c, float d, float level, juce::Colour col = colours::accent)
    {
        level = juce::jlimit (0.0f, 1.0f, level);
        if (level > 0.01f)
        {
            juce::ColourGradient glow (col.withAlpha (0.55f * level), c.x, c.y, col.withAlpha (0.0f), c.x + d * 1.6f, c.y, true);
            g.setGradientFill (glow);
            g.fillEllipse (juce::Rectangle<float> (d * 3.2f, d * 3.2f).withCentre (c));
        }
        g.setColour (juce::Colours::black);
        g.fillEllipse (juce::Rectangle<float> (d * 1.3f, d * 1.3f).withCentre (c));
        const auto off = col.darker (2.2f).withMultipliedSaturation (0.6f);
        const auto lit = off.interpolatedWith (col.brighter (0.25f), level);
        juce::ColourGradient body (lit.brighter (0.6f * level + 0.2f), c.x - d * 0.2f, c.y - d * 0.25f, lit, c.x, c.y + d * 0.5f, true);
        g.setGradientFill (body);
        g.fillEllipse (juce::Rectangle<float> (d, d).withCentre (c));
        g.setColour (juce::Colours::white.withAlpha (0.25f + 0.3f * level));
        g.fillEllipse (juce::Rectangle<float> (d * 0.35f, d * 0.25f).withCentre (c.translated (-d * 0.12f, -d * 0.2f)));
    }

    void drawTooltip (juce::Graphics& g, const juce::String& text, int width, int height) override
    {
        const auto r = juce::Rectangle<float> ((float) width, (float) height);
        g.setColour (findColour (juce::TooltipWindow::backgroundColourId));
        g.fillRoundedRectangle (r, 4.0f);
        g.setColour (findColour (juce::TooltipWindow::outlineColourId));
        g.drawRoundedRectangle (r.reduced (0.5f), 4.0f, 1.0f);
        juce::AttributedString s;
        s.append (text, font (13.0f), findColour (juce::TooltipWindow::textColourId));
        s.setJustification (juce::Justification::centredLeft);
        juce::TextLayout tl;
        tl.createLayoutWithBalancedLineLengths (s, r.getWidth() - 20.0f);
        tl.draw (g, r.reduced (10.0f, 7.0f));
    }

    juce::Rectangle<int> getTooltipBounds (const juce::String& tipText, juce::Point<int> screenPos,
                                           juce::Rectangle<int> parentArea) override
    {
        const int maxW = 300;
        juce::AttributedString s;
        s.append (tipText, font (13.0f));
        juce::TextLayout tl;
        tl.createLayoutWithBalancedLineLengths (s, (float) maxW);
        const int w = (int) std::ceil (tl.getWidth()) + 22, h = (int) std::ceil (tl.getHeight()) + 14;
        return juce::Rectangle<int> (screenPos.x > parentArea.getCentreX() ? screenPos.x - (w + 12) : screenPos.x + 24,
                                     screenPos.y > parentArea.getCentreY() ? screenPos.y - (h + 6) : screenPos.y + 6, w, h)
            .constrainedWithin (parentArea);
    }
};

} // namespace tt::ui
