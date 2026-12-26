#include "FaustNodes.h"

#ifdef _MSC_VER
 #pragma warning (push, 0)
#endif

#include "faust/dsp/dsp.h"
#include "faust/gui/MapUI.h"
#include "faust/gui/meta.h"
#include "faust/dsp/poly-dsp.h"
#include "tt_faust_gen.h"

// Faust's GUI class keeps these as globals; one definition per program.
std::list<GUI*> GUI::fGuiList;
ztimedmap GUI::gTimedZoneMap;

#ifdef _MSC_VER
 #pragma warning (pop)
#endif

namespace tt
{
// ---- automation ----------------------------------------------------------------------------------------------

juce::StringArray FaustNode::automate (const std::map<juce::String, AutoPts>& lanes, int latency)
{
    juce::StringArray unknown;
    auto s = std::make_shared<AutoState>();
    s->latency = latency;
    std::set<std::string> now;
    for (auto& [name, pts] : lanes)
    {
        const auto label = name.toStdString();
        auto zones = zonesFor (label);
        if (zones.empty() || pts.empty())
        {
            if (zones.empty())
                unknown.add (name);
            continue;
        }
        s->ctls.push_back ({ std::move (zones), pts });
        now.insert (label);
    }
    ever.insert (now.begin(), now.end());
    for (auto& label : ever)
        if (now.count (label) == 0)
            if (float v; settingFor (label, v))
                s->restore.push_back ({ zonesFor (label), v });
    automated = std::move (now);
    plan.set (std::move (s));
    return unknown;
}

const FaustNode::AutoState* FaustNode::autoBegin (juce::int64& t0, bool& moving)
{
    const AutoState* s = plan.get();
    if (s == nullptr)
        return nullptr;
    if (plan.takeChanged())
        for (auto& [zones, v] : s->restore)
            for (auto* z : zones)
                *z = v;
    if (s->ctls.empty())
        return nullptr;
    const auto* t = dynamic_cast<const Transport*> (getPlayHead());
    t0 = (t != nullptr ? t->blockPos : 0) - s->latency;
    moving = t != nullptr && t->blockPlaying;
    return s;
}

void FaustNode::autoSet (const AutoState& s, juce::int64 t)
{
    t -= ((t % autoGrid) + autoGrid) % autoGrid;
    for (auto& c : s.ctls)
    {
        const float v = autoValue (c.pts, t, c.hint);
        for (auto* z : c.zones)
            *z = v;
    }
}

namespace
{
class FaustFx final : public FaustNode
{
public:
    FaustFx (::dsp* d, const juce::String& name)
        : FaustNode ("faust:" + name, d->getNumInputs(), d->getNumOutputs()), fx (d)
    {
        fx->buildUserInterface (&ui);
        reduces = name == "compressor" || name == "gate" || name == "limiter";
        auto& zones = ui.getLabelMap();
        auto zone = [&] (const char* label) { auto it = zones.find (label); return it == zones.end() ? nullptr : it->second; };
        if (name == "compressor") { boost = zone ("makeup"); blend = zone ("mix"); }
        if (name == "limiter")    boost = zone ("gain");
    }

    bool setParam (const juce::String& name, float value) override
    {
        auto& zones = ui.getLabelMap();
        auto it = zones.find (name.toStdString());
        if (it == zones.end())
            return false;
        values[it->first] = value;
        if (! isAutomated (it->first))
            *it->second = value;
        return true;
    }

    std::vector<float*> zonesFor (const std::string& label) override
    {
        auto& zones = ui.getLabelMap();
        auto it = zones.find (label);
        return it == zones.end() ? std::vector<float*>() : std::vector<float*> { it->second };
    }

    bool settingFor (const std::string& label, float& v) override
    {
        auto it = values.find (label);
        if (it == values.end())
            return false;
        v = it->second;
        return true;
    }

