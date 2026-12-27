// The playing session: builds and re-builds the audio graph from a spec written by the Python side
// (tunetrack/live.py), keeping every device that has not changed so edits land without reloading plugins.
#pragma once

#include "FaustNodes.h"
#include "Lanes.h"
#include "Nodes.h"
#include "SfzNode.h"

#include <functional>
#include <set>
#include <utility>

namespace tt
{
struct ParamWatch;  // Session.cpp: counts a plugin's own setting changes (its window)

class Session
{
public:
    using Graph = juce::AudioProcessorGraph;

    explicit Session (Transport&);
    ~Session();

    // (Re)prepare for a sample rate and block size. offline = faster than real time.
    void prepare (double sampleRate, int blockSize, bool offline);

    // Message thread. Returns { warnings: [...], latency: samples, nodes: n, settle_ms: n }.
    juce::var apply (const juce::var& spec);

    // Plugins that were given a saved state finish loading on the message thread; parameter overrides for them
    // wait until then. Returns the ms still to wait (0 = nothing pending); finishSettle applies what waited.
    int settleRemainingMs() const;
    juce::StringArray finishSettle();

    // How many threads compute lanes (Lanes.h), this one included. Message thread, while no audio runs.
    void setThreads (int n) { pool.setThreads (n); }
    int threads() const { return pool.threads(); }

    // Audio thread (the message thread offline), right before graph.processBlock: the session graph's automated
    // plugin parameters move, then every lane computes the block.
    void runLanes (int numSamples)
    {
        applyPlan (autos, transport);
        pool.run (schedule.get(), numSamples);
    }

    // Message thread. Move faders, pans and send levels at once, without a reload: [{id, db?, pan?}, {id, to, db}]
    // (id "master" is the master fader; `to` names the bus a send goes to). The next apply() sets them from the
    // spec again. Returns the changes that found nothing to move, or an empty string.
    juce::String mix (const juce::var& changes);

    juce::var peaks();
    juce::var reductions();  // {ref: dB} of each built-in compressor, gate and limiter, the most since the last look
    juce::var stereo();      // [left rms, right rms, correlation -1..1] of the mix since the last look
    void resetBuiltIns();  // clear the state of every built-in synth, effect and SFZ instrument (not the hosted plugins)
    int latency() const { return totalLatency; }

    // The "is this instrument ready" probe, offline only. A plugin instrument cannot say when it has finished
    // loading its samples, so each new one is played a note from its own part (the median pitch, at that note's
    // velocity) and measured after the instrument, before its inserts. probeBegin arms every instrument not yet
    // heard to settle and returns how many; the caller runs the graph, stopped, for `length` samples and a block
    // more; probeEnd measures. An instrument is ready once it sounds and is no louder than on the probe before
    // (still loading = getting louder). probeEnd returns how many are not ready; giveUpProbes marks them ready
    // and says why each was not.
    bool hasUnproven() const;
    int probeBegin (juce::int64 length);
    int probeEnd();
    juce::StringArray giveUpProbes();

    // Is anything still sounding with nothing playing? Offline only. listen() starts it; the caller runs the graph,
    // stopped, for a while; ringing() cuts off the instruments of the strips still heard and says whether there were
    // any (false too once what is left has not died down for 16 looks: it hums by itself); listened() ends it.
    void listen();
    bool ringing();
    void listened();

    // Write strips' audio before the fader ({strip id: wav path}) during the next offline render, `length` samples
    // from song position 0. closeTaps finishes the files and returns {strip id: peak}.
    juce::String armTaps (const juce::var& taps, juce::int64 length);
    juce::var closeTaps();

    // ref: "<track id>/inst", "<track id>/fx/<n>", "master/fx/<n>". Empty string on success, else the problem.
    juce::String openEditor (const juce::String& ref);
    void closeEditors();
    juce::String saveState (const juce::String& ref, const juce::File& to);

    // A plugin's parameters as the live instance has them: [{index, name, value, text, steps?, label?}] (query:
    // names containing it). Empty string on success, else the problem.
    juce::String listParams (const juce::String& ref, const juce::String& query, juce::Array<juce::var>& out);
    // The text a parameter shows at a 0..1 value, and the 0..1 value that shows a text ("-1 dB"), without moving it.
    juce::String paramText (const juce::String& ref, const juce::String& name, float value, juce::String& text);
    juce::String paramValue (const juce::String& ref, const juce::String& name, const juce::String& text, float& value, juce::String& note);
    // Settings changed in plugin windows: {ref: [changes, changes saved, window open]} for every plugin whose
    // window is open, or was and what was done in it is not saved yet.
    juce::var windowEdits() const;
    // Save the plugin at `ref` to `file` and keep this instance playing as the device the next spec describes:
    // the same plugin with that state file and `params` (its window stays open, nothing reloads).
    juce::String adopt (const juce::String& ref, const juce::File& file, const juce::String& stateName, const juce::var& params);

