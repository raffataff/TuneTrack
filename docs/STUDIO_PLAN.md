# TuneTrack Studio: plan and handover

Read this first if you are picking up the studio work in a new session. It is self-contained: what the owner
wants, what was decided and why, what exists, what is verified, what to build next, and what only the owner can
unblock. Keep it current: when a stage lands or a decision changes, edit this file in the same change.

Last updated: 2026-11-18. Merged to `main`: `studio-core` (PR #4), `desk-takes` (PR #5, 47e445a: takes on the
Desk, benches, Needs You per situation, reports and scorecard, the usage cuts, the Mix console, per-seat craft
text, the take fixes below, and stage 3's first cut), a dependency bump (PR #6), `crew-usage` (PR #7, 826a36e:
the take-path fix, `listen()` for a bar range, lean MCP instructions, batched auditions, open tasks for the seats
that add tasks), `offline-engine` (PR #8, 880e673: stage 3.2, offline rendering through the engine), and
`engine-lanes` (PR #9: stage 3.3, strips on several cores, sample-rate conversion, the mono sidechain key, SFZ
through sfizz; and stage 3.4, automation of any device setting, tempo-synced effects, time-stretch of audio clips),
and `picture` (PR #10, 59bf871: stage 5's first cut, the picture, hit points, tempo fitting; and stage 4, tracking:
recording, passes, comping, punch, keyboards, devices, nothing recorded through the interface yet), and
`picture-2` (PR #11, be0a55d: stage 5's second cut), and `studio-stage-6` (PR #12, 07bf87b: live faders, the
Desk's automation lanes, console effect settings, crew audition model and pick-a-crew, MIDI group comp, stage 6's
first cut, the AGPL-3.0 `LICENSE`). Uncommitted on `main` (2026-11-17, later): stage 6's second cut, the redesign
(new shell, MIX room, CABLES room, GEAR grouping, icon, display font); see stage 6 in section 6. Also uncommitted
(2026-11-18): the review sheet, for a person in the Review seat (stage 6, "A person's review"), and sign-off and
Co-Producer with the Needs You sheet (stage 6, "Sign-off and Co-Producer").

---

## 1. What the owner wants

TuneTrack today is an AI-driven music workstation for game soundtracks: a Python library, 75 MCP tools, a CLI, a
skill, and a small browser editor over an offline render engine. The owner wants it to become their main music
tool, for games, video and their own music: an **agentic studio**.

Their requirements, in their terms:

- **A crew of agents by role** (producer, mixer, ...). They choose which AI app and model fills each role, and
  can sit in any role themselves, do the work by hand, and hand it back like any other agent.
- **A real DAW**: play back in real time, full fader desk, meters, spectrum analysers, everything a human
  producer expects. When nobody is listening, agents should run however is fastest, not in real time.
- **Record real audio**: plug in a guitar or microphone (they have an SSL 2 interface with ASIO drivers).
- **Studio-shaped UI**: a rack/HUD they can rearrange, an overview of what every seat is doing, click into a
  seat to see its work. The monitor/talkback section is the chat: press and talk to the producer or a seat.
- **"Needs You"**: one clear list of what needs their attention: things to audition, choose, or unblock.
- **Auto-detect their AI apps** (Claude Desktop, Claude Code, Codex, Kilo Code in VS Code with its free and
  cheap models) and let any of them fill seats.
- **Easy plugins and instruments**: add new ones without fuss, hear them while choosing, and let agents choose
  instruments too. They want Spitfire LABS and BBC Symphony Orchestra set up (not installed yet).
- **Any genre done properly**: 8-bit, lo-fi, energetic, orchestral that sounds composed; humanised or quantised
  as the genre needs.
- **Score to picture and games**: work from video, screenshots, or the game itself; build cues around hit points.
- **MCP and skills throughout**, modular, every part able to talk to every other, usable from Claude Desktop or
  Codex as well as from its own app.
- **Look**: sleek, dark, digital with a vintage-studio feel; classy and distinctive. Explicitly not generic
  "AI slop" UI. Smooth and intuitive, but deep.

How they want the work run: the lead agent decides what to build and in what order. Routine parts may be handed
to **Opus 5.5 at medium effort** subagents, with tight briefs and a review of their output; the hard parts
(design, merge logic, audio engine, musical quality) stay with the top model. Commits and pushes still need the
owner's say-so.

---

## 2. Decisions made (and why)

| Decision | Why |
|---|---|
| **Extend TuneTrack, don't restart** | The model, harmony, notation, `listen()`, tools and skill are the musical brain and already work. Two things were missing: a crew layer and a real-time engine. |
| **A seat is a standing job; its occupant is replaceable** | The same seat can hold a launched agent, an outside app that joined over MCP, or the owner. All three use the same tools and hand work in the same way, which is what makes "step in and hand back" work. |
| **State lives in files under cross-process locks** | TuneTrack was already built this way (`project.json` + lock + revision). The board and takes follow it, so the MCP server, CLI, editor and every agent process can all work at once without a central daemon. |
| **Seats work in takes; accepting is a three-way merge by department** | Several agents can work at once without hearing each other's half-finished work, and nothing overwrites accepted music. See section 4. |
| **The Producer is the musical coordinator; the floor manager is plumbing** | There is no separate "orchestrator" agent. Scheduling, retries, routing and the Needs You list are code, so they work even when an agent is offline. |
| **Launched agents get only their seat's studio tools** | No shell, no file access. Everything they do goes through MCP and is visible on the board. |
| **Audio engine: C++ on JUCE (probably Tracktion Engine), not Rust** | Hosting commercial VST3 plugins with their own windows (HALion, Groove Agent, Waves shells, SSL) is the hard part of a DAW. The current renderer (DawDreamer, pedalboard) is already JUCE underneath, so the owner's plugins are known to work there. Rust has no mature VST3 host. Built on bare JUCE 9 (2026-11-14, section 6, stage 3). |
| **One engine, two modes** | Live through the audio interface when the owner listens; faster than real time and cached when agents work alone. What agents measure must be what the owner hears. DawDreamer stays until the new engine null-tests against it. |
| **UI: web tech (canvas for meters/spectrum), wrapped as a desktop app later** | Best fit for a bespoke rack look, and plugin windows open as native windows from the engine process anyway. |
| **Frontend stays plain JS/CSS with no build step (decided 2026-11-13)** | The server serves `src/tunetrack/web/` as it is, so `pip install` is the whole install and there is no Node toolchain to keep working. Two classic scripts share globals: `app.js` (desk + header) and `studio.js` (rack). Revisit only if the live-engine UI (stage 3) outgrows it. |
| **The editor's server hosts the floor manager; one manager per session** | The UI has to start, pause and stop the crew, and a manager that stays up picks up new tasks and Needs You answers by itself. `floor.py` holds an OS lock on `<session>/studio/floor.lock` while it runs, so the editor and `tunetrack crew run` cannot both drive one session. |

Open decisions:

- **Licence.** The engine links JUCE under its AGPLv3 option, so the engine's source has to be offered under
  AGPLv3. The owner said (2026-11-14) the project will probably be open source. An AGPL-3.0 `LICENSE` and a
  licence section in the README are in the working tree as of 2026-11-17, uncommitted; confirm with the owner that
  this is their choice before it is committed.
- Decided 2026-11-14: bare JUCE, not Tracktion Engine (section 6, stage 3).

---

## 3. The departments

Defined in `src/tunetrack/roles.py` (purpose, what each may change, tool list, suggested model tier).

| Seat | Owns | Notes |
|---|---|---|
| producer | form, brief, tracks | Plans, hands out tasks, auditions and accepts takes. Works on the session directly. Top-tier model. |
| spotting | form, brief | Picture/game: cue sheet, hit points, tempo map. Optional. |
| composer | notes, form, tracks | Themes, harmony, structure. Top-tier model. |
| arranger | notes, tracks | Who plays what, voicings, articulations, dynamics. Merges into composer on small jobs. |
| rhythm | notes, tracks | Drums, percussion, bass, feel. |
| sound | sound, tracks | Chooses and shapes instruments. |
| tracking | notes, tracks | Recorded audio: a person records on the Desk, an agent can comp and clean. Optional. |
| mix | mix, master | Balance, EQ, dynamics, space, automation, master chain. |
| review | nothing | Independent ears; reports and files fix tasks. Best on a different model from the composer. |

Mastering/delivery, scheduling and Needs You belong to the studio, not to a seat.

---

## 4. What exists now

On `main`.

### Code map

| File | What it is |
|---|---|
| `src/tunetrack/roles.py` | The nine seats; tool groups; `tools_for(seat)`. |
| `src/tunetrack/studio.py` | The board, in `<session>/studio/state.json` + `events.jsonl`: seats and occupants, tasks with dependencies, messages (talkback), attention items (Needs You), activity log. `me()` / `seat_join()` say which seat a process speaks for (`TUNETRACK_SEAT`, else the user). |
| `src/tunetrack/takes.py` | Takes in `<session>/takes/<id>/` (`project.json`, `base.json`, `take.json`); `merge()` (three-way), `changes()` (readable diff), `take_new / use / diff / sync / submit / accept / reject / discard`, `take_pending()`: every take whose work is not in the session, with where it stands and whether anyone is dealing with it, and `take_cleanup()`: deletes the files of accepted and closed takes but keeps their `take.json` record (the user only; lists unless told to delete); accepting or discarding a take also cleans the ones that ended over `AUTO_CLEAN_DAYS` (1) ago. |
| `src/tunetrack/crew/detect.py` | Finds Claude Code, Codex and Kilo CLIs and their models; cached in `library/agents.json`. |
| `src/tunetrack/crew/runners.py` | Launches an agent CLI headless (`Launch` → `Run`), normalises its event stream. Runners: `claude`, `codex`, `kilo`, and `script` (a Python file standing in for a model, for tests). |
| `src/tunetrack/crew/briefs.py` | What a launched agent is told: seat instructions, the Producer playbook, the Mix stopping rule, the seat's craft text, and the task message. |
| `src/tunetrack/crew/craft.py` | How each seat does good work, written per seat (2026-11-14) instead of cut from `skill/SKILL.md`: the Composer gets melody, harmony and the notation; Mix gets levels, EQ engines, sidechain and loudness; and so on. A test keeps each text to the tools that seat has. Briefs went from 5,500-15,500 characters to 3,500-12,000 (Composer 14,700 to 6,100). |
| `src/tunetrack/crew/floor.py` | The floor manager: `Floor(session).run()` starts agents on ready tasks, logs their activity, routes handed-in takes, handles failure. `kickoff(brief)` gives the Producer its first task. Holds the one-manager lock (`FloorBusy`, `managed()`), skips seats on hold, `stop()` / `stop_seat()` requeue without counting the attempt, and `_recover()` requeues tasks a dead manager left "working". |
| `src/tunetrack/review.py` | A person's review from the Review seat. `review_send(verdict, findings, notes, task, again, checked)` files it as a report (kind "review", by "review") with its findings kept as data in `studio/reviews/R<n>.json`, gives each seat one task with all its findings (Mix's waits for the others), gives the Producer one task for the findings left to it (or a note alone), closes the review task with a result, and queues a second listen (`recheck`) that waits on every fix. `review_draft(task, draft)` keeps the sheet's draft in `studio/drafts/`. Both are editor calls (`server.STUDIO`), not MCP tools: an agent in Review still uses `report_write` and `task_add`. |
| `src/tunetrack/signoff.py` | Where the user signs off the crew's work: each seat's SIGN OFF switch (`seat_signoff`, presets `crew_involve`, `away_set`), the stops on Needs You (`stage` signoff / confirm / plan / choose, built by `take_ticket`, `hold`, `plan_ticket`, `choose_ticket`), routing a hand-in (`route`, `audition_task`), `gather_plans` and `away_pass` (each floor tick), and `carry()`, which does what the user answered (`attention_resolve` calls it). Stage 6, "Sign-off and Co-Producer". |
| `src/tunetrack/crew/host.py` | The crew hosted in a long-lived process (the editor's server): `crew_start(brief)`, `crew_stop()`, `crew_state()`, `seat_hold(seat)`. Runs `Floor.run(keep_alive=True)` in a thread per session. |
| `src/tunetrack/bench.py` | `seat_bench(seat)`: a read-only snapshot of a seat's work (its take in progress, else its handed-in take, else the session) with what the take changed marked: notes added and removed, each mix value next to what it was, instruments, form, last render. What the seat's first workstation tab draws. The Mix console's controls edit through the Desk's own calls, not through this module. |
| `src/tunetrack/crew/scorecard.py` | `crew_scorecard()` counts each seat and agent from the activity log (runs and how they ended, tool calls, minutes, takes handed in / accepted / first time / returned, asks). `crew_review()` files it as a report and tasks the Producer with the written review. `remember()` / `crew_history(seat)` keep it across sessions in `<library>/crew_history.json`; the seat picker shows it per model. |
| `src/tunetrack/mcp_server.py` | 20 new tools (70 total; `report_write / report_list / report_read` for every seat, `take_discard` for the Producer). `apply_seat()` strips a seated agent's server down to its seat's tools; seated agents also get seat instructions. |
| `src/tunetrack/server.py` | `/api/events` (server-sent events: project version + board activity, and with `?take=` the version of the take the Desk has open), board and crew functions callable from the editor (`STUDIO`), `board` and `crew` in `/api/state`, `studio_view()` for cheap redraws. A take on the Desk: `/api/state?take=tk3` and `/api/version?take=tk3`, a `take` field on `/api/call` that points the Desk's own calls at that take, and `take_cut()`. Stops hosted crews on exit. |
| `src/tunetrack/web/` | The studio UI. `index.html` (the shell: one fixed top bar, a rail of four rooms, a status bar), `style.css` (the design tokens and every part; no fonts or images fetched; the display font is a setting that uses fonts installed on the computer), `shell.js` (record options, SETUP font menu, status bar, `?room=` links), `studio.js` (Studio room: rack, seat workstations, Needs You, monitor/talkback, A/B audition), `app.js` (Desk room: arrangement / piano roll, and the take bar that says whether the Desk is editing the session or a take), `console.js` + `console.css` (the one mixing console: MIX room, the Desk's Mixer tab, the Mix seat's bench), `cables.js` + `cables.css` (CABLES room: the signal flow, patchable), `crewlinks.js` + `crewlinks.css` (the task cables between the rack's units, and the lights that run along them when seats talk), `needs.js` + `needs.css` (the Needs You sheet, and the top bar's INVOLVE key), `icon.svg` / `icon.ico`. |
| `src/tunetrack/cli.py` | `tunetrack crew detect / status / run [--brief] [--parallel] [--max-runs]`; `tunetrack takes clean [--project] [--days N] [--yes]`; `call` and `functions` now reach `studio` and `takes` too. |
| `src/tunetrack/picture.py` | Stage 5: the video the music is written to (`set_video`, `probe`, `scan` for cuts and production sound, `sheet` for frames, `mux`), hit points (`edit_hits`, `hit_rows`), the tempo that catches them (`fit_constant`, `fit_map`, `best_start`), timecode (`timecode`, `parse_time`, `tc_args`: drop-frame too) and the guide (`guide_stem`). `web/picture.js` is its lane and video window on the Desk; `bench._picture` and `studio.js workPicture` the Spotting seat's CUES. |
| `src/tunetrack/tracking.py` | Stage 4: what a recording becomes (`passes`, `place_audio`, `place_midi`, `commit`) and comping (`comp`, `split_clip`). `livehost.py` holds what is armed and runs `record` / `record_stop`; `web/tracking.js` is the Desk's side. |
| `src/tunetrack/gear.py` | Stage 6: every instrument and effect (`catalog`), NEW marks (`<library>/gear.json`), the folder watcher (`start_watch`, `poll`, `gear_folders`, `gear_rescan`) and hearing gear (`audition`, live or rendered). `web/gear.js` is the GEAR drawer. |
| `src/tunetrack/styles.py` | Stage 6: genre style sheets from `skill/styles/*.md`; `blend(brief)` (the main and the second style), `style_match` (what the dialogs show) and `section(style, seat, second)`, which `briefs.system` appends. The picker is `web/stylepick.js`. |
| `src/tunetrack/desktop.py` | Stage 6: `tunetrack app` (Edge or Chrome `--app` window, its own profile) and the Start menu shortcut; the server's idle quit is `server._should_quit`. |
| `src/tunetrack/model.py`, `engine.py`, `api.py` | Small changes, below. |

Changes to existing code that are easy to miss:

- `model.session_root()` / `Project.root`: a take reads its session's `audio/` and shares its `cache/`.
- `engine._cache_entry()`: each cache file is rendered by one process at a time, written under a temporary name
  and renamed when complete. Needed once several agents render at once.
- `api.set_default_project()` and `TUNETRACK_PROJECT`: a per-process default project, so an agent's tools edit
  its take without passing `project=` and without moving the editor's open project. Opening a project clears it.
- `api._path()`: a seated process may name a take of its session as `project="tk2"` or `"takes/tk2"`.
- `Project.track()` accepts `"t1 Pad"`, `"t1:Pad"`, `"t1 (Pad)"` (how listings and task texts write tracks).
- `api.render(out=...)`: a relative `out` is inside the session folder, not the calling process's folder.
- `studio.board()`: everything the UI draws in one read. `studio.seat_pause()`: a seat on hold.
- `takes.take_audition(take)`: render a take (or the session) to hear it; the UI's A/B uses it.
- An audition request on Needs You closes when its take is accepted, returned or discarded by anyone, with or
  without a floor manager running (`_Board.close_auditions`).
- The Desk names a take by id only (`tk3`, checked against a pattern and the open session's `takes/` folder), and
  the server passes `project=<take folder>` on each Desk call. It never calls `api.set_default_project`: that is
  one value per process and the server runs calls on several threads. So `take_cut()` cuts with `use=False`.
- A Desk call that carries a take also carries the session path the page believes is open; if the open project
  has changed, the call is refused (409) instead of editing the take with the same id in another session.
- `/api/state` returns `version` (what the Desk shows; `tk3@...` for a take) and `session_version`. The A/B
  audition and the stream compare against `session_version`, the Desk's own redraw against `version`.
- `mcp_server._launched()`: true in an agent the floor manager started (`TUNETRACK_SEAT` in its environment).
  `analyze()` then skips the PNGs and their paths; an outside app that took a seat with `seat_join` still gets them.
- Events carry text in full (`studio.EVENT_TEXT`, 20,000 characters). They were cut at 240 (messages) and 400
  (what an agent says), and the monitor draws from events, so long messages could not be read.
- Reports: `studio.report_write(title, body, kind)` keeps markdown in `<session>/studio/reports/<id>.md` with an
  index on the board (`board()["reports"]`). Talkback is for a few sentences; anything longer is a report.
- A returned take keeps its `reason` in `take.json`, so a person's task card and the Desk's take bar show why.
- Needs You items the floor manager raises carry `why` (limit, quota, login, attempts, start) and options whose
  `do` says what the answer means: `seat` (choose who sits there), `edit` (rewrite the task), `wait` (start again
  later: the task gets `not_before`), `cancel`, `stop`. `studio.attention_resolve` carries out wait and cancel,
  the floor reads the run-limit answer, the UI does seat and edit and then resolves. Options an agent passes to
  `ask_human` never carry `do`.
- A model that is out of usage (`floor._QUOTA` matches the error) is one item for every seat on it: seats on
  that model are not started, their tasks wait on the item, and it closes by itself when those seats have another
  model.
- A working task that gains an unfinished dependency is stopped and requeued, uncounted (`floor.tick`).
- `api._path("none")` and `takes.take_use("none" / "session")` mean what agents meant by them.
- A take reaches someone's ears whatever state its task is in. `floor._route_takes` goes by the take (the board's
  `routed` map: take id -> the hand-in that was routed), so a take handed in after its task was closed, or cut for
  no task, still becomes an audition (a Producer task carrying `audition: <take>`, or a Needs You ticket).
  `take_submit` moves a task that was already `done` back to `submitted`: its work is not in the session yet.
- A seat cannot set its own task `done` while that task's take holds work: with changes in an open take
  `task_update` refuses and says to hand in; with the take handed in it changes nothing and says the task is
  finished on acceptance. The Producer and the user still can.
- `floor._put_away_empty`: an open take that changed nothing, whose task is over and whose seat is not running, is
  closed (`rejected`, with a reason). A take with work in it is never closed by the floor.
- `api.render(out=...)` of the session adds `not_in_this_render` and a warning when takes hold work that the
  export does not contain. A working render (no `out`) and a render of a take do not.
- `studio.ASKS_PER_TASK` (2): a seat's third question to the user on one task is refused, quoting the answers it
  already has; `kind="blocker"` is not counted. A task released by an answer starts with zero attempts, and the
  restarted agent's prompt says the answer is settled.
- `take_discard` refuses a take that is already accepted or closed, and says what is left of its task.
- `floor._quota_lock`: two seats on one model that run dry in the same moment raise one item, not two.
- The Desk can call `harmony` (`server.CALLABLE`); the chord lane sends positions in beats.
- `app.js` `api(fn, args, take, rev)`: `take` defaults to what the Desk has open; a bench passes the take it shows
  (null: the session), so a bench edit lands in what the bench shows whatever the Desk is on.
- `/api/call` refuses (409) a Desk call on a take that is accepted or closed: a page a moment behind would have
  edited a folder nobody will hear.
- Edits that name a thing by its place in a list (`fx_update`, `fx_remove`, `fx_move`, `track_move`: `BY_PLACE` in `app.js`)
  carry the revision the page read (`rev` in the call body, `api.expected_rev` on the server) and are refused if the
  project has moved on; the page reloads. Field edits (a fader, a pan, mute) do not: the last writer wins per field.
- `mcp_server._mix_pass`: a working `render()` (no `out`) by a launched Mix agent comes back with `mix_pass` first
  ("Listening pass 2 of 3...", then "hand in now"). Counted per process, which is one run. Nothing is refused.
- `mcp_server._trim_schema`: tools are listed without the "title" labels the SDK writes into every schema (all
  70 tools: 34,500 characters of schema down to 25,600). Arguments are checked against the function signature as
  before.
- `mcp_server._take_in_hand`: `take_new()` from a launched agent whose tools already edit its own open take for the
  same task (or with no task named) returns that take instead of cutting another.

Usage (2026-11-14; what a model reads is not written for people, see section 8):

- `mcp_server._wire`: every tool answers in JSON on one line. The SDK wrote dicts indented, one value per line: two
  fifths of every answer. The name in the module (`mcp_server.render`) still returns the dict; only what is
  registered with MCP is compacted.
- `studio.studio_status(lean=True)` is what a launched agent gets from `studio_status()`: filled seats as
  `{"composer": "agent", "mix": "user"}`, open tasks and takes without their texts, the last five finished tasks as
  one line each. No empty seats, model names, role catalogue, summaries or results (6,200 characters down to 630 on
  the Lonely Walk board). The user's own assistant and outside apps still get the full board.
- A launched agent's `status()` lists patches as `"id [tags]"` under their plugin and has no project summary
  (31,000 characters down to 9,000); its MCP instructions no longer repeat what its brief says about seats.
- **The Producer is started on an audition with the take in front of it.** `floor._launch` puts the take's diff,
  the seat's summary, any conflict and what was asked for in the task message (`briefs._audition`) and points the
  Producer's tools at the take (`TUNETRACK_PROJECT`). `take_accept` / `take_reject` / `take_discard` finish the
  audition task themselves (`_Board.close_auditions`: its result is "tk9 accepted" or "tk9 returned: reason") and
  put the caller's tools back on the session (`takes._leave`). So an audition is render, listen, score, accept:
  no `task_update`, `take_use`, `project_info`, `studio_status`, `take_diff`, report or message around it.
- A take the user accepts or returns before the Producer was started closes the Producer's audition task: no run.
- No bookkeeping calls: the task message no longer ends with "Start with task_update(working)" (the floor marks
  it), and a seat that works on the session ends its turn with the outcome, which the floor stores as the result.
- `takes._to_session`: "back to the session" for a launched agent is the session it was started for
  (`TUNETRACK_SESSION`), not whatever project the editor has open by now.
- `studio.messages_read`: the messages put in a task message are marked read when that run ends well. Before, a
  seat that never called `inbox()` was sent every old message again with each task (Mix had 21 waiting).
- `briefs.RESULT_SHOWN` (240): how much of an earlier task's result a task message quotes. The Producer's task
  message says what each filled seat is for; other seats get the names only.
- Briefs (`briefs.SEAT`, `PRODUCER`): nobody reads along; a hand-in summary or result is three lines, a message
  two; `message_send` only when the receiver must act on it; `report_write` only when the task asks for a report;
  no narration between tool calls; `listen(section_bars=1)` only to find a bar. The tool docstrings say the same.
- `scorecard.crew_review`: the review task carries the returned takes with their reasons and asks for 40 lines
  (keep or swap per seat, what cost most, the instruction that would have avoided it) without re-reading every
  report and take.
- `audition([...])` takes up to 12 instruments in one call (Sound made 66 single calls).
- `render()` reports `file_format` (format, sample rate, channels, bits), and `project_set`'s docstring says what
  `tail` is: the most a one-shot render runs past the end, cut sooner once the sound has died.
- `api.track_update(output=...)` refuses a route that leads back into the track itself.

Loose ends closed (2026-11-14, on `main`):

- `floor._left_behind`: an open take whose task is over and whose seat is not at work. Empty, it is closed (as
  before). With an agent's work in it, the floor hands it in for the seat once (`handed_in_by_floor` on the take),
  saying the task was set done or cancelled, so it reaches the Producer or Needs You. A person's take is left alone.
- `floor._undecided`: a Producer run that ends an audition without `take_accept` or `take_reject` is started once
  more with a message saying so; a second undecided run closes the audition task and puts the take on Needs You.
- Audition tickets on Needs You carry DISCARD as well as ACCEPT and RETURN (`attention_resolve` option `c`).
- `takes.take_cleanup` / `tunetrack takes clean`: open and handed-in takes are never touched; ids are not reused.

On `crew-usage` (2026-11-16, merged in PR #7):

- `api._path`: when this process's tools point at a take, `project=` naming that take's own session (its folder
  name, path or `project.json`) resolves to the take. `"session"` / `"."` still mean the session itself, and any
  other project is not redirected. Seen live: a Mix agent passed `project="shop-loop"` on all 44 calls; every edit
  went to the session, `take_sync` then emptied its take, it closed its own task (allowed: the take held nothing)
  and the floor put the take away. Nobody heard the mix.
- `listen(start=, end=, section=)`: sections, `bar_lufs` (with `bars` saying where it starts) and masking for that
  range only; probe renders still cover the tracks asked for. With `section_bars`, `energy_arc` is left out.
- `mcp_server.LAUNCHED`: a launched agent's MCP instructions are four lines (quality bar, positions, middle C).
  The general workflow they replaced (3,000 characters) named tools most seats do not have, and the notation is in
  the brief of each seat that writes notes.
- `floor._more_auditions`: auditions ready at the same moment (seats that worked in parallel hand in together) are
  heard in one Producer run, up to `AUDITIONS_PER_RUN` (5); the run's start event lists them under `also`. The
  first take's diff comes as before, the others follow in the same message, and the Producer moves between them
  with `take_use`. Each accept or return closes its own audition task; one left undecided goes the way of an
  undecided audition (`_settle_also`), and a stop requeues them all uncounted. The Lonely Walk ran five auditions
  back to back, each reading the brief, tools and session again.
- `briefs._open_tasks`: the task message of a seat with `task_add` (Producer, Review) ends with the open tasks, one
  line each (`- T3 mix queued after T2: <title>`, titles cut at 70), audition tasks left out.

### How a session flows

1. `seat_assign` puts agents (or the owner) in seats. `kickoff(brief)` adds the Producer's planning task.
2. `Floor.run()` loops: for each ready task whose seat holds an agent, cut a take (unless the seat works
   directly), launch the agent with its seat env and tools, mark the task working.
3. The agent works in its take and calls `take_submit`. If it stops without submitting but changed something,
   the floor manager submits for it and says so in the summary.
4. A submitted take goes to the Producer agent as an "Audition take" task, or to the owner's Needs You list
   when no Producer agent is seated. Answering that item with Accept or Return carries out the decision.
5. `take_accept` merges into the session (one undo step). `take_reject` sends the reason to the seat, requeues
   the task, and the same take is continued.
6. Failures: an agent that never used a tool (not logged in, wrong model) becomes a blocker immediately; one whose
   model is out of usage becomes a single item for all seats on that model; a crash is retried with the reason,
   then becomes a blocker after `max_attempts`; a run past `run_timeout` is stopped; after `max_launches` runs the
   crew stops and asks how much further to go.

### The studio UI, as built

`tunetrack ui` (or `uv run python -m tunetrack.cli serve`) serves it at http://127.0.0.1:7373/.

- **Header**: transport (render-then-play, with a tag that says whether the audio is the current revision:
  `RENDER = REV 12` or `RENDER REV 9 · NOW 12`), the CREW cluster (RUN/STOP, BRIEF, a readout of agents at work,
  runs used / limit and cost), the NEEDS YOU lamp with its count, and the STUDIO / DESK room switch.
- **Studio room**: a rack with one unit per seat (lamp and state, a VFD with occupant, current task and last
  activity, a run clock, an activity meter fed by tool calls, SEAT / HOLD / OPEN). OPEN pulls out the seat's
  workstation: TASKS (add, cancel, requeue, mark done), TAKES (what changed, changes outside the seat's
  department flagged, conflicts, A/B audition, accept / return with a reason / discard), LOG, SETUP (occupant,
  takes or direct, standing notes). SEAT opens the picker fed by `crew.detect` (runner sign-in state, model
  tier and cost).
- **A seat's bench** is the first tab of its workstation and what it opens on (unless a take is waiting for
  your ears or you have a task of your own there). It is named for the seat: ROLL (Composer, Arranger, Rhythm,
  Tracking: every part on one piano roll over markers and the chord track, notes the take added lit, removed ones
  outlined, a chip per part to hide it), CONSOLE (Mix: a strip per track with fader, pan, mute/solo, inserts and
  sends, the last render's level, and a dashed outline where each moved fader was; master strip with band balance
  and LUFS), SOUNDS (Sound: one slot per instrument, what it was, AUDITION), PLAN (Producer: form,
  chords, the arrangement, every task and what it waits on), CUES (Spotting: the picture's timeline with cuts, loud
  production sound, bars and hits; the cue sheet with a frame per hit, what the take added or removed; cuts and
  stills), REPORT (Review with an agent in it: the last render as measured, and its last review), REVIEW (Review
  with you in it: the review sheet, below). It
  follows the seat's take live while an agent works, switches between the seat's takes and the session, and
  OPEN ON DESK lands on the matching Desk panel. ROLL, SOUNDS, PLAN and REPORT are read-only: editing is the Desk's
  job.
- **The review sheet** (`web/review.js`, `web/review.css`; you in the Review seat). A strip of the form (sections,
  bars, the loop, a red playhead, every finding as an amber flag) under PLAY and a BAR · TIME readout. PLAY, the
  top bar's transport and Space are one transport while the Desk is on the session; with a take on the Desk, PLAY
  plays the session through the A/B player. Click the strip to play from a bar, drag across bars to note a finding
  there, M notes one at the bar you are hearing, Esc leaves a text box. A finding: bars, the time it was noted (a
  key plays from there), tracks, the text, and FOR (Producer decides, or a filled seat). OVERALL, then IT'S READY or
  NEEDS WORK, HEAR IT AGAIN AFTER THE FIXES, and a line saying what SEND will do (or what stops it). Beside it the
  last render as measured. On a second listen the earlier findings are listed with FIXED / STILL OFF (STILL OFF
  copies one into this review). The draft is saved as you type. After sending: a SENT strip with the report and
  the tasks it made, and what comes next for you. The task card's MARK DONE is WRITE THE REVIEW in this seat.
- **The CONSOLE works.** Drag a fader or the pan strip (the drag is relative, so a stray click moves nothing; Shift
  is fine steps), double-click for 0 dB or centre, arrow keys / PageUp / PageDown / Home on a focused fader or pan,
  click the dB readout to type a level, click a send to type its level, M and S, click an effect to bypass it, a
  master fader, UNDO and REDO. An edit goes to what the bench shows: the take (in progress or handed in) or, with SESSION picked, the session
  itself; one undo step per gesture. The strip then shows the dashed outline of where the control stood before the
  take. A tag says when the seat's agent is at work in the same take. Under each strip's slots is a key row: +FX
  (the Desk's device picker; also on the master strip), +SND (a menu of the buses the track does not send to yet),
  OUT (Master or a bus, the current one marked). An × beside an effect or a send removes it. Removing, and every
  send edit, carries the revision the bench read. Effect settings are still the Desk mixer's (OPEN ON DESK).
- **Needs You**: one ticket per item with the answers that fit it. Audition tickets carry A/B keys, ACCEPT and
  RETURN. A seat's question gets keys to hear what it is about (A/B for a take it names, else PLAY SESSION) and
  short replies (SOUNDS RIGHT / NEEDS WORK… / YOU DECIDE, or GO AHEAD / YOU DECIDE / SKIP IT) next to the note
  box. The floor's tickets offer what the situation allows: carry on for 12 or 40 more runs or stop; try again now,
  in 15 minutes, or put another model in every seat that ran dry (one picker for all of them); rewrite the task,
  reseat, or cancel.
- **Monitor · talkback**: the activity and message feed, a target key per seat plus ALL, and WAKE: when the
  target's agent is idle, the message is also handed to it as a task so it answers now (one agent run). Long
  lines fold to a few rows; a click opens the whole text in a reader.
- **REPORTS** (key on the monitor): what the crew has filed, each opened in a reader, the scorecard for this
  session, and ASK FOR A REVIEW.
- **Desk room**: the arrangement, piano roll, mixer, track inspector, render report and brief. A bar across the
  top says what the Desk is editing: `SESSION` (green lamp, `THE SONG · REV n`) or a take (cyan lamp and a cyan edge
  round the whole Desk, a readout of seat, task and number of changes, tags for HANDED IN, RETURNED n× and
  SESSION MOVED ON). Under the ruler is the **chord lane**: the chord track drawn as blocks (an amber edge marks a
  chord in another key). Double-click a bar to write its chord (symbols or roman numerals; several in one slot share
  it; Tab sets it and moves to the next slot; empty clears it; an unreadable chord keeps the box open and says
  why), drag a chord's right edge to lengthen or shorten it, Write... for a whole progression over a section, the
  loop, or from the playhead (with a key for a modulation). The selector switches between the session and its open takes. Keys: CUT A TAKE… (seat, task,
  name), CHANGES (the take's diff), SYNC (bring in what the session accepted since; asks who wins on a
  collision), HAND IN… (shows the diff, flags changes outside the seat's department, takes a summary), BACK TO
  SESSION. In a take, every edit, undo/redo, playback and export is the take's; the transport tag says so
  (`TK3 · RENDER = REV 9`). The Desk goes back to the session by itself when its take is accepted or discarded.
- **Getting to a take from the Studio room**: OPEN ON DESK on every take in a seat's TAKES tab, DESK on an
  audition ticket in Needs You, and on a seat you sit in that works in takes, WORK IN A TAKE on each open task
  (CONTINUE TKn ON THE DESK when the task already has an open take, for example one that came back).

The UI follows `/api/events`; the 1 s version poll in `app.js` only runs while that stream is down.

### The merge, in one paragraph

`merge(base, src, dst)` returns `dst + (src - base)`. Units: project fields (form, brief, master), markers and
chord track (merged per bar range), and per track: existence, name/role, instrument (sound), each mix field, and
clips. Two sides changing the same MIDI clip are merged note by note using absolute time when they touched
different bars; the same bars is a conflict. Ids created on both sides are renumbered on the incoming side and
routing follows. Conflicts are reported and nothing is applied unless the caller chooses a winner. A change
outside the take's seat's department is flagged in `take_diff`, not blocked.

### Environment variables for a seated process

`TUNETRACK_SEAT`, `TUNETRACK_SESSION` (session folder), `TUNETRACK_PROJECT` (take folder, or the session),
`TUNETRACK_HOME` (library), `TUNETRACK_PROJECTS` (songs; without it, `projects_dir` in `config.json`, then `projects/`).

---

## 5. What is verified, and what is not

Verified:

- `uv run python -m pytest -q` → 305 pass (135 existed before this work; since 2026-11-16 the whole suite renders
  through the engine when it is built, about 60 s). `tests/test_crew_host.py` covers the manager
  lock, hold, stop, recovery, the host, `board()`, `take_audition()`, the server's calls, and a take open on the
  Desk (edits, undo and playback land in the take; ids only; a stale page is refused; the stream follows it).
- `uv run python tests/fuzz_merge.py 600` → `bad 0`. It builds random edits with the real API and checks four
  properties of the merge. **Run it after any change to `takes.py`.** It found two real flaws during development.
- Live, on a throwaway project: a free Kilo model (`kilo/kilo-auto/free`) and a Codex model
  (`gpt-5.6-luna`, low effort) each sat in the Composer seat, wrote a melody in a take using only studio tools,
  and handed it in (about 22 s each).

- Live, 2026-11-13 (stage 2b): **a whole session from one brief with no manual steps.** Producer + Composer + Mix,
  all on `kilo/kilo-auto/free`, an 8-bar menu loop: the Producer set the contract and handed out two tasks, the
  Composer wrote three parts in a take, the Producer auditioned and accepted it, Mix balanced it and added a
  reverb bus in a take, the Producer accepted that. 7 agent runs, 769 s, $0, about 3.6 M input tokens (mostly
  cached). What the agents tripped over is listed below; the fixable ones are fixed.
- Live, after the fix: a free Kilo model with Kilo's own tools denied still reaches the studio tools (4 calls,
  none failed).
- The studio UI in a browser, against a copy of that session with a scripted stand-in Composer: add a task,
  RUN, watch the unit work, the take arrives on Needs You, A/B audition (both sides render and play), RETURN
  with a reason (the same take comes back reworked), ACCEPT (merged, ticket closes, desk reloads), talkback
  with WAKE, HOLD (run stops, task requeued uncounted), STOP, the seat picker, the Desk room. No console errors.

- Takes on the Desk in a browser, 2026-11-13 (`desk-takes`), against a scratch library with the owner in the
  Composer seat: WORK IN A TAKE cuts a take and opens the Desk in it; notes, undo/redo and playback go to the take
  and the session file stays as it was; a change to the session lights SESSION MOVED ON and SYNC brings it in; an
  edit to the open take by another process shows up without a reload; HAND IN puts it on the seat's TAKES tab;
  RETURN then CONTINUE TK2 ON THE DESK reopens the same take; accepting a take that is open on the Desk puts the
  Desk back on the session. No console errors.

- Live, 2026-11-13 afternoon: **a session driven from RUN in the browser** on a scratch library, free Kilo models
  in Producer and Mix, a person in Composer. BRIEF and RUN started it; the Producer planned (13 tool calls, 95 s);
  the person's take, cut with WORK IN A TAKE and handed in on the Desk, reached the Producer agent as an audition
  task and was accepted; a second take was returned with a reason, continued on the Desk and handed in again;
  HOLD stopped a real agent mid-run and requeued its task uncounted.
- Live, the same afternoon: **the owner ran that session on for about four hours** with seven seats filled, first
  on free Kilo models and then on Codex `gpt-6.1-terra`: 47 agent runs, 827 tool calls, 12 takes (10 accepted), a
  24-bar loop exported. What it showed is in the second trips table below.
- In a browser, against a copy of that session: every bench view draws from real data, the scorecard matches the
  log, a 1,700-character talkback message opens in full, the grouped out-of-usage ticket opens one picker for both
  seats, and a quick reply resolves a listening request. No console errors. 246 tests pass.

- Live, 2026-11-13 night: **a short session on the new briefs** (`output/_preview/brief_check.py`, scratch
  library, Producer + Composer + Mix + Review on `kilo/kilo-auto/free`, an 8-bar shop loop): 7 runs, 1,576 s, $0,
  both takes accepted first time, nothing left on Needs You. No seat asked the user to listen (0 `ask_human`).
  Polling is gone: at most 3 `studio_status` + `inbox` calls in a run (it was 20 each). Review filed its
  findings with `report_write` and the Producer's session review arrived as a report. Two things it showed: Mix
  still made six render/listen passes where its brief says three at most (140 s in all, so cheap, but the rule is
  not being followed to the letter), and the free model sent `report_write` with no arguments four times before
  getting it right (its own mistake; it corrected itself on the validation error).
- In a browser, against a copy of that session: the chord lane draws under the ruler and lines up with the lanes;
  double-click, Tab to the next slot, an unreadable chord, two chords in one slot, dragging an edge out and back,
  a progression over the loop, and a chord written in a take (the session's chord track stays, the take's diff says
  `form chord track`). 258 tests pass; `fuzz_merge.py 600` → `bad 0`.

- In a browser, 2026-11-13 late night (`output/_preview/console_check.py`: a copy of the short session, a person in
  the Mix seat, a take cut for it): every console control named above, with real pointer drags for the faders and
  pan; two controls moved in quick succession both land; a click without a drag changes nothing; the take's change
  count and the dashed outlines follow; UNDO and REDO; SESSION picked on the bench edits the session and the Desk
  follows; a Desk effect-bypass sent against an old revision is refused and the Desk reloads. No console errors
  apart from the refused call.
- Live, 2026-11-13 late night: **the Claude runner** (`output/_preview/claude_smoke.py`, scratch library, Composer on
  `claude-haiku-5-5`, low effort, one run): 15 s, 8 tool calls, none failed, $0.011, a two-bar melody written in a
  take and handed in, the audition ticket raised. Session id, text, tool calls, tool results and usage all parsed.
  Claude Code loads the studio's tools on demand (one `ToolSearch` call in the run). One trip: it called
  `take_new()` although its take was cut, worked in the new one and left the first open and empty; fixed
  (`_take_in_hand`).

- Live, 2026-11-13 night: the pass-check session (`output/_preview/pass-check/summary.json`): Mix made 2 renders in
  its run, inside its limit of three. On The Lonely Walk, Mix averaged 2.2 renders a run over five runs.
- Live, 2026-11-14 (the owner, on their own library): **The Lonely Walk**, a 48-bar orchestral cue on Codex models
  (Producer `gpt-6.1-sol` medium; Composer, Arranger, Mix, Review `gpt-6.1-terra` medium; Sound `gpt-6-luna` high):
  49 runs, 1,006 tool calls, 65 minutes of agent work, 15 of 15 takes accepted (13 first time), cue delivered. What
  it cost and what was done about it is in the usage table below. The Producer's review (R22) recommends the same
  crew again with Terra medium tried in Sound.
- In a browser, 2026-11-14 (`console_check.py`): on the console, +SND adds a send and the key goes dark when there
  is no bus left, × removes it, OUT routes to a bus and back, a bus is not offered itself, × removes an effect and
  UNDO restores it, +FX on the master opens the picker and adds the effect, the take's change count follows. No
  console errors.
- Live, 2026-11-14 (`cuts-check`, `kilo/kilo-auto/free`, the usage cuts, old craft slices; cut off when the app
  restarted, 5 runs): answers 650 characters per call (1,262 before), an audition 3 steps and 44k tokens (10 and
  202k), `studio_status` 630 characters. Steps per run not comparable: auto routing sent each run to another model.
  It showed the Mix agent editing the session past its take (fixed on `crew-usage`, section 4).
- Live, 2026-11-16 (`craft-check`, pinned to `kilo/nvidia/nemotron-3.5-super-vl:free`, the model of most of the
  13 Nov baseline; craft text, lean MCP instructions, the path fix): 10 runs, 1,047 s, $0, 2.65M input tokens, as
  the baseline. Like for like: the Composer's writing run 12 steps and 320k tokens (20 and 960k), an audition 3-5
  steps and 60-98k (10 and 202k), Review one run of 4 steps and 57k (two runs, 421k), planning 175k (277k in two
  runs). Mix 17 steps and 512k (14 and 436k), with 4 renders against its 3. No polling, no asks to the user, one
  report. The savings went into duplicate tasks (about 1.4M tokens): see the table below. In a browser the same
  day: an audition ticket's DISCARD closes the take without merging and the other ticket's ACCEPT still merges.

- Live, 2026-11-16 (`dup-check`, same model and brief, with the open-task list and batched auditions): 10 runs,
  1,264 s, 2.80M input tokens. No duplicate tasks: the Producer returned the first mix to Mix with a reason instead
  of adding a second Mix task, the one task it added (shorten the bass tie at the seam) was new work, and Review's
  two fix tasks covered problems no open task did. The cue went Composer, Mix (returned once), seam fix, Review
  within the 10 runs, every take accepted or returned and none left open. Per run the model varies a lot on the
  same task (the Composer took 12 steps in one session and 23 in the next).

Not verified:

- Stage 3.3 through a real audio device: lanes on the ASIO callback thread (dropouts, CPU) and a converted
  device have only been checked offline and through the `pull` op. Nobody has heard LIVE since lanes.
- Lanes with the owner's heavy plugins (HALion, BBC SO) rendering on worker threads: the suite's HALion probe test
  passes, the big fuzeball session was not re-measured with lanes (its files were missing that day, section 8).
- Batched auditions on a live session: no two takes were handed in at the same moment in `dup-check`.
- **The loop-seam figure drives extra work.** In both 2026-11-16 sessions an 8-bar loop's `edge_level_diff_db`
  (7-8 dB, bar 8 into bar 1) set off a seam fix by the Composer, a returned mix and a Review task. Nobody has
  listened to whether that jump is audible on a loop whose downbeat is simply louder than its last bar. Worth a
  person's ears before agents spend more runs on it.
- The fixes for takes that miss the session, the question cap and the put-away of empty takes have tests (some
  driven by stand-in agents) but have not been seen in a live session.
- A person stepping into a take while its agent is at work (allowed; edits are serialised by the project lock,
  and nothing warns that someone else is in it).
- The new floor behaviour (one out-of-usage item per model, a run stopped when its task gains a dependency) and
  have tests but have not been seen in a live session (the short session on free models never ran dry).
- On free Kilo models the Producer's and Review's runs hit the 480 s limit four times in the pass-check session
  (10 runs for a 7-run job). The model was slow that night; not looked into further.
- One run of the whole suite failed once in `test_a_crashing_agent_is_retried_then_becomes_a_blocker` while that
  live session and a preview server were running on the same machine; alone and on the next full run it passed.

- **Claude Code in a whole session.** One Composer run is verified (above); a Producer or Mix run on Claude, a
  resumed run and a run that hits a usage limit are not. Its tool-call event fixtures in the tests are still
  hand-written.
- The console with an agent at work in the same take (the tag is drawn from the crew state; no agent was running
  in the browser check), and on a touch screen.
- Kilo: `--variant` on free models.
- The UI on a narrow window (it reflows below 1180 px; only glanced at), on a long session (hundreds of
  events), and after the event stream drops and reconnects.

What real agents tripped over (stage 2b), and what was done:

| Trip | Outcome |
|---|---|
| Kilo's own subagent tool `task` was called when the model meant `task_update` (every run), and its `read` tool was tried on `analyze()`'s PNGs, which Kilo refused and which ended two runs early (each cost a re-run) | Fixed: the Kilo config now starts with `"*": "deny"`, so only the studio's MCP tools exist for the agent. |
| Tracks written as `"t1 Pad"` (the Producer's task text named them that way) | Fixed in `Project.track()`. |
| `project="takes/tk2"` resolved against the agent's working folder | Fixed in `api._path()`. |
| `render(out="renders/menu_loop_mix")` landed in the folder the MCP server ran in (the repo root) | Fixed: relative `out` is inside the session. |
| First calls with scrambled argument names (`{"Pad": "A", "3": "C3"}`) | The free model's own mistake; it corrected itself on the validation error. Left alone. |
| Agents cannot see the PNGs `analyze()` returns (piano roll, spectrogram) | Fixed (`desk-takes`): a launched agent gets the checks without the pictures or their paths, and is told `score()` and `listen()` are its view. Sending the pictures as MCP image content was not done: nobody has checked which of the models in use can read images, and one that cannot may end its run on them. |
| Mix spent about 10 minutes and 14 renders chasing band percentages | Fixed (`desk-takes`), not yet seen live: the Mix brief has a stopping rule (`briefs.MIX`: fix the two or three things a listener notices, two passes, three at most, hand in with what is left). |

What the two sessions of 2026-11-13 afternoon tripped over, and what was done (all on `desk-takes`):

| Trip | Outcome |
|---|---|
| The Producer added tracks nobody was asked to write (Pad and Bass had no task) | Fixed in the playbook: every track needs a task that writes its part; Sound cannot write notes, so a colour track needs a note-writing seat too. Seen again later (an Air Bells track sat empty for 140 minutes). |
| The Producer accepted a take, which freed the mix task, and only then added the part that had to come first | Fixed twice: the playbook says to add the task and the dependency before accepting, and the floor stops a run whose task gains an unfinished dependency. |
| A free model ran out of usage and every seat on it raised its own "not logged in?" blocker (10 runs lost, 6 tickets) | Fixed: one item per model, seats on it are not started, answers are try again / in 15 minutes / another model for all of them. |
| The run limit (12 at a time) stopped the crew three times; with the user away that cost two hours | The ticket now offers 12 or 40 more runs or stop. The default limit is 40; 12 was typed into the brief box. |
| Agents asked the user to listen for them four times ("no audible playback") and Review left its task waiting three times | Brief and `ask_human` now say render() and listen() are their ears and that asking is for taste between takes. Tickets from seats carry play keys and short replies. Seen live that night: no seat asked. |
| The Producer polled `studio_status` and `inbox` 20 times each in one run while the Composer worked | Brief: end your turn when you are waiting; you are started again when there is something to do. Seen live that night: 3 at most. |
| A returned take showed a person no reason outside the log | The reason stays on the take and shows on the task card and the Desk. |
| Talkback and what agents said were cut at 240 and 400 characters; the Producer's closing crew review could not be read | Events carry full text; long lines fold and open in a reader; old sessions read full messages from the board. |
| The Producer was asked for a review of each agent and had nowhere to put it | Reports (`report_write`) and the scorecard. |
| `take_use("none")`, `project="none"`, handing in an empty take when nothing needed changing | The first two are accepted; the third's error says to finish the task with `task_update` instead. |
| Rhythm set its task done and then handed in its take (the Pulse). The task was no longer "submitted", so nobody was asked to audition it and the final export went out without the part | Fixed four ways: a seat cannot close a task whose take holds work, a late hand-in puts the task back to submitted, routing goes by the take, and an export lists the takes it does not contain. The Producer's finishing step says to clear them and it has `take_discard`. |
| A Mix task that needed no change left an empty take open for the rest of the session | The floor closes an empty take once its task is over. |
| The Producer asked, was answered, re-checked everything and asked again: three runs on one accepted take. Review's waits for answers were counted as "tried 3 times without finishing" | Two questions per task, then only blockers; an answer resets the task's attempts; the restarted run is told the answer is settled. |
| Found by a flaky test: two seats on one model that ran dry at the same moment each raised their own ticket | One lock around look-then-raise. |

What the short sessions of 2026-11-14 and 16 tripped over, and what was done (`crew-usage`):

| Trip | Outcome |
|---|---|
| A Mix agent passed `project="shop-loop"` (its session's name) on all 44 calls: every edit went to the session, its take ended empty and was put away, nobody auditioned the mix | Fixed in `api._path`: from a take, the take's own session means the take |
| Auditioning the Composer's take, the Producer added a second Mix task beside the planned one (it cannot see the board in an audition); Review then filed a seam fix and a masking fix the Producer had already handed out. 12 tasks for a job planned as 4, two Mix runs on the same bars, about half the session's tokens | The task message of a seat that can add tasks (Producer, Review) lists the open tasks; the Producer's playbook says to `task_update(detail=...)` the waiting task, Review names the task that covers a finding instead of adding one |
| Mix rendered 4 and 5 times against a limit of 3 (told, not refused) | Left; not-done item 7 below |
| The Composer's seam fix ran 481 s with 6 renders and was stopped by the time limit | Not looked into; it was one of the duplicate tasks |

What The Lonely Walk cost (2026-11-14), measured from its run logs, and what was done. The session read
**21.8 M input tokens** (20.0 M of them cached) and wrote 109 k, over 1,054 agent steps. Every step re-reads the
whole run so far, so a step saved is about 20 k tokens and a character saved in an early answer is paid back on
every later step.

| Where it went | Outcome |
|---|---|
| The Producer was woken 22 times (6.2 M tokens), 19 of them to audition one take. It was not polling between runs (the floor wakes it on a hand-in), but each wake-up opened with `task_update`, `take_use`, `project_info`, `studio_status`, `take_diff` and closed with a report, two messages, `take_use`, `task_update`: about ten steps around four of work | The audition arrives with the take in front of it and closes itself (above). Expect 5 to 6 steps instead of 15 |
| `studio_status` 27 calls at 9,300 characters: every seat including empty ones, model names, the role catalogue, full summaries and results | The short board, 630 characters |
| Answers indented one value per line: `listen` 62 calls at 10,700 characters (31,000 with a block per bar), `status` 10 at 32,000, `project_info` 57 at 5,400, `score` 65 at 4,000 | One line each (about 40% off); `status` cut to 9,000 for agents; the playbook says when a block per bar is worth it |
| 25 `report_write` calls (22 reports, the Producer filed one per audition) and 41 `report_read` | Reports only when a task asks; the audition's verdict is the accept or the reason on the return |
| 57 messages (22,000 characters), most of them "tk9 passes" to seats that needed to do nothing; unread ones were sent again with every task | Messages only when the receiver must act; read once |
| One `task_update(working)` to open and one `task_update(done)` to close every run: about 90 steps | Gone |
| The session review: 48 calls, 494 k tokens, 15,000 characters | 40 lines, from the counts and the returns |
| Sound: 7.1 M tokens in 10 runs, 66 `audition`, 37 `sfz_list`, 32 `sfz_info`, `status` 8 times | `audition` takes a list; the playbook has Sound told what the parts will demand. Its two empty investigation runs were a tool gap (below) |
| The Producer spent 53 calls and two questions to the user on delivery: `tail=6` did not add six seconds, and nothing said what sample rate the file has | `file_format` in the render report; `tail` explained |

Not done, in order of what they would save:

1. Done 2026-11-14 (partly): **seen live** on free Kilo models (section 5, the cuts-check session). Answers are
   half the size and an audition is 3 steps. Steps per run could not be compared: see the note there.
2. Done 2026-11-14: per-seat craft text (`crew/craft.py`).
3. The second half of the schema trim (optional parameters as `anyOf [type, null]`): needs one live run per runner.
4. Done 2026-11-16 (`crew-usage`): `listen()` for a bar range, and no `energy_arc` when sections are bars.
5. Done 2026-11-16 (`crew-usage`): one Producer run for several takes handed in together (up to five).
6. Done 2026-11-17 (script runner only, not seen live): a cheaper model in the Producer seat for auditions only,
   the top one for planning and the final listen. `seat_assign(audition_model=)` (same runner; the seat picker's
   "Auditions on"); the floor starts audition tasks on it, except the audition that may close the last open work.
7. A Mix agent that renders past its limit is told to stop and is not refused (seen live: five renders against
   three). Refusing the fourth render is the next step if it keeps happening on paid models.

What the session's own review (R22) says the studio lacks, not built:

- A sampled instrument's release or envelope cannot be changed: `sfz_info` shows no such control, and a HALion
  "Amp Decay" set through `track_update(instrument_params=...)` read back unchanged. Two Sound runs ended empty.
- EQ cannot be automated for a section; Mix used volume automation instead. Built 2026-11-16 (stage 3.4):
  `automation(..., device=)` automates any effect or instrument setting, the EQ's included.
- An articulation per phrase (spiccato for bars 13-24 only) needs the bars moved to their own track by hand.

Known gaps and risks:

- Each answer to a Needs You item still restarts the seat that asked (one agent run). The cap and the "settled"
  line bound it; answers to several items from one seat are not batched into one run.
- A take the floor handed in for a seat and that was then returned, with its task still closed, stays open and
  `loose`: it is not handed in a second time, and nobody is asked again.
- The chord lane edits the chord track only. Notes already written do not follow a changed chord; `score()`
  shows what no longer fits. Chords typed as roman numerals are kept as typed.
- On the console, effect settings are still the Desk mixer's. The other benches are views.
- A person in the Mix seat who moves a fader with SESSION picked edits the session directly, as on the Desk; the
  bench does not steer them into a take.

- **Context cost per agent step was about 25k tokens** before the 2026-11-14 cuts (28k on Claude Code, measured in
  the smoke); not re-measured since. Mostly cached.
  Measured 2026-11-13 (characters / 4): what TuneTrack itself sends is 5k (Spotting) to 12k (Composer) of that:
  for the Composer 2.9k of tool descriptions, 4.5k of tool schemas after the label trim (6.1k before) and 3.5k of
  brief, 2.9k of which is the `skill/SKILL.md` slice (now 0.8k of craft text). The rest is the agent CLI's own
  prompt. Still to take: the
  SDK writes every optional parameter as `anyOf [type, null]` with `default: null`; collapsing that would halve the
  schemas again (to 16,200 characters for all tools) but a client that checks arguments against the listed schema
  would then refuse an explicit null, so it needs one live run per runner (Claude, Codex, Kilo) first.
- Finished takes are cleaned (everything but `take.json`) by `tunetrack takes clean --yes` / `takes.take_cleanup`, and on their own a day after they end, when the next take is accepted or discarded.
- Tool lists per seat are coarse (`track_update` covers both fader and instrument). The real guard is the
  out-of-department flag at `take_diff`.
- Kilo has no strict mode: MCP servers in the owner's own `kilo.jsonc` would also load (it has none today).
- A take a person hands in is routed like an agent's (audition task for a Producer agent, otherwise a Needs You
  ticket), with or without a task, but only while a floor manager is running, because routing lives in
  `floor._route_takes`. With the crew stopped it waits on the seat's TAKES tab, where ACCEPT works.
- The Desk sends the revision it read only with edits that name a thing by its place (`BY_PLACE`). Whole-list
  note saves are guarded by `expect_notes`; field edits are last-writer-wins by design; clip edits name a clip id.
- The hosted crew stops when the editor's server stops. Nothing restarts it; RUN does, and recovery requeues
  what was cut off.
- Talkback WAKE costs one agent run per message to an idle seat. It is a visible toggle, on by default.

---

## 6. Build order

Stages 1, 2, 2b (except the Claude runner) and 2c (first cut) are done. Each stage below says what done looks like.

### Stage 2b: prove the crew with real models

- Done 2026-11-13: one real small session end to end on free Kilo models, and the trips it showed fixed (section 5).
- Done 2026-11-13 late night: the live smoke for the `claude` runner (section 5). Its event parsing needed no fix.
- Done 2026-11-13 (`desk-takes`): the two open rows of the trips table (no pictures for launched agents, a
  stopping rule in the Mix brief).
- Done 2026-11-13: the second live session, and a long one run by the owner (section 5).
- Done 2026-11-13 night: a short session on the new briefs (section 5). Agents no longer ask the user to listen
  or poll while waiting, and reviews arrive as reports. Left: seeing the take and question fixes in a live session.
- Done 2026-11-14: the owner's first whole session on paid models (The Lonely Walk), measured, and the usage cuts
  that followed (section 5). Mix's pass count held (2 renders a run).
- Done 2026-11-14/16: two short live sessions on free models to see the cuts (section 5). They work where they do
  not depend on the model (answer size, the audition). Left: the "not done" list under the usage table.

### Stage 2c: the rack UI

- Done 2026-11-13 (first cut, see "The studio UI, as built"): the rack, seat workstations, Needs You, talkback,
  the crew hosted in the server, the look, honest playback labelling. The owner can run a session, watch every
  seat, answer Needs You and audition takes without the CLI.
- Left, in order of value:
  1. **The owner's first look.** Nobody but the builder has seen it. Expect a round of changes to the look.
  2. Done 2026-11-13 (`desk-takes`): **a take open on the Desk**, cut and handed in from the UI, so a person in a
     seat works like any other seat (see "The studio UI, as built").
  3. Done 2026-11-13 (`desk-takes`): a real-model session driven from RUN with a person in a seat.
  4. Done 2026-11-13 (`desk-takes`, first cut): per-seat benches (ROLL, CONSOLE, SOUNDS, PLAN, REPORT), read-only.
     Done 2026-11-13 late night: the Mix console's controls work (faders, pan, M/S, effect bypass, typed
     levels, send levels, master fader, undo). Done 2026-11-14: adding and removing effects and sends, and
     routing. Done 2026-11-17: effect settings on the console (click an insert: built-in knobs, a plugin's
     settings with search, bypass, remove, Window on LIVE). Left: editing on the other benches.
     The Composer's chord-track editor is on the Desk (the chord lane, done 2026-11-13 night).
  5. Done 2026-11-13 (`desk-takes`): Needs You answers per situation, full-length talkback, reports, scorecard and
     crew history. Left: the owner's view of how these read in use. Done 2026-11-17 (script runner only): a
     review that also weighs cost per accepted take once paid runs report usage (each run's usage is on its `end`
     event; scorecard, history and the review table show it per seat and model); picking a crew from history
     automatically (`scorecard.crew_pick`, PICK A CREW in REPORTS and the brief; applied only on the user's click).
  6. Later niceties: workflow/audio cable view, movable modules (stage 6), push-to-talk.

### Stage 3: live engine (first cut built 2026-11-14, on `main` since PR #5)

Decided in the spike: **bare JUCE 9, no Tracktion Engine.** `project.json` stays the one model; the engine is a
player that loads a flat spec. Tracktion would have been a second model to keep in step, harder to null against
DawDreamer, and the built-in Faust devices need custom nodes either way. Revisit for stage 4 (recording, comping).

Built (`engine/`, `src/tunetrack/live.py`, `tests/test_live.py`, `engine/README.md` has the detail):

- `tunetrack-engine.exe`: one process hosting the session in a JUCE graph. VST3 instruments and effects (states,
  shell plugins, settings by number or shown text), the built-in synths and effects (Faust turned into C++ by
  `engine/tools/gen_faust.py`, settings live), faders, balance pan, volume/pan automation, sends, buses, sidechain
  keys, master chain, plugin latency lined up by JUCE. Audio clips play as dry stems the offline worker renders
  and caches; their inserts run live. SFZ instruments did too until stage 3.3 put sfizz in the engine (item 3).
- Real time through ASIO (the SSL 2) or Windows Audio, transport with seek and loop, meters per strip, plugin
  windows (`editor`), saving a plugin's state (`save_state`), offline render from the same graph.
- Hot swap: `Player.sync()` reloads when `project.json` has a new revision; devices that did not change keep
  playing (a note edit, a fader move or an insert setting never reloads a plugin).
- `tunetrack live <project>` plays; `--null-test` compares both engines; `--devices` lists outputs.

Measured 2026-11-14 on `fuzeball-galactic-anthem-v2` (30 tracks, 19 HALion/Groove Agent instances, SSL, Waves,
Valhalla): live at 28-43% CPU of one core, no dropouts, 512-sample ASIO buffer; offline 22 s for 71 s of music.
Against the offline renderer: same RMS, octave bands within 0.14 dB, loudness curve 0.99 alike. Deterministic
material cancels to -50..-200 dB per track (HALion, SFZ, audio, all ten built-in effects, the whole mixing path).
Round-robin samplers and built-in synth parts where a voice is freed at a different sample never cancel.

Found on the way, worth knowing:

- HALion Sonic's licence client crashes the process when a throwaway instance was made first, which is what
  listing a plugin file's contents does. The engine lists in a second short-lived process and caches the result
  (`plugin-cache/` beside the exe). `TT_TRACE=1` prints load steps, wiring and symbolised crash stacks.
- Valhalla Supermassive arrives with its buses off under JUCE 9; the engine switches main buses on.
- MIDI timing offline is the MIDI file's: ticks at 960, tempo in whole microseconds, cut to a sample.
  `live._midi_clock` reproduces it; one sample out changes which synth voice plays a note.
- The offline Faust host computes built-in synths one sample per call, which frees a releasing voice at the
  first near-silent sample: long releases are cut short (about 0.1 s instead of the set time). The engine matches
  this with `--per-sample`; without it releases ring out. Decided 2026-11-16: ring out (`synth_per_sample` off,
  stage 3 item 2).

Left, in order:

1. Done 2026-11-14: **UI transport on the engine.** A LIVE key beside the transport (remembered per browser).
   On: play, stop, seek and loop drive one engine hosted by the editor's server (`livehost.py`, `/api/live`
   streams position, meters, CPU and dropouts); the playhead follows the engine, the mixer strips and the master
   show live peaks, and VST3 devices get a Window button in the inspector. The engine follows what the Desk shows
   (the session or the open take) and reloads on every new revision. Off: the browser preview as before, and the
   engine shuts down so the audio interface is free (Cubase and the engine cannot share the ASIO driver).
   Checked in the browser on a scratch synth session: start, seek, loop wrap, an edit while playing, meters, off.
   Not checked by a person yet; opening a take while live was checked on the server side only. Live plays the raw
   mix (no loudness normalisation or limiter, the tag's tooltip says so). Done 2026-11-17: live peaks on the console
   bench and Window buttons for master inserts (Desk mixer strips). The output device picker came with stage 4
   (the LIVE tag's device menu, `livehost.device`).
   Done 2026-11-17, after the owner's first LIVE try ("the faders didn't seem to do anything in real time"): a
   fader, pan or send being dragged on the Desk or the console is heard at once (`live_mix` -> the engine's `mix`
   op, no reload; the edit still saves on release and the reload sets the same values). An automated fader used
   to ignore its level in both renderers (6 of 7 tracks in `test-track`); now `track_update` moves the whole
   curve by the change (answer `moved`), and while dragging the engine plays the curve offset by the move
   (`FaderParams.trim`). The Desk mixer marks such tracks "auto". `tests/test_live_mix.py`. Not yet heard by the owner.
2. Done 2026-11-16 (`offline-engine`, PR #8): **offline rendering goes through the engine.** What agents
   measure (`render`, `listen`, `audition`, exports, stems, layers) is now rendered by the engine the owner hears.
   The Python mixer stays (faders, sends, buses, loudness, stems in numpy, as before); only the jobs moved:
   - Per-track audio before the fader comes out of the engine as **taps** (`render` op `taps`, written by the
     fader node, lined up for latency). Every uncached track renders in one batch: tracks keyed by each other's
     sidechains share an engine, the rest spread over `render_workers` engines side by side. Bus and master chains
     run in one engine kept for the render. SFZ stays with the worker; with inserts, its dry render is a stem.
   - **The ready probe**: before a render, each new plugin instrument is played one of its own notes, measured
     after the instrument, until it sounds and stops getting louder (rounds 250 ms apart, 15 s cap; `unready` names
     the rest). HALion with no settle wait at all: silent without the probe, every note right with it (751 ms).
   - Cache keys carry the engine build and synth mode. A track that comes out silent or never settled is used once
     and not cached; a crashed engine fails only its group and leaves nothing in the cache.
   - `engine.offline_backend()` / library config `offline_engine` (`auto`, `engine`, `dawdreamer`);
     `live.engine_runs()` falls back to DawDreamer when Windows will not start the build. The null tests still
     render their reference with DawDreamer.
   - `synth_per_sample` (library config) picks the built-in synth mode for live and offline alike. **Off by
     default: the owner chose ringing releases (2026-11-16).** Per-sample mode (DawDreamer's way) frees a
     releasing voice at its first near-silent sample, so a single string or oscillator stops dead at note-off:
     `synth:pluck` loses its 0.35 s release; `pad`, `bell` and `epiano` sound the same either way. Existing projects
     with plucked built-in parts now ring a little longer, and the built-in kit's crash rings past a short note
     instead of being choked (so `listen()` no longer warns about it). `true` brings the old sound back.
   Measured on a copy of `fuzeball-galactic-anthem-v2` (30 tracks, 19 HALion / Groove Agent): fresh 48.9 s
   (DawDreamer 59.7 s), one note edited 9.7 s (21.4 s), cached 1.8 s; no warnings, no instrument unready. Master
   level equal, octave bands within 0.11 dB, loudness curve 0.992 alike. Per track: deterministic parts cancel to
   -45..-145 dB; Groove Agent kits, HALion Taiko and the built-in `drums` and `saw_pluck` synths do not (equal level
   and bands; round robin, noise, voice allocation). The built-in `drums` synth on "Hybrid" has a loudness curve
   only 0.82 alike: the same through the old master path, so it predates this stage, but agents now measure the
   engine's version of it.
   Left: the probe could replace most of the fixed settle wait (2 s + 0.4 s per plugin with a state) for
   instruments, but parameter overrides still wait for it; one engine computes on one core (item 3).
3. Done 2026-11-16 (`engine-lanes`, PR #9), stage 3.3:
   - **Several cores** (`engine/src/Lanes.h`). Every source strip whose inserts listen to no other strip is a lane:
     a graph of its own, computed before each block by `LanePool` on worker threads (one per physical core but one,
     at most 8; `--threads`). The session's graph sees a lane as one device with the lane's latency, so alignment
     is JUCE's as before. Keyed strips, buses and the master stay in the session's graph. Renders are bit for bit
     the same on 1 and 4 threads. One engine, 16 built-in synth strips with three effects each, 39 s of music:
     5.3 s on one thread, 3.5 s on two, 1.7 s on four, 1.05 s on eight. Offline, `engine.engine_threads` shares the
     cores out between the `render_workers` engines (16 logical cores / 4 engines = 4 each); the bus and master
     engine gets one. Live playback uses the default.
   - **Sample-rate conversion.** The session runs at the project's rate. On load the device is asked for it (an
     ASIO interface switches); one that cannot keeps its own rate and is fed through `Resampler.h` (Kaiser-windowed
     sinc, cut-off under the lower Nyquist): level exact, flat to 18 kHz at 48 to 44.1 kHz, no fold-back (a 30 kHz
     tone from a 96 kHz project under -60 dB at 48 kHz), 1-2% of a core. JUCE's own windowed sinc was tried first:
     -0.09 dB at every frequency and no low-pass going down. The LIVE tag's tooltip says when playback is
     converted. The old "device runs at X Hz" problem is gone.
   - **Mono sidechain key**: a one-channel key input (TDR Nova's) hears (L + R) / 2, as the offline worker feeds it,
     not the left alone. The test fails with the old wiring.
   - **SFZ in the engine (sfizz 1.2.3)** instead of stems, live and offline (`engine/src/SfzNode.cpp`,
     `engine/cmake/Sfizz.cmake`). The owner OK'd the download; the source release is unpacked in
     `engine/third_party/sfizz/` (not in git; the plugin installer the owner ran there put only its uninstaller in
     it, the plugins went to Common Files). Played at TuneTrack's player's level: sfizz's -7.35 dB master volume is
     set to 0, and its own CC7 volume link starts at 127 where the file reads no CC7 (the General MIDI 100 was
     -4.15 dB on everything). Renders are bit for bit repeatable: two patches to sfizz on configure (a random
     generator per SFZ node; the offline wait covers loads still queued), and the node is told it runs offline
     (a node added to a JUCE graph is not; without it sfizz streamed in real time and a held note dropped out 0.17 s
     in, differently each render; there is a test). `sfz_player: "tunetrack"` keeps the old player. Measured
     against it: The Lonely Walk's six VSCO/piano tracks within 0.1 dB, master equal, render 6.3 s (8.1 s); VSCO
     violins and cello pizz, jRhodes and Salamander within 0.5 dB (Salamander's loudness curve 0.85 alike: sfizz
     plays its ARIA velocity/CC opcodes); Virtuosity drums +3.3 dB; Meatbass pizz, near silent in the old player
     (-71 dB: its envelope is CC-driven), now plays. Not checked: live playback through the audio interface
     (real-time streaming; the `pull` op runs offline). DawDreamer is still used for plugin scanning,
     `patch_capture`, preset import and `plugin_params`.
4. Done 2026-11-16 (`engine-lanes`, PR #9), stage 3.4: the README limits.
   - **Device automation.** `Device.automation` (`{setting: [[beat, value]]}`) on any effect or instrument, set with
     `automation(track, param, points, device=<effect index> | "instrument")` (`track="master"` for master effects).
     Built-in settings are checked on the edit (an unknown one gets the list); a VST3 parameter goes by name, index
     or shown text and is checked on load (a warning). An automated setting ignores its static value. In the engine
     (`engine/src/Automation.h`): a VST3 parameter is set at each block's start (512 samples offline), built-ins move
     every 32 samples of song time inside the node, so their renders do not depend on the block size. The value is
     read at the song time of the audio arriving at the device: a step after plugins with 0 to 184 samples of latency
     lands on the same sample. A cleared lane goes back to the setting, or to the value before automation (checked on
     a running engine). builtin:eq on SSL / Nova: the lanes are the translated plugin settings at each point, and a
     band at 0 dB or a filter at its off point stays in a hair inside its range, so a sweep from flat works. Lanes
     are in the render cache key, arrange insert/delete moves them, `project_info` and effect labels show
     `~setting`, the console's slot shows `~`. The DawDreamer fallback holds the setting and says so; SFZ
     instruments have none (cc). Measured: a gain ramp -40 to 0 dB within 0.3 dB at each point; Nova's mid band from
     flat to +12 dB on a 1 kHz tone; Nova's Output Gain by its shown text (`tests/test_automation.py`).
   - **Tempo-synced effects.** The engine's play head carried the tempo map since stage 3; now checked: Waves
     H-Delay synced to the host at 1/4 follows a change from 120 to 60 bpm (it glides to a new time, so its first
     echo after a change or a load is ~25 ms early). SSL X-Delay ignored the host tempo even at a steady 60 bpm, in
     DawDreamer too (the plugin, or a setting not found). The built-in delay's time is in beats: `live._delay_lane`
     steps `delay_sec` at each tempo change and follows `time` automation (before, it kept the first tempo's time).
     The DawDreamer worker gets the tempo map too (`set_bpm` per tick) for the plugins it hosts; Waves plugins run
     through pedalboard there and see no host tempo.
   - **Time-stretch** (built by an Opus subagent, reviewed): `Clip.bpm` (the tempo the audio was played at: the clip
     follows the tempo map, pitch kept) and `Clip.pitch` (semitones); `audio_import(bpm=, pitch=)`,
     `clip_edit(op="stretch")`; split moves the right half's offset in source seconds. Rubber Band through
     pedalboard's `time_stretch`, one constant-tempo segment at a time with 10 ms crossfades (its per-sample factor
     array lagged tempo steps by ~15 ms). Rubber Band's own rate is off by 0.05-0.3% (22-31 ms by the end of 30 s):
     it is measured once per ratio per process on a click train and resampled away, with a pitch nudge of up to
     0.03 semitones; beats land within 0.8-2 ms, pitch within 1-2 cents. A 38 s clip takes ~2.2 s, plus 3-5 s the
     first time a process meets a ratio; each stretched clip is cached (`cache/stretch-<key>.wav`). Formants are not
     kept (keeping them dropped a pure tone 9 dB). A new `bpm` keeps the clip's source audio, so its length in beats
     changes. `tests/test_stretch.py`.
   - Found on the way: the engine's audio stem key (`live-in-*`) left out the tempo map, so a tempo change before a
     clip could replay a stale stem. Fixed (audio stems are assembled again once).
   Done 2026-11-17: the Desk draws and edits automation (`web/automation.js`): an "A" on a track header opens its
   lanes under it (volume, pan, every device setting with a lane, "+ lane" for any instrument/effect setting);
   click adds a point (snapped unless Alt), drag moves it (Shift fine, Escape cancels), right/double-click removes;
   one `automation(clear=True, points)` call per gesture. Still: VST3 automation is per block, not sample
   accurate; nobody has heard any of it.

### Stage 4: tracking (built 2026-11-17 in two cuts, merged in PR #10)

The one idea: **a recording is passes, and a pass is an ordinary clip.** Each time round the loop while recording,
and each new recording over old material, is a pass. `Clip.lane` is the pass number (0 = not recorded); the passes
of a track share a stretch of time and one is heard, the others are muted clips, which every renderer already
skips. So comping is clip editing (cut at the edges, mute, unmute), nothing is ever deleted, takes merge it as they
merge any clip, and there is no second model. "Take" was taken (the crew's), so code and UI say pass.

Built (`engine/src/Recorder.h`, `src/tunetrack/tracking.py`, `web/tracking.js`, `tests/test_tracking.py`):

- **Engine.** The device opens with its inputs when asked (`device` with `"inputs": true`, or `--inputs`; an ASIO
  driver is one device both ways, elsewhere the system's default input; if that fails it runs on with outputs and
  says why in `input_problem`). A strip's `"input": {"ch", "monitor"}` puts an `InputNode` before its inserts,
  summed with what is already recorded, heard only while monitoring. `record` writes each armed audio track's
  input channels as they arrive (24-bit WAV, mono or a pair, through JUCE's threaded writer) and the keyboard's
  events, with `marks` saying where the transport was at the start and at every loop wrap; `record_stop` returns
  them with the latency of the graph, the way out and the way in. While recording the transport does not stop at
  the song's end. `click` is a metronome after the master (`ClickNode`; never offline), and `count_until` plays it
  before the punch only. The transport can now start before sample 0 (a count-in from bar 1): the seek sentinel
  moved from -1 to `Transport::noSeek`. MIDI inputs are opened by `inputs` (every keyboard, again for one plugged
  in later) and reach the armed strip's instrument through its `MidiSourceNode` (`thru`), sounding stopped or
  playing; `midi` injects events. `pull` grew `input` (a file as the device's input), `midi` and `hold`, so all of
  this is tested without a device and without a sound.
- **Python.** `Track.input` (interface inputs from 1; `track_update(input=)`), `Clip.lane`. Armed and monitored are
  not in the project: `livehost` keeps them per engine and passes them to `live.build_spec(tracking=)`; an armed
  MIDI track's instrument is loaded even with no notes. `livehost.record(beat, count_in)` / `record_stop()` (and
  plain stop) write the result into what the Desk shows, session or take, as one undo step (`tracking.commit`):
  one clip per pass on one file (`audio/rec/<stamp>-<track>.wav`), moved earlier by the latency, the count-in cut
  off, each pass heard over its own stretch with a later one over an earlier one, older material under them muted,
  a short last pass (stopped mid-loop) kept but not heard. Keyboard events become notes as played, no quantising,
  moved by the way out only; sustain and controllers go to the clip's cc lanes. `record_offset_ms` in the library
  config corrects a driver that reports its latency wrong.
- **Comping.** `comp(track, start, end, use=<pass>)` (API, MCP tool 75, the Tracking seat has it): the pass heard
  over a stretch. Audio cuts get a 4 ms fade either side; comping back joins the pieces again.
  `project_info` shows `pass` on clips.
- **The Desk.** On each track header R (arm) and, on audio tracks, I (monitor) and the input chip (a menu of the
  interface's inputs by name, and stereo pairs); a level line under an armed audio track's header. On the
  transport ● (record from the playhead), CLICK and the count-in (0, 1, 2 bars), shown when the engine is built and
  usable with LIVE on. A track with passes draws each on a row inside its lane, the heard one bright. Ctrl+drag
  along a pass comps it in over that stretch; a clip's menu has "Hear pass n here". The tag reads `LIVE · REC`.

Checked: 12 tests (349 in all pass), among them a loop recording through the server (three passes, the file equal
to what came in, one undo step, a comp) and a keyboard note that sounds and lands on its beat. In the browser on a
scratch session with an engine that has no device: arm, click, record and stop (nothing came in: it says so), the
pass rows, a Ctrl+drag comp. Found on the way and fixed: without a picture the Desk's track headers had no height
(stage 5's grid row; `#trackHeaders` now names its row), and clicking an audio clip threw in `focusRoll`.

Second cut, the same day (everything the first cut listed as left except the owner's own recording):

- **Punch.** `live_record(beat, until=)`: one pass from the punch in to the punch out, then the transport plays
  half a second on (what was played is still arriving), stops by itself, and the watcher in `livehost` commits
  it; the live state's `done: {n, recorded | record_error}` tells the Desk (`n` goes up each time). The count-in
  bars play the music too unless the punch is at the song's start, so they are the pre-roll. While recording, an
  armed audio track's own material is silent from the punch in to the punch out (`StemNode::duck`, a 5 ms ramp),
  so the old pass is heard up to the punch and after it, never under it. PUNCH on the transport uses the loop
  region as the two points.
- **A device at another rate.** No longer refused. The input is written as it arrives, at the device's rate
  (`file_sr`), and the marks say when each stretch of the song was *heard* in device samples (the converter's
  queue is counted in); `tracking.at_project_rate` brings every time into project samples and the clips need
  nothing else, since a clip's place in its file is in seconds and files at another rate were already resampled
  on the way into a render. Not heard through the engine there (`live_arm(monitor=)` says to use the interface's
  direct monitoring); a keyboard plays with a few ms of jitter and is recorded at the time it was played.
- **Which keyboard plays which track.** Each keyboard has its own queue into the audio thread and a number (the
  order they were opened; 0 = the on-screen keys, which play every armed track). `live_arm(track, keyboard=name)`
  is kept with the armed state, `thru_from` in the spec, `midi_src` in the recording; a track keeps only its
  keyboard's notes.
- **Devices.** `live_devices()` / `live_device(name=, input=)`: the output and the input device, kept in the
  library config (`live_device`, `live_input`). A chosen device that is not there at start falls back to the
  engine's own pick, with a warning.
- **Quantise on record** (`live_record(quantise=beats)`: starts move, lengths stay), **comping a group**
  (`comp(group=true)`: audio tracks from the same recording follow, each to its own number for that time
  round; they are matched by the recording's file stamp), `/api/peaks` (one byte per 5 ms, for real waveforms),
  and the bench's clips carry pass and muted.
- **The Desk**: waveforms, taller lanes for many passes, PUNCH, the quantise menu, the keyboard menu on R, the
  device menu, on-screen keys, Ctrl+Shift+drag to comp a group, passes on the Tracking seat's bench.

Checked: 22 tests in `tests/test_tracking.py`, among them a punch through the server (stops by itself, the old
pass silent under it and back after it, the new clip equal to what came in), a loop recording through a 44.1 kHz
device into a 48 kHz project (file equal to the input, marks within 2 samples, clips where they belong), and a
track that hears keyboard 2 and not keyboard 1. 359 tests pass in all. In the browser on a scratch session (engine
with no device): lanes grow for five passes, waveforms load, a Ctrl+Shift+drag comps two tracks recorded together,
the on-screen keys send notes, a punch reports its two points and stops. Not looked at in the browser: the device
menu and the keyboard menu (nothing to list without a device), the Tracking bench's pass strips.

**Not checked: anything through the SSL 2.** No input has been opened on a real device, so real latency figures,
monitoring, the click's level, a MIDI keyboard, switching device while the engine runs (`scanForDevices` on a
live ASIO driver) and the punch's half-second post-roll are all unheard.

Left:

1. **The owner records something**: a guitar or voice pass round a loop, a punch, and a keyboard part. Expect the
   latency to need `record_offset_ms` (clap against the click, read the offset off the clip).
2. Small things seen on the way: input monitoring through the engine needs the device at the project's rate.
   Done 2026-11-17: every new pass carries `Clip.rec` ("<stamp>/<round>"), so a group comp follows MIDI tracks
   too, matched by the time round (a round the keyboard sat out is skipped; old clips without it are left alone,
   old audio still matched by file name). A punch with the loop on (and the loop region over it) is a pass each
   time round, kept only between the punch points, until stopped (PUNCH with LOOP on in the Desk); without the
   loop it is still one pass that stops by itself. No engine change.

### Stage 5: picture and game (first cut 2026-11-16, PR #10; second cut 2026-11-17, branch `picture-2`, not committed)

Stage 4 was skipped at first at the owner's word and built the day after; nothing here depends on it.

The one idea: **the picture lives in seconds, the music in beats.** `Project.picture["start"]` is the song time at
which the video's first frame plays, and a hit is a moment of the picture (`Project.hits`: `{"t": picture seconds,
"name" [, "soft"]}`). So a tempo change moves the bars under the picture and never the hits. With no video, picture
time is song time, so a game cue can carry hits too. Both fields are left out of `project.json` when empty, and both
are `form` in a take (whole-value: two takes that both edit the cue sheet conflict).

Built (`src/tunetrack/picture.py`, `web/picture.js`, `tests/test_picture.py`):

- **The video.** `picture(file=...)` copies it to `<session>/picture/` (takes share it), probes it with ffprobe
  (duration, frame rate, size, codec, sound, start timecode) and makes a 720p H.264 proxy beside it when the browser
  could not play the original (ProRes, HEVC, over 1080p). `start=` moves the first frame; an image file becomes a
  screenshot in `brief.stills` instead.
- **Reading it** (`picture.scan`, once per file, kept in `<name>.scan.json`): cuts from ffmpeg's scene score at
  320 px (scores from 0.08 up are kept, so `threshold=` needs no second pass; default 0.3), the production sound's
  level twice a second and its sudden loud moments, and a strip of up to 120 thumbnails for the Desk. `picture()`
  answers with cuts as `[seconds, bar:beat]`, `sound.loud` spans and `sound.peaks`.
- **Seeing it.** `picture_frames(at="cuts" | "hits" | "stills" | [times])` returns one contact sheet, each frame
  labelled with number, timecode and bar:beat, as MCP image content. A launched agent gets the image without the
  path. **Not checked: which models in use read an image in a tool answer** (the old worry from `analyze()`); a
  model that cannot will spot from cuts and sound alone, or fail the run.
- **Hits and tempo.** `hits(add/remove/clear)` takes seconds, `m:ss.s` or `HH:MM:SS:FF` (from the file's start
  timecode; non-drop) and answers each hit with `at`, `off_ms` and `on` (within half a frame of a beat or bar).
  `tempo_fit()` lists the five steady tempos that catch the hits best (soft hits count a third);
  `tempo_fit(mode="map")` nudges the tempo between hard hits, by at most `bend` percent, so each lands exactly on a
  beat or bar, and names the ones it cannot reach. Nothing is written without `apply=True`. `project_info` lists
  the hits, so every seat sees them.
- **Delivery.** `render(out="cue.mp4")` (.mov, .webm) renders the mix one-shot and puts it under the video, lined up
  by `start`; the video stream is copied when it is H.264.
- **Seats.** Spotting has `picture`, `picture_frames`, `hits`, `tempo_fit` and a craft text that says the order;
  the Producer can look (`picture`, `picture_frames`) and is told that with a picture the tempo is fitted before any
  part is written; the Composer's craft says what a hit asks for. 74 tools.
- **The Desk.** A PICTURE lane under the chord track (film strip, cut ticks, hits with their miss in ms or a green
  mark when exact; hit lines run down through the tracks) and a video window that follows the playhead, preview or
  LIVE: it runs by itself while the transport plays and is pulled back past 120 ms of drift (measured 26 ms);
  stopped, it shows the frame under the playhead. `+ Pic` sets the picture (a typed path: a page cannot learn a
  file's path), double-click the lane or `H` marks a hit (while playing it does not stop to ask), right-click
  renames, softens, removes, or puts the first frame there, `Fit…` lists tempos with the miss per hit and applies
  one steady or exact. GUIDE plays the video's own sound, off by default and never in a render. `/api/picture`
  serves the video with Range requests (seeking needs them).

Checked in the browser on a synthetic 20 s video (scratch library): the lane, scrub, play and stop, past the end,
a hit by key, the fit dialog, an exact map applied. 11 tests (337 in all pass); the video ones skip without ffmpeg.

Second cut (2026-11-17, branch `picture-2`):

- **The Spotting seat's bench, CUES** (`bench._picture`, `studio.js workPicture`): the picture's timeline (strip,
  cuts, loud production sound, bars, hits with their miss), the cue sheet with a frame per hit (`/api/picture
  ?kind=frame&t=&w=`, cut once into `picture/frames/` and cached by the browser for good), hits the take added
  (NEW) or removed, the cuts and the stills. Read-only and polled like the other benches: it reads the scan file,
  never ffmpeg. Stills (`kind=still&n=`) also show on the Desk's Brief panel, each with × to take it out
  (`picture(remove_still=n)`).
- **Dragging in the picture lane** (`picture.js`): a hit moves frame by frame and the video window shows the frame
  it is on; the picture's first frame (its left edge, or Shift anywhere on it) slides the whole picture against
  the music, onto the grid or anywhere with Alt, before the music too. One `hits` / `picture` call on release;
  Escape cancels.
- **Tempo changes on the ruler**: a cyan tick at each and its bpm along the bottom where it fits; right-click
  adds one on a beat, removes the one under the pointer, or clears them all.
- **The guide through the engine**: on LIVE the video is muted and `live_guide(db)` puts the picture's sound
  (`picture.guide_stem`: the video's audio at the song's rate, placed by `start`, cached) on a strip of its own
  (`live.GUIDE`, `"out": "direct"`: the engine links it past the master to the output, so the master's inserts and
  fader leave it alone and the graph lines it up with the master's latency). The GUIDE level sets it, for as long as
  the video window is open; `livehost` keeps the level across takes and engine restarts. Offline renders never ask
  for it.
- **Drop-frame timecode** (29.97 / 59.94): `probe` notes it from the file (";" in its timecode, or none at all),
  `picture(drop_frame=)` switches it, and every timecode read or written (hit rows, sheets, typed times, the
  video window) counts it. Typing "HH:MM:SS;FF" reads as drop-frame on its own.
- **A free start for the steady fit**: `tempo_fit(free_start=True)` lets the picture slide by under a beat
  (weighted circular mean of where the hits fall in a beat; a picture at or after the music is never pushed before
  it). Each candidate gives `start` and `shift_ms`; apply writes both. The Fit dialog's MOVE THE PICTURE TOO.
- **Hits merged one by one in takes** (`takes._Merge.hits`): a hit is the frame it marks, so two seats adding
  different hits keep both, a moved hit is the old frame gone and a new one there, and only one frame changed two
  ways (or changed and removed, or two hits added within half a frame) is a conflict. `take_diff` lists each hit
  added, removed or changed.

Checked: 368 tests pass (9 new). In the browser on the scratch library: a hit and the picture dragged (on the grid
and off it with Alt), the ruler's tempo menu, the Fit dialog with a free start, the CUES bench and its frame and
still endpoints (bad input refused), and LIVE with no device: the guide at -6 dB on a `direct` strip, the video
muted, off again when the window closed. The engine test pulls the guide with the master at -40 dB: heard at
-6 dB, in time with its stem, silent when turned off. Not checked: anything drawn (the pane would not take
screenshots that day), and GUIDE through the SSL 2.

Left:

1. **The owner's eyes on it with a real video**, and one real spotting run (Spotting on a model that reads images).
   GUIDE on LIVE through the SSL 2.
2. The game side: an agent reading or playing the game itself.

### Stage 6: polish

Desktop packaging, movable rack modules, voice talkback, watched plugin folders with auto-scan and a gear
browser that auditions live, genre style sheets as per-seat skills.

First cut built 2026-11-17 and merged in PR #12 (458 tests). The owner tried it the same day: the Start menu
shortcut works, GEAR works, the rack rearranges. Their asks: an icon and favicon, GEAR separated by company and
effect type, the cable view, and a big graphical update ("looks like it was made by a child AI"), above all the
Desk, with toolbar keys that stay put between views and a real mixer. They tested Cyber Astra and Nexaro (both
installed for their user) as display fonts. All of that is the second cut, below the first cut's notes.

- **Movable rack modules** (`studio.js` "movable modules" section; drag a unit by its ears, fold it to 1U, a LAYOUT
  menu with hide-empty-optional, fold all, side left/right and reset; the bays swap and resize). It is saved
  through `server.ui_prefs` (`<library>/ui.json`, key `studio_layout`), so every browser and the app share one
  layout. Checked in the browser (pointer events): a unit dragged below another, a fold (101 to 28 px), both kept
  across a reload, hide-empty, side left, the column grip (380 to 440 px, double-click back), the bay split, the
  bays swapped by their headers, reset. Below 1180 px the grips hide and the column stacks, as designed.
  **Voice talkback** (`web/voice.js`): hold TALK or the backquote key to talk; the
  browser's own speech service (Microsoft's in Edge, Google's in Chrome) turns it into text. SEND ON RELEASE, and
  READ ALOUD, which speaks new messages to you with a voice per seat. Its hook is one line in `studio.js` `ingest`.
- **Gear** (`gear.py`, `web/gear.js`, `tests/test_gear.py`, 36 tests). `catalog()` lists every instrument and
  effect, marking items new since `<library>/gear.json` (the first look counts everything installed as seen). The
  watcher (`start_watch`, started by `server.main`, every 15 s) scans a new VST3 file once its files stop changing;
  `gear_folders` adds or removes watched folders, `gear_rescan` scans on request (with `retry_failed`). `audition`
  plays the gear on the live engine in a loop, in the open project's key and tempo, from
  `<library>/audition-live/`, and arms an instrument for the keyboards; without LIVE it renders a short file. An
  effect is heard on a bus that a built-in e-piano and drums play through. `livehost.state()` carries `audition`
  while the engine plays it.
  The **drawer** opens from the header's GEAR key (its lamp and count say how many are new; the lamp pulses while
  scanning) over either room: a VFD search over name, maker and tags, ALL / INSTRUMENTS / EFFECTS and a source
  filter; sections (Just arrived with MARK SEEN, saved sounds and SFZ grouped by maker or library, folded when
  long, plug-ins, built-ins); the chosen item on a face plate with what it is, its notes and tags, a phrase menu,
  AUDITION (· LIVE when LIVE is on; Enter, Space or a double-click; STOP), and USE: an instrument goes on any
  instrument track or a new track, an effect on any track, the master or a new bus, in whatever the Desk shows.
  FOLDERS lists the watched VST3 and sample folders (typed paths), RESCAN NOW, failed scans with RETRY ALL, what
  was found lately. A VFD strip along the bottom says what the watcher is doing. Closing the drawer stops a live
  audition and points the engine back at the Desk's project (`gear_audition_stop(take)`). The Desk ignores an
  audition: its playhead, play key, meters, the console's meters and the R buttons stay out of it, Space plays
  the Desk (taking the engine back), and the tag reads `LIVE · GEAR AUDITION`.
  Fixed on the way: `gear_seen(ids)` before the first look marked everything else new; `gear_folders(remove=)`
  did not expand `~`; the watcher rewrote `gear.json` every 15 s.
- **Genre style sheets** (`styles.py`, `skill/styles/*.md`, `tests/test_styles.py`). Thirty-nine sheets: chiptune, lofi,
  orchestral, epic (hybrid battle), synthwave, cozy, ambient, horror, electronic, playful, rock, metal, jazz,
  hiphop, celtic, western, eastasian, funk, pop, latin, reggae, blues, anime (the last thirteen
  added 2026-11-29); since 2026-12-26 house, techno, trance, dnb, dubstep, ukgarage and idm (split from electronic,
  which stays for EDM and general cues), folk, triphop, dreampop, industrial, nordic, balkan, middleeastern, indian and
  afro, with ambient, horror, playful, cozy and synthwave deepened. A test checks that the synths, kits, effects and
  rhythms a sheet names exist. Since the same day built-in synths follow cc("bend") too, two semitones each way
  (`tests/test_synth_bend.py`), and the sheets say so. Each has a front matter
  (title, the genre words that pick it, one line about it) and a few lines per seat. `briefs.system(style=)` adds
  the seat's section after its craft text; the floor reads the session's style at each launch (`Floor._style`).
  Since 2026-12-26 a session has a main style and may have a second one to borrow from (`styles.blend`):
  `brief.style` and `brief.style2` when set (a sheet's name, "none" for no sheet, "auto" to clear), else the words of
  `brief.genre`. The last genre word of the first phrase is the main one ("orchestral rock with electronic" is rock,
  then orchestral); moods and places ("dark", "space") never outvote a genre, and a genre no sheet fits gets none
  ("barbershop"). Front matter: `match`, `loose`, `setting`, `leads` (see `styles.py`). Each seat reads
  its section of both, the main one winning; render's band warnings take the wider limit of the two; `balance()`
  goes by the main one. `project_set` answers with `style_sheets`. Not yet used in a real crew run.
  The Producer's craft lists the names and says to set it while planning; the BRIEF dialog and the Desk's Brief
  panel have a STYLE menu (`styles.style_list`). A test keeps every section to the tools its seat has. The Mix
  craft's stale "EQ cannot be automated" now points at `automation(device=)`.
- **Desktop app** (`desktop.py`, `tests/test_desktop.py`; built by an Opus subagent, reviewed). `tunetrack app
  [project]` starts the server in app mode and opens Edge (else Chrome) with `--app` on its own profile in
  `<library>/app-profile/`; without either it opens a normal tab and says so. In app mode the server counts pages
  by their `/api/events` stream and quits 90 s after the last one closed (120 s if none ever came), never while a
  hosted crew is running or the engine is recording. `tunetrack app --shortcut` writes a Start menu shortcut
  (pythonw, so no console window). An already-running `tunetrack ui` server is reused and never quits by itself.

Checked in the browser on a scratch library (`output/_preview/gear_check.py`, port 7395: the owner's plugin
registry and patches copied in, their SFZ folder listed in place, an engine with no device, one SFZ arriving after
the first look, one failed plugin): 1,023 items in their sections, the NEW count on the key and MARK SEEN, search
and filters, an offline audition that plays and stops, a live audition looping on the engine with the Desk's
transport, meters and R buttons left alone, the Desk's play taking the engine back, closing the drawer stopping
the audition, USE making a new track and putting an effect on the selected track, folders added, refused and
removed, RESCAN, and both STYLE menus. No console errors.

Not checked: anything heard (the engine had no device), the drawer at phone width, a real plugin arriving while
the watcher runs, the shortcut and the app window themselves (not run from Claude's tools: AppData writes are
virtualised there), voice talkback (needs a microphone and the browser's speech service).

**Second cut (2026-11-17, uncommitted on `main`): the redesign.**

- **The shell** (`index.html`, `style.css`, `shell.js`). One top bar that is the same in every room and never
  wraps: project and undo on the left; transport (SVG keys), a caret with the recording options (CLICK, PUNCH,
  count-in, quantise), LIVE, the position readout and BPM / KEY / SIG in the middle; the crew, NEEDS YOU, GEAR and
  EXPORT on the right. Keys that need LIVE are greyed out, never hidden, so nothing moves. Narrow windows drop
  labels in steps (1540, 1400, 1260 px). Rooms are a rail on the left (STUDIO, DESK, MIX, CABLES, SETUP at the
  foot); each room's own tools are a bar along its top (the Desk's: take, SNAP, KEYS). A status bar holds the
  status line, the render state and the engine readout. `/?room=mix` (and `&tab=mixer`) opens a room.
- **The look**: new tokens (graphite surfaces, hairline borders, one amber accent, VFD readouts), crisper keys,
  segmented groups, restyled rack, bays, tickets, modals, menus and the gear drawer. The Desk's canvases share a
  palette (`CV` in app.js): rounded clips with a title band, phrase shading, beat lines, a ruler with the loop on
  top, section flags and bar numbers that do not collide, a VFD chord lane, a piano roll with real keys and
  rounded notes, a velocity lane with stems, a centred empty state.
- **Fonts** (SETUP): a font per role, each a CSS variable: Labels (`--legend`), Text (`--ui`), Displays
  (`--screen`: rack screens, playhead; defaults to Numbers) and Numbers (`--mono`, also the canvases' labels), plus
  label spacing, width and capitals. The pickers list the fonts installed on this computer (`font_list` reads the
  Windows font registry; the page keeps the ones it can draw): font files are never in the repo (the repo is
  public). The choice is `fonts` in ui_prefs (the old `display_font` is carried over), so the app window and every
  browser agree.
- **Icon**: `web/icon.svg` (favicon) and `web/icon.ico` (16 to 256 px); `desktop.make_shortcut` sets it.
- **The console** (`console.js`, `console.css`): one component for the MIX room (full height), the Desk's Mixer
  tab (compact: pan, fader, M/S; a strip's summary opens it in MIX) and the Mix seat's bench (take ghosts). It
  draws `seat_bench("mix")` for what the Desk is editing. Strips: colour cap, inserts with an in/out lamp, sends
  with a level bar, output, a pan knob, a long fader on a dB scale beside a stereo meter with peak hold and a clip
  lamp, readouts, M/S, a name plate; insert and send sections are as tall on every strip so the faders line up;
  buses after a BUSES divider; the master pinned on the right with band balance, LUFS and true peak. An effect's
  settings open on the right in MIX. The old Desk mixer (`renderMixer`) and studio.js's `workConsole` body are gone.
  **Rebuilt 2026-12-25** (uncommitted): `consolefx.js` (curves, dials, graphs; the curves are the built-in effects' own
  filters, within 0.13 dB of what they do to an impulse), `consolecentre.js` (VU and phase meters, loudness, scenes,
  control room) and `console.js` (strips, the insert rack, the CHANNEL page). Inserts move by drag or Alt+arrows
  (`fx_move`: within a strip, to another, to the master, or a copy). The INPUT section is a `builtin:input` effect in
  the chain, added first when one of its controls is first touched; the rack leaves it out but its place counts. New in
  the model: `solo_safe`, `group` (A to H, moved by the page), `pre` on a send, `Project.scenes` (`mix_scene`,
  `mixdesk.py`). The engine reports gain reduction per insert and the mix's rms and correlation, and its MonitorNode
  does level, dim and mono after the master, so a render never has them. A page rendering without LIVE does the same
  through `MON` in `app.js`. Low windows drop INPUT, then SCREENS, then SENDS, so the faders keep their travel.
- **Physics and maths inserts** (2026-12-25, uncommitted): 17 built-in effects in `src/tunetrack/inserts.py` (README has the
  list, the file's head the house rules). Each setting's default, range, unit and knob travel sit in one table that feeds
  `synths.FX`, `FX_RANGES`, the console's knobs and GEAR's types; `consolefx.js` draws each. Clocked ones get the beat from
  `live._clock_lanes`; the DawDreamer fallback counts from the project's tempo and ignores tempo changes. Both engines agree to
  -85 dB or better (`riser` -44: free-running oscillators). `tests/test_inserts.py`.
- **Drum kits** (2026-12-25, uncommitted): `drumsynth.py` (the voices, numpy), `drumbook.py` (209 sounds and 53 kits as
  data: add or tune a sound here only), `drumkits.py` (kits, mixing, saved kits, cache). A sound is rendered once per dial
  setting into `library/drums/samples`, a generated `.sfz` in `library/drums/kits` maps it, and the ordinary sampler plays it,
  so the engine needed no change. `Device(type="kit"|"drum")`. A saved kit is written out into the song when it is put on a
  track, so deleting it breaks nothing. The Faust `synth:drums` is hidden but still plays in old songs; the string
  `"synth:drums"` on a new track means `kit:909`. The sheet is `web/drums.js`. A kit is split like
  MODO: its output tracks are Kick, Snare, Clap, Hat, Toms, Cymbals and Perc (`drumkits.GROUPS`). There is no plugin
  with outputs behind them: `engine.strip_track` makes each one an ordinary instrument track with the kit's pieces and
  notes of its group, so both players and the cache need nothing special (a hat edit renders only the hat). The kit's
  own strip plays the groups that have no track. Splitting an existing kit moves its inserts, fader and sends to the bus. `tests/test_drumkits.py`.
- **GEAR grouping** (built by an Opus subagent, reviewed): a GROUP BY switch, MAKER or TYPE (TYPE by default for
  EFFECTS); `gear.catalog()` items carry `maker` and `type` (VST3 sub-categories when a scan stores them, else
  name and tag keywords). 59 gear tests.
- **CABLES room** (`cables.js`, `cables.css`; built by an Opus subagent, reviewed): columns INPUTS, TRACKS,
  BUSES (a bus feeding a bus gets its own column), MASTER, OUTPUT; cables in the source's colour, sends dashed with
  their level, sidechain keys cyan; drag OUT or SEND onto a bus or the master to route, click a cable for levels or
  to remove it; animated flow while LIVE plays.
- **Task cables on the rack** (`crewlinks.js`, `crewlinks.css`, asked for by the owner 2026-11-17): a patch gutter
  beside the rack (it moves to the other side with the side column) and a jack on each unit's ear. One cable per
  open task, from whoever handed it out (the board's `by`) to the seat doing it; several tasks between two seats
  share a cable with a count. Colour is the task's state (queued dim cyan, working cyan, handed in green, waiting
  on you red). A new cable draws itself in; a closed one fades out. A task from You comes in over the gutter's
  outer edge. A cable nests outside the shorter cables it spans, so cables don't cross. Live events only (not the
  replayed history): talkback runs an amber light along the two seats' cable, or along a faint dashed cable for
  the moment when they share no task; a take handed in or accepted is a green box; a Needs You question goes out
  over the edge with a red light and flashes that bay; a message to everyone flashes every jack. Click a cable to
  open that seat on its tasks. With reduced motion, jacks flash and nothing moves. Checked on a scratch crew
  (`output/_preview/links_check.py` port 7393, then `links_drive.py` makes them talk): every pulse kind, the
  plug-in and unplug, fold, an open bench, the side column on the left, the click. While the pane is hidden the page
  paints no frames, so lights wait until it shows.

Checked in the browser on a scratch project (`output/_preview/ui_check.py`, port 7392, no audio device): every
room at 1600 px, the top bar fitting, a fader drag and mute saving, an effect's panel opening on the right, the pan
knob saving, the record options, the font menu finding both installed fonts and saving the choice. Screenshots by
headless Edge (`--timeout` at 11 s or more: the console's first read lands after the page). Not checked: the cable
drags by hand, anything heard, the app window itself.

**A person's review** (2026-11-18, uncommitted). The owner sat in Review on What Am I Thinking, listened after the
mix and had nowhere to put the review: the task card offered only MARK DONE (one line in a prompt) and nothing
reached the Producer. Built: `review.py` and the review sheet (section 4: code map and UI). How the findings travel,
and why:
- One task per seat holding all its findings, not one per finding: each task is a run and an audition.
- Mix's task waits on the other seats' and the Producer's from the same review: a mix made before notes change is
  made twice.
- "Producer decides" is the default FOR when a Producer is seated, since the owner thinks of a review as going back
  to the Producer; naming a seat skips that run. A note with no findings goes to the Producer.
- `studio._review_links`: while the Producer works on its review task (`from_review`), every task it adds, or
  rewrites with `task_update(detail=)`, is added to the depends of the queued tasks that wait on its task (Mix's
  fixes, the second listen), unless that would make a cycle. The Producer is told so in its task and sets no
  depends itself (`task_update` replaces the whole list, which an agent gets wrong).
- The second listen (`recheck`) waits on every fix task and opens on the sheet with the earlier findings to tick.
- Also: the seat lamp said YOUR MOVE for a person's task that was still waiting on other tasks; it now says WAITS ON.
  `bench._form` carries `tempo_changes`, so the sheet maps time to bars by the session's own tempo map.
Checked in the browser on a scratch copy of that crew (`output/_preview/review_check.py`, port 7391, no audio
device, no crew launched): drag across bars 17-24 made a finding there; typing, tracks and FOR saved and survived a
reload; clicking bar 5 played from bar 5 with the readout, section and playhead following; M noted bar 12 while it
played; Esc then Space stopped it; SEND filed R1, closed the review task, gave Composer T3 and Mix T4 (after T3), and
queued the second listen T5 after both; marking T3 and T4 done opened T5 with FIXED / STILL OFF; narrow widths
stack the measurements under the sheet. 14 tests in `tests/test_review.py`. Not checked: a real crew acting on a
review, anything heard.

**Fixes from the What Am I Thinking session review** (2026-11-18, uncommitted). A Haiku read of the logs said the
cue was passed as ready with bar 32 silent and a fading ending. Wrong: it measured tk11's copy. The session at rev 41
had both fixes (bar 32 -17 LUFS, the ending rising to -10). What really went wrong: Mix's tk11 was cut at rev 39 in
the 2 s before T29 got its depends on T28, and the resumed run mixed and summarised that stale copy. Built:
- `crew/floor._launch` syncs a reused open take; `takes._catch_up` on `take_submit` syncs a take whose session
  moved and sends an agent seat back once to listen (a person's take is synced and handed in); `take_accept` onto a
  newer rev returns `listen` (re-listen before passing it).
- `review.review_check` (on picking IT'S READY: silent bars, an ending falling > 3 LU under the 8 bars before, each
  earlier finding's bars beside their neighbours, takes not in) and `review.finalize` (a ready verdict with nothing
  left for the crew renders `renders/<name>_final.wav` + `.json` in a background thread and files a "final" report;
  `final_status` for the sheet's banner).
- `listening.verify_track` hears each note for its own length (at least 0.3 s): a humanised pickup 22 ms before a
  barline read as "notes but no sound" and cost a run and an empty take (tk9).
- Subagents: standalone `!f` in TTN; clearer `sfz_info` / `audition` / `automation` (master) / `cc` errors;
  scorecard counts rejected takes and shows `$x/take` or `$x/task`; `cleanup.py` + MCP tool `cleanup` (prunes
  cache renders no live project uses; dry run on that session: 5.2 GB of 5.3 GB). 511 tests.
Not checked in the browser: the sheet's MEASURED NOW block and final-mix banner.

**Sign-off and Co-Producer** (2026-11-18, uncommitted). The owner asked for more say: to hear and confirm a seat's
work before it goes on (e.g. Sound's instruments before the Producer), to change it themselves, or to send it back
with notes; to be Co-Producer; and one clear place for whatever needs them. Agreed design and what was built:
- **SIGN OFF, one switch per seat** (board seat field `signoff`, `signoff.seat_signoff`, also in `seat_assign`, the
  seat picker, SETUP and a key on every rack unit). On a seat that makes takes: its agent's hand-in stops at the user
  first (stage `signoff`: PASS TO PRODUCER with a note, SEND BACK, ACCEPT, which skips the Producer's run, or
  DISCARD). Turning it on for a seat that works on the session moves it to takes. A person's own take has no stop.
- **Co-Producer = SIGN OFF on the Producer**, not a stop on every seat: the Producer's own calls already cover each
  seat's work, so the user hears each take once, with the verdict attached. `takes.take_accept / take_reject /
  take_discard` by the Producer record a `proposal` on the take and put up stage `confirm` (CONFIRM, OVERRULE: send it
  back or accept instead, ASK AGAIN: a new audition task with the user's note). The audition task closes as
  "accept proposed, waiting on the user", so the Producer's run ends normally (`_undecided` treats a proposal as
  decided). A clash is answered before anything is held. A take the user already passed is accepted straight away.
- **Plans**: tasks a signed-off Producer or Review adds (`task_add`) are `held` ("plan") and `_ready` skips them;
  `signoff.gather_plans` (each floor tick) puts them up as one stage `plan` item once that seat's run is over and it
  has no ready task (an outside app: 3 s after its last task). The item carries what the Producer's run changed on
  the session itself (live, undoable, not held). APPROVE releases them; SEND BACK keeps them held and gives the
  Producer "Revise your plan", whose new tasks join the next plan item. The user can edit, drop and add tasks in the
  plan (`task_add(plan=)`).
- **Versions to choose from**: a seat (`options` 2 or 3, SETUP) or one task (`task_update(options=)`, or "two
  versions next time" when sending back) asks an agent seat for several takes; the brief says how (`briefs.OPTIONS`).
  The floor holds those hand-ins until the run is over, then stage `choose`: KEEP one (the rest are discarded; the kept
  one goes to the Producer, or is accepted when there is none) or NONE OF THESE (the first goes back, the rest go).
- **Presets and away**: `signoff.crew_involve` (HANDS OFF, CO-PRODUCER, EVERY HAND-IN; the board says which, or
  `custom`) and `signoff.away_set` (a stop that waited N minutes goes through as if its switch were off; a choice
  between versions and a hand-in with no Producer agent still wait). The top bar's INVOLVE key opens both.
- **The Needs You sheet** (`web/needs.js`, `needs.css`): full-width sheet from the NEEDS YOU key or any row of the
  room's bay (now compact rows, each headed with what it needs: LISTEN & SIGN OFF, CONFIRM, APPROVE PLAN, CHOOSE,
  ANSWER, UNBLOCK). The workspace is the take as its seat's bench draws it (Sound: slots with was/now, a phrase per
  sound, CHANGE… swaps an instrument in the take from the device browser inline; note seats: the roll; Mix: the
  console, editable), the Producer's verdict, A/B, OPEN ON DESK, and the take's diff; a plan as editable rows; the
  versions side by side. Questions and blockers use `ticketEl` (the old ticket) flat in the workspace. `studio.js`
  hands its helpers over as `window.TTStudio` (it is one closure). What the user changes in a take after its hand-in
  (`handed.json`, `signoff.your_changes`) is told to the Producer when they pass it.
- One line each in the briefs (`CO_AUDITION`, `CO_PLAN`, Review's), nothing for a signed-off seat itself.
22 tests in `tests/test_signoff.py`, scripted agents. Checked in the browser (`output/_preview/signoff_check.py`,
port 7390, no device, no crew launched): every kind of item renders; CHANGE swapped Pads in tk1 and PASS told the
Producer "They changed: Pads: instrument synth:pad -> synth:dark_pad"; a plan edit, an added task and APPROVE
released all three; KEEP B discarded A and sent B to the Producer; ASK AGAIN without a note is refused; presets and
AWAY switch the rack keys and the top bar. Not checked: a real crew through these stops, anything heard.

**Songs that grow** (2026-11-18, uncommitted). The owner found songs stuck at about four parts and short: the
Producer planned the smallest cast and form, and nothing asked for more. Now: `brief.length` (s or m:ss) and
`brief.size` (small / medium / full, typical part counts in `craft.PRODUCER`, not limits) size the plan, with a
`brief.arrangement` map of which parts enter and leave per section (Brief tab fields for all three). Composer,
Arranger and Rhythm may add a part their bars need (`craft.GROW`, the one exception to "stay in your task's
tracks"); when the take is accepted, `studio.new_parts_to_sound` puts the new instrument tracks on Sound's queued
task, or a new Sound task that queued Mix tasks wait for (`take_accept` reports it as `new_parts`). Prompt budget
raised to 14,000 for the Producer (owner OK'd). `tests/test_new_parts.py`. Not tried with a real crew yet.
`test_signoff.py::test_a_plan_sent_back_is_revised_and_comes_back_as_one` is flaky (about 1 in 3 runs).

**The Drive fixes** (2026-11-22, branch `the-drive-fixes`, not committed; plan in `docs/THE_DRIVE_FIXES.md`). The
crew test's mix came out wrong through tool bugs, not the seats. Pan 1 < |x| <= 100 is read as percent, beyond
raises; built-in effect/synth settings are checked by name and range when set (`synths.FX_RANGES`,
`api._check_builtin`); `api.mix_problems` finds tracks a render would drop, and `take_submit`/`take_accept` refuse
them; render puts "TRACK MISSING FROM THE MIX" first; an export of the session returns `delivery` (length vs brief,
loop, parts present, L/R, tail, seam). Flow: `needs_you` only through `ask_human` (the floor requeues a stuck one);
talkback reaches a stuck seat; the user's sign-off note goes with a return; `kickoff` stores `brief.request` and every
task names it; `project_set` names each bad field and changes nothing; the user's accept of the last take gets a
Producer "Final listen" task (two floor/signoff tests now expect that run). Tools: quoted strings and "none"/"null"
are tidied in `mcp_server.tool`; a bare end bar is inclusive in score/notes_read/listen; a beat past the bar raises;
run logs get a timestamp; a run silent 10 minutes shows QUIET; scorecard counts only ask_human asks and tool errors
(floor logs `tool_errors` on the end event); seats lose `project_list`. `tests/test_drive_fixes.py`,
`tests/test_drive_fixes_c.py`; 590 pass. Part D (repairing The Drive itself) waits for the owner.

**Hands-on at a sign-off** (2026-11-23, same branch, uncommitted). The owner wanted to go hands-on with any signed-off
seat's work and found the Needs You answers unclear ("A · SESSION", "B · TK3"). Now: A/B keys read "▶ THE SONG NOW" /
"▶ WITH TKn" everywhere; each answer has a line under it saying what it does (`needs.js` `explain`); a take item has
OR GO HANDS-ON: EDIT <SEAT>'S TAKE (the Desk opens their take; its take bar says WAITING ON YOUR SIGN-OFF and the go
key is SIGN OFF…, back to that item, instead of HAND IN) or START FROM THE ORIGINAL (`signoff.your_version`: a take of
the user's from the song as it is, `replaces` + `for_task` on its meta; CONTINUE picks it up again). WHAT YOU CHANGED
SINCE IT WAS HANDED IN lists `signoff.take_yours`. Any take of the user's goes through the Desk's HAND OVER sheet
(`signoff.hand_over`): TO THE PRODUCER (routed at once, even with the crew stopped; optional seats the Producer should
have check it, said in the audition note; signed, so Co-Producer does not stop the user on their own take) or INTO
THE SONG NOW. Handing over a version that replaces a seat's take takes over its task and discards theirs (its stop
closes with it). `tests/test_hands_on.py`. Checked in the browser (`output/_preview/handson_check.py`, port 7389): both
paths, the sheet, the tags. Not tried by the owner or with a real crew.

**Guitar tab** (2026-11-29, uncommitted on `main`). The owner wanted MIDI parts as guitar tab to play or record on
their guitar. The Desk's bottom panel has a TAB tab (`web/tab.js`/`.css`): parts are added from a MIDI clip's or
track's right-click (Guitar tab) or + PART, listed as chips (× removes; click: octave up/down/fit), each drawn as its
own staff on the song's timeline with bar numbers and the chord track above, the playhead, notes sounding now lit,
hand-position marks (5fr) and FOLLOW scrolling while playing; click sets the playhead, Ctrl+wheel zooms. TUNING
(standard, drop D, E♭, D, drop C, DADGAD, open G/D, 7-string, 4/5-string bass), CAPO, COMBINE (all parts on one
guitar) and COPY TEXT (plain-text tab). Picking an audio track with the piano roll in front brings the tab up; picking
a MIDI track puts the roll back if the switch was automatic. Choices are kept per project in the browser, not in the
song. The fretting is `tab.py` (`api.guitar_tab`, UI-only, no MCP tool): a Viterbi over (fingering, hand position)
per note group: stretch, skipped strings, position, shifts (cheaper with more time) and cutting off ringing strings;
out-of-reach parts move by octaves (whole part, then note by note, shown purple). `tests/test_tab.py`. Checked in the
browser (`output/_preview/tab_check.py`, port 7389). Not tried by the owner.

**Desk edit tools (2026-11-30, uncommitted).** The owner asked for the editing tools of a professional DAW. Built:
a tool palette on the Desk bar with Cubase's keys (1 pointer, 3 scissors, 4 glue, 5 eraser, 7 mute, 8 pencil), multi-
clip picking (Ctrl/Shift-click, box on empty lane space; moves, Alt-copies, deletes, mutes as one undo step), left-edge
trim (audio offset follows), audio fade-in/out knobs and a volume knob along a clip's top edge (fades drawn), Q
quantize with a settings pop (grid, strength, swing, lengths, hit sensitivity): MIDI notes go to the song's grid;
audio was first cut at its hits and each slice moved (replaced the same day by hit markers, below; spectral-flux
onsets, numpy, are still used to find the hits and by "Cut at hits").
Alt+X split at playhead, G glue, M mute, Ctrl+C/V clips (by offset) and notes. Auto-punch: `Project.punch` (red flags
on the ruler; I/O at the playhead, Alt-drag, drag a flag, ruler menu); PUNCH records between them (else the loop).
Piano roll: select / draw / erase / split / glue tools, box select without a modifier, double-click adds, FUNCTIONS
menu (quantize starts/lengths, legato, fixed length, overlaps, humanize, velocity, transpose, reverse, select), and the
picked notes survive a save. Code: `clipedit.py` (+ `api.clip_edit` takes a list), `web/tools.js`/`.css`, the canvas
work in `app.js`, `tests/test_clipedit.py`. The agents' `clip_edit` got trim, glue, quantize, slice,
fade (`fade=[in, out]`), gain; `punch` is UI-only (agents don't record). Checked by synthetic events in the pane
(`output/_preview/tools_check.py`, port 7389). Not tried by the owner; not tried with LIVE recording through punch.

**Hit (warp) markers (2026-11-30, uncommitted).** The owner disliked audio quantize cutting clips and asked for
Cubase/Reason-style hit markers that stretch the audio. `Clip.warp = [[file second, beat in clip], ...]` (`warp.py`):
the file runs straight between pins (song seconds for a clip at its own speed, beats for one following the tempo),
at its own speed after the last one. Audio quantize now finds hits, pins each and moves it toward the grid (no cuts);
the first hit moves the clip's start so the audio before it is never stretched. Split, trim, resize, glue, copy and
`stretch(bpm)` keep the markers (a pin is added where an edge cuts a stretched piece). Rendering (`engine._time_stretch`
via `warp.plan`): each piece between pins is stretched by Rubber Band on its own with context either side; the piece
before a hit gets silence after it (not the hit: it smeared a copy in, up to +24 dB before hits) and the crossfade into
a hit is 1 ms, ending 0.25 ms before it; other seams use a correlation-compensated crossfade (dips on a held tone at
±40 ms moves went 0.9 → 0.35 dB). Stretched pieces are cached in memory, so moving one marker stretches two pieces
(~0.13 s). Measured on a sampled kit played ±30 ms loose (`output/_preview/warp_real.py`): hits land 0.6 ms off the
grid on average, attacks within 0.9 dB (worst 2.4) of the same pattern played on the grid. Desk (`web/warp.js`):
markers along an audio clip's bottom edge, drag (grid; Alt free) with the waveform following, click to add,
Shift-click / double-click to remove, the stretch shown amber past ±15% and red past ±40%; clip menu: find markers,
clear them, remove one. Agents: `clip_edit` quantize on audio, `unwarp`. Not heard by the owner yet.

Left:

1. **The owner's look** at the redesign, and their font pick (SETUP). Run `tunetrack app --shortcut` again from
   their own terminal so the Start menu entry gets the new icon.
2. Desktop packaging beyond the app window (an installer, a tray icon) only if the owner wants it.
3. The crew's "workflow" cable view (seats, tasks, takes) was not built; only the audio routing.

---

**Reference tracks (2026-12-25, uncommitted).** `reference.py` measures a recording once (sheet in `<session>/cache/reference-*.json`,
file in `<session>/references/`); `brief.reference_tracks` lists them with what the user lends (`use`: mix, form, groove, key).
`project_info` shows each in a line, `listen()` holds the mix against the `mix` ones, the Brief tab has the card (`web/refs.js`).
The old `brief.reference_file` still counts as a mix reference and becomes a listed one at the first change. Left out because it
scored near chance on the owner's songs: which sections repeat. Not checked on commercial songs.

**Chords and beats of a reference (2026-12-26, uncommitted).** `chordbeat.py` runs two small ONNX models (`src/tunetrack/models/`,
13 MB: beat_this small0 and BTC large, both MIT) with onnxruntime, the optional extra `chords`; the spectra they need are made
in numpy. New use `chords`; the beats also give the tempo, beats a bar and section starts. The cache mark holds whether the reader
is there, so installing it measures again. Tried and left out: splitting stems first (no gain for chords), bass, melody
and note transcription (scored poorly), a penalty for changing chord (no gain).

**Scope (built 2026-11-24, ported 2026-12-26).** `scope.py` measures what the owner's OmniScope app shows, offline: `scope()` for
agents (HEAR seats), its warnings in `listen()`, and the app itself in `web/omniscope/`, opened from the report's Files card
(`web/omniscope-link.js`). A split kit is measured as all its pieces; in the mix each resonance names a piece, not the kit bus.

**Studio room polish (2026-12-25).**

- **Rack faces** (`rack.css`): one grid for every unit; the faces close up by the rack's own width (`rkM`, `rkS` on
  `#units`, set by a ResizeObserver in `studio.js`), since the side column is the user's to size.
- **Three displays per seat** (`screenfx.js`), stepped with the DISPLAY keys left of the glass (or the arrow keys on
  them); the choice is `studio_layout.disp`. `ScreenFX.show / state / io / kick` drive them; the IN and OUT lamps and a
  wavefront on the glass follow `crewlinks.js`. Off with motion off: one still frame each.
- **GEAR** is hidden in the Studio room but keeps its place, so no key moves between rooms.
- **Escape** closes a menu, then a dialog (its Cancel key if it has one), then the sheet, one layer per press.
- **Needs You**: the bay's cards carry the key answers (`TTNeeds.bay`; a note opens in the card, DISCARD asks for a
  second press; the title opens the sheet). The sheet says ALL CLEAR and closes itself after the last item.

## 7. Only the owner can do these

| Needed for | What |
|---|---|
| Claude as a crew agent | Done: the CLI is logged in (`crew detect` says `auth: ok`, and one run worked, 2026-11-13). |
| Stage 3 | Done 2026-11-14: Build Tools, CMake and JUCE 9 are installed. Done 2026-11-16: Smart App Control switched off (it blocked a fresh engine build, and with it LIVE). Left: choose the repo's licence (below). |
| Orchestral palette | `BBC Symphony Orchestra (64 Bit).vst3` is in the VST3 folder as of 2026-11-16 (not scanned or tried yet), but no BBC SO samples were found on C:, D: or F: (2026-11-17): download them in the Spitfire Audio app (installed). LABS is no longer offered by Spitfire (the owner, 2026-11-17). Free orchestra already here: VSCO 2 CE (SFZ, `library/instruments/INSTALLED.md`). Then `tunetrack scan` and capture patches. |
| SFZ in the engine | Done 2026-11-16: sfizz's source is in `engine/third_party/sfizz/`. Left: hear an SFZ track on LIVE (real-time streaming is not checked). |
| Stage 5 | Done: `ffmpeg` 9.0.2 is on PATH. Left: try the picture lane with a real video, and GUIDE on LIVE through the SSL 2 (in time with the picture? loud enough against the music?). |
| Stage 4 | Record through the SSL 2: LIVE on, choose a track's input, R, ●. Say how far off the beat a clap against the click lands (that sets `record_offset_ms`), and whether monitoring through the engine is usable or the interface's direct monitoring is better. Close Cubase first (one ASIO client at a time). |
| Stage 6 | Done 2026-11-17: the shortcut works. Left: run `uv run python -m tunetrack.cli app --shortcut` again in their own terminal (from Claude's tools the Start menu write is virtualised) to get the new icon; look at the redesign and pick a display font (SETUP); try GEAR with LIVE on through the SSL 2. |
| New tools in their own apps | Restart Claude so the MCP server reloads (it runs from this checkout). |

---

## 8. Working rules for this repo

- **Commands from an agent's shell**: `uv run tunetrack ...`, `.venv/Scripts/tunetrack.exe` and now `uv run pytest`
  are blocked there by Windows Application Control. Use `uv run python -m tunetrack.cli <command>` and
  `uv run python -m pytest -q`.
- **Untracking files deletes them on the next merge.** Stage 3.2's commit (58c95f5) took `projects/` and
  `library/crew_history.json` out of git with the files left on disk; merging it into `main`, where they were still
  tracked, made git delete them from the working folder (found 2026-11-16: 14 sessions' `project.json`, 8 audio
  clips, the crew history). Restored the same day with the owner's OK: from `58c95f5^`, and The Lonely Walk from
  its newest `history/` snapshot (rev 39; git had rev 31; its last save after that is lost). All 15 sessions load
  with their audio. Before a commit that untracks files, copy them somewhere outside the repo, and check they are
  still on disk after the merge.
- **Don't commit or push unless the owner asks.** The repo is public (`raffataff/TuneTrack`): no secrets, no
  licensed sample content, and never the owner's email (use the GitHub noreply address already in git config).
- **Don't disturb the owner's open project.** `library/state.json` holds what their editor shows; `project_new`
  and `project_open` change it. For experiments use a folder outside `projects/`, pass `project=` or
  `set_default_project`, and restore the current project afterwards.
- **Live model calls cost the owner money.** Use the `script` runner for tests, free Kilo models or low-effort
  cheap models for live checks, and keep them tiny.
- **Never read credential files** (`~/.codex/auth.json`, Kilo/Claude auth stores) or change the owner's app
  configs (`~/.claude`, `~/.codex`, `~/.config/kilo`).
- **`patch_capture` opens a plugin window on the owner's desktop**: only when they are at the computer.
- **What an agent reads is not written for people.** Tool answers, the board an agent sees, task messages and
  hand-in summaries are read by models and paid for on every later step: keep them to what the reader acts on. The
  owner does not want to be in the loop of everything; what people read is the UI (Needs You, the benches, REPORTS).
  Before adding a field to a tool answer or a line to a brief, ask which agent decision it changes.
- Subagents: brief them with the exact files they may touch, no commits/installs/config changes, a cap on live
  calls; then read their diff and re-run the tests yourself.
- Writing style in code and docs: plain, specific, no filler. Tool docstrings are prompts for other agents:
  say what done looks like.

## 9. Picking up: first ten minutes

```bash
git status --short
```
```bash
uv run python -m pytest -q
```
```bash
uv run python tests/fuzz_merge.py 200
```
```bash
uv run python -m tunetrack.cli crew detect
```

Then read `roles.py`, `studio.py`, `takes.py` and `crew/floor.py` in that order (about 1,700 lines), and
`tests/test_crew_floor.py` for how a session is driven. For the UI, read `web/studio.js` top to bottom (about 820
lines) and the "takes on the desk" part of `web/app.js`, and run it against a scratch library: set `TUNETRACK_HOME` and `TUNETRACK_PROJECTS` to temporary folders
before starting the server, and seat a `script` runner so nothing is spent.

The owner has now used the UI for a full session (2026-11-13) and asked for better Needs You handling, readable
talkback, and agent reviews; all three are built on `desk-takes` and waiting for their reaction. Since then the
short live session on the new briefs is done, and so are three of the known gaps (chord track on the Desk, takes
that miss the session, a run per Needs You answer), and late that night the Mix console's working controls, the
pass count told to Mix with each render, the Claude runner smoke, and the Desk's revision guard. On 2026-11-14 the
owner ran a whole orchestral session on paid Codex models (The Lonely Walk) and asked for less text and fewer
wasted runs: the usage cuts and the rest of the console are built (section 5), and so are per-seat craft text, the
take cleanup command, loose takes handed in by the floor and undecided auditions (all on `main` since PR #5). On
2026-11-16 two live sessions showed agents editing the session from a take by naming it, and duplicate tasks;
both fixed on `crew-usage` (PR #7) and the second seen gone live. Later that day stage 3.2 was built on
`offline-engine`: offline renders go through the engine (section 6, stage 3, item 2). The owner chose ringing synth
releases (`synth_per_sample` off). PR #8 merged it. Later still, stage 3.3 on `engine-lanes`: strips on several
cores, sample-rate conversion, the mono sidechain key, and SFZ through sfizz in the engine (section 6, stage 3,
item 3); then stage 3.4 on the same branch: automation of any device setting, tempo-synced effects, time-stretch
(item 4; 326 tests pass). PR #9 merged both. The same day the session files were found deleted from disk by the merge
(section 8) and restored. Next: the owner's ears on LIVE with lanes and an SFZ track, their ears on the loop-seam
figure (section 5, "Not verified"), a short live crew session on the engine backend, the schema trim (needs one
live run per runner), a whole session with Claude in a seat.

To measure a session's usage: each run's log is `<session>/studio/logs/<task>-<attempt>-<seat>-<yyyymmdd-hhmmss>.jsonl` (the agent
CLI's own event stream). For Codex, `turn.completed` carries `usage`, and each `item.completed` of type
`mcp_tool_call` carries the tool, its arguments and its answer. Count calls and answer characters per tool and
per seat, and input tokens per run: `uv run python output/_preview/usage.py <session folder>` (untracked, like
the other throwaways there; forty lines to rewrite if it is gone). For Kilo, `step_finish` carries `tokens` and the
model it was routed to, and `tool_use` the tool, input and output: `output/_preview/usage_kilo.py`.
**Pin a model when comparing sessions.** `kilo/kilo-auto/free` routes each run to a different free model, and step
counts per run follow the model far more than the brief (an 83-step Composer run on one, 20 on another).

To try it on a scratch session, add a temporary entry to `.claude/launch.json` (it is tracked: remove the entry
before any commit) that runs one of the throwaways in `output/_preview/` with `uv run python`; `output/` is not
tracked. `serve.py` serves `output/_preview/live` (the owner's long test session) on port 7399,
`brief_check.py [model] [folder]` reruns the short live session (free models, about 25 minutes),
`serve_check.py` serves a copy of its result with nobody to launch, `console_check.py` does the same with a person
in the Mix seat and a take cut (port 7397), and `claude_smoke.py` is the one-run Claude check.