    void prepareToPlay (double sr, int block) override
    {
        fx->init ((int) sr);
        auto& zones = ui.getLabelMap();
        for (auto& [k, v] : values)  // init() puts every control back to its default
            *zones[k] = v;
        scratch.setSize (juce::jmax (1, fx->getNumInputs()), juce::jmax (16, block));
    }

    void reset() override { fx->instanceClear(); }

    void processBlock (juce::AudioBuffer<float>& buf, juce::MidiBuffer&) override
    {
        const int n = buf.getNumSamples();
        const int ins = fx->getNumInputs(), outs = fx->getNumOutputs();
        if (n == 0 || n > scratch.getNumSamples() || buf.getNumChannels() < juce::jmax (ins, outs))
            return;
        float* in[8];
        float* out[8];
        for (int c = 0; c < ins; ++c)
        {
            scratch.copyFrom (c, 0, buf, c, 0, n);  // Faust code may write an output before reading every input
            in[c] = scratch.getWritePointer (c);
        }
        for (int c = 0; c < outs; ++c)
            out[c] = buf.getWritePointer (c);
        juce::int64 t0 = 0;
        bool moving = false;
        const auto* a = autoBegin (t0, moving);
        if (a == nullptr || ! moving)
        {
            if (a != nullptr)
                autoSet (*a, t0);
            fx->compute (n, in, out);
            measure (in, out, n);
            return;
        }
        float* pin[8];
        float* pout[8];
        for (int i = 0; i < n;)
        {
            const int k = autoSpan (t0 + i, n - i);
            autoSet (*a, t0 + i);
            for (int c = 0; c < ins; ++c)  pin[c] = in[c] + i;
            for (int c = 0; c < outs; ++c) pout[c] = out[c] + i;
            fx->compute (k, pin, pout);
            i += k;
        }
        measure (in, out, n);
    }

private:
    // What went in against what came out, with the make-up gain taken off again: the level these effects took away.
    void measure (float* const* in, float* const* out, int n)
    {
        if (! reduces)
            return;
        float a = 0.0f, b = 0.0f;
        for (int c = 0; c < 2; ++c)
            for (int i = 0; i < n; ++i)
            {
                a += in[c][i] * in[c][i];
                b += out[c][i] * out[c][i];
            }
        if (a < 1.0e-9f * (float) n)
            return;  // silence in: nothing to take away
        const float up = boost != nullptr ? std::pow (10.0f, *boost / 20.0f) : 1.0f;
        const float idle = blend != nullptr ? (1.0f - *blend) + *blend * up : up;  // its gain when it does nothing
        const float db = 10.0f * std::log10 (a * idle * idle / juce::jmax (b, 1.0e-12f));
        if (db > reduction.load (std::memory_order_relaxed))
            reduction.store (juce::jmin (db, 90.0f), std::memory_order_relaxed);
    }

    float* boost = nullptr;
    float* blend = nullptr;
    std::unique_ptr<::dsp> fx;
    MapUI ui;
    std::map<std::string, float> values;
    juce::AudioBuffer<float> scratch;
};

struct Poly : public mydsp_poly
{
    using mydsp_poly::mydsp_poly;

    void setAll (const std::string& label, float v)
    {
        for (auto* voice : fVoiceTable)
        {
            auto& zones = voice->getLabelMap();
            auto it = zones.find (label);
            if (it != zones.end())
                *it->second = v;
        }
    }

    // Every voice stopped and its oscillators, filters and delay lines cleared: a render then starts the same
    // way each time.
    void silence()
    {
        allNotesOff (true);
        for (auto* voice : fVoiceTable)
            voice->instanceClear();
    }

    bool has (const std::string& label)
    {
        return ! fVoiceTable.empty() && fVoiceTable[0]->getLabelMap().count (label) > 0;
    }

    std::vector<float*> zones (const std::string& label)
    {
        std::vector<float*> out;
        for (auto* voice : fVoiceTable)
        {
            auto& m = voice->getLabelMap();
            if (auto it = m.find (label); it != m.end())
                out.push_back (it->second);
        }
        return out;
    }
};

class FaustSynth final : public FaustNode
{
public:
    FaustSynth (::dsp* d, const juce::String& name, int voices, bool oneSampleAtATime)
        : FaustNode ("synth:" + name, 0, 2), perSample (oneSampleAtATime)
    {
        poly = std::make_unique<Poly> (d, juce::jmax (1, voices), true, false);
    }