    // Writes the plugins found in a VST3 file to an XML file. Run in a process of its own (see loadPlugin).
    static bool describe (const juce::String& pluginPath, const juce::File& out);

    Graph graph;
    double sampleRate = 48000.0;
    int blockSize = 512;
    bool offline = false;
    bool perSampleSynths = false;

private:
    struct Slot
    {
        Graph::Node::Ptr node;
        juce::String ref, applied, key;
        juce::var deferred;
        Graph* in = nullptr;  // the session's graph or a lane's
        bool fresh = false, plugin = false;
        bool ready = false, probeSilent = true;  // the ready probe (instruments only)
        float probeDb = -1000.0f;
        int probes = 0;
        // automation: the spec's lanes ({param: [[sample, value]]}); for a plugin, the lanes as parameter index
        // -> 0..1 points, each automated parameter's value before it was first automated, and the settings
        juce::var autoSpec;
        juce::String autoSig, faustSig;
        std::vector<std::pair<int, AutoPts>> autoParams;
        std::map<int, float> preAuto, staticValues;
        // settings: each one the spec sets, as it was before (put back when the spec stops setting it)
        std::map<int, float> preParams;
        // a hosted plugin: what its identity is made of (adopt makes it again), and the edits made in its window
        juce::String keyHead, path, shell;
        bool instrument = false, keyed = false, outs = false;
        std::shared_ptr<ParamWatch> watch;
        bool windowed = false;  // its window is open, or was and what was done in it is not saved yet
        int savedGen = 0;
    };
    struct Strip { Graph::Node::Ptr head, tap, fader, inst; };  // inst: an instrument whose outputs feed other strips
    struct ProbeWant { juce::String slot, ref; Graph::Node::Ptr midi, meter; int channel, note, velocity; };
    class EditorWindow;

    using Maker = std::function<std::unique_ptr<juce::AudioProcessor> (juce::String&)>;
    Slot* take (const juce::String& owner, const juce::String& identity, const juce::String& ref, const Maker&);
    Slot* device (const juce::String& owner, const juce::String& ref, const juce::var& dev, bool instrument, bool keyed);
    std::unique_ptr<juce::AudioPluginInstance> loadPlugin (const juce::var& dev, bool instrument, bool keyed, juce::String& error);
    void applyPluginParams (Slot&, const juce::var& params);
    void resolveAutomation (Slot&);  // a plugin's lanes against its parameters (message thread)
    void publishAutomation();        // every graph's plan and every built-in's lanes, with the latency now
    void link (Graph::Node* from, Graph::Node* to);
    void linkKey (Graph::Node* from, Graph::Node* fx, const juce::String& owner, const juce::String& ref);
    void rebuildAll();  // lanes, their latency, the session's graph, the faders' latency
    void updateLatencies();
    Slot* findRef (const juce::String& ref);
    void dropWatch (Slot&);

    Transport& transport;
    juce::AudioPluginFormatManager formats;
    std::map<juce::String, std::unique_ptr<juce::OwnedArray<juce::PluginDescription>>> typeCache;
    Graph::Node::Ptr outNode, monitor;
    std::map<juce::String, Slot> slots, next;
    std::map<juce::String, int> seen;
    std::map<juce::String, Strip> strips;
    std::vector<ProbeWant> probeWants;
    juce::StringArray tapped;
    std::vector<Graph::Connection> wires, wired;
    Graph* building = nullptr;                         // where take() adds nodes: the session's graph or a lane's
    std::vector<Graph::Connection>* wiring = nullptr;  // where link() adds connections
    std::map<juce::String, std::shared_ptr<Lane>> lanes, nextLanes;  // by track id
    std::map<juce::String, std::vector<Graph::Connection>> laneWires;
    std::set<Graph*> changed;  // graphs that gained or lost a node in this apply
    LanePool pool;
    Shared<LaneSchedule> schedule;
    Shared<AutoPlan> autos;  // the session graph's automated plugin parameters
    juce::String autoSig;
    std::map<juce::String, std::unique_ptr<EditorWindow>> editors;
    juce::StringArray warnings;
    juce::int64 settleUntil = 0;
    int totalLatency = 0, freshStates = 0;
};

}  // namespace tt
