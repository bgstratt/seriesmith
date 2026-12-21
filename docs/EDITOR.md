# The editor

The seriesmith editor is a page in your browser: `seriesmith serve` serves it at
http://127.0.0.1:8190. This is the guide to driving it: the order things happen in, what
every button does, and what each click, double-click and right-click means in each panel.

The page has the **Shots** and **Refs** tabs down the left, the **Viewer** docked in the
middle, the **Timeline** along the bottom, and along the top **Render on**, the **Jobs**
button (the queue), **Settings** and **Theme**. Everything else — the Script and Series
config, Series settings, the Inspector, Recording, Models, the **Gallery** and the dialogs —
opens as a floating window you can move, and dock beside the viewer.

**Inside ComfyUI** (seriesmith's node pack linked into its `custom_nodes`) the same editor
is three panels of ComfyUI's own: **seriesmith Shots** and **seriesmith Refs** in the
sidebar and **seriesmith Timeline** in the bottom panel. When that ComfyUI runs
seriesmith's queue, a bar on top of seriesmith Shots has **Render on**, **Jobs** and
**Settings**; the floating windows open over the canvas.

[INSTALL.md](../INSTALL.md) installs it. [AUTHORING.md](AUTHORING.md) is the format of the
two files you write. [API.md](API.md) is the HTTP contract underneath, for changing the
editor rather than using it.

## The order things happen in

The editor renders an episode. The writing is still yours, but it can make the episode for
you to write into:

1. **Install seriesmith**, the node pack and the model files ([INSTALL.md](../INSTALL.md)),
   or set up a cloud backend ([SETUP.md](SETUP.md)).
2. **Run `seriesmith serve`** (`--root C:\Shows` names your project folders) and open
   http://127.0.0.1:8190. Local renders go straight to your ComfyUI. `run_seriesmith.bat`
   does the same (setting itself up the first time) and opens the page in your browser
   (`run_seriesmith_ext.bat` opens it to your network too: a laptop or phone pairs once, with
   the code **Settings → Other devices → Pair a device** shows on the PC, and is listed there
   with **Remove**). To stop or restart it: **Settings → This server → Stop / Restart** (Restart
   starts it again under the .bat launchers, and the page reloads), `seriesmith stop
   [--restart]`, or Ctrl+C. A stop closes the page's connection and writes the queue's
   journal first, so it's quick, and jobs on Router are picked up on the next start.
3. **Open the episode's name in the top bar (in ComfyUI, at the head of the Shots tab) →
   Browse and add new…** and add the
   folder that *contains* your episode folders (the root), then pick the episode from the
   same dropdown.
4. **No episode yet? New episode…** in that same window writes the two files for you — see
   below. Otherwise write them yourself: `Shows\ep01\series.json` and `Shows\ep01\ep01.md`
   ([AUTHORING.md](AUTHORING.md) opens with a complete pair to copy).
5. **Build.** This runs `build` for both passes and fills the shot bin.
6. **Go to Refs and make the references** — character sheets, props, plates, voices.
   Renders are blocked until the pictures a shot needs are on disk, so this comes before
   rendering, not after.
7. **Come back to Shots and render.** Each take is a job: watch them in **Jobs**.

**Proxy or final.** The proxy pass is the same shots at the same seeds, rendered small and
cheap: it tells you whether the cut works, the timing lands and the characters hold, for a
fraction of the time. A proxy take is no preview of its final, though, and most work
renders final and re-renders what's wrong, so a page opens on `final` until you choose one,
and an episode opens on the pass that has its takes. On Seedance 2.5 a proxy take is a
**draft** whose final can be made from it exactly as drawn (**Finals from drafts**,
below).

## Simple mode

**Simple / Advanced** at the top of the sidebar. Simple is for making clips without
setting up a series: the sidebar becomes one **Make** panel and the Refs tab, the
settings and the text windows wait in Advanced. It is remembered in this browser.

- **Project**, the panel's title: its name is a dropdown of Simple's projects (a series'
  episodes open in Advanced), cut off at the edge when it's long. Its last choice, **Browse
  and add new…**, opens **Project folders**, where **New series/project…** makes one, a folder of
  its own (`<Name>/<name>/` in the folder you are in), so its clips, people and places stay
  together. An episode of a series opened from there switches to Advanced.
- **A clip**, **A picture** or **Several shots** (or **A series…**, the series wizard).
- **What happens?**: the prompt, as you'd describe the shot to a camera crew, and in the
  same card:
  - **Who**: **select…** people by their picture, or **+ Create** someone: a name, a
    description and, if you have one, a picture of them (it is taken in and used as it
    is; without one it is made from the description). Once added, they are in Who.
  - **Where**: **from description** (the prompt is the place, and each clip imagines it
    its own way), a place picked by its picture, or **+ Create** one to keep: a name and
    a picture you have, or one made from words, so it looks the same in every clip that
    picks it; once added, it is the clip's Where. Decided later that a place should recur? Right-click the clip at a good
    frame in the viewer (the picture itself, not its thumbnail), **Frames › Character or place from this
    frame…** ([below](#a-character-or-a-place-from-a-frame)).
  - **Said** (a clip with people in it): the lines, under who says them.
- The settings: **Model** (the video model, what each is good at in its tooltip, this
  machine's default marked: the one picked in Settings, else the first installed, H3 first;
  for a picture, the image model, Krea 2 first the same way: an edit model draws the
  people and the place from their pictures, a text-to-image one from their words),
  **Framing**, **Length** and **Size**. Several shots has a row per shot instead (what we
  see, framing, length), in order, sharing the people and the place.
- **Generate** (**Generate N shots** for several) queues one take, or one picture; another
  click, another.
- **Length**: a box for seconds, and beside it **lengths**, the ones the shot form offers
  (each with what it suits), to fill it from; `auto` fits the dialogue, and LTX-2 can
  choose its own (`model`). The shot form and the new episode wizard ask the same way. Each model renders on its own frame grid, so under it is what the model picked
  makes of it: rounded up (1.62 s is 4 s on Seedance), and past the model's longest, its
  longest.
- **Size** is the clip's picture size for the pass you're on (proxy or final): width ×
  height in pixels, typed or filled from **sizes** beside them (H3's 1344×768, 480p, 720p,
  1080p, their vertical sizes, square), starting at the project's. **Generate** renders at
  what the boxes say, as the model takes it (H3 needs multiples of 32: 1280×720 is
  1280×704): a clip at another size than the project's keeps it as its own size override,
  the one Inspect shot shows and saves. **Save as the project's size** (there when the boxes
  differ) makes it every later clip's. Under it, what another model picked for the clip
  makes of it. The New take dialog and the inspector's override ask for a size the same
  way, their boxes empty for the shot's own.

Queuing makes whatever pictures the clip still needs first (a person's, the place's), on
the same queue, and the takes once they are made; **Your clips** lists them, newest
first: a clip plays its newest take, several shots play cut together, a picture opens
its pictures. Underneath each project is an ordinary episode, **Clips**
(`Clips/clips/` in your first project folder) or one of your own: each clip is a shot of
it, so everything in Advanced works on it too, and a clip can later go into a real series. **A series…**
starts the series wizard.

## Shots

### The toolbar

The open episode is named once, with its series before it: its name is a dropdown of every
episode, whose last choice, **Browse and add new…**, opens **Project folders** (add or
remove roots, open an episode, New episode…, New series/project…, Import…). Beside it,
**proxy / final**: which pass you are looking at and rendering, in every panel.

- On seriesmith's own page (`seriesmith serve`), both are in the top bar, after the name
  seriesmith, and the panels and the timeline don't repeat them.
- In ComfyUI, where each panel can be open alone, the episode is the title of the Shots and
  Refs tabs, on a line of its own under the series, and the timeline keeps a small dropdown
  with the same choices; proxy / final is in the episode's card, the Refs tab's bar and
  the timeline's bar.

At the head of the Shots tab, **Rescan the project roots** (after adding an episode folder
outside the editor) and **Simple / Advanced**.

The **refresh** beside the head reads the episode again from disk and rescans the project
folders. Under it, the Shots toolbar:

| Button | What it does |
|---|---|
| **+ Shot** | **Add a shot** after the selected one, as a form (below) |
| **Script** | **Edit the episode's script** — opens the Script window |
| **Series** | **Series settings** — the series config as a form; a section with a guide has a **Docs ↗** link to its page on the docs site |
| **Issues** | The pass's notes (below), with how many are open |
| play, **Timeline** | In ComfyUI only, where the timeline is a bottom panel: **Play all** (the cut, played from its takes, no export needed) and **Open the timeline**. On seriesmith's own page the timeline is always in view, with Play all in its bar |
| **⋯** (More) | The rest, each by its name: **Edit the selected shot** as a form, **Inspect the selected shot**, **series.json as text**, **Recording** — attach a dialogue recording and time the script against it (`align`); for a song, its **Vocal stem** part (optional, off by default) makes the singing's stem on local ComfyUI, aligns **from the vocal stem**, and lets **dub shots hear the vocal stem** (RECORDED_DIALOGUE.md) — and, in ComfyUI, **Open the Refs tab** |

Under it, the episode's card: **Model:**, the episode's video model (below), the row
that works on the pass: **Build** (runs `build` for both passes from the script and series config), **Re-render
stale** and, in proxy, **Finals from drafts**; then **Generate missing**, when a shot has no
take yet. The card's first line says how far through the pass it is (done of total, failed,
how long a shot takes, how long is left), with a bar under the card's contents.

The arrow at the start of that line folds the card to the line alone, and gives the room to
the shots; the browser remembers it. Folded, the line still says what needs doing, as
buttons: **N missing** queues them as Generate missing does, **N stale** as Re-render stale
does. A build that fails opens the card.

Beside the filter, **List / Board** (remembered in this browser): the list has a row per
shot, its takes under it; the board shows each sequence as a grid of its shots'
pictures (hover scrubs one, click selects, double-click plays, right-click as a row).
**Gallery** opens every take of the episode, large ([The gallery](#the-gallery)); a
sequence's header, double-clicked, opens it on that sequence.

**A row's badges** come in three looks, by how much they ask of you. Filled red is
something wrong: a take failed, the cut's pick can't be used, references are missing.
Outlined orange needs a look: stale, no takes, a placeholder, an override written for an
older build. Outlined grey is a fact: left out, moved, trimmed, an override, an upscale, a
model other than the episode's. A job on its way (queued, rendering) has its own colour. A
row shows its two most serious and a count (`+2`); hover the count for the rest and their
reasons, or open the row to see them all. A **lock** before the shot's id is its approved
take, locked in the cut; it is a mark of its own, on the timeline's clip as well. A clip too
narrow for a badge's words wears its level as a coloured left edge, and the words are in
its tooltip. A take's seed, and whether it was the same or a new one, are in **Details**.

### The episode's model

**Model:** is the model every shot without one of its own renders on, with whether it is
ready on this machine. Its list is grouped by where a model runs: **Your GPU** first, then
**Comfy Router (paid)**, as every model picker in the editor is. Choosing one here is the
episode's (kept in `overrides.json`); the list gives the line to put in `series.json` to
make it permanent, and **Use series.json's** goes back. A model that isn't ready says what
it lacks, and **What's missing** opens its files in the Models window. **Add / validate
models…** at the foot of the list opens the Models window (below).

### New series, new episode

In **Project folders** (**Browse and add new…** in the episode dropdown), browse to a
folder and press **New series/project…** (a show of its own, in a folder made inside this one; in
Simple mode it asks only for a name and makes a Simple project) or
**New episode…** (in this folder: the show's folder, not an episode's). Either opens a
short wizard:

**Start from**, at the top, is where the story comes from: **A structure** (the default), **A
script** (a seriesmith script, pasted or from a file), **My agent** (written by the script-writing
skill in your own agent and sent here over MCP: the guide's **Copy instructions for your agent** has the
episode's folder and the steps, the cast and places included), **A single shot**, or **An edit (FCP7 XML)…**.
Wherever the editor says to use the skill (these two, the guide, and Settings' **Your agent**), **Get the
skill** downloads its zip and **How to use it** opens the page on installing it; the copied instructions
say where it is too, for an agent that doesn't have it.

1. **Idea**: for a new series its title and its look; for a next episode its title. When the
   folder already has episodes, it says so: the new one continues that series. **More** has
   what's otherwise filled in for you: the show folder (made from the title), the episode's
   name (the next number there, `ep03` after `ep02`), and for a new series its id, the video
   model, the final and proxy sizes (896×512 by default), how dialogue sounds and the speech
   pace. Everything else is in Series settings, any time. **Look** offers presets as pictures, the same
   woman in a red coat in each (prestige drama, neon noir, 1970s film, documentary, black
   and white; genres: western, thriller, road movie, horror, fantasy, romance, war,
   Technicolor musical, 80s VHS; 3D animated, 2D cartoon, anime, stop-motion, watercolor,
   graphic novel…): one fills the line, which stays yours to edit, as it is in Series
   settings. A genre's picture shows its world (a frontier town, a desert highway), but the
   line is only the look (light, lens, grade, stock): your locations and characters decide
   where the story is, so a western look on a city street is a dusty, sun-bleached city. **Build the look** under
   them writes the line from its parts, a row of pictures each: **Medium**, **Camera**,
   **Lens**, **Film / sensor**, **Light**, **Grade**. Each pick adds what a director of
   photography would say of it ("anamorphic lenses: oval bokeh, horizontal lens flares…");
   a second click on a pick clears it, and a drawn or animated medium folds Camera, Lens and
   Film away. A look preset sets the rows too, so you can start from one and change a part.
   The picks rewrite the line only while it's still theirs: once you edit it by hand they
   leave it alone, and **Use the built line** puts theirs back. The picks are kept in the
   series config (`style.look_parts`). **Save as a preset…** under the line keeps it (and
   its picks) as a look of yours: it is offered under **Yours** in every show on this
   machine, and its ✕ removes it. Until it has a picture its tile shows its words; the
   picture button on the tile gives it one, three ways, none of them automatic: **Render
   it** on the sample scene on a model you pick (the woman in red at the tram stop, as the
   built-in looks are, so the tiles compare), take it **from your work** (a frame of the shot
   take selected in Shots, at the second you say, or the picture selected in Refs), or
   **import a picture** of your own. A relight of yours gets one the same ways; rendered,
   it's an edit of the sample street or of the woman on it, on an edit model.
2. **Story**: a structure and how many minutes; the script itself; or, for a single shot, where it
   happens, who's in it, size, length, what happens, dialogue, camera and sound (that one comes
   after the cast, and the shot form adds the rest). For **My agent** there's nothing to fill in.
3. **Cast and places**: who and where the episode is about — a character (name, design,
   voice), a location (a short name and its description), a prop or vehicle —
   each with its picture path filled in from the show's layout. A script's people, things and
   places the series hasn't got are already here as cards, under the names the script uses. A
   next episode carries its neighbour's whole cast over, so you add only who and what is new.

**Create** writes the two files in one go: a series config of the episode's own (a next
episode's is its newest neighbour's, with the new cast added) and the script. The episode
opens and builds, and **the guide** opens (below). The paths are `../refs/...`: **one `refs`
folder beside the episodes, shared by all of them**, while each episode keeps its own
config. That is the layout to want: shared references, per episode cast lists.

**The guide** (**Guide…** in the Shots tab) says where the episode has got to and what's next:
Story, Cast and places (make the pictures), Storyboard, Film, Watch. It keeps no record of its
own: the step comes from the script, the pictures and the takes, so you can close it, work
anywhere else and come back. Press a step to look at another one.

**An edit (FCP7 XML)…**, at the top of the wizard (and **Import…** › **An edit (FCP7
XML)…** in **Project folders**), makes the series
from an edit cut elsewhere instead (Premiere, Resolve, Final Cut 7, or seriesmith's own XML
export): pick the `.xml` (or give its path on this machine), choose how its footage comes in
(**Used part + handles**, **Reference in place**, or **Reference in place + playable
proxies**), name the show, and the wizard says what it will make (shots, takes, the sounds
of the mix, the proxies, and what doesn't come through) before **Import** makes it, builds it
and opens it. The footage is made on the queue, a job per source in Jobs, each shot's take
appearing as it's done. [IMPORT_XML.md](IMPORT_XML.md) is the guide.

The line beside the buttons names the folder they make things in: the selected folder, else
the one you're in (an episode's show when an episode is selected). In a folder that isn't
inside a project root, these buttons add it as one first (on the PC only; another device
can't add a root).
`seriesmith new Shows\ep02 --title "…"` makes an episode without the UI, from the newest
episode there or the starter pair (one character, one prop, one location, three shots).

One thing to know about sharing: a ref's *live file* is shared, its candidates and its pick
record are not. Picking a new take of a shared sheet in one episode replaces the file every
other episode reads, and their takes go `stale: ref`. That is usually what you want (fix
the sheet once, **Re-render stale** everywhere); when an episode genuinely needs its own
look for a character, give it an episode-local path (`refs/walker_ep02_sheet.png`, no `../`).
The Refs tab now warns you before that happens — see **Sharing refs between episodes**.

### Rendering the shots that need it

Two buttons beside Build ask for work in bulk:

| Button | What it queues |
|---|---|
| **Generate missing (n)** | every shot with no finished take and nothing queued — the first pass, and anything that failed |
| **Re-render stale (n)** | every shot whose newest take is out of date: the script, a reference, the preset, the model's prompt template or the target changed since it rendered |

**Re-render stale** is the other half of the edit loop: change a line, rebuild, and the takes
that no longer match are badged `stale` — this queues exactly those. It renders each shot at
its **built seed** (`stable_seed`, the one a first take uses), so the new take differs from the
old one by your edit and nothing else. A take that was itself a redo on a rolled seed goes back
to the built seed, which is the shot as it would render now.

A take badged only `unknown` (no provenance: it predates take sidecars) is left out — it isn't
evidence of anything. A shot with a take already queued is left out too. Hover the button for
the reasons behind the count ("12 script, 3 ref").

When some of the shots are missing refs or their model isn't ready, both open the **Render**
dialog first: what it will queue, what it would skip (missing refs are left out unless you
render anyway), **Video model class for this run** (a one-off, the shots' own targets
unchanged) and **Render on** (below). Otherwise they queue at once; a batch for a paid
backend, or of more than 8 renders, asks first.

### Finals from drafts

A Seedance 2.5 proxy take is a 480p **draft**, and for 7 days its 1080p final can be made
from it exactly as drawn: the same prompt, pictures, seed and sound. In proxy, **Finals from
drafts (n)…** lists the drafts the proxy cut uses, with their thumbnails; the shots with no
final yet start ticked, an expired draft is greyed out, and **Make n finals** queues them
(each a paid render, on the final pass). One at a time: **Make final from draft (1080p)…**
in a draft take's menu, which warns when the shot has changed since the draft.

### How far through a pass you are

Beside the filter box, the Shots tab reads out the pass as it goes:

```
37/240 · 12q · 24m · ~20s/shot · ~68m left
```

Shots with a finished take out of the shots in the pass, then takes queued, failed
shots when there are any, how long this run has been going, its rate, and what is left at that
rate. The timeline header shows the same line while anything is queued, since that is the
window you watch a long pass from. Hover either for the arithmetic.

The rate is **wall clock per finished take**, not how long a take takes: with 200 jobs on
the queue most of a take's own clock is waiting its turn, and that would read far slower
than the pass really goes. Takes from an earlier sitting don't count — a gap of more than
15 minutes starts a new run — and no rate is shown until two takes of a run have finished.
With nothing queued you see the last run's rate and no estimate.

### Shots and takes

The bin is grouped by sequence (`sq01`, `sq02`, …) with every shot under it and every take
under the shot.

- **Click a sequence header** to expand or collapse it.
- **Click a shot** to select it. The Script window follows the selection, and so does
  Inspect.
- **Select several** with **Ctrl+click** (⌘ on a Mac: adds or takes out one) or **Shift+click**
  (everything from the last one clicked, in the cut's order), here, on the board or on the
  timeline. A bar says how many: **Generate N** queues a new take of each (a shot's first at
  its built seed, a new seed otherwise, as Generate does), **Render…** opens the Render
  dialog for them first, and × or Esc clears it. Right-click one of them for the same two.
  Clicking a shot outside the selection ends it.
- **Click a take** to select that candidate; **double-click** opens it in the Viewer.
- **Sound.** Everything about a shot's sound is one card, in a dialog from the chip on its
  row, **Sound…** in its context menu, and **Replace audio…** (which opens it at the cut).
  The shot form's **Sound** has its first two parts, the next render's; a replacement in the
  cut is set on purpose, from the dialog, and stays over the takes that come after it. The
  parts:
  - **Next take:** **Default** (what the script and series config say, shown in brackets),
    or **Generate**, **Clone** or **Dub** for this shot alone.
  - **Dub to** (Dub only): **the recording** (its aligned window, when the episode has a
    recorded track and the shot was aligned), **a dub track**, or **a take's sound** (any
    finished take, either pass: a proxy's delivery for the final), each playable. **Generate
    a dub track** renders the shot for its sound only, at 64x64 on the model beside it, its
    voices cloned, in about 15 seconds once the model is loaded; dub tracks are kept apart from
    the takes (`<episode>/dub/<shot>/`). The models offered are the ones whose target says they
    render a dub track (H3 Ref2VA, FastH3 Omni, LTX-2.5); it starts on the series' voice model
    (Series settings, **Voices**) when that is one of them, else on H3 Ref2VA. **Keep the
    model's sound effects under the voice** (on), or the voice alone.
  - **In the cut:** what the cut plays for it: its take's own sound (on **Dub**, its dub:
    the cut and export play what the shot is dubbed to, whichever take is in the cut), a dub
    track or a take's sound in its place, or silence. This changes no render (the mouths don't follow it);
    **Adjust…** sets where it starts, its offset and level, or another shot's take or a file;
    on a dubbed shot it opens on the dub, so its start and offset can be lined up with the lips.
    **Play all** plays it on the Dialogue track, as the export does, and the clip's sound lane
    draws it.

  The next take does what is set: a dub of a track plays it, evened out to one loudness, on
  any H3 or LTX model, and the take carries the dubbed voice. Changing it marks the shot's
  takes **stale: sound**, so **Re-render stale** catches them. Without the voice model on your
  ComfyUI, Generate a dub track carries a warning sign and opens **Features** at it. With
  several shots selected, **Sound…** sets their next take (a dub of the recording only), and
  **Generate dub tracks** makes one for each.

  **…then render** (beside Generate a dub track; **Dub track, then render** in the context
  menu; **then render** with several selected) is for when there's no time to listen first:
  it queues a dub track, and once it's made, sets the shot to dub with it (keeping
  the voice-alone setting) and renders the shot on its own model. If the track doesn't come
  out, nothing renders (the step says so in Jobs). A shot whose model can't dub a track is
  left out, with a warning.
- **Use** puts that take in the cut. A take has to be finished and have video before it can
  go in.
- **The ⋯ button, or right-click anywhere on a shot or take**, opens the context menu. It is
  the same menu in the bin, the timeline and the viewer's column of takes.
- **Import video…** (under a shot's takes, or in its context menu), or a video file dropped on
  the shot's row: a clip from anywhere (your phone, another tool) as the shot's next take,
  in the cut. See [Takes from outside](#takes-from-outside).

### Take checks

Once a take finishes, seriesmith looks it over for things a video model sometimes does
that the script didn't ask for. It marks what it finds and changes nothing:

- **cut at 0.58 s**: the picture cuts to another shot partway through, a shot asked for as
  one continuous shot. Trim the take past it, or render another. A `continuous: multishot`
  group's own cuts don't count.
- **words 80%**: what was said doesn't match the shot's lines. Whisper listens to the take,
  on the computer's processor so the graphics card stays free for rendering, and the badge
  says how much of the script it heard. Hover it for both: the script, and what Whisper heard.
  Whisper can mishear a name, so listen before you throw a take away. A dropped, cut short or
  garbled line shows up here. This only runs when the model voiced the lines (Generate or
  Clone, not a dub) and a Whisper model is downloaded (Features, Sound: **Whisper small.en** is
  the quickest, and the Recorded dialogue line's medium.en does too).
- **3 people for 1**: more people or faces in the take than the shot has, for a quarter second
  or more: a duplicate of a character, a stranger walking in, one person with two heads. The
  shot has its `who:` and `with:` characters and its `extras:`, counted from their words ("a
  night nurse" is one, "two paramedics" two). Extras whose number isn't said ("nurses passing",
  "a few") leave the take unchecked. Fewer is never flagged: a turned head or a person out of
  frame is fine. Someone in the background the script doesn't name counts, so look before you
  re-render: name them in `extras:` if they belong. This runs on the processor too, about 20 s
  a take, when ComfyUI has ultralytics and the two detectors are downloaded (Features, Tools:
  **Count check**).

The badges are on the take in the bin and on its tile in the gallery. A check comes in a few
seconds after the take does (the count check in about 20). It doesn't hold up the next render. A place that slowly turns
into another during one camera move isn't a cut, so it isn't caught. Takes made before
checks existed are checked with `seriesmith takes <episode> --check`.

### Retries

A render can try again by itself when a take fails its checks. In the **Render** dialog, or
**New take like this one…**, **If a take fails its checks** sets it for the rest of the session:

- **1 to 5 new seeds**: each failed take is followed by another on the same model with a new
  seed, until one passes or the seeds are spent. Each retry's note says which take it follows
  and why ("retry 1 after t03: a cut at 0.58 s").
- **then from its first frame (FL2VA)**: when the seeds are spent (or with none asked for),
  the shot renders once more on the model's first-and-last-frame version: H3 Ref2VA on H3
  FL2VA, FastH3 Omni on FastH3 FL2VA, H3 Singularity and Pika H3 Flex on theirs, H3 Hybrid on
  H3 FL2VA. It starts
  from a first frame, the first of these there is:
  - the shot's own first keyframe, if it has one (one you gave, continuity, a frame you
    picked), kept as it is;
  - the failed take's first frame, if nothing its checks found is at its opening (no cut in
    its first half second). Its characters and place already look right;
  - a first frame made on the keyframe model, as **Generate first frame** does. The fallback
    renders once it's made. If it can't be made, or the keyframe model is a paid one, the
    retries end there.

It stops as soon as a take passes. It also stops once you pick a take for the shot in the
cut, since that choice is made. Retries run on local renders only, because each one on a
paid backend costs. Jobs shows each retry as a step that waits for its take's checks.

**Render on H3 FL2VA from its first frame** (a take's context menu, under Frames; named for
the take's model's fallback) is the last retry asked for by hand, whatever the take's checks
found: the same first frame, in the same order, then the render. **Use this frame as this
shot's first frame** only sets the keyframe: the frame on screen in the viewer, else the
take's first frame, becomes the shot's live first keyframe, for a render on FL2VA after.

### The context menu

Everything you do to a shot lives here. What you do to the take comes first; the rest is in
groups that open beside the menu when you hover them.

| Item | What it does |
|---|---|
| **Render this shot** | Queue it with its current settings, on its backend |
| **Render with settings…** | The same, after changing model, LoRAs, steps, seed or target for this run |
| **Play** / **Play from here** | Open the take in the viewer; play the cut starting at this shot |
| **Compare with…** | Compare two takes side by side or with a wipe |
| **Use this take** | Put it in the cut |
| **New take like this one…** | Re-render from *this* take's exact settings, with a new seed by default. The one you will reach for most. Its **Sound** line shows the shot's sound (generate, clone or dub) and a dub's lip sync, read-only: they're the shot's, changed in Edit shot (**Sound**, **Lip sync**) |
| **Re-render part of this take…** | Make a stretch of the take again as a new take, keeping the rest and its sound (see **Re-rendering part of a take**) |
| **Make final from draft (1080p)…** | A Seedance proxy draft's final, exactly as drawn (paid; see **Finals from drafts**) |
| **Cancel this render** | Stop a queued or running take |
| **Upscale and post ›** | **Upscale (2x)…**, **Keep upscale**, **Remove upscale**: the take's upscale (see **Finishing**; a kept one is left alone by Master). **Post-process…**, **Remove post**: finish the upscale |
| **In the cut ›** | **Flag to come back to** (see **Flagging clips**); **Mark for faces** (see **Marking clips for faces**); **Lock in the cut** (it can't be moved, trimmed or re-picked); **Leave out of the cut** (it keeps its place in the script and its takes; Export, Play all and Master skip it); **Split at the playhead** (`Ctrl+K`) and **Merge with** the next shot (see [Splitting and merging shots](#splitting-and-merging-shots)); **Move left / right in the cut** (`Alt+←` / `Alt+→`); **Clear trims**; **Cold open ends here** (every shot from the cut's first through this one plays before the opening titles: written into the script as `cold_open:`, the old one kept in `_history`; each cold-open clip carries a **Cold open** band and the last an **▸ Opening** marker; a band turns red, with a **Cold open** badge in the timeline's head, when a marked shot plays after one that isn't, and an **across the opening** badge says music crosses the break) and **No cold open** ([TITLES_GUIDE.md](TITLES_GUIDE.md)) |
| **Fades and dissolve ›** | **Fade in from black**, **Fade out to black**, **Dissolve from the clip before**: each on at 12 frames, or off (see **Fades and dissolves**) |
| **Colour ›** | **Match the sequence to this by** skin, frame or luma (see **A clip's colour**) |
| **Frames ›** | **Use previous shot's last frame as first frame** (continuity: chain this shot onto the one before); **Use this frame as the next shot's first frame** (the same, pushed forward); **Use this frame as another shot's keyframe…** (any shot you name, its first frame, or its last with `last` after the id: `sh5012 last`); **Save this frame as a picture** (a PNG kept in the episode's `refs\stills\`, its path copied for a `first:` or `last:` line, and downloaded); **Hold this frame after it…** (a freeze frame); **Character or place from this frame…** (in the viewer, at a frame); **Generate first frame** / **Clear keyframe** (make or drop its opening still) |
| **Sound ›** | **Sound…** (how the shot's sound is made); **Dub the shot with this take's sound**; **Generate a dub track** / **Dub track, then render**; **Replace audio…** / **Back to its own audio** (what the cut plays for this clip instead of its own sound: a dub track, a take's sound, a file, silence. It changes no render: the mouths don't follow it) |
| **Shot ›** | **Edit shot…** / **Add a shot after** (the shot form, below); **Show in script**; **Import video…**; **Show missing refs (n)**; **Add issue…** (see **Noting what's wrong**) |
| **Inspect shot** | The Inspector: model (and, for a continuous shot, **Continues:** how it carries on from the shot before it and on what model: latent, a first frame on FL2VA or anchored on Ref2VA, multishot), overrides, refs used, refs missing. A continuous shot also wears a badge everywhere it's listed (`latent ← sh010`, `first frame ← sh010`) |
| **Show details** / **Copy path** | The take's sidecar, and its file path |
| **Discard take…** | Move a candidate to `_trash/` — nothing is deleted, but the bin stays readable |

### Editing a shot

**+ Shot** in the Shots toolbar adds a shot after the selected one; **Edit** in the toolbar's **⋯** (or
**Edit shot…** in the context menu) opens the selected one. The form is the shot's lines
in the script as fields, in cards; each field's help is on its label (point at the ⓘ):

- **Shot**: its id, in the script's own numbering (between sh010 and sh020 a new one is
  sh015), and for a new shot the sequence it goes in, or a new sequence with its location.
- **Who** and **With**: picked from the cast in the series config, in order; **+
  Character** / **+ Prop** opens a new cast card. **Where**: another location than the
  sequence's; **+ Location** opens a new one. What a card saves goes straight into the
  field it was added from, and is in every picker at once: no reopening the form, no
  waiting for its picture.
- **Framing** (extreme close-up to extreme wide), **Length** (type the seconds or pick from
  **lengths**: the model's grid, or auto to fit the dialogue). Under them, **Framing, as
  pictures**: the nine sizes as the same woman on the same street, close to wide, each with
  how much the frame holds ("chest up", "head to toe"), and the four angles (POV, over the
  shoulder, low, high); open while the shot has no framing. **Lens** beside them (`lens:`):
  the look builder's lenses (spherical, anamorphic, vintage, wide, long, shallow focus,
  tilt-shift) and deep focus, for this shot only; **Lens, as pictures** shows each. Empty
  leaves it to the look. A lens is one sentence the shot's action opens with: it never
  changes the pictures, and with a plate as the reference the plate keeps its own focus and
  framing, so it may show little on H3. It shows most on models that draw the place from
  words (LTX-2, Wan).

Wherever the form (or the wizard, or the series settings' cast list) names someone or
somewhere, it shows their picture: a character's face, cut from the last panel of their
sheet (a whole body doesn't read that small), a group's or a prop's whole picture, a
location's plate; initials until there is one. **select…** and the location buttons open the
pictures to pick from, and pointing at a name shows it larger.
- **What renders** (the right side, at the top) starts with **Video model**: the model this
  shot renders on (*the episode's*, or another, with the Models button beside it). A held shot
  says it has no model yet and won't be filmed; pick one here to film it. Under it, the size,
  the length and the audio, and **What the model is told**.
- **What happens**, **Dialogue** (a row per line: speaker, on screen / V.O. / O.S., how
  it's said, the words), **Camera** (type it, or build it from H3's moves: a move, its
  amplitude and its speed, and **where it goes**: what the move travels toward or reveals,
  "toward her face", "revealing the square", which the model frames the end of the move from;
  **Camera moves, as clips** shows each move as a short clip of the same street, played while
  you point at it, and picking one starts the line with it), **Sound**,
  **Extras**, **On-screen text**.
- **More** (the arrow, folded): music, and the score's marks: **Beat** (the beat of the
  episode's structure this shot starts, its beats offered from the series config's own
  `sound.format`, else the script's `// structure:` line: a `// beat:` line above the shot;
  its help links the spotting sheet, whose Draft… drafts the score from them), **Theme mark** (a theme on this moment, `glance,
  given`: a `// theme:` line) and **Hit** (accent, arrive, drop or turn on the shot's first
  frame as it plays in the cut, in the pass's mix: one undoable mix edit, saved with the
  shot); what the shot's model loads, its **Model file**, **LoRAs** and **Steps**, each
  picked from what it can load; continuity
  (**Continues**: its own line, or *the sequence's (latent)* when the `#` header sets it,
  with a line under it saying how it carries on and on what model); first and last frames (the default, generate, import, none, or **a
  picture you have…**, picked in the folder browser and kept relative to the episode; on
  save that picture becomes the shot's live keyframe, a new take of it), each
  with its candidates under it once the shot is saved: every finished take of that keyframe
  small (larger on hover), the live one ringed, and a click on another makes it live, as
  picking it on the Refs tab does (none shown when it's set to none or has no takes); the
  audio policy, **Lip sync**, pace and profile.
- **Lip sync** is how closely a dubbed shot copies the recording it's lip-synced to (the
  script's `retention:`): *copy it exactly* (`fully_copy`: the recording is the shot's whole
  soundtrack, so the mouths have to follow it), *copy the voices* (`partially_copy`: the model
  adds its own sound, and may sing or say its own version, the mouths following that) or
  *borrow the voice only* (`reference`). *The default* names what the shot gets without one:
  the series config's `audio.retention`, else the model's for its sound (on H3, *copy it
  exactly* for a dub, *copy the voices* for a dub keeping the model's effects, which a
  recorded show's dialogue shots are unless the shot says otherwise). A song's on-camera
  singing wants *copy it exactly*. Only a dubbed shot uses it.
- **LoRAs** is a chain: one row per LoRA with its strength, **+ LoRA** for another, applied
  in order (it writes `lora: a.safetensors:0.6, b.safetensors`). A hosted model has no
  model file or LoRAs to pick, and its steps read *none (the provider's)*.
- **On Comfy Cloud** (Render on **cloud**, or the series config's **backend** set to it),
  the model file and LoRA lists are Comfy Cloud's: its own files and any your Comfy
  account imported (Creator and Pro plans can import models and LoRAs). A LoRA that
  isn't there reads *(not on Comfy Cloud)*. The series config's fields follow its own
  **backend** field, as edited.

Beside the fields is what will render on the current pass, compiled as you type: the
model, size and frames, the dialogue's pace against the shot's length (with how long it
needs when it's tight), the build's warnings for this shot, and the prompt the model is
told (**copy** takes it whole). **Save** writes only this shot's lines into the script
(keeping its comments and any line the form doesn't know), with a history copy, and
rebuilds. **Save and generate** then queues a take on the current pass.

### Editing a prompt

**Inspect shot** is where a shot's prompt, seed, model, LoRAs and steps are edited, per
pass. It is a column of cards: the take (its picture, the buttons below), **Model** (the
shot's target), **Its pictures** (the refs its model reads), **In the cut** (trims, lock,
sound) and **Render settings** (what that model loads — model file, LoRAs as a chain,
steps — then the prompt and seed, with the built values folded under them). Save, then
render it — the take's card has two buttons for that:

| Button | What it does |
|---|---|
| **Generate (new seed)** | queues another take immediately: the saved override and a new seed, no dialog (**Generate** when the shot has no take yet) |
| **New take…** | opens the settings dialog first: what changes (from which take, the seed, a note, what to keep), the model, the output's size and pass, the prompt; its foot sums it up beside **Generate proxy take** (or final) |

In that dialog, **use LoRAs** opens checked with the LoRAs the take would use (on H3 Hybrid, its
turbo LoRA): change, add or remove rows there. Unchecked is no LoRA at all, the full model, both
of a two-stage model's (Wan 2.2's high and low noise LoRAs) included. **Steps** left empty shows in
gray what the take uses: the shot's steps, or with a speed-up LoRA turned off, the model's own
without it (20 on H3 Hybrid and Wan 2.2, with the sampler and cfg that go with them). Type a number
to set them yourself.

**Unsaved edits are kept.** Edit while the shot renders: a take landing refreshes the panel
around your edit, not over it. What you haven't saved is also kept in this browser, for
each shot and pass, so a reload, a closed tab or another shot opened in between puts it
back where you left it, with when you made it. The same goes for a ref's settings, the
shot form, Series settings and the Script and series config windows. Save or **Discard
edits** (Revert, or closing a window without saving) clears it. When the file has changed
since (a save elsewhere, an outside editor), the Script window shows it as a conflict
(**Reload** / **Keep mine**), and the shot form and Series settings offer your edits back
(**Put them back** / **Drop them**) rather than putting them over the newer version. The
edits live in this browser only: another browser or PC doesn't see them.

Story edits — action, camera, dialogue — belong in the **Script** window instead, not in an
override. **Promote** moves overrides that the authored files can express back into them.

### Rendering one shot on another model

The Render dialog has **Video model class for this run**, and New take like this one…
**Model class**: a one-off, sent with the render, leaving the shot's own target alone.
Under it, the size and length are **that target's, for this shot** — not a preset. That matters because a target's frame grid decides the length: one
shot came out 448×256 at 124 frames on H3, 448×256 at 129 on LTX and 640×352 at 125 on Wan.
The dialog asks the server for the real numbers (P9), so what it prints is what you get.

An override you set on the shot doesn't travel: overrides belong to a target, so a one-off run
on another one uses that target's own defaults. The Inspector says the same thing the other way
round — when a field is overridden it shows **Built: steps 4 · model …**, what the build
compiled, so you can see what you have changed it from.

### Noting what's wrong with a pass

A proxy pass exists to show you structure: what happens where, and what is wrong. **P10** gives
that review a notepad — `<episode>/_issues.json`, filled while you watch and emptied when the
problems are fixed.

**While you watch:** press **n** (in Play all it notes the clip on screen and pauses; otherwise
the selected clip), or right-click a clip and choose **Add issue…**.
A small box opens with the shot and the take it is about; type a sentence and press **Enter**
(Shift+Enter for a second line). Its **Category** can file the note as what kind of problem it
is: identity, wardrobe, place, light, morph, artifact (the render itself breaking: a lattice,
lines, smears), action, camera, count, cut, lipsync, text, performance (the acting: delivery,
reactions, how people play off each other) or other. Leaving it at **(none)** is fine. `i` and `o` are still trim-in and trim-out at the playhead, as
in any NLE, which is why the note key is `n`.

**Issues** in the Shots toolbar shows how many are open and opens
the list, where
**Copy export** puts the whole document on the clipboard for an assistant, **✕** resolves one,
and **Clear addressed** empties the ones whose shots you have already fixed. Once the notes
are in more than one category, **Show** narrows the list to one (and **Re-render noted** to
its shots). A clip with open
notes shows the same speech bubble in the timeline.

The same thing from the command line:

```
seriesmith issues Shows\ep05 --proxy --add sh0140 "Kell enters from the wrong side" --category action
seriesmith issues Shows\ep05 --proxy --add-from notes.txt    # one "sh0140: …" per line
seriesmith issues Shows\ep05 --proxy                         # the list
seriesmith issues Shows\ep05 --proxy --export                # one document to paste
seriesmith issues Shows\ep05 --clear --addressed             # empty what is done
seriesmith issues Shows\ep05 --history                       # every note that has gone, counted
```

Each note **snapshots what produced the take**: the script's lines for that shot, the prompt the
pipeline compiled from them, the reference pictures it used, and the rendered file. That is
deliberate — the note is about the shot *as it was rendered*, so when you paste the export into
an assistant it sees what actually caused the problem, not whatever the script says after you
have started editing. Editing the script later never rewrites a note.

A shot that has since been rebuilt or re-rendered reads **(addressed)**. Nothing is deleted for
you: `--clear --addressed` empties those when you are satisfied, and an episode with no issues
has no issue file at all.

**Nothing is lost when a note goes.** A note you resolve or clear moves to the show's history,
`_history.jsonl` beside `series.json`, marked with how it ended: **rebuilt** (you changed the
script or the series config), **rerendered** (a newer take), or **dismissed** (dropped with
nothing changed). `seriesmith issues <episode> --history` lists it with a count per category and
ending. Over a few episodes, that shows which problems keep coming back, and whether a script
edit fixes them or only a new take does.

### Flagging clips to come back to

A note is for an assistant: it snapshots the script and the prompt so the script or series
config can be rewritten. When you only want to remember a clip, to re-render it or change its
prompt yourself, **flag** it instead. In Play all, press **M** to flag the clip on screen.
Playback keeps going, so you can flag clips in one pass through the cut. Press **M** again on a
flagged clip to clear its flag. Outside Play all, M flags the selected clip; the clip's menu has
**Flag to come back to** too.

A flagged clip has a pink flag in its corner, and the timeline's header counts them. Click the
count, or press **Shift+M**, to go to the next one. A flag changes nothing that is played or
exported. A locked clip can still be flagged. Each pass's cut keeps its own flags (in
`cut.json`), and Ctrl+Z undoes a flag like any cut edit.

```
seriesmith cut Shows\ep05 --proxy --flag sh0140      # --unflag to clear; --show lists them
```

### Marking clips for faces

While you watch the dailies, press **R** on a clip whose faces need refining: a wide or a
medium-wide where a face came out smeared or garbled. It works like **M**: in Play all it marks
the clip on screen and playback keeps going, outside Play all it marks the selected clip,
**R** again unmarks it, and the clip's menu has **Mark for faces** too (In the cut ›). A marked
clip has a lime figure in its corner, left of a flag (its own mark, like the flag: it never
folds into the badges' overflow); the timeline's header counts them, and **Shift+R** or a click
on the count goes to the next one.

R turns the clip's faces the other way and keeps that as the clip's own answer, either way:
**marked** (true) or **kept out** (false). It's the last word, over the series setting below
and a shot's own `post.faces` in overrides.json, so a clip you mark or unmark stays as you left
it whatever the series says later. When the series refines every shot, R on a clip keeps it out:
it gets a grey figure with a minus (**Keep out of faces** in its menu). **Faces as the series
says** (In the cut ›, shown once a clip has a mark either way) clears it.

The mark is the clip's faces setting. The Post dialog for one take shows it as **Refine faces**
(ticked when the clip is marked) and saves what you leave it at as the mark when you queue; for
several takes or the cut it says how many are marked and offers **Also refine every other clip,
this run**.

A mark changes nothing played; it says the clip's faces get refined wherever it's finished:

- **Upscale** (the cut menu's **Upscale the cut**, a take's **Upscale…**): a marked clip's face
  pass is queued right behind its upscale.
- **Post-process** (any choice, by the recipe or for the run): a marked clip's post refines its
  faces too, so a later SeedVR2 clean-up doesn't drop them. Only a post that turns faces off
  outright (`"faces": false`) leaves them.
- **Master**: with Post-process by the recipe, a marked clip's post adds faces to it; with
  Post-process **Off**, a marked clip gets a post of faces alone, and the master plays that post
  for it and the upscale for every other clip.
- **Refine faces on marked clips…** (the cut menu) does it now, for clips already upscaled.

So: watch the dailies at render size, mark as you go, then upscale, post and master as usual.

Not wanting to mark at all: **Series settings → Finishing → Post: refine faces → every shot**
refines every clip but those kept out with R (the Post dialog counts them). The default,
**clips marked with R**, is the mark alone.
A locked clip can be marked; each pass's cut keeps its own marks, so mark in the pass you'll
upscale. A clip whose post was already made another way is kept as it is (as any post made with
other settings is): post it again, or master with **Conform**, to add its faces.

```
seriesmith cut Shows\ep05 --mark-faces sh0370        # --unmark-faces keeps it out; --clear-faces: the series'; --show lists them
seriesmith post Shows\ep05 --only sh0370 --faces      # once it's upscaled
```

### A clip's colour

The inspector's **In the cut** section has six sliders for the clip: **exposure** (stops),
**contrast**, **blacks** (lift or crush), **saturation**, **warmth** (amber or blue) and
**tint** (magenta or green), each at 0 as shot. Warmth and tint together correct any colour
cast. Drag one and the
viewer shows it at once (the shot's takes, and Play all); let go and it's saved in the cut.
Double-click a slider to put it back to 0; **Reset** clears them all. It's not a grade: one
simple adjustment to bring a clip in line with its neighbours. Real colour work goes to
Resolve or Premiere with the cut's clips.

**Match the sequence to this by** (above the sliders, or **Match the sequence to this** in a
clip's menu) sets the sliders of every other clip in its sequence so they look like this one,
as it is now (its own sliders included). seriesmith looks at a few frames of each clip and
finds the settings that bring it closest to this clip. There are three ways to compare:

- **Skin**: the people's skin. Exposure, warmth, tint and saturation are set so the faces
  sit in the same light, whatever else is in the frame; contrast and the black point stay as
  they are. Usually the best across different framings (a wide shot and a close-up, or two
  models). A clip with too little skin in it is skipped. Two actors with different skin
  tones pull each other's colour a little.
- **Frame**: the whole picture, all six sliders. Good between shots of the same setup. Across
  different framings it matches what's in them as well as the light: a frame full of green
  dresses pulls a pale close-up green.
- **Luma**: the brightness alone. Exposure, contrast and the black point are set; warmth,
  tint and saturation stay as they are. Handy after Skin, or when only the exposure is off.

It takes a few seconds. The result is a starting point: check each clip and adjust its
sliders. Locked clips are left alone, and Ctrl+Z undoes the whole match.

### Fades and dissolves

A clip can **fade in** from black at its start and **fade out** to black at its end, each on
its own: a scene can fade out and the next come in on a cut. It can also **dissolve in** from
the clip before it: the two overlap, and the cut is that much shorter. Set them in a clip's
menu (**Fades and dissolve ›**: 12 frames, or off), as frames in the inspector's **In the cut**
section, or by dragging on the timeline:

- Each curve has a small handle at its inner end. Drag it to make the fade or dissolve longer
  or shorter; drag it back to the clip's edge (or the join) to take it off. A tip shows the
  length as you go, Esc cancels, and Ctrl+Z undoes it.
- A clip with no fade shows a handle in each top corner when you hover it: drag one inwards
  to make a fade in or a fade out.
- A dissolve starts from the menu; then either half's handle sets its length.
- A locked clip has no handles.

The timeline draws them as thin curves over the clips, as long as they last: a fade in rises
from the clip's bottom-left corner, a fade out falls to its bottom-right, and a dissolve is
an X across the join (each clip gives half its length to it, so the timeline is as long as
the export). Hover a curve for its length. Play all shows the fades; a dissolve plays as a
cut at its middle, so the timing stays the export's. Exporting makes them for real. A join
with a dissolve has no fades, and one that doesn't fit the clips is left out (the export
says which).

**A clip whose colour is out of line** with the rest of its sequence (brighter or darker,
flatter or punchier, warmer, cooler, a green or magenta cast, more or less colourful) has a
small badge on the timeline: three colour circles in a ring. Hover it to see what's off.
Its colour counts, so fixing it with its sliders, or with **Match the sequence to this** on
a clip that looks right, clears the badge. A sequence needs three clips with takes
to have a "rest" to compare with. Every take is measured as it's made; for takes made
before this, the Cut menu's **Check colour** measures them once.

The take isn't changed: the colour is applied when the cut is exported (Export, Titles, 2x and
Master all assemble it). A clip with a colour has a palette icon on the timeline. It's part of
the pass's cut, so Ctrl+Z undoes it, a locked clip keeps it, and each pass has its own.

### A profile for one take

New take… has **Profile…** beside the output's size when the series config has
profiles: picking one sets this take's model, steps and LoRAs from it and opens the
prompt with its look words and lens, as `profile:` would in the script. It changes this take
only (tick **Save these as the shot's override** to keep the model settings); to give a shot
or a sequence the profile for good, set it in the shot form or write `profile:` in the script.
Series settings' **Profiles** section makes and edits them: each has its look words, a lens,
the video model, steps, attention (H3's: Spark, full, or a faster full), and LoRAs. Or start from a shot you've set up the way you
like: the shot form's **Save as profile…** (beside its Profile) keeps that shot's lens, video
model, model file, LoRAs, steps and `attention:` as a profile under the name you give, saves the
series config, and puts the shot on it (its own lines for those go, or they'd still win); Save
the shot to keep that. Other shots and sequences then take it with `profile:`.

### Re-rendering part of a take

Right for a take that's good except for a stretch: a hand, a yawn, the last two seconds. **Re-render part
of this take…** (a take's right-click menu, or the button under the shot's viewer) opens the take in a player. Scrub to where it goes wrong and
press **Start here**, then **End here** or **To the end**, or type the times. It works at any length.

**Change the prompt as well.** It opens with the prompt this take used. A new seed alone changes details such as the
background and hands and usually keeps the same action, so describe what should happen in those frames ("a small tired yawn, then he blinks and settles back").
Every run takes a new seed, and the result is a new take: the one you started from stays, and the cut only changes if it follows the newest take.

- **What stays:** the whole clip is sampled, with everything outside the range held, so there's no join. A few frames either side
  of the range change slightly. The new take has the original's frame count and sound.
- **Dialogue:** the sound is the original's, so a mouth that changes can drift from the words. Check the lip sync.
- **A flaw outside the range stays.** Held frames also steer the new ones, so a flaw all through the clip needs a full new take.
- **Which models:** H3 Ref2VA, Singularity, H3 Hybrid, Pika H3 Flex, FastH3 and LTX-2, on local ComfyUI. A take from any other model can be brought in: it's encoded from its video into the model you pick, at its own size as near as that model allows. A take at another frame rate than the model's is refused. A take kept without a latent (usually a proxy) is encoded the same way.
- **What encoding costs:** the kept frames are softer, and on LTX-2 the outer edge of the frame goes slightly darker. A take that kept its latent on the model you pick avoids both, so use that model when you can. An H3 encode adds about 40 seconds.
- **On LTX-2:** it works in steps of 8 frames, so the change can reach further past the range: in three tests, up to 5 frames before it and up to 10 after. A take encoded and rounded up to LTX-2's frame grid is trimmed back to its own length, and keeps no latent of its own.

### Keeping a take's frames

**New take like this one…** (and the Inspector's **New take…**, which is the same dialog) has
**Keep the frames (PNG sequence)**. It writes every frame of that take beside its mp4:

```
<episode>/renders[_proxy]/<shot>/frames/<shot>_t<NN>_000000.png …
```

For a shot that is right but for a frame or two: retouch those PNGs and re-encode the
sequence yourself. It costs ~2.5 s a shot and a few hundred MB a take, so it is per render
rather than a setting — the one-click **Generate (new seed)** never keeps frames.

A render is reproducible, so you can also fetch the frames of a take you already like:
re-render it with **that take's seed** (New take… → seed *same*, or type it) and tick the box.
Verified 2026-09-22 on this machine — two renders at one seed gave byte-identical frames and
mp4 — but it is worth confirming after a ComfyUI or driver update before you rely on it.

### The graph a model renders with

Each target renders a ComfyUI workflow, and the **Models** window (Model: → **Add / validate
models…**, or the sliders button beside any model picker) shows which copy of it is in force,
per target:

| It says | What that means |
|---|---|
| **repo** | the graph seriesmith ships, in `targets/<kind>/<id>/workflow.json` |
| **ComfyUI** | a workflow of that name is saved in this ComfyUI, and it wins |
| **$VAR** | that environment variable points at a file, which beats both |
| **edited here** | the graph in force isn't the repo's — ignoring everything a render
  patches anyway (model, LoRAs, prompt, size, seed, the episode's folder) |

To change how a model renders, press **Copy to ComfyUI**: the repo's graph is written into
ComfyUI's workflows under the name the target looks up. Open it on the canvas, change what
you like, save — from then on your saved copy is what that target renders. Your own graph
works the same way: save it in ComfyUI under that name (the Models window shows the name,
with a copy button). **Revert to the repo's copy** deletes the saved one and puts the shipped
graph back; it never touches an environment variable.

What a render sets per shot stays out of your hands: the prompt, size, length, seed, model
and LoRAs are written into the graph at queue time, so editing those widgets on the canvas
changes nothing. Everything else — samplers, extra nodes, upscalers, how the picture is
built — is yours.

From the command line: `seriesmith targets` prints the same per-target line, and
`--install-workflow <target>` / `--revert-workflow <target>` are the two buttons.

### The Models window

Everything about the models a show can use is in one window: **Model: → Add / validate
models…** in the Shots tab, or the sliders button beside every model picker (the shot
inspector's and Edit shot's video model class, New take like this one, Render's run target,
the Refs tab's refs / keyframes / voices models, and the series settings' four). It opens on
**All targets**:

- **Add a model**: a Comfy Router model from its catalog, or a workflow of yours (below).
- **Hosted models to try**: the Router models seriesmith ships untested (drafts). **Probe**
  one — a shot for a video model, a ref for an image model (one picture: a character's first
  view, or a keyframe to see its pictures go in) — look at the take, then **Enable** it: it
  joins the pickers in every show (kept in seriesmith's settings, `enabled_drafts`), and
  **Back to draft** takes it out again.
- **Your own models**: the ones added here, for every show or for this show only.
- Each model's **details** (its row in the table, or the picker at the top) say what files it
  needs and where its graph comes from, and carry its **Limits**.

### Comfy Router models

A hosted model needs your Comfy API key (Settings) and no GPU. seriesmith ships the ones it
has tried (Seedance, Kling, Wan, Veo, Runway, hosted H3; Nano Banana, Seedream, GPT Image,
Flux, Qwen, Krea 2 and more: **Hosted models to try** and the pickers list them) and a few
drafts. To add another: **Add a Comfy Router model…**

1. **Pick it.** Router's catalog, narrowed by typing any part of an id and by Video / Image
   / All (a guess from the name). A model already added says so; one whose name says
   text-to-video is marked (seriesmith draws from pictures, so it will be refused).
2. **Read it.** seriesmith reads the model's published schema and proposes where a shot's
   (or a ref's) prompt, pictures, length, size, seed and sound go. A field written for
   several models at once is flagged **Check this**, its text beside it: that's where a
   limit hides that the schema states only in prose (Seedance 2.0's 4–15 s, Wan 2.7's
   720P/1080P).
3. **Its limits**: the form below. Correct what the prose says.
4. **Dry run (free)**: the exact request for a shot (or a ref) you pick, nothing sent.
5. **Save** for every show (beside seriesmith's settings) or this show only. It's a draft:
   probe it, then enable it.

What a hosted take costs is the provider's; Router's own figure is recorded on the take when
it reports one (in the provider's units, which aren't Comfy's credits). While Router runs an
account's requests in turn, the Jobs window says where each is: *waiting at Router (#2 in
line)* or *running on Router*.

### Limits

Every video model, and every hosted image model, has a **Limits** card in its details: one
line, and **Edit**:

| | Local workflows | Hosted models |
|---|---|---|
| Length | the frame grid (LTX `8k+1`, H3 `17k+5`, Wan `4k+1`), the trained length | whole seconds: a range or a set |
| Size | the multiple (64, 32, 16), snap or refuse, the longest side, the pixels, or a list of the only sizes it takes | the resolutions (named, or WxH) |
| Prompt | — | the longest, in characters: a longer one loses its style line first, then the place and looks, keeping the action and dialogue |
| Pictures | needs a first keyframe | how many (a total, the plate counted), first and last frame, how they're sent (a link, inline, the Seedance library) |
| Sound | — | whether it makes any: off, its prompt has no quoted lines |

A change to one seriesmith ships is kept on this machine (settings `target_limits`) — **Back
to shipped** drops it; a change to your own model is written into its target.json.

### Your own model, from your own workflow

A workflow of yours can become a model, video (for shots) or image (for refs and keyframes).
Save the graph in ComfyUI, then **Add a model from a workflow…**:

1. **Pick the workflow, say what it makes (or leave it on auto), and Read it.** Auto reads
   the graph: a video node, a frame count or a video save makes it a video model; otherwise
   it's an image model. seriesmith works out which widget takes the prompt, the negative,
   the size, the length, the seed, the steps, the sampler and each model file.
2. **It can end in any save node.** SaveVideo, SaveWEBM, an animated WebP or PNG, Video
   Combine (with its sound), a frames saver, SaveImage, a node pack's own: the best of the
   graph's outputs (a video file, then an animation, then frames; a save before a preview)
   is the take, and seriesmith saves it in that node's place. When the node takes a finished
   video, the node making the video is the one replaced. Other outputs are dropped.
3. **An image model's LoadImage nodes are its pictures.** Without any it's text to image (a
   character's views, props, plates); with them it edits, and each take's pictures go into
   them in order — an edit's source, a keyframe's characters then its plate. Every take
   needs a picture, so an edit workflow is for keyframes and edits.
4. **Read the notes.** **Errors** stop it being saved (the graph itself is wrong);
   **warnings** are worth checking (the longest length is a guess, where the keyframe goes
   in, a model file seriesmith can't check); **notes** say how the graph was read (which
   node saves, links cut so a shot's value goes in, widgets left as you set them).
5. **Answer what no graph can state** (a video model: the frame grid, size multiple, fps,
   sound, whether dialogue is spoken) and **Save** — for every show, or this show only
   (`<show>/targets/<id>/target.json`). It's a draft until enabled; **Probe** it first.

`seriesmith target-from-workflow <workflow> [<episode>] --save` is the same thing without
the UI (`--save --every-show` for every show).

### A character or a place from a frame

It's in **the viewer**, the player above the timeline: double-click a take to open it there,
play or scrub it to the moment you like, and right-click **the picture itself** →
**Frames › Character or place from this frame…**. The same menu from a take's thumbnail, the
timeline or the shot list has no frame to take, so there it only says where to go.

- **A new character**: a name, who they are in the frame ("the woman in the red coat, on
  the left") and, if you like, what they look like (said in every shot they're in). The
  frame goes to an edit model (the series' own, or one you pick: FLUX.2 Klein edit, Qwen,
  ...), which cuts them out onto a plain background as their three-quarter view; their
  side, back and face views are then drawn from that one, each picked as it comes out,
  and stitched into their sheet.
- **A new place**: a name; the edit model takes the people out, leaving the place as its
  plate.
- **For one there is**: the frame, cut out (or as it is), as a new candidate of a
  character's view or a place, beside its pictures (and, for a character, its other views
  drawn from it too, as candidates); you pick which is live.

**Use the frame as it is** skips the edit. It all goes on the queue; the Refs tab shows the
candidates as they arrive, and any view can be made again from there.

### The storyboard

**Storyboard…** in the Shots tab plans an episode from a story structure: each beat's target
against its real shots, shots with no model yet, an animatic from dropped pictures, and converting to a
model. It edits the script directly. See [STORYBOARD.md](STORYBOARD.md).

## Refs

Used heavily at the start of a series and rarely afterwards, if the references come out
right. Every character view, prop, plate, voice and shot keyframe the series config and
script call for is listed here.

- **+ Add** at the top adds a character, group, prop, vehicle, location or voice to the
  series config, on its card (as each group's **+ Character**, **+ Prop**, **+ Place**,
  **+ Voice** does); **Series** opens Series settings. **Drop pictures on a group's +** (sound
  files on **+ Voice**), here or in Series settings' Cast and places, for a new entry each: named
  Character 1, Location 1 and so on, the file its live picture or sample, and its required words
  "as in the reference picture" ("as in the sample") until you rewrite them on its card. On a
  card, **Rename…** changes the id of something no shot uses: its pictures, takes and voice
  sample move with it. It's refused while any script or other entry names it.
- **Made with** names the models that make refs, keyframes, edits, turns and voice samples;
  **Change** opens their pickers: **Refs render with:**, **Keyframes with:**, **Edits
  with:**, **Turns with:** and **Voices with:** (a choice here is this episode's, kept in `overrides.json`,
  with the `series.json` line to make it the series default; none when `series.json`
  already names that model); a ref with its own model
  keeps it. **Edits with:** lists only the models that can edit a picture: it is what
  Edit and Relight start on, unless you pick another in their own dialog. **Turns with:** is
  the model **↻ Turn** runs on: **Automatic** (Qwen 2.1 + angles when it's installed, else
  the Edits model), **Qwen 2.1 + angles**, or any other edit model, told the turn in words.
- **this episode / all / missing** filters the list; **List / Board** (remembered in this
  browser) shows the refs as rows that open to their candidates, or as a grid of their
  pictures, each group ending in an add tile. A click on a picture opens that ref in the
  list. A character shows its face (its face view's pick, else its three-quarter view's,
  else the sheet's face panel; a one-picture character, `sheet_panels: 1`, its whole
  picture), which tells the cast apart at a glance; the four-panel sheet is in its open
  row, and double-click opens it. A character marked one picture whose picture is a
  four-panel sheet says **sheet marked one picture**: renders send the whole strip, so set
  its card's Picture layout back to the four-panel sheet. (A card that takes a picture
  you have marks the character one picture only when the picture isn't a sheet's shape.)
- A shared ref whose live file another episode picked (the series' `../refs/` layout) says
  so when it's open, and lists that episode's candidates, read-only (each episode keeps its
  own): **From ep01**, the live one first. Double-click one to see it whole.
- **Click a ref** to expand it; **double-click the ref's row** (or its picture on the board)
  to open every picture of it in the [gallery](#the-gallery), its live one large; a group's
  header, double-clicked, opens the gallery on that group (Voices': its Sound tab, on the
  Voices chip), and **Gallery** beside the filters on every ref.
- **Double-click a candidate** (one of the four view images) and it opens against the live
  one, for comparison.
- **Click a candidate** to see what made it: its model, settings and prompt. **show all**
  opens the whole prompt in a box to select (a click selects it all), and **copy** puts it
  on the clipboard, to run it somewhere else.
- **Voices** has **Generate missing**: a voice sample for each character with none (and
  none on its way), each a candidate to listen to and pick, as Clone speaks in it. A
  character with no voice sample yet takes its first finished one as its sample (the series
  config gains its `voice_sample`); later ones wait for you to pick.
- **A voice on H3.** The voice models (**Voices with:**, or a voice's own **Voice model**)
  include H3 Ref2VA, marked **(sound only)**. On it, **Generate** renders a shot where the
  character speaks, tiny and for its sound only, the voice made from the character's
  description (never cloned from its sample): its longest line in a shot of its own, or
  the line you type under **the line it says…**, always in a calm, natural, everyday voice (a
  sample is their ordinary voice; each shot's note colours it when the shot renders). Each
  read lands as a candidate when it's done. A character with no lines in the episode has
  nothing for it to say: open an episode it speaks in.
- **Dub tracks** (after the refs): the shots that have one, or whose sound is set to dub,
  as shot keyframes list only those there are: its lines, how many it has and its sound.
  **Generate** makes another; open a row for its dub tracks (play, **Use**, make another on
  another voice model), or **Sound…** for its whole Sound card. A shot's first dub track
  comes from its Sound card or **Generate dub tracks** with shots selected.
- **Dialogue, Music, Effects, Ambience** (after the dub tracks; voices and dub tracks are the
  dialogue's): **Dialogue** is the Dialogue track's **Voices only** for the pass, with **Make
  voice stems** and how many are split, then every shot in the cut: what the track plays for it
  (whole, voices, silent), **Whole** and **Voices** to hear each side alone, its own way
  (**Track's**, **Whole**, **Voices**) and **Split again**. **Music** lists the episode's cues, how many takes each has and whether it's in this pass's
  mix; a row opens the cue window. A cue in the mix has **plays in the mix**: untick it to
  silence the cue in this pass's mix and Play all without taking it out (Ctrl+Z undoes it).
  The **trash** button deletes the cue (below). **Effects** lists every shot with effects made in this pass
  (picked or not): its takes, which one plays and whether it's stale. A row opens to its takes
  (fetched then): its **sound line** (the shot's `sound:` line, what the effects are made from:
  edit it and **Save** writes only that line into the script and rebuilds, **Save and make**
  then makes a take from it), play one alone, **Pick** it, **Make again** (on a model of your
  choice), **Mute**, or **No effects**. Then the files on that lane of the pass's mix, where each starts
  (it moves with its shot) and its level, with a button to show the lanes and one to take it out
  of the mix (the file stays).
  **Ambience** lists each place's **ambience bed** first: the place (a location, with its
  angles and relit versions), its `ambience` words, how many of this episode's shots it plays
  under, its takes and whether it's made. Open a row (its takes are fetched then) to play the
  live bed and each take, **Make it** / **Render again** (on the default model, or pick
  another beside it), click a finished take to make it the bed, or **Mute** the place in this
  pass's mix. A take is finished as it lands: its first and last 1.5 s off, brought to the bed
  level. Then the files on the ambience lane, as for Effects. A file goes on from a shot's menu
  (Sound ▸ Add an effect / ambience from a file) or by dropping it on the lane.
- **The +** on the Music, Effects and Ambience heads, as on the cast groups, opens a small
  dialog. **+ Cue**: a new cue over a span of the cut, its first and last shot (or a sequence's
  button for all its shots; it starts on the shots selected, else the sequence under the
  playhead) and **Score** or **Song**; **Make the cue** opens it in the cue window. **+ Effects**:
  the cut's shots by sequence, each sequence with a box for all its shots, ticked to start on
  the shots without effects (a shot with them shows its take), and the foley model (the
  default first); **Make effects** queues them. **+ Bed**: the places the cut's shots are at
  (an angle or a relit version is its place, unless it says its own `ambience`), each saying
  whether its bed is made and whether it has words; say what's heard there (new words are
  written to the location's `ambience` in the series config, and the episode rebuilt), pick the
  model when there's more than one, and **Make it**. **Drop a sound file on any of the three**
  and it goes on that lane from the playhead, or the cut's start: a file of your own, not a cue
  or a bed. Files on the music lane are listed under the cues.
- **Right-click is your browser's menu here**, not the editor's context menu. The Refs tab
  has buttons instead.
- **Expand the prompt** (it shows the series config's wording) to edit it, change the
  model, add LoRAs, or change the seed and steps. Settings above the views are shared by
  all five; the prompt is per view.

### Making references

- **Generate** makes candidates. The view selector and the count beside it decide which
  view and how many, each with its own seed — **you do not have to redo all five views.**
  If only the back view is wrong, regenerate the back view. **All five views** makes the
  three-quarter, waist up, face, side and back on one seed.
- **Import…** takes an image from the machine `seriesmith serve` runs on, and you can drag a file onto a slot
  or use Upload. Hand-made and externally generated references are the expected case; the
  generators are the fallback.
- **Generate missing** fills everything the episode needs in one go. It does the pictures —
  **not the voices.** Generate a voice from its own ref row.
- **Clear** unpicks a ref; **Discard** bins a candidate.
- **Edit** a picture (a candidate, or the live one) and the edit window opens on its
  instruction. **Relight** above it is a row of presets shown as pictures, each the same
  sample place or figure under that light: time of day (dawn to night), weather (overcast,
  rain, fog, snow, storm), light (neon, moonlight, streetlights, firelight, police lights,
  emergency red, sunbeams, a flashlight) and, for a character's view or a prop, portrait
  light (Rembrandt, rim, top light, low-key noir, soft beauty, silhouette). A plate and a
  figure each get their own wording. Picking one fills the instruction, which stays yours
  to edit or replace; the edit model changes the light and keeps the rest. **Read it
  first:** a relight names where its light comes from, and the edit model can draw in what
  it names. The presets say "any lamps already there" or put the source off-frame, but a
  model can still add a lamp, a sign or a fire: cut what the picture hasn't got from the
  instruction (rather than adding "no lamps", which puts the word in all the same), and
  compare the result with the original.
- **Re-render…** on a sequence's header (Shots tab) renders all its shots again as new takes
  with the same seeds, so only what you changed (a relight, a character's new sheet) differs.
  Your takes stay; pick the new ones as usual. **Re-render stale** above the list does the
  same for every shot whose inputs changed, across the episode.
- **Relights of your own.** **Save as a relight…** under the edit window's Relight keeps the
  instruction you've written; on an edited take, **save as a relight…** beside its instruction
  keeps it with that take's picture as its tile. Yours are offered under **Yours** in every
  show (the edit window's Relight and a sequence's Relight…), for a plate or a figure as you
  saved them; ✕ on the tile removes one.
- **A whole sequence under another light**: **Relight…** on a sequence's header (Shots tab)
  relights every plate the sequence uses at once, for a flashback, a dream or a night
  version. Pick a relight picture or say it in your own words. Each plate becomes a new
  location (`street_dusk`), made on the edit model from the plate itself, so the place stays
  and only the light changes. The dialog lists what it will make before you start. **Point
  the sequence at the relit plates** (on by default) rewrites the sequence's location and its
  shots' `plate:` lines, so the next render uses them. Pick the takes in Refs as usual.
- **Turn** (**↻ Turn** at the top of a view's column: side, back or face) draws that view
  from one the character already has, the three-quarter if it's picked, by turning the
  camera around them. It runs on Qwen-Image 2.1 with the multi-angle LoRA when that is
  installed ([FULL_SETUP.md](FULL_SETUP.md), "360s and turned views"), which turns a figure
  most surely; else on the episode's Edits model, told the turn in words. **↻ Turn with**,
  above a character's views (the same choice as **Made with** › **Turns with:**), chooses
  (Automatic, Qwen 2.1 + angles, or any edit model), for the episode; the button turns orange or red when that model isn't ready, and its tooltip
  names the model it will use. A new candidate, not picked: the same character from another
  side, rather than four views drawn apart.
- **Make 360** (a place's row, under its plate) outpaints the plate into a 360 panorama.
  Open it to look around and save a view as a new angle of the place.
- **Waist up** (a character's second column) is the picture for medium shots, where the whole
  figure's face is too small for a model to read. **⊕ Closer** draws it from the three-quarter
  view, the face taken from the face view. Once the three-quarter, the waist up and the face are
  all picked, the series config names the pictures separately and each shot sends the one its
  size asks for: three-quarter for a wide, waist up for a medium, the face for a close shot. **Picture**
  in the shot form (the script's `view:`) sends another one, the side and the back included.
  These pictures are trimmed as you pick them: the empty wall beside the figure is cut away (never
  the figure, nor the top or bottom), so a model draws them larger. The candidate keeps the whole
  picture.
- **A crop** (a place that is one part of another's plate, closer: its row says "↳ left of
  vending_alcove_night, 1.6×") gets its picture by itself, the part cut and stretched. **Upscale**
  on its row queues that part through Kandinsky ImageSR 2.0 on this machine's
  ComfyUI (the Features window has it, under Upscaling) for the detail a stretch can't give, at the **creativity** picked beside it: 0 keeps closest
  to the plate, up to 8 draws in more of its own, which a shot on that plate then copies. The
  same list offers **Steppe 2x** and **Steppe 4x** instead (Steppe 2.0, also under Upscaling); the row then says "upscaled", and the
  button **Upscale again**. When the plate it's cut from changes, it's stretched again at once,
  ready to upscale again. **Generate** instead asks the edit model to draw that part anew.
- **uncropped N** on a place's row: N medium and close shots play on its whole plate, and
  come out as wide as it. Point at it for the shots; give them a crop (+ Location, **Angle of**
  this place, **Crop**), or, if the plate is already that close, mark the place
  `framing: close` (or `medium`) in series.json.
- **no description N** on a crop's row: N close shots of a thing (no one named in them) play on
  it, and it has no description of its own, so their prompts name it by its master's first
  clause: the room, not the thing. Give the crop a short description that starts with the
  thing itself ("close on the cracked dashboard of an old pickup truck, ...").
- A character's sheet is stitched automatically once all four views are picked — or you
  supply a finished one, below.
- **A view's settings vs the character's.** Seed, model, LoRAs and steps set on a character's
  row are shared by all five views; open a view and its editor says which of the values on
  show it inherited ("Its steps come from Ada and are shared by all five views"). Change one
  there and it becomes that view's own; **Remove this view's own settings** drops only those
  and leaves the character's. A view's prompt has the series config's wording behind it, so
  **Diff** shows what you changed and **Series config** puts it back.

### A place's tour

A location (or one of its angles) with a plate has a **Tour**: pick a move (or write one),
set how long it runs, and **Run tour**. H3 moves the camera through the place from its plate
and holds; each held frame lands as one of the place's tour holds, and **Grab frame** in
the viewer keeps another. **Use** copies a hold in as a plate candidate of the location or
an angle; **Use and sharpen** queues a sharpening edit on it too. **Upscale 2x** redraws a
hold at twice its size on H3 (a 1344x768 hold comes back at 2688x1536), as a new hold to use
instead: do it before you use a hold as a plate, since close shots are cut from the plate. It
needs H3's latent upscaler, the one a take's upscale uses.

### References you already have

Three routes, and all of them are supported:

1. **Copy the file into the folder** `series.json` names. This has always worked and still
   does: the build counts it, renders read it, and if you replace it later the takes that
   used it go `stale: ref` so **Re-render stale** offers them. The row says the live file was
   "put there outside the editor", which is not a complaint — it means there is no candidate
   behind it to compare or go back to.
2. **Drop one file on a slot** (or **Upload…**). A prop, a plate, a voice, a keyframe, one of
   a character's four views — and, since P8, **a character's row takes a whole 4-panel
   sheet**: drop it there, or use **Upload sheet…**. It becomes a candidate and goes live
   without being stitched, so a second one can sit beside it and you can switch between them.
   Picking all four views afterwards stitches over it; the row always says which of the two
   the live file came from.
3. **Drop the whole lot on the Refs tab** (or **Supply files…**, which also takes a folder).
   Every file is matched to a slot by its name and you get the table *before* anything is
   sent: what goes where and why, and what was left alone with the reason. Press **Supply n**
   and they upload one at a time, each going live. Nothing is guessed — a name that could
   mean two slots, or two files wanting the same slot, are listed as left alone for you to
   rename.

Names are matched against the file each ref already names in the series config
(`walker_sheet_4panel.png`), the ref's id (`walker.png`), a view's tag or word
(`walker_02_side.png`, `walker_side.png`), a plate (`highway_dawn.png`, `bg_highway_dawn.png`)
and a voice (`walker.wav`). A trailing `_v2` or `_final` is ignored. The extension decides
between a picture and a sound, so `walker.png` is the sheet and `walker.wav` the voice.

`seriesmith supply <episode> <folder> --dry-run` prints the same table from the command
line, which is the quickest way to fill a show whose pictures are already on disk.

You can also paste an image onto a slot with Ctrl+V.

### Sharing refs between episodes

With one `refs` folder beside the episodes, a ref's **live file is the whole show's** — in a
real series that is every ref, so the editor does not badge them all as "shared". What it
tells you instead is when the file that is live *isn't your episode's doing*:

| On the row | What it means |
|---|---|
| **from ep03** | ep03's pick wrote the file that is live now |
| **not from here** | nothing has a candidate for it: it was copied in by hand, or replaced outside the editor |

**Generating candidates never touches it.** Candidates are private to the episode, and the
one automatic pick only happens for a ref with no live file at all. So regenerate freely — it
is picking, uploading, supplying and clearing that the other episodes feel.

You get a confirm when:

- **you pick over a file another episode picked.** Their pick loses and their takes go
  `stale: ref` — they can re-pick their own take to get it back.
- **you pick over a file nothing has a candidate for** (the "not from here" case). There is no
  copy anywhere: this one is gone for good, which is why the wording is blunter.
- **you clear, or discard the take that is live, on a shared file.** That *deletes* it, and
  every episode that needs it is blocked until something is picked again — so this one asks
  whoever owns it.

Picking over your own episode's pick says nothing, which is the case you are in all day while
making refs. On the command line, `seriesmith refs <episode> --clear <ref>` refuses a shared
live file unless you pass `--yes`.

### Choosing a model

The target picker sets which image model generates. They are not interchangeable:

| Target | Reads references? | Notes |
|---|---|---|
| `krea2` | No | Text to image. The default, and it holds a character across four views well because they share one seed |
| `z_image_turbo`, `flux2_klein` | No | Text to image |
| `moss_image_sft`, `moss_image_base` | No | MOSS-Image: text to image, good with lettering and layout; the SFT is the one to draw with, the base is for LoRAs trained on it |
| `flux_kontext` | One | The only edit target that takes a negative prompt |
| `flux2_klein_edit` | Up to 4 | The default for keyframes when Qwen-Image 2.1 isn't installed |
| `minimax_h3_still` | Up to 9 | The video model rendering 5 frames and keeping the first |
| `qwen_image_21` | Up to 16 | The default for keyframes when installed. Text to image *or* an edit, decided by whether there is anything to edit from. The only one with a usable denoise; cfg, scheduler and negative prompt are ordinary settings |
| `flux3_klein` | Up to 10 | FLUX.3 Image Klein: text to image *or* an edit, as `qwen_image_21`. cfg, scheduler and negative prompt are ordinary settings |
| `flux3_klein_turbo` | Up to 10 | The step-distilled FLUX.3 Klein: the same in 16 steps at cfg 1, so no negative prompt |
| `minimax_h3_image` | Up to 16 | MiniMax-H3-Image: text to image *or* an edit, as `qwen_image_21`, in 6 steps at cfg 1 (no negative prompt). Draws at about 4 MP; uses H3's own text encoder |
| `fasth3_omni_still` | Up to 9 | FastH3 Omni rendering 5 frames and keeping the first, as `minimax_h3_still` |
| `fibo2_dev` | Up to 4 | Fibo 2.0: text to image *or* an edit (relights too), 50 steps at cfg 5. Non-commercial licence |
| `fibo2_edit_turbo` | Up to 4 | Fibo 2.0's 4-step edit model: edits only, so not for a character's first views |
| `hidream_o1` | Up to 10 | HiDream-O1-Image: text to image *or* an edit, as `qwen_image_21`, 40 steps at cfg 5 with a negative prompt. Draws at about 4 MP |
| `hidream_o1_dev` | Up to 10 | HiDream-O1 Dev, distilled: the same in 28 steps at cfg 1, so no negative prompt |
| `ideogram_46` | Up to 4 | Ideogram 4.6 dev: text to image *or* an edit, in 12 steps with no negative prompt. Its prompt is a JSON caption seriesmith writes; a free edit keeps everything it didn't change pixel for pixel |

The hosted image models (Nano Banana, Seedream, GPT Image 2, Flux Kontext Pro, Krea 2 on
Router, …) are under **Comfy Router (paid)** in the same pickers; most of them take
pictures to edit from. `seriesmith targets --kind image` says which are installed.

### Wardrobe variants

A subject with `of:` in the series config is the same character in different clothes, with
its own sheet ([AUTHORING.md](AUTHORING.md), "A wardrobe change is a new subject"). How its
views are made depends on the model:

- **On an edit model** (`qwen_image_21`, `flux3_klein`, `flux3_klein_turbo`, `minimax_h3_image`, `flux2_klein_edit`, `flux_kontext`,
  `minimax_h3_still`, `fasth3_omni_still`, `fibo2_dev`, `fibo2_edit_turbo`, `hidream_o1`, `hidream_o1_dev`, `ideogram_46`) each view is generated **from the character's own matching view** —
  the towel's back panel is an edit of their back panel.
- **On a text-to-image model** there is nothing to edit from, so it draws the variant from
  its `design` **on the character's seed**. Closer than a fresh draw, but not the same
  thing.

**Order matters.** A whole pass plans every job before anything is picked, so in the first
pass a variant has nothing to edit from and comes out cold. Run the pass, let the
character's views pick, *then* regenerate the variant. To check which happened, select the
candidate and read the **drawn** row: `edited from Dana (three-quarter)`, or `from the
prompt alone`.

## Importing a series or an edit

**Import…** (in **Project folders**, beside New series/project… and New episode…) asks which:
**An edit (FCP7 XML)…** (above: the wizard's From an edit), or a seriesmith series, which brings a
whole season in at once:
pick the scripts (`Files…`) or a folder of them (`Folder…`), with one series config for the
lot or one per episode (a `series.json` beside a script, or named after it). Each script
becomes an episode folder under the show you choose, named from its header; the import
says which went in and why any didn't (a script with no header, a config that doesn't
build it). Then build and render them as any other episode.

## Features: installing models, node packs and tools

**Settings → Features…** lists what can be added to this install, grouped as
[FULL_SETUP.md](FULL_SETUP.md) has it: video and picture models, H3's sparse attention,
voices, music, ambience and effects, upscaling, post-processing, 360s, turns and relights,
the hosted models' Comfy API key, seriesmith's node pack, comfy-api-proxy and ffmpeg.
Model files and ffmpeg it installs; a node pack, Python package or the API key it says
how to put in (ComfyUI-Manager, the pip command to copy, or Settings).

- **Each feature** has a checkbox and a status: **Installed** (ticked, greyed), **Partly
  installed**, **Not installed**, or **Restart ComfyUI** (a node pack is in, not loaded
  yet).
- **The chevron** lists the feature's files, packs and packages, each with where it goes
  and its size. A gated file links its licence page.
- **The foot** adds up what the ticked features still download; each file shared between
  features counts once.
- **A node pack, Python package or API key** missing shows how to put it in under its
  feature: ComfyUI-Manager for a pack and the pip command for a package (each with a copy
  button), Settings for the Comfy API key. A feature made only of those can't be ticked.
- **Install** queues the rest. The card on top follows each item (a download's bytes)
  and has **Stop**. A stopped download resumes next time. When seriesmith's own pack was
  linked, it says to restart ComfyUI.
- **Gated files** (LTX-2.5, FLUX) need a **Hugging Face token** in Settings and their
  licence accepted on Hugging Face. Without them the file fails, saying which.
- **What's missing** has an **Install** button beside each file with a known download
  (it opens Features to show the progress), and one beside each missing node: it links
  seriesmith's own node pack, or names the pack that provides the node and how to put it
  in (ComfyUI-Manager, or its repo to clone), or, for one of ComfyUI's own nodes, says to
  update ComfyUI.

## Where shots render

Every render, reference, voice, upscale, post and tour is a **job**, and a job runs on a
**backend**: `local` (your own ComfyUI), `cloud` (Comfy Cloud),
`deployment:<target>` or `router` (a hosted model). **Render on** in the top bar (on top of
seriesmith Shots inside ComfyUI) picks one for every render from the page this session, and
the Render dialog's own row for that request: every backend this machine is set up for, a
greyed-out one not answering. Left at **each shot's own**, a shot uses its own (an
override), the episode's, the series config's `series.backend`, else its target's first. A
hosted target (Seedance, Krea 2 on Router) only runs on `router`; a shot sent somewhere its
target can't run says so in its error ([SETUP.md](SETUP.md) sets backends up). The take's record says
where it ran.

## Jobs

The **Jobs** button (top right) shows how many jobs are queued and running; it opens the
queue:

- One lane per backend. Your own ComfyUI runs one job at a time; a cloud backend several.
- Each job shows what it is (`ep02 sh140 t03`, a ref view, an upscale, a tour), its
  progress, and its log (where it ran, what it held or started from, how it ended). A job
  that succeeded shows what it made: the take's frame, the ref's picture, the upscaled crop.
  Its picture and its name open what it was for, in its episode: the shot in Shots, on the
  take it made, or the ref in Refs.
- **Cancel** stops a running job or takes a waiting one off the queue (its take is marked
  failed, `canceled`). **Cancel all**, at the top, does that to every job once you confirm: the
  waiting ones leave first, so none of them starts as the running ones stop. Each lane lists its jobs in the order they'll run: the running ones, then the waiting ones in turn. **Earlier** / **Later** move a waiting job one place, and **To the front** makes it the next to run; a lane can be
  **paused** (**Pause** / **Resume**), which lets the running job finish and starts nothing
new.
- **Again** runs a finished job once more, as a new take with the same settings. On a
  paid backend it first asks whether the old run finished after all (a lost connection,
  not a failed run): if it did, that run is collected into its take instead of paid for
  twice.
- A job that waits for another says so: a `continuous:` shot waits for the shot it
  continues, a post for its upscale.

The queue lives in the server: closing the page leaves it running, and reopening it shows
where things are. What it would lose to a restart, it doesn't:

- **A restart.** The queue keeps a list of its live jobs (`queue.json` beside the
  settings file). When `seriesmith serve` starts again, a job that had reached its backend
  is found again by its run's id and collected as if nothing happened ("(found again)" in
  Jobs): on your ComfyUI (by its prompt id), on Comfy Cloud, a deployment or Router.
  A job still waiting in seriesmith's queue (your ComfyUI takes one at a time, so after a
  big **Generate missing** most are) had cost nothing: it is queued again by itself, in the
  order it was queued, keeping its take number, and nothing is left failed.
- **A dropped connection.** A run's backend out of reach (the network, ComfyUI
  busy loading, a 5xx) is asked again for up to 15 minutes before the run is given up on;
  the job itself goes on where it runs.
- **A hung job.** Each kind of job has a generous time limit (a render 2 hours, an
  upscale 4, a post 6, a ref picture 30 minutes, a tour 1 hour); past it, it is stopped and
  failed, saying so, so a stuck ComfyUI doesn't hold its lane for good.
- **A full disk.** A job that needs more room than is free where its files go (a render
  1 GB, an upscale or post 3 GB) is refused before anything is reserved.
- **Paid runs.** Runs on Comfy Cloud, Router, a deployment or a provider of yours are counted (**paid runs**
  in the Jobs window's title, with **reset**); a batch of them asks first, and **Settings**
  can cap them per session.

## Settings

**Settings** in the top bar (on top of seriesmith Shots inside ComfyUI) is this machine's
own, never the series'. **External accounts** has a row for each service that renders for
you, with its own key: **Comfy Cloud & Router** first (the Comfy API key, from
platform.comfy.org; paid use is billed to that account; under it, while Comfy's SDK installs
for Cloud and Router, how that is going; the Cloud address), then each API provider (Atlas
Cloud, ElevenLabs, ...: its key, **get a key** and its **docs**), and **Add a provider…**,
which opens Models on **Add a model from another API** with its provider form open (as in
[ADDING_MODELS.md](ADDING_MODELS.md)), its first model following. **Your agent** is where to get the
script-writing skill (**Get the skill**, **How to use it**), for writing or converting scripts in Claude or
your own agent over `seriesmith mcp`. **Paid runs** is the cap per session on
every billed run (Cloud, Router, a deployment or a provider; empty is none). **This computer**
has where your **ComfyUI** is, the **Video
model** and **Picture model** a series naming none renders on (what seriesmith found
installed in ComfyUI, unless you pick one), whether local renders go **through
comfy-api-proxy** (advanced; off: straight to ComfyUI), **Features…** (below), the
**Hugging Face token** for gated downloads in Features, **Folders** (your own ffmpeg; ComfyUI's
folder, when it can't be asked), **Use from an LLM (MCP)** (how to add this install to an LLM
client you use: its command line, the JSON block, the command itself, each to copy, with a
read-only switch; nothing is installed and nothing runs until the client starts it:
[COMMANDS.md](COMMANDS.md#an-llm-driving-seriesmith-seriesmith-mcp)), and **deployments** (a model built into a Comfy deployment of its own, which then
shows in **Render on** as `deployment:<model>`). Saving applies at once. They live in
`%APPDATA%\seriesmith\settings.json`; a value the environment sets (`COMFY_API_KEY`, ...)
wins and shows as such. On the standalone page opened on the PC that runs the server,
**This server** has **Stop** and **Restart**.

## The viewer

Docked in the middle of the page: the selected shot's takes (step with `←` `→`, compare two
**side by side** or under a **wipe**, **Play all** for the cut), a ref's candidates, a
location's tour (keep any frame as a hold), and a 360 in its own viewer. Drag its tab out to
float it, or dock another window beside it. It follows the selection: an episode opens on its
first shot's take, and a shot clicked in the list or on the timeline shows its take in the
cut, waiting on its first frame (a take row clicked shows that take). Double-click, or the
play button, plays it. Play all, a ref's pictures and a cue's window stay as they are when a
shot is clicked. In ComfyUI the viewer is a window: a selection moves it only when it is
already open on a shot. The shot's **takes are a column on the picture's left** (the one
in the cut ticked, the one playing outlined, a take's badge only when something about it is
unusual): click one to load it, Ctrl/⌘-click to load it as B, right-click for its menu; the
column scrolls when there are many. Under the picture, **Details**, **New take from…**,
**Re-render part of…** and **Use** (which reads **In the cut** on the cut's take).
**Click the picture** to play or pause it (as
`Space` does): a take, two side by side (they play together), Play all, the gallery, a clip's
Replace audio preview. **Scroll on the picture** to zoom in about the pointer (up to 10x),
**drag** to look round while zoomed, and **double-click** for the whole picture again: a take
or a ref's candidate in the viewer, Play all, the gallery's picture or shot. Two pictures side
by side zoom together, so the same detail stays in both; a new take or picture starts whole,
and Play all keeps its zoom from shot to shot.

**Play all** has its own **Loop** (the cut starts over at the end; remembered) and **Titles**
(remembered): the intro and outro a master puts on, played where it puts them (the intro after
the cold open, else before the first shot), the episode's title drawn on them. The cut waits
while one plays; **Skip**, or play, moves on ([TITLES_GUIDE.md](TITLES_GUIDE.md)).

**Full screen** (the button by Close, or `F`) puts the viewer on the whole screen, its
controls with it; `F` or `Esc` brings it back. The sidebar's right edge and the timeline's
top edge drag to resize the panes (double-click one to put it back); the sizes are kept
in this browser.

## The gallery

Every picture of the episode's refs, every take of its shots, or every take of its sound,
large, in one window: where the sidebar shows one ref or one shot at a time, small, the
gallery shows them all, every version with the one in use badged, and steps through them with
the arrow keys.

![The gallery: the Dean episode's characters and places in Flow](site/images/gallery.jpg)

**Opening it.** In Refs: double-click a ref (on its live picture), a group's header (on
that group; Voices' on the Sound tab's Voices), or **Gallery** (every ref). In Shots: double-click a sequence's header (on that
sequence), or **Gallery** (every take). Inside, **Refs / Shots / Sound** switches between them, and
the episode list switches episode with it open.

**The grid.** In Refs, chips for the groups (**Everything**, Characters, Props & vehicles,
Locations, Shot keyframes) and **live only** (each ref's live picture); in Shots, a list
(**Every sequence**, **In the cut**, then each sequence) and **cut only**. The **search** box
narrows either to what has every word typed: in Refs, a ref's name, kind (character, prop,
location), group, whose it is, a picture's view (face, side, back, sheet, 360, tour), the
episode it's from, or **live**; in Shots, as the Shots tab's filter, a shot's id, size, who's
in it, sequence or what happens, and a take's number (t03), its model, or **cut** (`ecu
seedance`: the extreme close-ups rendered on Seedance). Enter goes back to the arrows; Esc
clears it. Each ref or shot is a section, its versions newest first, the one in use badged **live** or **cut**, a take
with a fresh upscale **2x**. A ref whose live file has no candidate behind it (put in its
folder by hand, or brought in with the series: the Refs tab's **not from here**) shows that
file first as its **live file**, badged **live**, to look at and download; it has no prompt or
seed, and nothing to pick. Its name, clicked, narrows to it (the chip with **×** widens it
again). **Sections** or **Flow** (one run of rows, each one's pictures together, its name on
the first) and **S / M / L**, both remembered; every picture at its own shape. Hover a picture
for its view and take, a take's for what happens in the shot, and a take scrubs its frames
under the pointer. Pictures load as they come into view.

**A picture or a take, open.** A click opens it over the grid; **← →** step through the
whole grid in order, across refs and shots (**Home / End** to the ends), and **Esc** goes
back to the grid where you were. A take plays: **space**, **,** and **.** a frame, the
transport under it, **2x** for its upscale (the same switch as the viewer's and Play all's).
Beside it, what it was made with:

- a picture: its model, file, seed, settings, when it was made, the prompt it was drawn with
  and what it was **drawn** from (each picture named a link to that ref's pictures);
- a take: the prompt **it** rendered with (its own record, read when it opens, not the
  shot's prompt now), its model, LoRAs, seed, steps, size and length, its upscale, and
  **the pictures it was sent**, each a link to that ref's pictures, **changed since** where
  that picture has been redrawn since the take.

Its buttons: **Pick** / **Use** (make it the live picture, or the cut's take), **Regenerate**,
**Compare with live** / **Compare with cut** (side by side in the gallery, in step; **C**;
it stays on as you arrow through), **Download**, **Copy prompt**.

**Regenerate** makes a new one like it with a new seed: a picture with its own prompt, model,
LoRAs, steps, cfg, sampler settings and size (an edited one, the same edit of the same
picture); a take, the shot as it is now, the take its parent (as the Inspector's **Generate
(new seed)**). A picture nothing drew (imported, a frame, a 360, a tour's hold) has none.

**Saving.** Each picture has a tick and a download on hover. Tick some (**shift**-click ticks
a range; with some ticked a click ticks), and the header says how many, with **Download**,
**Select all** and **Clear** (**Esc**). One saves as itself; more save as one zip,
`<episode>-gallery-<n>.zip`, made by the server (pictures whole, a take's video, or its
upscale under 2x). The selection is kept as you change what's shown, and cleared with the
episode.

**Sound.** The **Sound** tab is the episode's sound, a section per cue, place, shot, voice
and line, each take a waveform with its length, newest first:

- **Music**: each cue's takes, theme songs among them (they're in the Refs tab's Music too); a
  take that is a series theme is badged **theme**. In use: the take the cue's item in this
  pass's mix plays, badged **in the mix**.
- **Ambience**: each place's bed, its picked take badged **picked**.
- **Effects**: each shot's effects for this pass, the one in the mix badged.
- **Voices**: each voice's samples and each line's takes from a voice model, the picked one
  badged; each tile names the model that made it beside its take number (**imported** for a
  file brought in with no model recorded), since its foot shows the words.

A video take's own sound isn't here (it's on the take), nor the stems made from other sound (a
take's voices-only stem, a recording's vocal stem). Chips narrow it to a kind, a section's
name to that one; **in use only**, **S / M / L** and the search (a cue's name or id, a shot,
a place, a line's words or voice, the take, its model, **theme**, **mix**, **picked**) work as
they do for pictures; **↻** reads the takes again (it does by itself every 10 s while some are
on the way). Hold the pointer on a tile to hear its start. A take opened plays over the grid,
its waveform with the playhead (click it to seek), **space** to play or pause, **← →** to the
next. Beside it, what it was made with (read when it opens): its prompt or words, model, seed,
when, its length; a cue's tempo asked, fitted and heard, and its score. Its buttons: **Use**
(a cue's take into this pass's mix as the cue's item, its level fitted to the arc; a shot's
effects into the mix; a bed, a voice sample or a line picked), **Regenerate** (one more take
as its own window makes one: a line on a paid provider asks first, with its characters),
**Compare with the mix's** / **the picked** (the one in use beside it, the two in step,
**X** switching which you hear; **C**), **Download**, **Copy prompt**. Ticking and
**Download** work as for pictures: more than one saves as a zip.

**Other episodes' pictures.** A ref other episodes share (the series' `../refs/` layout)
shows their pictures after this episode's, badged with the episode, read-only here (each
episode keeps its own: no Pick or Regenerate, but Download, Copy prompt and Compare). They're
read as each ref comes into view, so the count reads **"29…"** while some are still to come.
**unused too** adds the refs no shot of this episode uses: another episode's cast and places,
with their pictures.

## The timeline

The cut as an editable track, along the bottom of the page.

- **Drag a clip** to reorder it; **drag its edges** to trim frame by frame. When the mix has
  music (a cue, a song on the Music lane) or the episode's recording is a song, the cut at the
  clip's end **snaps to its beats**, a downbeat from further away than a beat; the tip says
  which ("cuts on the downbeat, bar 12"). Hold **Alt** while dragging to trim frame by frame.
  Either edge snaps the cut at the clip's end (a head trim moves it too), to the music that
  stays put while you drag: music anchored to an earlier clip, or to this one when you trim
  its tail.
  The **magnet** in the timeline's head turns that snapping off and on (on by default); with it
  off, Alt snaps.
- **Drop a take from the gallery, or a video file**, onto a clip (that shot's take) or between
  two (a new shot there): [Takes from outside](#takes-from-outside). **Drop a picture** (png,
  jpg, webp) onto a clip or a shot's row and it's that shot's first keyframe, live at once,
  as an upload in Refs is. A shot whose model reads no
  keyframe keeps it unused, and says so.
- **Drop a picture between two clips** and it's held right there, a clip of its own: a card
  ("Two hours later"), a title, a still. A shot goes into the script for it on the **Hold**
  model (`target: hold`: no one in it, its action naming the picture, 3 s), the picture is
  its first keyframe, and it's generated: held still, on this machine, in a moment.
  **Drag either edge** of a held clip to make it as long as you want, frame by frame: its
  `dur:` changes and it's held again at that length. It's a shot like any other: edit it
  in the shot form, pick another model to render it instead, export, upscale and master
  it. (See AUTHORING.md, "A picture held still".)
- **A freeze frame**: a take's menu (in the viewer, right-click the picture at the frame you
  want; elsewhere, its last frame) has **Frames › Hold this frame after it…**. It asks how long, adds a
  shot on the Hold model right after it (its who, with and size; no dialogue, so no line is
  said twice), that frame its first keyframe, and generates it.
- **A held picture with lines** (a narrator over a freeze) is voiced when it's generated:
  its lines on the episode's voice model (an H3 dub track, sound only, unless the episode
  says otherwise), then the picture held over them, the voice as it came. Its **Sound**
  card has **Its voice**: pick another voice model (an audio model makes a take of each
  line; H3 "sound only" a dub track) and **Voice it again, then hold**. To move or trim the
  voice, use **In the cut › Adjust… / another source** (its offset, start and level against
  the picture; no render). Setting its **Next take** to Generate holds it silent.
- **Double-click** opens the clip; **right-click** is the same context menu as the bin, so
  everything above — new takes, keyframes, locking, audio — is available here too.
- **Ctrl + wheel** over the track zooms (or the slider).
- **Sound** unfolds the waveforms under the cut: each clip's own sound on the dialogue lane (the
  recording's, with Play all on it), and the mix's lanes (below).
- **What's exported** is what each shot's **Sound…** says: a shot on Dub plays its dub, Generate and Clone the clip's own sound, under
  the effects, ambience and music. Play all's **clips** / **recording** switch is for listening, and doesn't change it.
- **Export ▾** (the menu in the header) holds every way out of the cut: **Export**,
  **Titles** and **Premiere / Resolve XML**, each also **2x**, and **Master…**. The button
  says what's running (Assembling…, Adding titles…, Writing the XML…).
  **Export** assembles the pass's review cut into one mp4 (missing shots are skipped); the
  toast when it's done says its loudness against the target (see FINISHING.md, "The export's
  loudness"), as a warning when it's off. **Last export's report…** shows the whole log after the
  toast has gone: what was laid, the mix and the lines levelled ("sh190 +3.2"), the loudness, the
  subtitles and the picture's checks. It's kept as `last_export.txt` in the pass's renders folder,
  so it's there after a reload too.
  Before anything runs it says what's wrong with the cut: shots with nothing to play (no
  take, a failed one, trims that leave nothing; and whether one is rendering now), takes
  shorter than their dialogue on the recording, and the other pass's takes standing in.
  Click a shot to go to it, or **Export anyway**. Titles stops at a missing shot, since it
  needs every one. A cut with nothing wrong exports at once.
  **Export 2x** assembles from the takes' upscales. A clip without a fresh one (none
  yet, a stale or failed one) is upscaled first, by the series config's `upscale.master`
  recipe as Master does (each take's defaults without one), after saying which; the
  export starts by itself when the last upscale is in, and a failed one stops it.
  **Titles** assembles the whole cut and puts the series intro and outro around it with
  the episode's title (`_titles/INTRO.mp4` and `OUTRO.mp4` in the show folder; into
  `<episode>/publish/`), and **Titles 2x** upscales what's missing the same way.
  **Premiere / Resolve XML** writes the cut as a timeline an editor opens (FCP7 XML,
  `<cut>.xml` beside where the mp4 goes; Premiere: File ▸ Import, Resolve: File ▸ Import ▸
  Timeline). Nothing is encoded, so it's quick: each clip is its take's own file, in and
  out where the cut uses it, so the frames a trim or a dialogue window leaves out are there
  to slip into. The clips' sound is on A1/A2 (a replaced audio source as that file), the
  recording on A3/A4 when the episode has one; a dissolve is a cross dissolve on the join,
  a fade one from or to black; a sequence starts with a marker. A clip's colour isn't
  carried (grade it there), missing shots are skipped, and the files stay where they are
  (move the show and the editor asks to relink). **XML 2x** points at the upscales,
  upscaling what's missing first.
  **Play all** watches the cut straight from the takes without assembling anything.
- **Cut** (the menu in the header): undo / redo, **Reset order**, **Clear trims**, copy the
  order, trims and audio from the other pass, **Upscale the cut (2x)…**, **Post-process the
  cut…**, **Refine faces on marked clips…**, **Check colour** and the sound lanes. The header also
  counts the clips flagged and the clips marked for faces (click: the next one), moved out of script order, and missing refs (click: the Refs tab).

### Takes from outside

A shot's take doesn't have to be one seriesmith rendered.

- **A take from the gallery**, dragged onto the timeline. Drop it **onto a clip**: that shot's
  own take is simply picked; another shot's is copied in as a new take of the clip's shot, and
  picked (the clip stays where it is). Drop it **between two clips** (the wider marker): a new
  shot goes into the script there, after the one on the left, numbered as **Add a shot after**
  numbers it (`sh015` between `sh010` and `sh020`). Its lines are the dragged take's shot's
  (who, with, size, action, dialogue; not its continuity), with a comment saying where it
  came from, and its `dur:` is the take's length. The take is copied in as its first take and
  the clip appears where you dropped it. The script is saved as any edit is (the old one kept
  in `_history/`), and rebuilt.
- **A video file**, dropped from your computer onto a clip, a shot's row, or with **Import
  video…**: the shot's new take, in the cut. Dropped **between two clips**, the shot form opens
  there with the clip's length filled in. The form wants the action written (what happens in
  the shot: what a render of it would be told) before it saves. **Save** makes the shot with
  the file as its take. **Save and generate** does that and also queues a render of the new
  shot from what you wrote, a second take beside the imported one (the imported one stays in
  the cut); use **Save** to keep just the file.
- An H.264 mp4 goes in as it is. Anything else (ProRes, HEVC, a .mov, .webm or .mkv) is
  converted to H.264 at master quality first, so it plays in the editor; the original isn't
  kept. Up to 4 GB.

An imported take keeps its own length, frame rate, size and sound: the timeline, Play all and
the assembled cut use them, and a clip of another size or rate is fitted to the episode. It
has no seed or prompt, so it is never marked stale and **Generate (new seed)** on it renders
the shot as the script says. Its badge says **imported** (the file's name on hover) or **from
sh020 t03**; the gallery's viewer says the same. An upscale of it is the pixel method or
SeedVR2 (a re-sample needs what a render keeps).

Setting a shot's keyframe from its neighbour is how you make a cut continuous: use the
menu's **Use this frame as the next shot's first frame** on the take you like, and the
next shot starts where this one ended.

### Sound: the episode's mix

**Sound** in the timeline's header unfolds the lanes under the clips (remembered; it is also
where the waveforms are): a thin **hits** lane, then a lane per track: **Dialogue**, **Effects**,
**Ambience** and **Music** by default, and any you add. **Drag the line between the clips
and the lanes** to trade the clips' height for the lanes' (remembered in this browser;
double-click it for the height they came with). In a panel too short for a clip and every
lane, the lanes shrink first and then the track scrolls down to the last one.
They scroll with the clips; each lane's head stays on the left with its **fader** (dB, -60 to
+12), **M** (mute) and **S** (solo: hear only the soloed lanes). A fader nothing sets sits at its
default, shown greyed: 0 dB, but **-12 dB on Music**, so the score sits under the lines. A level
you set is the mix's own, 0 dB on Music too; a **double-click** drops it, back to the series
config's level or the default. Dialogue shows
each clip's own sound; the other lanes start empty. The mix is the pass's own (`mix.json`
beside `cut.json`), and assemble renders it into the export,
with stems beside it.

- **Tracks of your own**: a lane head's **⋮** (or a right-click on the head) renames the track,
  adds a new one below the lanes, moves it up or down, or deletes it. A new track has a
  **kind**: Dialogue, Effects, Ambience or Music, which sets its default level and how far it
  dips under speech (a music track starts at -12 dB and dips 9 dB), and whether its stem
  joins the M&E (every kind but dialogue). A second music track for a song under the score, a
  walla track (ambience), an ADR track (dialogue): each its own fader, mute, solo, stem
  (`<cut>_stems/<name>.wav`) and pair of tracks in the XML. Deleting a track with something on
  it asks there: move it to another track (one of its kind is offered first) or delete it
  with the track. The four default tracks can be renamed; Dialogue (the takes' own sound)
  can't be deleted. Move a block to another track by **dragging it up or down** onto that
  lane, or with its menu's **Track**. The ambience beds sit on the Ambience track (else the
  first ambience track), the shots' effects on Effects (likewise).
- **Right-click a lane** for its menu (it opens above the click near the window's foot): every
  lane can **Add a sound file here…**, **Add a take's sound here…** and open **Scoring
  (spotting)…**. A take's sound is a shot's take, dub track or line take, laid as a block of
  its own that slides and trims like a sound file: a J or L cut, or a held picture's voice
  moved. Put it on a track you add for it (an ADR track) to keep it apart from the clips'
  own sound. The shot under the click gets it in sync at its clip's first frame (another
  shot's sound goes where you clicked), and **Silence <shot>'s own sound in the cut** (on
  by default) sets that clip's audio to silent so it isn't heard twice (Replace audio
  gives it back). Music and the hits lane
  make a **New cue**; Dialogue has the shot's own sound (its Sound card, **Generate a dub
  track**, Replace audio), **Voices only** for the track with **Make voice stems**, and the shot's
  own way (keep its whole sound, or voices only); Effects makes the shot's effects (**Make
  effects**, on each foley model) and lists the effects takes; Ambience has the bed of the place
  of the shot under the click: **Make <place>'s ambience bed** when it has words and no bed yet
  (made at once), **Make <place>'s bed again** and **Open the bed…** when it's made, and **Make
  <place>'s ambience bed…** when the place has no words (the + Bed dialog, on that place). On a selection, the shot items act on
  every shot selected. **Double-click an empty spot on a lane** (or a lane's name) to open
  Scoring. A clip's own menu has the same under **Sound**:
  **Make effects** (below), **New music cue…** over it (or the shots selected) and **Add music /
  an effect / ambience from a file…** at its first frame.
- **Drop a sound file** (wav, mp3, flac, ogg, m4a…) from your computer onto a lane: it's
  copied into the episode's `audio/` and laid from where it fell, playing to the file's end.
- **Drag a block** to move it, **drag an edge** to set where it starts or stops (the head
  keeps the sound where it was, as a clip's trim does); **Esc** cancels. **Right-click** it
  for its gain (dB), fades in and out (frames), loop, label, **Plays in the mix**, **Clear the
  volume points**, or Delete. **Plays in the mix** unticked mutes it where it is (saved at once,
  undone with Ctrl+Z): drawn faint, silent in Play all and the export (its stem and the loudness
  too), and laid switched off in the Premiere / Resolve XML; tick it to hear it again.
- **Fade handles**: a block's fades have a small **white square** at each of its top corners,
  as a picture clip's fades have white circles (the volume points are pink dots, so the two
  don't mix up). A block with no fade shows its squares when you hover it, tucked in from the
  corners; **drag one inwards** for a fade in or a fade out, with a tip saying how long (frames
  and seconds) and what it was; **Esc** cancels. With a fade on, the square sits at its inner
  end and a white ramp is drawn over the block: drag it further in or back out, and to the
  block's edge to take the fade off. A shot's effects have them too, at the edges of what's
  heard (inside a trim). Each drag is one undoable edit; the menu's numbers stay.
- **Volume points** shape a block's level: the pink line across it (dB on its gain; a faint line
  marks 0 dB; drawn -24 to +12). **Double-click on the line** for a point there, at the line's
  level; **drag a point** up or down for its dB (0.5 dB a step, half a dB per pixel moved) and
  along to move it to the shot and frame under it, with a tip saying both (**Esc** cancels);
  **right-click a point** to delete it. Between points the level slides, before the first and
  after the last it holds, as the export plays it. A cue take picked with its gain fitted brings
  its points with it. The cue window's arc is green: that's what was asked of the music, this
  is its level in the mix.
- **Ambience beds** sit on the Ambience lane as dashed blocks named for their place: each run of
  shots set in one place (a location, its angles and relit versions) plays its bed, looped,
  crossfaded half a second into the next place's at the cut. They are laid from the cut and the
  series config, so they follow every trim and reorder and can't be dragged; a place not made
  yet is drawn hollow. **Right-click** one for the place's **level** (dB, every run of it, on
  the Ambience fader), **Mute this place**, or **Open its ref…**; a **double-click** opens the
  ref too. A file you put on the lane plays over the beds. A location gets a bed from its
  **Ambience** words (its form, or `ambience` in series.json).
- **Effects from the picture**: a clip's **Sound ▸ Make effects** makes its sync sound
  (footsteps, a door, the cups on the table) from the frames of the take the cut plays, all of
  it, on the Effects lane; with several clips selected, one take for each of them. It's never
  automatic: many takes already have their model's effects in their own sound, so ask only for
  the shots that need them (a dubbed or cloned shot, a model with no sound). The default model
  is MiniMax H3 (about 10 s a shot once loaded); **Make effects on…** offers the others
  installed (LTX-2.3 Foley, HunyuanVideo-Foley XL: a minute or two). The words are the shot's
  `sound:` line, else its action: give a shot a `sound:` line ("cup taps on formica, hands
  clapping") for effects worth having, since an action written for the picture can mislead
  ("…looks up, about to sing" gets a voice). The job shows in the Jobs list, and a toast says
  when it lands; each new take is picked into the mix as it lands (its level and mute kept); an earlier one is a pick away.
- **A shot's effects** sit on the Effects lane at its clip, named for the shot and the model,
  laid from the cut so they follow its trims and can't be moved. **Drag an edge** to trim it
  (voices creeping in at the end of a take, where it should just die away): the block stays
  where it is and as long, the trimmed end is drawn hatched and is **silent**; the tip says how
  many frames, **Esc** cancels. Its **volume line** works as an item's: **double-click** on the
  line for a point, drag a point up or down (its dB) or along (its frame), **right-click** a
  point to delete it. **Right-click** the block for its
  **level** (dB, on the Effects fader), **Trim head** and **Trim tail** (frames), **Fade in** and
  **Fade out** (frames, at the edges of what's heard: Apply or Enter), **Reset trims and levels**
  (its whole clip heard again, its points gone; its level stays), **Mute**, **No effects for** the shot, its **takes**
  (fetched when the menu opens: ▶ to hear one alone, **Pick** to put it in the mix; the newest
  first) and **Make again** on the model chosen beside it. When the cut plays another take of
  the shot, or that take is rendered again, the effects are **stale**: drawn dashed with a
  warning, left out of the mix and the export until they're made again, or **Keep as it is**
  plays them anyway. A new take (Make again) is picked as it lands, keeping the level, trims,
fades and points you gave the shot; the earlier ones stay in the menu to pick back. Every
change is one undoable edit (Ctrl+Z), heard in Play all, the export and its effects stem, and
in the XML as the clip trimmed to what's heard.
- **Voices only** (right-click the Dialogue lane, or its head's **⋮**, or the Refs tab's Dialogue): each clip plays its take's **voice stem**,
  its sound with the model's own music and room tone split off (Hybrid Demucs on local
  ComfyUI), so the beds, effects and score aren't fighting a different bit of music at every
  cut. **Make voice stems** beside it splits every take the cut plays (one job a take, in Jobs,
  about a second each once loaded) and says how many are split ("8/10 shots split"); a take
  rendered again is split again when you ask. With it on, a clip playing its stem has a small
  mark on the Dialogue lane; a shot the script gives **no lines** is **silent** there (its
  stem would hold the model's ad-libs and walla: drawn faint); a shot whose stem is missing or
  stale **plays its whole sound**, with a warning mark, never silence. A clip's **Sound** menu
  sets the shot its own way: **Keep its whole sound**, **Voices only** (its stem even with no
  lines: a gasp the model gave it) or **Split its voice again**; click the checked one again
  to go back to the track's. Play all, the export, its stems, the XML (the clip's sound is the
  stem's wav) and the ducking all hear the same. A clip given sound of its own (Replace
  audio…) keeps it. With the takes' own effects gone, make effects for the shots that need them.
- **The music's beats** are drawn faintly across the Music lane (downbeats taller), where a
  trimmed clip's cut snaps to (above). A cue take's come from its measured downbeat at the
  cue's tempo; a song or any other file on the lane is measured once (about a second a minute
  of it) and kept beside it as `<file>.beats.json`; with no music on the lane, the episode's
  recording's, when it has a steady beat (a song does; speech doesn't). Zoomed out, the beats
  thin to the downbeats, then to none.
- **Hits** are the moments a cue lands on ("the door bursts"). **+** adds one at the Play all
  playhead, a **double-click** on the hits lane adds one there; drag it to move it,
  right-click or double-click it for its name, its kind (accent, arrive, drop, turn: the
  marker's colour) and whether it must land.
- **Duck regions** change the ducking for a stretch. **Right-click any lane ▸ Duck region
  here** makes one over the shot under the pointer, head to tail (with several clips
  selected, **Duck region over the N shots selected**); or **Shift+drag** along the hits lane
  for one over just that stretch. A new region is **score forward**: the music doesn't dip
  under the lines there (it carries the scene) and the dialogue is lowered 4 dB instead. It's
  drawn as a striped span down all the lanes, green for score forward and blue for a dip of
  its own, with a tab on the hits lane saying what it does ("Score forward", "Dip -18 dB";
  hover it for the whole of it). **Drag the tab's edges** to move where it starts and ends;
  **right-click or double-click the tab** (or right-click a lane over it ▸ **Duck region
  here: …**) for its menu: **Score forward** or **Its own dip** (how far the music dips under
  the lines there: deeper than the track's -9 dB for a busy scene, or less), the ambience's
  dip (empty: the track's own) and how far the dialogue is lowered; **Apply**, or **Delete**.
  Its edges are anchored to shots, as everything here is, so it moves with the cut. Play all
  and the export both follow it; where two overlap, the one made later wins. The spotting
  sheet's map shows them on its Music rows.
- Everything on the lanes is anchored to **a shot and a frame of its take**, not to a time: a
  trim or a reorder carries it with its shot, so a hit stays on its action. Moving a block
  re-anchors it to the shot it now starts in. An item whose shot leaves the cut drops out
  of the mix (said so on export).
- Each change is saved at once and is one step of the timeline's undo (`Ctrl+Z` undoes cut
  and mix edits in the order you made them).
- **Play all plays the mix**: every item at its gain, fades and volume points, the ambience
  beds looped under their shots, each shot's picked effects at its clip, each lane at its
  fader, mute and solo, and the music and ambience **ducked under speech as the export ducks
  them**: the server works out where someone is speaking from the clips' own sound (fetched with
  the mix, again when the cut or a take changes) and each lane dips by its duck depth there
  (music -9 dB, ambience -6 dB by default; a duck region changes it for a stretch). The
  dialogue fader turns the clips' own sound down (not up: a video plays at most at its own
  level), as does a region that lowers the dialogue. With **Voices only**, a clip playing its
  stem is muted and the stem plays in its place, on the dialogue fader.

### The spotting sheet: the episode's music

**Scoring** in the timeline's head (or any sound lane's menu, **Scoring (spotting)…**, or a double-click on a lane) opens
the scoring window on its **Spotting** tab, the episode's view of its music: where cues go
before they're shaped ([SCORING.md](SCORING.md), "The spotting sheet"). Its other tabs are the
selected cue's **Score**, **Arc** and **Orchestration & takes** (the cue window's); with no cue
in the episode yet, one of them opens the **New cue** dialog (+ Cue's) and the cue opens on that
tab. The two views share the window's place and size. Spotting is
Play all's player in that window (it remembers its place; `Esc` closes it), so the mix plays
under the picture as Play all plays it, and every Play all key works in it.

- **The picture and its transport**: play / pause, a frame back or on (`,` `.`), **◀ Hit** /
  **Hit ▶** (or `[` `]`) to the hit before or the next, **+ Hit at playhead** (the same as the
  Hits lane's **+**: name it and set its kind on the lane), the playhead's timecode and the
  hit it's on.
- **The music map**: the whole episode, a row per sequence in cut order (a sequence the cut
  splits is two rows), each with its shots, the **hits** coloured by kind (as on the Hits
  lane), **Music** (the cues: label, score or song, the take in the mix or *not placed*,
  *stale* when the cut has moved under it), **Ambience** (the places' beds) and **Effects**
  (the shots', stale ones marked). Click a cue to select it, then a tab (or double-click it)
  to shape it, and the **Spotting** tab to come back; drag a hit along its row to move it (it
  snaps to a frame and is anchored to the shot there; Esc cancels, Ctrl+Z undoes); click a hit, or anywhere on a row, to go
  there. **Right-click a row** (its head, or any lane at the frame under the pointer) for **New
  cue here** (to the end of that shot), **New cue over <sequence>**, **New cue from here to the
  end of <sequence>**, **Mark a hit here**, **Make effects for <sequence>** and, when its shots
  share a place, **Make <place>'s bed** (or its dialog when the place has no words); a new cue
  opens on the Score tab. **Right-click a cue** for **Open in Score**, its arc, its
  orchestration and takes, **Render its takes**, **Plays in the mix** (when it's in the mix: a
  muted cue's block is faint and tagged *muted*) or **Delete cue…**.
- **The selected cue** (on the right): its **hits table** (name, kind, must, anchor, the cut's
  timecode, the bar and beat it lands on, how far the fit leaves it off its line, and each
  measured take's error in frames, best take first, the one in the mix marked ●; orange past
  2 frames); a click on a row takes the picture there. **The tempo**: asked, fitted, the
  stretch, the worst must-hit, and **the nearest other tempos** that land the hits (each with
  its worst must-hit error): a click holds the cue at that tempo (its bpm set, **fixed**), and
  its takes go stale. **Takes**: ▶ plays one under the picture from the cue's in point, in the
  cue's place, without changing the mix (**Back to the mix** stops it); **Render** makes new
  takes; a YuE2 take's line says what it planned. **Theme**: the cue's theme, set as in the cue
  window. **Direction**: the series' score direction and the script's `music:` notes.
- **Stale cues** at the foot: every cue whose take in the mix the cut has moved under (or, with
  none picked, all of whose takes it has), with **Render** each, or **Render all stale**.
- **Draft…** in its head drafts a first-pass score from the script's `// structure:` and
  `// beat:` lines ([SCORING.md](SCORING.md), "A first pass from the script"): it asks first and
  writes nothing, showing each draft cue (its time, a section per beat with its mood and energy,
  its theme, its hits), what it leaves to you (music in the scene, a montage, a card) and its
  notes (a theme the series doesn't have yet). **Write N cues** writes them (`d01`...,
  *Draft:* labels, nothing rendered) with their hits, and turns the Dialogue track to voices
  only unless **Keep the takes' own sound** is ticked; a cue of yours under one leaves it out.
  A script with no beat lines is said at the top, with a **Structure** to lay out over the cut
  (its beats where each falls in a story, on the nearest sequence; listed under it) and
  **Write these beat lines into the script** to keep them.
  With a draft there already, **Replace the earlier draft** must be ticked first; a draft cue
  with a finished take is kept (listed as *Kept*) and the new draft trimmed around it, unless
  **Rendered ones too** is ticked (a series theme's cue is kept either way).
- The **?** in its head shows how to use it.

### The cue window: a piece of score

A **cue** is music written to the cut: its tempo is fitted so its hits fall on bar lines,
and it is rendered as several takes, measured and ranked ([SOUND.md](SOUND.md)). To make
one, select the shots it plays over and **right-click the Music lane (or the hits lane) →
New cue over the shots selected…**, or right-click where it should start for **New cue
here**, which runs to the end of that shot. A cue's block on the Music lane shows a note
icon; **double-click it** to open the cue. The window takes the viewer's place; **Timeline**
or **Esc** goes back, and the pass toggle switches it with the rest of the editor. The cue in
its head is a list of the episode's cues: pick another (or **‹** **›** for the one before or
after) to see it on the same tab, without going back to Spotting.

**Muting or deleting a cue.** To stop hearing a cue but keep it, untick **plays in the mix**
(the Refs tab's Music row, its block's menu on the Music lane, or its menu on the spotting map):
it stays where it is, faint, silent in Play all and the export, and Ctrl+Z brings it back. To
be rid of it, **Delete cue…** (the trash in the cue window's head, on its Refs tab row, or its
menu on the spotting map) asks first ("m03 and its 5 takes go to the episode's _history folder;
it's taken out of the proxy and final mixes"), then moves its folder (its spec and every take)
to the episode's `_history/cue-m03.<date-time>/` and takes it out of both passes' mixes. Ctrl+Z
can't bring that back: move the folder back to `sound/m03/` by hand. It's refused while a take
of it is still queued or rendering (cancel it in Jobs) and while another cue uses it as its
theme. The cue window showing it goes back to the spotting sheet.

The **Score** tab lays everything on one bar grid at the cue's tempo, from its pre-roll (the
bars before its in point, hatched) through its tail, scrolling together:

- **Picture**: the shots it plays over. **Hits**: each hit in its span, coloured by kind, with
  the bar and beat it lands on and how far off its line the tempo fit leaves it (frames;
  a dashed hit may miss). The **ruler**: bar numbers, beats as ticks.
- **Sections**: the cue's stretches in whole bars, worked out from the hits until you change
  them. **Click** one to edit it on the right; **drag an edge** to move it (whole bars).
- **Intensity**: the arc, energy 1 (sparse) to 5 (fortissimo), the line the model is told
  and the takes are ranked against. With no points of its own it is the line the sections
  imply (hollow points); **drag** a point (to a beat, half a level) and they become the
  cue's own; **double-click** adds one, **right-click** removes one, the **×** by the lane's
  name goes back to the sections'. It is drawn in green: the timeline's gain is another
  curve (dB, the mix), and a crescendo drawn there isn't one the music plays.
- **Takes**, best first: each its waveform from its first bar line, its loudness per bar
  (white, dashed) over the arc, then each hit's error in frames (orange past two; **—**:
  nothing in the music there), its shape error (how far it is from the arc), its score
  (what ranks it), the tempo heard, and **stale** when the cut has moved since it was made
  (hover for what). **▶** plays it with a playhead over the grid; **Pick** puts it on the
  Music track of the pass's mix, from the cue's in point, its level fitted to the arc with
  breakpoints (at most 6 dB a bar). A YuE2 song's take also says what it planned (**Plan: 44
  bars of 2/4, intro, verse, chorus · 0.6 s short of it**; hover it for the tempo the plan was
  written at and sung at) and draws its planned sections along the bottom of its waveform; a
  take made with a theme names it.
- **Render N takes** queues that many, each its own seed; they fill in as they land. On a model
  that bills per take (a hosted one, or one that runs a Comfy partner node) the button is marked
  paid and asks first, saying where it's billed; so does making bars again, and the gallery's
  Sound tab's **Regenerate**.

The panel on the right edits the **section** selected (its name; its words: instruments,
texture, direction; its energy from and to; its lyrics, for a model that sings) or, with
none selected, the **cue** (label, model, its **Theme**, tempo and whether it's fixed, meter,
key, style, tail, takes a render makes) and the **fit**: the tempo asked and fitted, the stretch, and the
worst must-hit's error, or why it can't be planned. Below either is **exactly what the
model is told**, and the script's `music:` notes it took in. Each change is saved and the
cue planned again (typing saves when you pause). A YuE2 song with no lyrics says so under the
fit: it can't render until a section has some.

**Theme** carries another cue's melody into this one (the leitmotif): **none**, **a series
theme** (one of the series config's `sound.themes`, by name), **another cue's take** (the cue,
then one of its finished takes, fetched when you pick the cue) or **a sound file** (a path
inside the episode or the show's folder, typed or **Browse…**). Under it, how the cue's model
hears it: Stable Audio 3 renders from its sound, fitted to the cue's tempo and bars, at a
**strength** (0.86 unless set: lower keeps more of the theme, higher moves toward the cue's
words); YuE2 sings its melody (a YuE2 take's own plan, or a transcription of anything else);
ACE-Step takes its sound as its timbre. A model that hears no theme says so and offers one that
does. A changed theme or strength makes the takes stale.

Each finished take's row has **★ Series theme**: a name, a role (show, story, runner), whose
it is (cast ids, the series' characters offered: a character's theme), a line
on what it is and **every episode** (on: written into every episode's series config beside
this one, as each has its own), and **Save** makes the take a series theme any cue can carry.
A take rendered from a theme with SheetSage2 installed says how much of the theme's melody it
kept (**theme kept 52 %**, or **lost the theme** under 30 %, ranked after the rest).

**Meter** is a choice of 2/4, 3/4, 4/4, 5/4, 6/8, 7/8, 9/8 and 12/8, or **Other…** for your own
(beats/unit, 1 to 16 beats of a 2, 4, 8 or 16); the grid's beats to the bar are its top number.
ACE-Step's time signature takes 2, 3, 4 or 6 beats, so for another meter it says which it gets
(the meter as written goes in its tags). **Key** is none (the model's choice), one of the 12
major or 12 minor keys, or **Other…** for your own text (a mode, "D dorian": only Stable Audio
reads a key that isn't major or minor).

Each tab has a **?** in the window's head: a strip of numbered steps for that tab and a link
to the full guide ([SCORING.md](SCORING.md)). Close it with its **×**; it stays as you left it,
per tab. A cue with no takes yet links the guide too.

The **Arc** tab is the intensity lane large, on the same bar grid, with the picture, the hits
and the sections above it for reference (edit the sections in Score). Draw the arc first:

- **Draw**: drag across the lane; the stroke is put on beats and simplified into points, and
  replaces the points it spans. **Points**: as in Score (drag one, double-click adds one,
  right-click removes one). **Smooth** eases each point toward its neighbours.
- **Shapes** replace the points over the cue's span (its in point to its out point; beyond
  them the arc holds): **slow burn**, **build and release**, **sting**, **pulse**, and **from
  the script** when the shots it plays over have `music:` notes (a gentle default shape: the
  notes reach the model as words, not as a curve).
- **Snap peaks to hits** moves each peak of the arc to the nearest **arrive** (or turn) hit
  and each low to the nearest **drop** (or turn), within a bar, so the climax lands on the
  reveal.
- **Sections from the arc** cuts the sections where the arc turns (its peaks and lows, on the
  nearest bar line), each its energy from and to from the arc. It asks before replacing
  sections you've set (their names and words go).

Beside it, **What the model hears**: each section's words and its energy as the model is told
them ("rising from quiet to fortissimo, building"), then the prompt as it stands. Sections are
the finest a model follows, so it flags what it can't: a **peak or dip inside a section**
(**Split at bar N** makes it an edge) and, once the arc has points of its own, a section whose
words don't say what the arc does there (Sections from the arc follows it). The arc is kept by
ranking the takes against it and fitting the picked one's gain to it, not by the words alone
([SOUND.md](SOUND.md)).

The **Orchestration & takes** tab has the **orchestration grid**: a row per family of
instruments (strings, solo horn, brass, woodwinds, timpani/percussion, piano, harp, choir to
start with; **+ Family** adds one, type in its label to rename it, **×** removes it) and a
column per bar, under the ruler and the sections. Pick a **brush** (off, under, present, lead)
and click a cell, or drag across bars and rows to paint them; each stroke is one save. Each
section is told who plays in it, strongest first, after its own words ("strings present,
brass lead"); a change inside a section can't be followed, so the strongest level there wins,
and the cells that won't be heard as painted are hatched.

Below the grid are the **takes**, as in Score (where the same drag selects bars too). **Drag across bars of a take** to select them,
then:

- **Comp bars a-b from…** another finished take (pick it in the list): a new take, this one
  with those bars from the other, spliced on the bar lines (both are at the cue's tempo),
  measured and ranked with the rest, labelled "comp of t03 + t01 bars 5-8".
- **Lower bars a-b with breakpoints…** by the dB you set, for the take that's in the mix:
  volume points on the cue's block on the Music lane (a short ramp at each end, the level
  either side kept), one step of the timeline's undo, which you can drag there afterwards.
- **Repaint bars a-b** (ACE-Step takes): those bars made again on the take's own model, its
  prompt and seed, the rest of the take its own (its audio spliced back at the bar lines with
  short crossfades): a new take, queued, labelled "repainted bars 5-8 from t03", measured and
  ranked with the rest. Unticked, **new music** off, it plays the same music again in those
  bars on the take's beat; ticked, it writes new music there, which can leave the beat over
  four bars or more: the take shows **on the beat n/m (k)**, its onsets on the take's beats
  against the original's k there (orange when it fell off). A take of a model that can't
  repaint (YuE2, Stable Audio 3) has the button greyed, saying why. It needs seriesmith's
  `SeriesmithAudioSpanMask` node in ComfyUI: restart ComfyUI after updating seriesmith.

### Finishing: upscale, post, master

**Re-sample through** in the Upscale dialog sends takes other models made through an H3 model, its prompt built from the script and the characters' references (see FINISHING.md).

A take's menu has **Upscale (2x)…**: a re-sample on the take's own model (more detail, the
same performance) or an upscale model, its own audio kept. For H3 and Wan 2.2 14B takes the
dialog also offers **Steppe**, Steppe 2.0's latent upscaler (Features, Upscaling: Steppe 2.0
video), with its **Steppe model**: Fast or Base. **Post-process…** then finishes
that upscale: an enhance step (draft, production or cinematic) and motion blur. Each
dialog follows the series' recipe (`upscale.master`, `post.master`, in Series settings) or,
with **Choose for this run**, your choice. The Cut menu does the same for the whole pass.

**Master** (the timeline's Export ▾ → **Master…**) shows what each shot of the cut is
against the series' upscale recipe, queues the upscales it needs, then assembles the master
into `<episode>/master/`, with the intro and outro when the show has `_titles/`. It is a
job the server keeps, so closing the dialog or reloading the page doesn't stop it. **Keep
upscale** on a take makes Master leave that upscale alone.
[POST_PROCESSING.md](POST_PROCESSING.md) has the detail.

### Keyboard

These work while the timeline or Play all has focus, and never while you are typing in a field:

| Key | What |
|---|---|
| `Space` | Play / pause the cut |
| `J` `K` `L` | Shuttle back / pause / forward |
| `I` `O` | Trim the head or tail at the playhead |
| `Ctrl+K` | Split the clip at the playhead in two shots (`Ctrl+Alt+K`: the magnet the other way) |
| `N` | Note what is wrong with the clip (the one on screen in Play all) |
| `M` | Flag or unflag the clip to come back to (the one on screen in Play all) |
| `Shift+M` | Go to the next flagged clip |
| `R` | Mark the clip for faces, to refine once upscaled, or keep it out (the one on screen in Play all) |
| `Shift+R` | Go to the next clip marked for faces |
| `Alt+←` `Alt+→` | Move the selected clip in the cut |
| `Ctrl+Z` / `Ctrl+Y`, `Ctrl+Shift+Z` | Undo / redo the cut (and the mix) |
| `Ctrl + wheel` | Zoom the track |
| Wheel over the picture, drag, double-click | Zoom the picture about the pointer, look round while zoomed, back to the whole picture (the Viewer, Play all, the gallery) |
| `←` `→` | Step candidates, in the Viewer |
| `,` `.` | Step a frame back / forward, in the Viewer, Play all and the spotting sheet |
| `[` `]` | The hit before / the next, in the spotting sheet |
| `Escape` | Close a menu, or cancel a drag |
| `Ctrl+S` | Save, in the Script and Series config windows |


### Splitting and merging shots

A shot that should be two is split where it plays, and two that should be one are merged: the
script is written for you ([SPLITTING.md](SPLITTING.md) is the design).

- **Split** (`Ctrl+K`, the split button in the timeline's head, or the clip's menu ▸ In the cut
  ▸ **Split at the playhead**): stop Play all where the shot should change. The shot ends there
  and a new one carries on for the rest of its time, straight after it, with its cast, place,
  size and sound (a held shot's picture too, so it doesn't wait for one). Its action is the first
  one's under a `// split from` comment: give it its own in Edit shot (`seriesmith check` warns about two shots in a row with the same action, a jump
  cut).
- **Where it lands.** With the **magnet** on (the paperclip in the timeline's head), a split
  snaps to the nearest beat or downbeat of the music, the start of a word of the recording, or a
  hit, within a quarter of a second; the message says which. While Play all is paused, those
  points show as ticks on the clip's ruler, the one `Ctrl+K` would take in red. Hold **Alt** for
  the frame the playhead is on (with the magnet off, Alt snaps).
- **Its lines.** Each line goes to the side it's heard on (the recording's words, or the take's
  own), and a line sung or said across the split is divided at a word. A shot with nothing heard
  divides them where the script's timing puts them (the grey words), and the message says so:
  check them once it's rendered.
- **Its take.** A rendered shot keeps its picture: the take the cut plays is cut in two, each
  half the next take of its side, picked. Cut takes are never stale, so rendering the stale
  shots doesn't redo them; render either side again when you want it new. The whole take stays
  in the first shot's takes. A cut take upscales by the pixel methods or SeedVR2.
- **Its window and the mix.** Each side gets its part of the shot's window on the recording, so
  nothing needs aligning again; hits, music, volume points and duck regions past the split move
  to the new shot and stay where they were.
- **The words.** The hits lane shows the shots' words under the hits, each where it starts
  (written out where there's room). In the text's own colour, the words heard: in an episode on
  a recording, the recording's; in a shot whose model spoke its lines (generate, clone), its
  take's own, as the take checks heard them. In grey italics, where the script's timing puts a
  shot's lines while nothing in it has been heard (not rendered yet, or a take not checked): an
  estimate, the speech pace `seriesmith check` uses, until the model times them. The hits keep
  their colours. Words aren't hits: the cue window and the score draft don't see them.
  Right-click one ▸ **Split before** it.
- **Merge** (the clip's menu ▸ In the cut ▸ **Merge with** the next shot): the two become the
  first, as long as both, its action and cast kept and the second's lines added to its own (a
  line a split divided is one again). It asks first when the second had an action of its own.
  With both rendered, its take is the two joined, so the cut plays as it did until you render it
  as one. Not across a sequence or a beat, and only shots that follow each other in the script.
- `Ctrl+Z` undoes a split or a merge, in turn with the cut's and the mix's edits.

## Where it all lands

Everything the editor does is a file in the episode folder, and the command line does the
same things to the same files: `overrides.json` (prompts, seeds, models, targets),
`cut.json` (order, trims, locks, flags, per-clip audio), `mix.json` (the sound: tracks, faders,
items, hits, ducking, loudness), `sound/` (music cues and their takes, the shots' effects
takes), take sidecars beside each render, and
`_history/` copies of the script and series config each time you save. Nothing is hidden in
a database, and nothing is lost — a discarded take moves to `_trash/`.