    bool acceptsMidi() const override { return true; }

    bool setParam (const juce::String& name, float value) override
    {
        const auto key = name.toStdString();
        if (played (key) || ! poly->has (key))
            return false;
        values[key] = value;
        if (! isAutomated (key))
            poly->setAll (key, value);
        return true;
    }

    std::vector<float*> zonesFor (const std::string& label) override
    {
        if (played (label))
            return {};
        return poly->zones (label);
    }

    bool settingFor (const std::string& label, float& v) override
    {
        auto it = values.find (label);
        if (it == values.end())
            return false;
        v = it->second;
        return true;
    }

    void prepareToPlay (double sr, int) override
    {
        poly->init ((int) sr);
        for (auto& [k, v] : values)
            poly->setAll (k, v);
    }

    void reset() override
    {
        poly->silence();
        poly->setAll ("bend", 0.0f);
    }

    void processBlock (juce::AudioBuffer<float>& buf, juce::MidiBuffer& midi) override
    {
        const int n = buf.getNumSamples();
        if (buf.getNumChannels() < 2 || n == 0)
            return;
        float* out[2];
        int done = 0;
        juce::int64 t0 = 0;
        bool moving = false;
        const auto* a = autoBegin (t0, moving);
        if (a != nullptr)
            autoSet (*a, t0);
        if (! moving)
            a = nullptr;  // set once for the block
        auto run = [&] (int upTo)
        {
            while (done < upTo)
            {
                int k = perSample ? 1 : juce::jmin (upTo - done, MIX_BUFFER_SIZE);
                if (a != nullptr)
                {
                    const juce::int64 t = t0 + done;
                    if (done > 0 && ((t % autoGrid) + autoGrid) % autoGrid == 0)
                        autoSet (*a, t);
                    k = autoSpan (t, k);
                }
                out[0] = buf.getWritePointer (0, done);
                out[1] = buf.getWritePointer (1, done);
                poly->compute (k, nullptr, out);
                done += k;
            }
        };
        for (const auto meta : midi)
        {
            run (juce::jlimit (0, n, meta.samplePosition));
            const auto m = meta.getMessage();
            if (m.isNoteOn())             poly->keyOn (0, m.getNoteNumber(), m.getVelocity());
            else if (m.isNoteOff())       poly->keyOff (0, m.getNoteNumber(), 0);
            else if (m.isAllNotesOff() || m.isAllSoundOff()) poly->allNotesOff (m.isAllSoundOff());
            else if (m.isPitchWheel())
            {
                const float v = (float) m.getPitchWheelValue() - 8192.0f;
                poly->setAll ("bend", v / (v > 0.0f ? 8191.0f : 8192.0f));
            }
        }
        run (n);
        midi.clear();
    }

private:
    // Controls the notes and the pitch wheel move, not a setting.
    static bool played (const std::string& label)
    {
        return label == "freq" || label == "gain" || label == "gate" || label == "bend";
    }

    std::unique_ptr<Poly> poly;
    std::map<std::string, float> values;
    bool perSample;
};
}  // namespace

std::unique_ptr<FaustNode> createFaustFx (const juce::String& name, bool sidechain)
{
    if (auto* d = ttCreateFaust (sidechain ? "fxsc" : "fx", name.toStdString()))
        return std::make_unique<FaustFx> (d, name);
    return nullptr;
}

std::unique_ptr<FaustNode> createFaustSynth (const juce::String& templateName, int voices, bool perSample)
{
    if (auto* d = ttCreateFaust ("synth", templateName.toStdString()))
        return std::make_unique<FaustSynth> (d, templateName, voices, perSample);
    return nullptr;
}

}  // namespace tt
