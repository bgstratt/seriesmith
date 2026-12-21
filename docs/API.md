# seriesmith editor API

HTTP routes for the editor in `web/`, served by `seriesmith serve`
(`seriesmith/server/standalone.py`, default `http://127.0.0.1:8190`) beside the page
itself. The routes are thin: every one calls a seriesmith function (`edit`, `jobs`,
`takes`, `refs`, ...) through `seriesmith/api.py`, which already has tests; the same
handlers can be mounted on a ComfyUI's own server (`seriesmith/server/comfyui.py`). This
file is the contract between the routes and the UI. Change it first when either side
needs something new.

Every job — a render, a reference, a voice, an upscale, a post, a tour — goes on
**seriesmith's queue** (`seriesmith/queue.py`, `runner.py`) and runs on a **backend**
(`local`, `cloud`, `deployment:<target>`, `router`; [SETUP.md](SETUP.md)). Where a route
below returns a `prompt_id` (or a record has `comfy_prompt_id`), it is the queue's job id:
the editor follows a job by it, and `GET /seriesmith/jobs` lists them. A route that takes
an optional `backend` sends its jobs there instead of each job's own.

Sections dated before 2026-10 and marked **[settled]**, **[added]** or "Phase N" are the
design record carried over from h3pipe: where they name h3pipe's nodes (`H3SaveRefTake`,
`H3ContinuityFrame`, a `project_root` input), seriesmith does the same thing through the
queue — files go up with each job and come back as its outputs.

## Route index

Every route `seriesmith/api.py` (`ROUTES`) and `seriesmith/server/queue_views.py` serve,
with the section that documents it. Later sections amend earlier ones, so read a route's
section and search for the path for its later additions.

| Route | Section |
|---|---|
| `GET` / `PUT /seriesmith/config` | Config |
| `POST /seriesmith/server/stop` | Config (standalone only) |
| `GET /seriesmith/episodes`, `GET /seriesmith/episode`, `GET /seriesmith/shot`, `GET /seriesmith/take`, `POST` / `GET /seriesmith/download`, `POST /seriesmith/build` | Episodes |
| `GET` / `POST /seriesmith/episode/new`, `POST /seriesmith/import`, `POST /seriesmith/import/xml` | Episodes |
| `GET` / `POST` / `DELETE /seriesmith/issues`, `GET /seriesmith/issues/export`, `GET /seriesmith/issues/categories` | Issues |
| `GET /seriesmith/file`, `GET /seriesmith/thumb` | Files |
| `POST /seriesmith/render`, `POST /seriesmith/cancel` | Rendering |
| `PUT /seriesmith/pick`, `PUT /seriesmith/cut`, `PUT` / `DELETE /seriesmith/override` | Cut and overrides |
| `POST /seriesmith/take/import`, `POST /seriesmith/take/copy` | Takes from outside |
| `GET /seriesmith/mcp` | Using seriesmith from an LLM |
| `POST /seriesmith/cut/reset`, `POST /seriesmith/cut/copy`, `GET /seriesmith/peaks` | Phase 9b |
| `POST /seriesmith/levels` | Waveforms (backend): Play all's levelling |
| `POST /seriesmith/assemble` | Assemble |
| `POST` / `DELETE /seriesmith/upscale`, `GET /seriesmith/upscale/options`, `PUT /seriesmith/upscale/recipe`, `PUT /seriesmith/upscale/keep`, `POST /seriesmith/master`, `GET /seriesmith/master/job` | Upscale |
| `POST` / `DELETE /seriesmith/post`, `GET /seriesmith/post/options` | Post-process |
| `GET /seriesmith/info`, `GET /seriesmith/jobs`, `POST /seriesmith/jobs/{action}`, `GET /seriesmith/backends`, `GET` / `PUT /seriesmith/settings` | The queue |
| `GET /seriesmith/browse` | Round 2 additions |
| `GET /seriesmith/refs`, `POST /seriesmith/refs/generate`, `PUT /seriesmith/refs/pick`, `POST /seriesmith/refs/import`, `PUT` / `DELETE /seriesmith/refs/override` | References (Phase 5) |
| `POST /seriesmith/refs/tour`, `/refs/tour-frame`, `/refs/tour-upscale`, `/refs/copy-take`, `/refs/relight`, `/refs/upscale-crop`, `/refs/from-frame`, `/refs/video`, `GET /seriesmith/refs/videos`, `GET /seriesmith/refs/owner-takes`, `GET /seriesmith/refs/shared-takes` | References (Phase 5) |
| `GET /seriesmith/ambience`, `GET /seriesmith/refs/one` | Ambience beds |
| `GET /seriesmith/fx`, `GET /seriesmith/fx/shots`, `POST /seriesmith/fx/render`, `POST /seriesmith/fx/pick` | Effects |
| `GET /seriesmith/drafts` | References (Phase 5): Seedance drafts |
| `POST /seriesmith/clip/queue`, `POST /seriesmith/clips/ensure`, `POST /seriesmith/clips/new` | References (Phase 5): step 12, simple mode |
| `GET /seriesmith/targets`, `GET /seriesmith/models` | Targets (Phase 7); Model families |
| `GET /seriesmith/presets`, `GET /seriesmith/presets/image`, `POST /seriesmith/presets/own`, `/presets/own/picture`, `/presets/own/render`, `/presets/own/delete` | Presets as pictures |
| `PUT /seriesmith/episode-target` | Readiness, requirement tiers, and the episode target |
| `POST /seriesmith/refs/keyframe` | Continuity keyframes |
| `DELETE /seriesmith/refs/pick`, `PUT /seriesmith/refs/defaults` | Phase 8.5 |
| `POST /seriesmith/discard`, `POST /seriesmith/refs/discard`, `POST /seriesmith/refs/generate-missing` | Phase 8.6 |
| `POST /seriesmith/refs/match` | Supplying references you already have (P8) |
| `GET` / `PUT /seriesmith/source`, `POST /seriesmith/source/check`, `POST /seriesmith/check`, `POST /seriesmith/shot/preview`, `GET` / `POST /seriesmith/promote` | Phase 9a |
| `GET /seriesmith/align/ready`, `POST /seriesmith/track`, `POST /seriesmith/align`, `GET /seriesmith/align/job`, `POST /seriesmith/refs/voice-from-take` | Phase 9c |
| `POST /seriesmith/audio/import` | Phase 9d |
| `POST` / `DELETE /seriesmith/workflow/install` | Phase 11 |
| `GET /seriesmith/workflows`, `POST /seriesmith/targets/inspect`, `PUT` / `DELETE /seriesmith/targets/custom` | Phase 12 |
| `GET /seriesmith/router/models`, `POST /seriesmith/targets/router-inspect`, `POST /seriesmith/targets/router-dryrun`, `POST /seriesmith/targets/prompt-preview`, `PUT /seriesmith/targets/prompt`, `POST /seriesmith/targets/schema`, `GET`/`PUT`/`DELETE /seriesmith/providers`, `PUT /seriesmith/providers/key`, `POST /seriesmith/providers/read-spec`, `POST /seriesmith/providers/draft`, `POST /seriesmith/providers/check`, `PUT /seriesmith/targets/limits` | Hosted models, limits and your own workflows |

Not seriesmith's own: the page's websocket `/ws` (Live updates) and, under `seriesmith
serve`, ComfyUI's `/models`, `/object_info/{node}` and `/queue` (Models). The `api.py`
routes and `server/stop` also answer under `/api/seriesmith/...` (inside ComfyUI, every
route does, as ComfyUI serves its own).

## Conventions

- Prefix `/seriesmith/`. JSON in and out (`Content-Type: application/json`), UTF-8.
- **Episodes are named by absolute folder path**, `ep`, in the query string for GET
  and in the body for writes. Every `ep` must be inside a configured root (see
  `/seriesmith/config`), or the route answers 403. Relative `path`s are relative to `ep`,
  use forward slashes, and stay inside it — with two exceptions for a series config that
  names a file above its episode (2026-09-22, `_in_series_home`): a config living in the
  episode's **parent** opens that whole folder, and a config living in the **episode** that
  names `../refs/...` or `../audio/...` opens exactly those two folders of the parent. The
  second is the shared-refs layout a multi-episode series uses — one `refs/` for the show,
  a `series.json` per episode so an episode can add props and locations of its own — and
  without it every sheet and plate in the Refs tab is a broken image. A sibling episode's
  files, the show folder's own files and anything outside a configured root stay refused.
- **`pass`** is `"final"` or `"proxy"`. Default `"proxy"`, except the upscale, post and
  master routes, where it is `"final"`. (The editor itself opens on `final` until the user
  picks a pass; it always sends one.)
- **Seeds are strings** in every request and response. Built seeds are 63-bit and
  JavaScript numbers lose precision above 2^53. Never parse them to a JS number.
- Errors: status 4xx/5xx with `{"error": "message"}`. 400 bad input, 403 path outside
  roots, 404 unknown episode/shot/take/file, 409 conflict (e.g. picking an unusable
  take), 415 a body not sent as `application/json` (or `multipart/form-data` where a route
  takes an upload), 500 anything else. The message is written for a person.
- **`source_path`** (an import's file on this machine: a take, a ref, a video, a
  recording, a character's lines, an FCP7 XML and the media it names) is an absolute
  path, anywhere from the PC running seriesmith and inside a root from another device
  (403: send it as a multipart upload instead).
- **From the PC only** (403 from another device): in `PUT /seriesmith/settings`, a change
  to `ffmpeg_dir`, `comfyui_dir`, `comfyui_url`, `comfyui_key_url`, `local_url`, `cloud_url`, `local_via`,
  `deployments`, `api_key`, `hf_token`, `provider_keys` or `paid_limit` (the same values
  sent back unchanged pass); `PUT` / `DELETE /seriesmith/providers` and
  `PUT /seriesmith/providers/key`; `POST /seriesmith/jobs/paid-reset`. The PC is a request
  from its own address that is addressed to it as localhost or 127.0.0.1; under any other
  name it is another device (401 until paired). A request with the header
  `X-Seriesmith-Client: mcp` (the MCP server's) needs no pairing from the PC but isn't the
  PC's own either: no PC-only change, and a `source_path` outside the project folders must
  be a picture, a video or a sound by its extension (an edit's `.xml` for the XML import),
  on this PC's own disks.
- **`PUT /seriesmith/settings`** from another device may carry the PC-only fields as long
  as each is what the setting already is (the page sends every field): only one that would
  change answers 403.
- **The standalone server's answers** carry a `Content-Security-Policy`: the page runs the
  server's own script files and loads and connects to nothing else.
- **A file route** (`GET /seriesmith/file`, `/thumb`, a zip) answers with
  `X-Content-Type-Options: nosniff`, and a type the page doesn't show as a download.
- **Who it answers** (`seriesmith serve`, `server/guard.py`): a request with an `Origin`
  must come from the server's own page (the Origin's host and port are the request's
  `Host`), and one the browser marks `Sec-Fetch-Site: cross-site` is refused; a request with
  no Origin (a program) is answered. The `Host` must be `localhost`, `127.0.0.1` or `::1`
  when the server listens on this machine only; on every interface, also an address, a
  plain machine name, a `.local`, `.lan`, `.home.arpa` or `.ts.net` name, or one given with
  `--allow-host` / `SERIESMITH_ALLOWED_HOSTS`. Otherwise 403. Inside ComfyUI, each of
  seriesmith's routes checks the Origin the same way; the names it answers to are ComfyUI's.
- **Other devices** (`server/pairing.py`, both hosts): a request from the PC the server runs
  on (a loopback address) is answered as always. One from any other device needs that
  device paired, or it gets 401 `{"error", "pair": true}`; the page, its `/assets/` and the
  pairing routes are open so the page can ask for the code.
- Blocking work (file scans, hashing, ffmpeg, build) runs off the event loop
  (`run_in_executor`). No route blocks the server.

## Config

### `POST /seriesmith/server/stop` (standalone only)

Body `{restart?: bool}`. Stops `seriesmith serve` cleanly: the page's connection closed,
the queue's journal written, then the process exits — with code 3 when `restart` is set,
which `run_seriesmith*.bat` starts it again on. Only from the machine it runs on (403
otherwise: a paired device can't stop it). `seriesmith stop
[--restart] [--port N]` calls it.

### Pairing another device (both hosts)

- `POST /seriesmith/pair/code` (this PC only): a new six-digit code, replacing any on offer:
  `{code, expires, seconds}`. Good for five minutes and five wrong tries; one device per code.
- `GET /seriesmith/pair`: `{local, paired}`, whether this device must pair first.
- `POST /seriesmith/pair` `{code, name?}`: the device paired; the answer sets its cookie
  (`seriesmith_device`, HttpOnly, SameSite=Strict, about a year). 403 for a wrong or
  expired code.
- `GET /seriesmith/devices` (this PC only): `{devices: [{id, name, added, seen, address}]}`.
- `POST /seriesmith/devices/remove` (this PC only) `{id}`: that device unpaired; the list.

The devices are kept in `devices.json` beside the settings, each cookie as its SHA-256 only.

### `GET /seriesmith/config`
```json
{"roots": ["C:/Shows"], "comfy": "http://127.0.0.1:8188",
 "review_copy": false, "version": 1}
```
Stored in seriesmith's user folder (the settings file's folder, `%APPDATA%\seriesmith\` on
Windows, for both hosts) as `default/seriesmith/config.json`. If that file doesn't exist,
`roots` comes from `$SERIESMITH_ROOTS` (`os.pathsep`-separated), else `[]`.

`review_copy` (2026-09-21, **false** by default) keeps a workflow's own video branch, so
ComfyUI writes a second copy of each render into its `output/` folder. Every take is written
into the episode by the saver either way (`renders[_proxy]/<shot>/`), so the second copy is
only a convenience for watching in ComfyUI. `render` matches the default
(`--review-copy` keeps it; `--no-review-copy` is the old spelling of the default).

`minimax_h3_ref2va`'s graph used to end in a `CreateVideo` titled "Review copy" and a
`SaveVideo` titled "Daily" (`output/video/H3_shot_*`) beside `SeriesmithSaveTake`; **both were
removed from the shipped workflow on 2026-09-21** (the graph snapshot golden was regenerated
for it: the graph is two nodes smaller, and the LoRA node jobs inserts is now id 43 rather
than 45). `binding.review_nodes` still lists those classes, so a *saved* graph that has them
— an older canvas copy, someone else's — is still stripped at queue time unless
`review_copy` is on.

### `PUT /seriesmith/config`
Body `{"roots": [...], "review_copy": true|false}`. The roots must exist; `review_copy` is
optional and keeps its stored value when the body leaves it out. Returns the new config.
The roots are what every path is checked against, so they change only from the PC running
seriesmith (403 from another device), and a new one can't be a whole drive or a folder
holding the user's own (400); one already set stays.

## Episodes

### `GET /seriesmith/episodes`
`edit.find_episodes(roots)`:
```json
[{"ep": "C:\\...\\DeanStories\\ep05", "name": "ep05", "series": "…", "title": "…",
  "built": {"final": true, "proxy": true}, "shots": 49, "script": "ep05.md", "simple": false}]
```
`simple`: one of Simple mode's projects, which its project picker lists (`clips.is_simple`:
its series config says `"simple": true`, or it is `Clips/clips/`).
Every folder up to two levels below a root with a series config and a script. The config
is the folder's own or — as `episode_series_config` has always allowed, and as of
2026-09-23 the listing too — the one in its parent, a series folder shared by the
episodes under it. In that case the script has to be named after the folder
(`ep05/ep05.md`), so a folder of loose notes beside the episodes isn't taken for one.

### `GET /seriesmith/episode?ep=…&pass=proxy`
`edit.episode_status(ep, pass)`, with seeds turned into strings. First it sweeps
queued takes whose job is gone (`takes.sweep_queued`): one of seriesmith's queue's
(`queue: "seriesmith"`) that the queue no longer has (the server restarted) is marked
failed; one queued on a ComfyUI directly (by h3pipe) is checked against that ComfyUI's
queue, with `as_of` taken *before* reading it (see below). Shots come in **cut order**:
```json
{"episode": "ep05", "title": "…", "pass": "proxy", "fps": 24.0, "width": 448,
 "height": 256, "folder": "renders_proxy",
 "shots": [{
   "shot": "sh020", "orphan": false, "sequence": "sq01", "length": 107,
   "seconds": 4.458, "size": "medium", "subjects": ["dean"], "audio_policy": "generate",
   "action": "Dean steps into the clearing at dawn.",
   "cut": {"take": 1, "picked": true, "pass": "proxy", "placeholder": false,
           "usable": true, "trim_in": 0, "trim_out": 0, "locked": false, "note": "",
           "in_cut_file": true, "frames": 107, "out": false, "flag": false,
           "refine_faces": false},
   "override": {"fields": ["prompt", "seed"], "stale": false},
   "takes": [{"take": 1, "status": "ok", "has_video": true,
              "seed": "6430499148929255544", "seed_source": "stable", "frames": 107, "note": "",
              "overrides": [], "stale": [],
              "thumb": "renders_proxy/sh020/sh020_t01.jpg",
              "strip": "renders_proxy/sh020/sh020_t01_strip.jpg",
              "mp4": "renders_proxy/sh020/sh020_t01.mp4",
              "queued": "2026-09-18T18:00:16-05:00", "finished": "…",
              "comfy_prompt_id": "…",
              "save_notes": "…"}]
 }]}
```
- `action`: the first sentence of what happens in the shot, as the script says it (cut
  at a word past 160 characters), for the board; left out when the script has none.
- `audio_retention`: how closely a dub shot copies its recording, as built (`fully_copy`,
  `partially_copy`, `reference`): the script's `retention:`, else the series config's
  `audio.retention`, else the model's for the policy (H3: `fully_copy` for `dub`,
  `partially_copy` for `dub_keep_foley`). Left out when the shot has none (it isn't dubbed).
- `status` is `queued` | `ok` | `failed`.
- `comfy_prompt_id` is set only while the take is queued (null after), and `save_notes`
  only when it failed (`""` otherwise): a finished take's are in `GET /seriesmith/take`.
  The same holds for its `upscale` and `post`.
- `stale` holds any of `script`, `ref`, `preset`, `mapping` (the model's prompt template changed) (and `target`, `chain`: a
  `continuous: latent` take whose previous shot in the cut now uses another take, or that
  take was rendered again, or the cut puts another shot before it); `unknown` means a
  take from before sidecars.
- `thumb`, `strip` and `mp4` are null when the file is missing.
- `length` / `seconds` are the build's. A take's `frames` is its real frame count, from
  the saver (its sidecar's `frames`), or null (not rendered, or a take from before the
  saver wrote it). `cut.frames` is the cut take's `frames` when that take is usable, else
  null. They differ for a `dur: model` shot: the build writes an estimate
  (`length_estimated` on the entry) and the model picks the length when it renders (the
  sidecar's `length_source` is `predicted`, versus `estimate` or `script`). The
  timeline and Play all use `cut.frames` / the take's `frames` at `fps` when present.
- A take's `fps` is the frame rate it was rendered at (its sidecar's `fps`; null for a take
  from before sidecars recorded it: the episode's). `cut.fps` is the cut take's, else the
  shot's target's. They differ from the episode's `fps` on Wan 2.2 14B (16 fps): the
  timeline and Play all time such a take as `frames / fps` of its own, and trims stay in
  the episode's frames. A shot's `seconds` is its build's `length` at its target's rate.
- The strip is `STRIP_FRAMES` (8) cells of equal width, left to right, evenly spaced
  through the clip. Hover scrub picks a cell from the pointer's x position.
- The example is the original shape. Fields added since, each in its own section below:
  the episode's `target`, `target_source`, `series_target` (The episode target) and
  `track` (Phase 9c); a shot's `target`, `target_source`, `built_target`, `profile`
  (Phase 7/8), `missing_refs`, `retarget_error`, `length_estimated`, `audio_in` /
  `audio_out`, `multishot` (a `continuous: multishot` group's script shots, each
  `{id, start, frames, size}`, `start` the frame it begins on in the take, as the script
  times it: docs/MULTISHOT.md), `continuous` (how it carries on from the shot before it,
  docs/CONTINUOUS.md: `{mode, from, hold?}`, `mode` the script's `first` | `latent` |
  `multishot` (its own `continuous:` line, else its sequence's), `from` the shot before it
  in the pass's cut, skipping orphans and shots left out (null: it's the first), `hold` the
  frames a latent shot holds of it; absent when it doesn't continue); `cut.fps`, `order`, `script_index`, `out_of_order` (Phase 9b), `audio`,
  `audio_file`, `audio_why` (Phase 9d); a take's `fps`, `width`, `height`, `target`,
  `audio`, `draft` / `from_draft` (Seedance drafts), `upscale` and `post`.

### `GET /seriesmith/shot?ep=…&pass=…&shot=sh020`
`edit.shot_detail(ep, pass, shot)`, seeds as strings. It has:
- `built`: the shotlist entry.
- `built_prompt`: text.
- `override`: this pass's effective override, without `base_hash`.
- `override_stale`.
- `effective`: what a render would use now: `prompt`, `seed`, `seed_source`, `model`,
  `loras`, `steps`.
- `takes`: each with its full `sidecar` and `files` (relative paths of mp4, thumb,
  strip, shotlist, h3_wav).

### `GET /seriesmith/shot`: a one-off target, and what the build compiled (P9, 2026-09-23)
Two additions to the inspector's detail, both from the same planner as `effective`
(`edit.shot_detail` → `jobs.plan_job`), so every field can be compared directly.

- **`?target=<video target>`** answers for a **one-off run on that target** instead of the
  shot's own, exactly as a render request's `target` would: the size is that target's, and the
  length is the shot's on **its** frame grid. That is the part a preset can't tell you — the
  same shot measured on three targets gave 448×256/124 frames, 448×256/129 and 640×352/125.
  Nothing is saved, and an unknown target is 400. The redo and render dialogs use it, so the
  size and length they print for a one-off retarget are the real ones.
- **`built_values`**: the same shape as `effective` with every override dropped — what the
  build compiled, on `built_target`. Absent when no override applies to the run being
  described, since it would only repeat `effective`; that includes a one-off `target`, because
  an override belongs to a target and none of the shot's is in force on another one. The
  inspector reads it to say what a value is deviating from ("Built: steps 4").

### `GET /seriesmith/take?ep=…&pass=…&shot=sh020&take=3` (the gallery, 2026-10-27)
`edit.take_detail`, seeds as strings: what **one** take was made with, read from its own
files when the gallery opens it (never for a whole grid). It has `status`, `has_video`,
`sidecar` (whole), `prompt` (the take's frozen shotlist's prompt as the loader joined it,
not the shot's now; null for a take with no frozen shotlist), `refs` (the pictures it was
sent, from the sidecar: `{id, kind, role, slot, path, sha1, exists}`, `id` the ref they
are, null where none matches; `sha1` the file's then, for the page to compare with the
ref's now), `reference_image` and `files` (as `GET /seriesmith/shot`'s takes). 404 for a
take that isn't there, 400 for a `take` that isn't a number.

### `POST /seriesmith/download`, `GET /seriesmith/download?id=…` (the gallery, 2026-10-27)
Several of an episode's files as one zip, the gallery's Download of a selection. The POST's
body is `{ep, paths, name?}`: each path checked as `GET /seriesmith/file` checks it (a shared
ref's other episodes' candidates included), up to 2000, a path given twice zipped once. The zip
is made there and then, stored rather than compressed (pictures and videos are compressed
already), names inside it the files' own (`x.png`, `x_2.png` where two are alike). It answers
`{"id", "name", "files", "bytes"}`; `name` is the request's, made safe, with `.zip`, else
`<episode>-<n>.zip`. The GET streams it (the page saves it under `name`). Zips are kept in the
settings folder's `downloads/` for an hour, then swept; a GET after that is 404.

### `POST /seriesmith/build`
Body `{"ep"}`. Runs `build` for the final pass, then the proxy pass, on the
episode's series config and script (`edit.episode_series_config` / `episode_script`).
```json
{"ok": true, "passes": {"final": {"ok": true, "report": "…stdout…", "error": ""},
                        "proxy": {"ok": true, "report": "…", "error": ""}},
 "crops": [{"id": "alcove_drinks", "status": "made", "path": "…"}]}
```
`crops`: each crop location's plate (docs/PLATE_VARIANTS.md), made from its master's after the
build: `made`, `current`, `yours` (a picture seriesmith didn't make, kept) or `waiting` (the
master has no plate yet, with `why`). A render (`POST /seriesmith/render`) and a ref generation
make them too.
A script error returns `ok: false` with the message (it names the line) in `error`.
The status is still 200: a script that doesn't compile is a result, not a server error.

### `GET /seriesmith/episode/new?parent=…[&show=…]`
The new episode wizard's start: what an episode made in `parent` (or in the show folder
`show` inside it, which needn't exist yet) would start from. `{"parent"` (with the show
folder), `"from"` (the newest episode there, or null: a new series), `"series"` (its series
config's text, or null), `"name"` (the name to offer: `ep03` after `ep02`, else `ep01`),
`"episodes"` (the names there)`}`. `parent` is checked as below.

### `POST /seriesmith/episode/new`  (P5, 2026-09-23)
Body `{"parent", "name", "title"?, "series_id"?, "show"?, "series"?, "script"?}` — the first step the editor could not
take before. `parent` is the folder the **episodes** live in (the show's folder, not an
episode's) and is checked like every other path: absolute, inside a configured root, or
403. `name` becomes both the folder and the script's stem (`ep02` → `ep02.md`), which is
what makes the episode discoverable; a name that isn't a folder name, or is one
`find_episodes` walks past (`refs`, `audio`, `shotlist`, `renders`, `renders_proxy`,
`views`, `targets`) or a Windows device name, is 400. An existing `<parent>/<name>` is
409 — nothing is ever written over.

```json
{"ep": "C:\\Shows\\Porchlights\\ep02", "template": "episode",
 "from": "C:\\Shows\\Porchlights\\ep01", "files": ["series.json", "ep02.md"],
 "refs": "C:\\Shows\\Porchlights\\refs",
 "check": {"ok": true, "errors": [], "warnings": [], "shots": [{"id": "sh010", …}]},
 "episode": {"ep": …, "name": "ep02", "built": {"final": false, "proxy": false}, …}}
```

- **The template** is the newest episode already under `parent` (`template: "episode"`):
  its series config is copied, so the cast, look, render profiles and targets carry over,
  and the script is a one-shot skeleton naming that config's own first character and
  location — a place to start writing, not a story. With no episode there, the shipped
  `examples/starter` pair is written instead (`template: "starter"`), which is also
  docs/AUTHORING.md's opening example (`tools/sync_starter_doc.py` keeps the two equal).
- **Every episode gets a series config of its own**, even under a show that has one. That
  is what lets episode four add a character without touching the first three, while
  `../refs/...` paths keep one shared `refs` folder. `refs` in the answer is where this
  config's pictures go, resolved and created.
- `title` titles the new episode (the script's `= <id>  <title>` line). `series_id` and
  the series' own title are the series', so they are written only when this is its first
  episode.
- The only thing rewritten in a copied config is `audio.track`, which follows the name
  (`audio/ep01_dialogue.wav` → `audio/ep02_dialogue.wav`): a recording is per episode.
- **The wizard** sends what it made: `series` (the series config's text — a new series',
  or the neighbour's with the new cast added; it must be JSON with a `series` block),
  `script` (the first shot's; without one, the skeleton from that config), and `show` (a
  show folder made inside `parent`, for a new series). `template` is then `"form"` and
  `from` the neighbour or null. The recording still follows the name.
- `check` is `check_text` on what was written, so the editor can show at once that it
  builds. `seriesmith.episode` is emitted for the new folder. Same thing from the CLI:
  `seriesmith new Shows\ep02 [--title "…"] [--series-id …]`.

### `POST /seriesmith/import`
The editor's **Import…** › a seriesmith series: a series config and a stack of scripts in, episode
folders out (`source.import_series`). Body `{"parent"` (a folder inside a root), `"show"?`
(the show folder to make or fill inside it; without one the episodes go straight into
`parent`), `"series"?` (the series config's text, for every script without its own),
`"scripts": [{"name", "text", "series"?}]}`. Each script becomes an episode folder named
from its header. Nothing is built. Returns `{"show",
"episodes": [{"ep", "name", "own_config", "check"}], "skipped": [{"name", "why"}],
"errors": [{"file", "error"}]}` and emits `seriesmith.episode` for each episode made.

### `POST /seriesmith/import/xml`
The new episode wizard's **From an edit (FCP7 XML)…** and `seriesmith import-xml`: an
edit (xmeml, as Premiere, Resolve, Final Cut 7 and `assemble --xml` write it) into a new
show and episode (`xmlimport.py`; the rules in IMPORT_XML.md). JSON `{"path"` (the XML's
absolute path on this machine; its media is looked for where it says, else beside it)`}`,
or multipart with `file` (the XML picked in the browser), plus `"parent"?` (the folder of
shows the new show goes in, inside a root; default the first root), `"in_show"?` (true:
`parent` is a show's folder and the edit its next episode, `ep03` after `ep02`, its series
config the newest episode's at the edit's rate and size, on `hold`; the answer's `episode`,
`in_show` and `from`, the episode copied), `"name"?` (the show's, or with `in_show` the
episode's title; default the sequence's), `"media"?` (`"handles"`, the default: each clip's span plus
`"handles"?` seconds, 1 by default, either side, H.264 at master quality; `"reference"`: each
source whole, hard-linked where the volume allows else copied, never re-encoded;
`"proxies"`: reference, with an H.264 proxy of each source the editor can't play, in
`<ep>/_proxies/`, the take's sidecar recording the original as its `master`, which assemble
cuts from) and `"dry_run"?` (true: nothing written). A form's fields arrive as text
(`"dry_run": "true"`, `"handles": "0.5"`).

Answers the summary: `{"sequence", "title", "show", "ep", "fps", "size", "media", "handles",
"shots", "black"` (shots of black made for gaps)`, "takes"` (to make)`, "missing"` (shots
whose file isn't there: no take)`, "sequences", "audio_items", "hits", "tracks"` (the mix's
tracks with items)`, "proxies"` (shots whose take is a proxy)`, "unplayable"` (`reference`:
shots whose take won't play in the editor)`, "clips": [{"shot", "name", "source", "dur",
"trim_in", "trim_out", "missing", "codec", "proxy"?, "plays"?, "note"?}], "warnings"}` (what
doesn't come through). Not a dry run, it also has `"build"` (as `POST /seriesmith/build`),
`"groups": [{"index", "kind": "source" | "black", "source", "clips"}]` and `"jobs"`: the
show is written and built before it answers, and each group (a source's clips, the gaps'
black) is a job on the queue's `cpu` lane (kind `xmlmedia`, journaled like a master), its
takes appearing as `seriesmith.take` events, `seriesmith.episode` as each ends. 400 for an
XML that isn't xmeml or has no clips on V1, or an option that isn't one; 403 for a parent
outside the roots; 404 for a path with no file; 409 when the show's folder is already there.

## Issues: a pass's notepad (P10, 2026-09-23)

`<ep>/_issues.json` — what is wrong with a shot **as it was rendered**, filled while watching a
pass and emptied once fixed. `seriesmith/issues.py` is the module; the file doesn't exist until the first
note and is removed when the last one goes.

An issue **snapshots** what produced the take: the script's lines for that shot, the prompt the
pipeline compiled from them, the reference files and the rendered mp4. That is the point — the
note describes that render, so deriving the text later (right for anything durable) would
destroy what the note is about. Editing the script never rewrites an issue.

`addressed` is computed on **every read** and never stored: true when the shot's `story_hash`
has moved (a rebuild) or a newer usable take exists (a re-render). It is per shot, not per
episode, so a rebuild on its own addresses nothing. Nothing is deleted for the user.

**The history** (2026-11-12): a note resolved or cleared leaves the notepad but is appended to
the show's `_history.jsonl`, beside `series.json` (only ever added to, one JSON line a note): the
issue as it was, plus `episode` (the folder's name), `ended` (`rebuilt`, `rerendered` or
`dismissed`: how it left, from `addressed` at that moment) and `ended_when`. Counted by
`category`, it shows which problems keep coming back and what fixed them (docs/DAILIES.md).

### `GET /seriesmith/issues?ep=&pass=`
`{"issues": [{id, shot, pass, take, note, category, source, when, shot_hash, target, script,
prompt, seed, refs, take_file, addressed}]}`, in the order noted. No `pass` lists both. Notes
from before categories have neither `category` nor `source` (read them as none and `human`).

### `POST /seriesmith/issues`
`{ep, pass, shot, note, take?, category?, source?}` → the issue, snapshotted. `take` defaults to
the one the cut plays, else the newest usable, and may be null (a note before anything has
rendered is worth keeping). `category` is one of the categories below, or null (left unfiled);
`source` is `human` (the default), `dailies` or `check`. 404 for a shot that isn't in the pass,
400 for a note that says nothing or is over 4000 characters, or a category or source not on the
lists. Emits `seriesmith.issues`.

### `GET /seriesmith/issues/categories`
`{"categories": [{id, about}], "sources": [...]}`: what a note can be filed as, in the order the
note box offers them (`issues.CATEGORIES`, the one list): `identity`, `wardrobe`, `place`,
`light`, `morph`, `artifact`, `action`, `camera`, `count`, `cut`, `lipsync`, `text`,
`performance`, `other`.

### `DELETE /seriesmith/issues?ep=&id=` / `?ep=&pass=&clear=1[&addressed=1]`
`id` resolves one (comma-separated for several); `clear=1` empties the pass, and `addressed=1`
with it takes only the ones whose shot has moved on. Answers `{removed, issues}`. 400 when
neither is given — there is no "delete everything by accident" shape. What goes is appended to
the history first.

### `GET /seriesmith/issues/export?ep=&pass=&format=md|json`
One document to hand to an assistant: `{"format": "md", "text"}` by default, or the JSON bundle.
Markdown is the default because the script excerpt is multi-line — in JSON it is `
`-escaped
soup you can't eyeball before pasting — and because it carries its own instruction line. It is
generated from the file every time, one way: it has **no machine markers, and nothing parses it
back**. Addressed issues are left out unless `addressed=1`.

### CLI
`seriesmith issues <episode> [--proxy|--final]` with `--add <shot> <note>`,
`--add-from <file>` (one `sh0140: what is wrong` per line), `--category <name>` (with either
add), `--export [--json] [-o FILE]`, `--resolve <id>`, `--clear [--addressed]` and
`--history [--category <name>]` (the show's history, with a count per category and ending).

## Files

### `GET /seriesmith/file?ep=…&path=renders_proxy/sh020/sh020_t01.mp4`
Streams a file inside `ep`, with HTTP Range support (aiohttp `FileResponse`) so
`<video>` can seek. The content type comes from the extension. The response carries
`Cache-Control: no-cache`, because a take re-rendered into the same number
(`--take N`) keeps its name. A path may climb out of the episode only to what its series
config names above it: the show's `refs/` and `audio/` (or the whole show folder, when the
config is there), and a sibling episode's ref candidates (`../<sibling>/refs/_takes/...`,
what `/refs/owner-takes` lists); never a sibling's renders or the show's own files.

### `GET /seriesmith/thumb?ep=…&path=…&w=256`
The same picture as `/file` finds it, made small for a picture shown small (the Refs tab
draws hundreds of reference pictures at a few dozen pixels; the files are full size, 722 MB
for one Porchlights episode's): `w` wide, rounded up to 128, 256, 512 or 1024, a JPEG on a
white ground. Made once, kept in the settings folder's `thumbs/` by the file's path, size
and time (so a shared ref's is made once for every episode, and again when the file
changes). A file Pillow can't shrink (not a picture, or unreadable) is served as it is.
Thumbnails run on two threads of their own, so a page asking for hundreds never holds up
the other requests; the editor asks for one only when its picture comes near the screen.

JSON replies over 64 KB are gzipped when the browser accepts it (the refs listing: 2.8 MB,
0.12 MB sent).

## Rendering

### `POST /seriesmith/render`
Queues takes on seriesmith's queue and returns without waiting. An optional `backend`
renders every shot of the request there.
```json
{"ep": "…", "pass": "proxy", "shots": ["sh020", "sh030"],
 "redo": true,
 "seed_mode": "auto", "seed": null,
 "model": null, "loras": null, "steps": null, "prompt": null,
 "parent_take": 2, "note": "calmer kettle", "size": null}
```
- These fields map to `jobs.RenderRequest`, with `seed` as a string.
  - `seed_mode` is one of `auto`, `new` or `same`.
  - `redo: false` skips shots that already have a usable or queued take, as the CLI does.
  - `null` means "not set in this request", so the built value and `overrides.json`
    apply.
  - `redo_range: {take, first, last, prompt?, via?}` makes frames `first`-`last` of a take again
    as a new take: the whole clip is sampled, everything outside the range held by a noise mask, so
    pixels change a little past the range (the VAE). The new frames ask `prompt` (a job's shape), else what that take
    asked (its frozen shotlist), not today's script; send `redo: true` and `seed_mode: "new"` too. The
    new take has the source's own sound over it and its frame count. A take with no latent on `target`
    (another model's, an import) is encoded from its video through `target`'s VAEs, or any take with
    `via: "frames"`: its size fitted to `target`, its frames rounded up to `target`'s grid for sampling and
    trimmed back after, at the same frame rate or refused. A take with a kept latent keeps its own size and
    length whatever the shot says now. Only a target with `continuous.latent` (H3's family) or `range` in its
    target.json (LTX-2) can do this, on local ComfyUI; the capability `remakes_frames` says which.
  - `dub_track: true` makes a **dub track**: the shot rendered for its sound only, on
    `minimax_h3_ref2va` at 64x64 unless `target` / `size` say otherwise (another H3, or
    `ltx2`: any model that clones), cloning, its prompt's sound fields asking for the
    dialogue alone. It is kept as a take of its own in `<episode>/dub/<shot>/`
    (`takes.DUB_FOLDER`), never in the shot's takes or the cut; its record says
    `dub_track`.
  - `then_render: true` (with `dub_track`; seriesmith's queue only; 2026-10-28) adds a queue
    step per shot after its dub track (`steps`: their ids, journaled, so a restart keeps
    them): once the track is made, the shot's sound is set to dub with it (`keep_foley` as it
    was) and the shot is rendered on its own model (`redo`, this pass, the request's
    `backend`). A track that didn't come out fails the step, and nothing renders.
  - Each shot renders with its **sound** as overrides.json sets it (`PUT
    /seriesmith/sound`), below.
  - `size` (`"1344x768"`, or `[1344, 768]`) renders this run at that size instead of the
    shotlist's; the take's sidecar records it, and a master re-samples it by its own size
    (`scale: "auto"`). A size off the target's grid is that shot's error (H3: multiples of
    32), or is snapped with a note on a target that snaps (LTX).
- Also in the body, each optional: `target` (a one-off video target for this run, Phase 8),
  `negative`, `allow_missing_refs`, `allow_model_mismatch` (Model families), `save_frames`
  (keep the frames as PNGs), `save_latent` (keep the latent for an upscale; null: the
  pass's default), `backend`, and `from_draft` (`{shot: proxy draft take}`, final pass
  only: see Seedance drafts).
- Each job's workflow is its target's (`jobs.target_workflow`, resolved once per target
  per request): an environment variable's file, else the copy saved in ComfyUI under the
  binding's `workflow_name`, else the repo's `seriesmith/targets/<kind>/<id>/workflow.json`
  (Phase 11). A target whose workflow can't be read fails every shot on it, per shot.
- For each shot the route calls `plan_job` and `Runner.enqueue_render`, which reserves
  the take (`start_job`, its record `queued`, `queue`: the queue's name, its `backend`) and
  queues the job. When the job starts its inputs are staged (keyframes, a composed sheet),
  the portable graph is built (`graph_for(..., portable=True)`) and sent to the backend,
  and the files it reports are written into the take (`collect_take`).
- A shot that can't be queued is reported for that shot; the other shots still queue. A
  job that fails when it runs marks its take failed with why.
- Continuity (`refs.refresh_continuity`): each `continuous: first` shot's first frame
  is cut again when its job starts (`refs.continuity_at_start`) and sent with it, from the
  take the cut uses then; each such job waits for the one it continues (the queue's
  `after`), so a chain
  queues in one request, in cut order. Before queueing, a missing or stale keyframe is cut
  from the current take (`continuity`: `[{shot, from, why}]`); the shots cut at start are in
  `continuity_at_start` (`[{shot, after}]`). One with nothing to start from, now or coming,
  is an error and isn't queued.
- Latent chains (`refs.chains_before_render`): a `continuous: latent` shot (its built
  entry's `hold`) queues the same way, in cut order behind the shot it continues, and is in
  `continuity_at_start` while that shot's take is in the request or still rendering. When
  its job starts, the previous take is found (`refs.chain_source`) and sent with it:
  SeriesmithChainLatent before the sampler holds its kept latent, else its last frames
  through the VAEs, and hands what it held to the saver, which records it in the take's sidecar when the job
  ends (`continued_from`: `{shot, take, pass, via, overlap,
  video_steps, audio_steps}`), and SeriesmithChainTrim before the saver. The sidecar's `hold` is
  the frames held; `length` is the take's own.
- Its upscale (upscale.set_chain) holds the previous take's upscaled latent tail; the
  upscale record's `recipe.held_from` names that take, and `chain_hold` (`{file, held,
  why?, video_steps, ...}`) says whether it was held when it ran. An upscale whose next
  shot in the cut is chained keeps `<stem>.up.latent.safetensors`.
```json
{"queued": [{"shot": "sh020", "take": 3, "prompt_id": "…", "seed": "…",
             "seed_source": "new"}],
 "skipped": [{"shot": "sh030", "reason": "has a usable take (pass redo: true)"}],
 "errors": [{"shot": "sh040", "error": "…"}]}
```

### `POST /seriesmith/cancel`
Body `{"ep", "pass", "shot", "take"}`. If the take's job is waiting, it leaves the
queue (`save_notes: "canceled before it ran"`); if it's running, the backend is asked to
stop it and the route waits for it to end (`save_notes: "canceled"`). Either way the take
is marked `failed`. Returns the take's new status. (A take queued on a ComfyUI directly,
by h3pipe, is still cancelled there.)

## Takes from outside (2026-10-27)

A shot's take that seriesmith didn't render: a video file, or another shot's take
(`seriesmith/takeimport.py`). It is a take like any other on disk (`renders[_proxy]/<shot>/`,
its sidecar, thumbnail and strip), with `source: "imported"` and nothing that made it: no
seed, prompt, model, target or hashes. So it is never stale, a redo renders a new take as
usual, and an upscale is the pixel method or SeedVR2 (a re-sample needs a latent and a
frozen shotlist). Its frames, frame rate, size and sound are the file's: the timeline, Play
all and assemble already time a take by its own `frames` / `fps`, and assemble conforms the
rate and size. The shot's `dur:` in the script is left alone.

### `POST /seriesmith/take/import`
`{ep, pass?, shot, source_path, pick?, note?}` (JSON: a video on this machine), or the same
as `multipart/form-data` with `file` (up to 4 GB; the route's own limit, past the 64 MB of
the others). The shot must be in the script (404). `.mp4 .m4v .mov .webm .mkv .avi` (400
otherwise, or for a file ffprobe finds no video in). An H.264 4:2:0 mp4 with AAC (or no)
sound is copied as it is; anything else is converted to H.264 (x264 CRF 12 slow, AAC 192k,
even sides, constant frame rate) so the editor plays it; the original isn't kept. The
sidecar has `source_path` (or `original_name` for an upload), `converted`, `frames`, `fps`,
`width`, `height`, `save_notes`. `pick` picks it; a locked cut entry keeps its take
(`picked: false`, `why`). Answers `{shot, take, pass, status, sidecar, mp4, thumb, picked,
why?}`; emits `seriesmith.take` and `seriesmith.episode`.

### `POST /seriesmith/take/copy`
`{ep, pass?, shot, from_shot, take, from_pass?, pick?}`: take `take` of `from_shot` (in
`from_pass`, default `pass`) copied in as `shot`'s new take: its mp4 (and `_h3.wav`), not its
upscale or post. The sidecar's `copied_from` is `{shot, take, pass, target, source}` and its
`note` "from sh020 t03". In `GET /seriesmith/episode`, an imported take also has `source:
"imported"`, `original_name` (the file's name) and `copied_from` (null for a file); a rendered
take has none of the three. 400 for the same shot in the same pass (that is a pick) or a take
that isn't finished, 404 for one that isn't there. Same answer as import. The gallery's
drag onto the timeline: onto a clip, it is copied into that shot and picked; between two
clips, the editor first adds a shot to the script there (as "Add a shot after" does, its
lines copied from the take's shot and its `dur:` the take's length), then copies into it.

## Using seriesmith from an LLM (2026-10-27)

### `GET /seriesmith/mcp[?port=8188]`
How an LLM client starts this install's MCP server (`seriesmith/mcp.py`, `launch`), for
Settings › This computer › Use from an LLM: `{"command", "args", "url", "how", "read_only"}`.
`how` is `"seriesmith"` when a `.venv`'s `seriesmith` launcher sits beside the server's Python
(`command` that, `args` `["mcp"]`), else `"python"` (`command` the server's Python, `args` the
path of `mcp.py`: a ComfyUI-Manager install). `port` is the one the page reached the server
on; `args` add `--url http://127.0.0.1:<port>` unless that is the default (8190). `read_only`
is the option that leaves out every tool that writes or queues (`--read-only`). 400 for a
`port` that isn't one. Nothing is started or written.

## Cut and overrides

### `PUT /seriesmith/pick`
Body `{"ep", "pass", "shot", "take": 3 | null, "from_pass": null | "final" | "proxy"}`.
Uses `takes.pick`. A take that isn't usable answers 409 unless `"force": true`.
`take: null` goes back to the latest usable take. Returns `{"cut": <cut.json>}`.

### `GET /seriesmith/cold-open?ep=…&pass=…`
The cold open against the pass's cut (`coldopen.state`): `{"shots" (the shots the script marks
`cold_open:` that open the cut, in cut order), "end" (the last of them; null: none), "frame"
and "seconds" (where a master puts the series intro in the assembled cut; null without a cold
open or with an error), "gaps" (marked shots that play after one that isn't), "error" (why a
master can't put the intro in: a gap, a dissolve across the break, every shot marked; else
null), "frames" (the cut's length as assemble lays it), "marked" (every shot the script marks,
in the cut or not), "crossing" (the music items of the pass's mix, not muted, that play across
the break: `[{id, label}]`; a master cuts them there)}`. Shots with no usable take are left out
of the run, as assemble leaves them. Master and Titles don't use `frame`: they read the break
from the shot list assemble wrote beside the file they title (`<cut>_shots.txt`).

### `GET /seriesmith/titles?ep=…`
The opening and closing a master puts around the episode, for Play all to play: `{"intro",
"outro" (paths for `GET /seriesmith/file`, relative to the episode, e.g.
`../_titles/INTRO.mp4`; null for none), "title" (the script's `=` line's), "subtitle"
(`publish.subtitle` with its defaults), "error" (why the clips can't be read, e.g. a
`publish.intro` that isn't there; else null)}`. `GET /seriesmith/file` serves those two files
exactly, wherever the series config puts them inside a configured root; nothing else of the
show folder.

### `GET /seriesmith/fonts[?ep=…&font=…]`
The font files on the machine the server runs on, for the title's font (Series settings):
`{"fonts" (their file names, sorted; Windows', the user's, macOS' and Linux's font folders),
"font", "found"}`. With `font`, `found` is the file a master would draw the title with
(a path; a relative one from the folder holding the episode's `series.json`; or a file name,
any case, the extension optional, from the font folders), else null; without it both are null.

### `PUT /seriesmith/cold-open`
Body `{"ep", "pass", "end": shot | null}`: the cold open marked in the script as the pass's
cut has it, every shot from the cut's first to `end` (null: none). A `#` header whose shots
are all in it gets `cold_open: true`, the rest of them each their own line, and every other
`cold_open:` line goes; the script is written (a history copy first) only when that changes
it, then rebuilt. Answers the state as GET does, with `changed` and `build` (null when
nothing changed). 400 for a shot not in the cut, a script that doesn't parse, or an `end`
that isn't a string or null.

### `POST /seriesmith/shot/split`
Body `{"ep", "pass", "shot", "frame", "base_hash"}` ([SPLITTING.md](SPLITTING.md)): the shot in
two at `frame`, a frame of its take at the cut's rate counted from its first (an anchor's frame).
The script: the shot ends there and a new one goes straight after it with its lines copied but
for its time (`dur:`, the `audio:` window), its keyframes, `continuous:`, the comments, and the
dialogue, each line to the side the recording's words put it on (a line across the split divided
at a word; with no words heard, all on the left). The new shot's action is under `// split from
<shot>: give it its own action`. The take each pass's cut plays is cut in two, each side's next
take, picked (`cut_from` on its record: never stale). `cut.json` gets the new shot after it (the
lock, colour and flag carried, the tail trim moved to it); in `mix.json` whatever was anchored
past the split is anchored in the new shot at the same place. Answers `{"made", "lines",
"lines_moved", "takes": {pass: {"from", "left", "right"}}, "note", "undo", "hash"}`. 409 when
the script changed since `base_hash`; 400 for a frame outside the shot, a locked clip, a shot
not in the script.

### `POST /seriesmith/shot/merge`
Body `{"ep", "pass", "shot", "base_hash", "next"?}`: the shot and the one after it in the script
as one, the first's: its `dur:` and window run to the second's end, its `last:` is the second's,
the second's dialogue joins its own (a line a split divided is one again); everything else the
second said goes. With both picked takes there, the merged shot's next take is the two joined.
The second's cut entry goes and what was anchored in it is anchored in the first, past its end.
`next` (optional): the shot the caller expects after it, 400 when the script's is another (the
cut can be in another order). Answers `{"merged", "gone", "takes": {pass: {"take", "from"}},
"dropped" (the second's own action, "" for a split's copy), "undo", "hash"}`. 400 across a
sequence or a beat, for the script's last shot, or a locked clip.

### `POST /seriesmith/shot/split/undo`
Body `{"ep", "token", "redo"?}`: the script, `cut.json` and `mix.json` put back as they were
before the split or merge `token` (its `undo`) made; the takes it cut stay. With `redo: true`,
it's made again and answers as the split or merge does (a new `undo`). 409 when the script
changed since.

### `GET /seriesmith/words?ep=…&pass=…`
The words as the pass's cut plays them, for the hits lane: `{"words": [{"word", "at": {"shot",
"frame"}, "end": {"shot", "frame"}}]}`. A shot with a window on the recording has the recording's
words inside it (the transcript align heard; the vocal stem's when the series dubs from it), each
in the shot whose window it starts in; any other shot has its take's own, as the take checks'
Whisper heard them (`<sound>.words.json`; a clip playing another's sound has none). A shot with
lines and nothing heard has its script's, laid over it by the speech pace (core/speech), each
with `"script": true`.

### `PUT /seriesmith/cut`
Body `{"ep", "pass", "entries": [{"shot", "take"?, "pass"?, "trim_in"?, "trim_out"?,
"locked"?, "note"?, "audio"?, "out"?, "flag"?, "refine_faces"?, "color"?, "fade_in"?, "fade_out"?, "dissolve"?}, …]}`. Replaces that pass's list, for reordering and trims.
Unknown shots are allowed; they become orphans. Returns `{"cut": …}`.
`"out": true` leaves the shot out of the cut: it stays in the script with its takes, its
place and its pick, and the status's `cut.out` says so; assemble, Play all, the cut's
upscales (`shots: null`), Master and the cut's neighbours (keyframes from the previous
shot) skip it, and the timeline shows it as a stub. A shot named outright (an upscale's
`shots` / `takes`) is still done. Latent pruning keeps its pick's latent. Reset keeps it
(as it keeps picks and locks); copying the other pass's order copies it.
`"flag": true` is a bookmark, "come back to this one" (re-render it, change its prompt): it
changes nothing played or assembled, a locked entry takes one, and reset and copying keep each
pass's own. The status's `cut.flag` says so; the timeline shows a marker and a count.
`"refine_faces": true` marks the clip for the face pass (the editor's R key): kept and shown as
a flag is, and its own (`cut.refine_faces`). A marked clip's post refines its faces whenever a
post doesn't say `faces` either way (post.faces_of, plan_post: the mark, then the shot's own
`post.faces`, then the series' `post.master.faces`, "every shot"); `"refine_faces": false` keeps
the clip out, null or absent leaves it to those, and each shot's `cut.faces_default` says what
it gets without a mark; `POST /seriesmith/upscale`
queues its face pass right behind its upscale (`faces_prompt_id` in its `queued` entry;
`"marked_faces": false` in the body doesn't; without the face pass on this ComfyUI the upscale
goes ahead and `errors` says why the faces didn't); master makes and plays its post in every
Post-process mode (`face_shots` in the plan; assemble `--post --post-shots`).
`"color": {"exposure"?, "contrast"?, "black"?, "saturation"?, "warmth"?, "tint"?}` is the
clip's colour (seriesmith/color.py): exposure in stops (-2..2), contrast (-1..1: a gain of
2^contrast around mid grey), the black point (-0.25..0.25: positive lifts, negative
crushes), saturation (-1..1: -1 grey), warmth (-1..1: amber / blue) and tint (-1..1:
magenta / green). Each is 0 when
left out; only the non-zero ones are kept (rounded to 3 places), all zeros is none, out of
range is 400. One linear map of the picture's RGB, applied by assemble when the clip is
re-encoded (Export, Titles, 2x; `--no-color` skips it); the take is untouched. The status's
`cut.color` is it (null: as shot); the editor previews the same matrix. A locked entry
refuses a change of it, as of its trims. Reset and copying leave it as it is.

`"fade_in"` / `"fade_out"`: frames the clip fades from / to black at its head / tail, each
its own (0 or absent: none). `"dissolve"`: frames it dissolves in from the clip before (the
two overlap: the cut is that much shorter; 0: a cut). Whole numbers 0..240 (400 otherwise).
Assemble makes them (xfade and acrossfade for a dissolve, fade and afade for a fade); a
join with a dissolve has no fades, and one that doesn't fit (a clip must keep a frame of
its own, its fades inside it; a dissolve into the first clip) is left out and said.
`--no-transitions` leaves them all out. The status's `cut.fade_in` / `fade_out` /
`dissolve` are them. A locked entry refuses a change, as of its trims.

### A clip out of line: `cut.look_off`, `POST /seriesmith/color/measure`
A take's look is measured when it's made (a render, a hold, an import or copy; also when a
render is found again after a restart): 128 of its pixels from five frames spread across it,
kept in its sidecar as `look` (`{"px": hex rrggbb..., "size"}`; color.look, stdlib, ~0.1 s).
`GET /seriesmith/episode` compares, for each sequence with at least three measured clips in
the cut (not left out, not orphans), each clip's pixels as its `color` leaves them (the
matrix and its clipping, as the export) with the sequence's middle: brightness (more than
half a stop), contrast (the luma's 5th-95th spread), warmth and tint (the mean colour), and
saturation. A clip too far off has `cut.look_off`, what's off in words (`["0.8 stop
darker", "cooler"]`); otherwise null. The timeline's colour badge. A take whose mp4 changed
since (its size) isn't counted. `POST /seriesmith/color/measure` `{ep, pass?}` measures the
cut's takes that have no look yet (made before looks were kept): `{"measured": [shots],
"had": n}`; the Cut menu's **Check colour**.

### A take's checks: `takes[].checks`
A finished take is checked once it's recorded (runner, on a thread of its own, one take at a
time; `SERIESMITH_TAKE_CHECKS=0` turns it off): seriesmith/takecheck.py. Kept in its sidecar
as `checks`: `{"v", "size", "cuts": [{"frame", "t", "score"}], "cut_score", "words": {"want",
"heard", "match", "model"} | {"why"} | null, "words_match"}`. `cuts`: frames whose scene-change
score (ffmpeg `scdet` at 256 wide) is 12 or more, less a multishot group's own cuts and
flashes (the picture back, a few frames on, within 0.25 of the jump: takecheck.is_flash). `words`:
Whisper on the CPU (small.en, else the first other model downloaded: takecheck.WORDS_MODELS;
track.transcribe_file, `--device cpu`) against the shot's lines,
when the model voiced them (`audio_policy` generate or clone); `why` when it couldn't listen,
null when there was nothing to hear. `GET /seriesmith/episode` gives each take `checks`:
`{"flags": ["cut", "words"], "cuts": [seconds], "match", "heard", "want", "why"}`, null when
it has none or its mp4 changed since (its size). `seriesmith takes --check` checks the takes
without any, `--recheck` every one.

More checks join through `takecheck.register(name, fn)`: fn(root, take, frozen_shot) ->
`{"flag", "why", ...}` or null, kept under `checks.more[name]`; a flagged one is one of
`flags` (and `summary.more`: {name: why}), so the badges and the retries treat it as a cut.
The hook a vision-language model's look at a take's frames comes in by.

### Retries: `POST /seriesmith/render`'s `retry`
`retry: {tries: 0-5, fallback?: true, paid?: false}` (seriesmith's queue only; not with
`dub_track`): each queued take gets a step (`steps`, journaled as `{"step": "retry"}`) that
waits for it to finish and be checked (up to 300 s after it finishes), then
`retries.decide`: with a flag and `tries` left, the shot again with `seed_mode: new` on the
take's own target, `retry.tries` one less; with none left and `fallback`, its target's
`retry.fallback` (target.json), its own `retry` `{tries: 0, fallback: false}`, led by a first
keyframe (`retries.decide`'s `frame`): the shot's live one when it has one (`live`); else the
take's first frame made live (`take`, `refs.keyframe_from_take`) when its checks found
nothing in its first 0.5 s and no registered check flagged it; else one made on the keyframe
image model (`make`, POST /refs/generate, count 1; not on a hosted one without `paid`), a
second step (`{"step": "retry_frame"}`) waiting for that take, picking it and rendering. One
that doesn't come out ends the retries.

`POST /seriesmith/render/fallback {ep, pass, shot, take, backend?}` is that last rung asked for
by hand, whatever the take's checks found (`retries.fallback_now`; a take not checked yet counts
as clean at its opening): `{"did", "frame", "target", "lines"}`; 409 when its target has no
fallback or the take isn't finished. The targets listing's `capabilities.retry_fallback` names
each target's.
It stops when the take passed, wasn't checked, the shot's cut entry picks a take, or the take
rendered on a backend other than `local` without `paid`. Each new take's `note` says why
(`retry 1 after t03: a cut at 0.58 s`); `retry_attempt` counts them.

### `POST /seriesmith/color/match`
`{ep, pass?, base, shots?, by?}`: the colour that brings clips in line with clip `base`, worked
out, not written: `{"base", "colors": {shot: colour}, "skipped": [{"shot", "why"}]}`.
`shots` defaults to the rest of the base's sequence in the cut (not orphans, not left out).
A clip is skipped when it's locked, left out, the base itself, or has no finished take. Each
clip is looked at over what the cut uses of its take (its trims: five frames spread over
it), at 160x90; the base as the cut colours it (its own `color` applied), a clip's own
colour replaced. The fields are searched (Nelder-Mead, helpers/colorstats.py, numpy, run
as a subprocess) through the same matrix assemble applies, clipping included, for the look
nearest the base's. `by` (default `frame`, `color.MATCH_BY`) is what's compared:
- `frame`: the whole picture, all six fields: each channel's 5th to 95th percentiles, its
  mean, and the midtones' distance from grey. Matches the content as well as the light.
- `skin`: the pixels that look like lit skin (found once in each, on the picture as it came):
  their median brightness, cast and saturation; sets exposure, warmth, tint and saturation.
  A clip (or a base) with under 2% skin is skipped, "too little skin".
- `luma`: luma's 5th to 95th percentiles; sets exposure, contrast and black.

The fields `by` doesn't set are the clip's own colour in the cut. 400 for an unknown `by`.
A starting point, not a grade: exposure, contrast and the black point can make nearly
the same picture between them, and the search prefers the least change. The editor sets the
colours with `PUT /seriesmith/cut` as one edit. 400 for a base not in the cut or without a
take.

### `PUT /seriesmith/override`
Body:
```json
{"ep": "…", "pass": "proxy", "shot": "sh020", "both": false,
 "fields": {"prompt": "…", "seed": "12345", "model": null, "loras": [...],
            "steps": 10, "size": "1344x768", "note": "…"}}
```
- Only the fields present are changed; `null` clears a field.
- `prompt`, `model`, `loras`, `steps` and `size` are per pass (`both: true` sets both
  passes); `seed` and `note` are shared. `size` ("WxH") makes every later take of that
  pass render at that size.
- Pass fields are stamped with that pass's `base_hash` (`jobs.story_hash` of the
  shot as that pass builds it now), exactly as `seriesmith override` does.
- Returns `{"override": {"final": {...}, "proxy": {...}}}`, each the effective
  override without `base_hash`, plus `stale` per pass.

### `DELETE /seriesmith/override?ep=…&shot=…[&pass=…]`
Removes the shot's override: one pass's fields if `pass` is given, else everything.

## The mix (2026-11-01)

The episode's sound beyond each clip's own: effects, ambience and music items, track
faders, ducking, hit points and the loudness target (docs/SOUND.md; the shape is
`seriesmith/mix.py`'s docstring). Assemble (Export, the 2x export, Master) renders it when the
pass has one: the clips' joined sound is the dialogue track, the mix replaces the cut's sound,
and the stems go to `<cut>_stems/` beside it; the XML export carries the items on their own
tracks.

### `GET /seriesmith/mix?ep=…&pass=…`
`{"mix", "files", "beds", "fx", "voices", "places", "series", "track_list", "defaults"}`: `mix` the pass's mix as `mix.json` holds it (`{}` for
none, defaults dropped, but a track's values kept as given: a 0 dB fader or an unmute overrides
the series config), `files` each item file's length in seconds (`null`: not there, or no
sound), `series` the series config's `sound.tracks` / `sound.loudness` under it, and
`defaults` `{tracks: ["dialogue", "effects", "ambience", "music"], labels, kinds, gain_db,
duck_db, duck, loudness}` (`gain_db` and `duck_db` by kind: a track's fader when nothing sets
it, music -12 dB; `labels` the default tracks' names). `track_list` the mix's tracks in lane
order, each `{"id", "kind", "label"}`: its own list (mix.json's `track_list`, 2026-11-02, docs/SOUND.md
phase 6), else the four defaults. A track's `kind` (dialogue, effects, ambience, music) gives
its default fader and duck depth, what a region's `music_duck_db` / `ambience_duck_db`
reach, and whether its stem joins the M&E; its id names its stem (`<id>.wav`) and keys
`tracks` and its items' `track`
(what a track dips under speech, the detector and the loudness target when nothing says).
`beds` the places' ambience beds laid under the cut (below): `[{"place", "label", "path"
(relative to the episode), "exists", "words", "shots", "in", "out" (anchors: the run's first
shot's first frame played, the frame after its last shot's last), "start", "end" (cut
seconds), "gain_db", "mute"}]`, one per run. `fx` the shots' picked effects laid at their clips
(below): `[{"shot", "take", "model", "path" (relative to the episode), "exists", "in", "out"
(anchors: the clip's first frame of the take, the frame after its last), "start", "end" (cut
seconds: the clip), "offset" (seconds into the file at `start`: the clip's trim), "gain_db",
"mute", "keep_stale", "stale" (why it no longer matches the cut's picture, or null), "heard"
(there, not muted, and not stale unless kept)}]`, one per shot in the cut with a pick (its own
trims, fades and points are the mix's `fx`: the block is the clip, what's heard of it the
clip less its trims). `voices`
the Dialogue track's voices only (below): `{"voices_only" (the track's), "split", "of", "queued"
(of the cut's shots that can be split, how many are, and how many are being), "shots": [{"shot",
"pass", "take", "path" (the take's voice stem, relative to the episode; null without a take),
"state" (ok | missing | stale | queued | failed | sourced: the cut gives it sound of its own |
silent: its take has none), "why", "voices_only" (the shot's, the track's under it),
"override" (its own: true, false or null), "plays" (voice | whole | silence: what the Dialogue
track plays for it), "lines" (the script gives it one), "measured" ({whole_rms_db,
voice_rms_db, rest_rms_db} or null), "seconds" (the split's)}]}` in cut order. `places` each
cut shot's place, by shot (2026-11-02; shots whose sequence has no location left out):
`{"place" (its bed's place when it has one, else its location's master, the location it is
`of`: where `ambience` words would give it one), "name", "bed" (the place has a bed)}`, what
the editor's "Make <place>'s ambience bed" acts on. Nothing is decoded. 409 when `mix.json` is there but doesn't read.

### Ambience beds (2026-11-01)

A location's place (it, or what it is `of`) may say what is heard there (`ambience`); its bed
is a ref, `ambience:<place>` (seriesmith/ambience.py, docs/SOUND.md phase 3), made on an
`ambience` target (`sa3_sfx_ambience` by default, `mmaudio_ambience`; the series config's
`refs.ambience_target`) through `POST /seriesmith/refs/generate` (`seconds` takes the bed's
length), picked with `PUT /seriesmith/refs/pick`, imported, overridden and discarded like any
ref. A take is finished as it lands: 1.5 s off each end (a take of 4.5 s or more), brought to
-32 LUFS, or less so its loud moments (the 95th percentile of its 3 s loudness) are no higher
than -30 (the sidecar's `bed`: `{seconds, trimmed, measured_lufs, loud_lufs, gain_db}`). Beds aren't in
`GET /seriesmith/refs`.

The mix lays them, never stores them: each run of consecutive shots of the cut whose
sequence's location has one place's bed gets that bed, looped (equal power) from its start,
the runs crossfaded 0.5 s into each other at their cuts; a shot whose place has no bed has
none. They sit on the ambience track (its fader and its ducking apply; items there play over
them). `mix.json`'s `beds` keeps only what you change of a place: `{"diner": {"gain_db": -3,
"mute": true}}` (both optional). A bed that's there and not muted makes a mix by itself: the
export renders it, the ambience stem and the M&E carry it, the XML lays it on the ambience
pair (its file end to end).

#### `GET /seriesmith/ambience?ep=…`
`{"beds": [{"ref", "place", "name", "words", "path", "exists", "locations" (whose shots play
over it), "used_by" (this episode's shots), "takes", "ok", "queued", "picked",
"can_generate", "why_not", "target"}], "target"}`: every place's bed, without its takes (one
look at each takes folder).

#### `GET /seriesmith/refs/one?ep=…&ref=…`
One ref as `GET /seriesmith/refs` lists one, with its takes: what a bed's row fetches when
it opens. 404 for no such ref.

### `GET /seriesmith/mix/duck?ep=…&pass=…`
`{"step", "curve"}`: the pass's "someone is speaking" curve, one value 0..1 per `step` seconds
(0.05) of the cut, computed from each clip's own sound (or its cut entry's audio source) laid
as the cut plays it, by the detector the export ducks with (mix.speech_of, the mix's `duck`
settings); with voices only, from each clip's voice stem (a silent clip not at all). Play all
dips music and ambience by it as the export does. Kept until the cut, a take's file, a stem or
the ducking changes.

### `GET /seriesmith/mix/beats?ep=…&pass=…`
`{"items", "recording"}`: the beats to cut to (docs/SOUND.md phase 5). `items` is `[{"id",
"path", "grid"}]` for each of the pass's mix's items on the music track, `recording` `{"path",
"grid"}` for the episode's recording (`audio.track`) or null. A grid is `{"bpm", "first"
(seconds into the file of its first beat), "downbeat" (its first downbeat), "beats_per_bar",
"seconds" (the file's length; null for a cue take), "steady" (a pulse to snap to), "source"}`:
`"cue"` for a cue's take (`sound/<cue>/tNN.wav`: the cue's tempo through the take's measured
downbeat, from its sidecar), `"measured"` for any other file (`strength` beside it: the tempo's
autocorrelation comb), measured once and kept beside the file as `<file>.beats.json` until the
file changes. Null for a file with no sound or no tempo. Measuring a song the first time takes
about a second a minute of it; the editor asks when the mix's music files or the recording
change, never on a timer. The timeline snaps a clip's trimmed edge to these beats and draws
them on the Music lane. 409 when `mix.json` doesn't read.

### `PUT /seriesmith/mix`
Body `{"ep", "pass", "mix"}`: replaces that pass's mix and answers `{"mix"}` as stored. 400 for
one that doesn't check (an unknown field, a track or anchor that isn't one, a level, fade or
loudness out of range, two items or hits with one id), or an item whose `path` leaves the
episode; 404 for an item whose file isn't there (`POST /seriesmith/audio/import` puts one in
`audio/`). The old file goes to `_history/` first; a mix that changes nothing writes nothing.
An item takes `mute` (true or false; stored only when true): silent where it is, in the export,
its stem, the loudness and Play all, laid disabled in the FCP7 XML. `beds` takes a place's `gain_db` (-60 to 12) and `mute`; `fx` a shot's `take` (required), `gain_db`
(-60 to 12), `mute`, `keep_stale`, `trim_in` and `trim_out` (frames silent from the clip's head
and tail: it keeps its place and length), `fade_in` and `fade_out` (frames, at the kept span's
edges; each 0 to 2400, whole) and `points` (an item's form, `[{"at": {"shot", "frame"}, "db"}]`,
each on the shot itself: 400 for one on another). `track_list` takes the mix's own tracks, `[{"id", "kind",
"label"}]` in lane order (stored only when it isn't the four defaults as they are; a label
only when it isn't the default's): 400 for one without `dialogue` (the takes' sound), a
default id of another kind (`music` is music), an id twice or one a stem can't have (`me`,
`mix`, a Windows device name), more than 16, or a `tracks` entry or item on a track not in
it (so a track with items is deleted by moving or deleting them in the same mix). `tracks`
`dialogue` takes `voices_only` (true or false: 400 on any other track, a dialogue-kind track of
your own too); `voices` a shot's own, `{"sh010": {"voices_only": false}}` (true or false,
required). Emits `seriesmith.episode`.

### Voices only (2026-11-02)

H3, Seedance and FastH3 Omni bake their own music and room tone into each take, different at
every cut. A take's sound split by Hybrid Demucs (seriesmith/voices.py; the vocal stem's job,
`SeriesmithVocals` on the local ComfyUI) is its **voice stem**, kept beside the take as
`<shot>_tNN.voice.wav` with `<shot>_tNN.voice.json` (`{status: queued | ok | failed, source:
{file, size, mtime} (the file split: the mp4, else its `_h3.wav`), queue_id, error, created,
finished, seconds, measured: {whole_rms_db, voice_rms_db, rest_rms_db}}`); **stale** when the
take's sound has changed since. With the mix's `tracks.dialogue.voices_only` (or a shot's own
`voices`), each clip whose stem is there and fresh plays it in place of its whole sound:
assemble's clips (so the mix, its stems and the M&E), the XML (the clip's A1/A2 item is the
stem's wav), the speech curve and Play all. A clip whose stem is missing or stale plays its
whole sound (assemble says so; `plays: "whole"` in `GET /seriesmith/mix`); a shot the script
gives no lines is silent on the Dialogue track unless its own `voices_only` is true; a clip the
cut gives sound of its own (`audio`) keeps it.

#### `POST /seriesmith/voices`
Body `{"ep", "pass", "shots"?: [...], "redo"?}`: split the take the pass's cut plays for each
shot (default every shot in the cut) on seriesmith's queue, one job a take (kind `vocals`, on
the local backend, in the Jobs list); `seriesmith.voice` `{ep, pass, shot, take, status,
error}` and `seriesmith.episode` as each ends. Answers `{"queued": [{shot, take, job}],
"skipped": [{shot, why}]}`: a stem already made (unless `redo`), one being made, a shot not in
the cut, a take with no sound. 400 for `shots` that isn't a list of ids or a `redo` that
isn't true or false; 409 without the queue. A ComfyUI that hasn't loaded seriesmith's node
pack fails the job, saying to restart it.

## Effects (2026-11-01)

A shot's effects are sync sound made from the frames of the take the cut plays for it
(seriesmith/fx.py, docs/SOUND.md phase 4), on a `foley` target: `h3_foley` (the default; H3
FL2VA given the take's frames from frame 0 at 256x160, about 10 s a shot), `ltx23_foley` (the
LTX-2.3 Foley LoRA) or `hunyuan_xl_foley` (HunyuanVideo-Foley XL); the series config's
`sound.effects_model` sets the series' own. Made only for the shots asked for. The words are
the shot's script `sound:` line, else its action, and "No dialogue, no voices, no singing, no
music."; the length is the take's, all of it; the seed comes from the episode, the shot and the
take number. The take goes up as a file (core `LoadVideo`), made the model's size and frame
rate first, so any backend can run it.

A shot's takes are `<ep>/sound/fx/<pass>/<shot>/tNN.wav` (48 kHz, exactly the picture's length:
sample 0 is the take's frame 0) with `tNN.json`: `{pass, shot, target, seed, text, text_from
("sound" | "action"), prompt, negative, values, source: {pass, take, size, mtime} (the take it
was made from, its mp4 as it was), video: {frames, fps, seconds, width, height}, status,
error, measured: {seconds, came, peak_db, rms_db}}`.

The mix lays them, never stores them as items: each shot in the cut with a pick in the pass's
`mix.json` `fx` (`{"sh010": {"take": 2, "gain_db": -4, "mute": true, "keep_stale": true,
"trim_out": 30, "fade_out": 12, "points": [{"at": {"shot": "sh010", "frame": 40}, "db": -6}]}}`)
gets it on the effects track at its clip, trimmed with the clip. Its own `trim_in` / `trim_out`
silence that many frames at the clip's head and tail without moving it; `fade_in` / `fade_out`
fade the kept span's edges and `points` shape its level, as an item's: heard so in the export,
its stems and loudness and Play all; the XML lays the clip trimmed to the kept span (the rest
of the file as handles), its fades and points as an item's. **Stale** when the cut plays another
take of the shot (its number or pass) than the effects were made from, or that take's mp4 has
been written since (its size or mtime): left out of the mix and said so (assemble's report,
`stale` in `GET /seriesmith/mix`), unless `keep_stale`. A heard one makes a mix by itself: the
export renders it, the effects stem and the M&E carry it, the XML lays it on the effects pair.

### `GET /seriesmith/fx?ep=…&pass=…&shot=…`
`{"shot", "pass", "cut_take" ({pass, take} the cut plays, or null), "picked" (the take the mix
plays, or null), "settings" (the mix's `fx` for the shot), "text", "text_from", "takes"}`: the
shot's effects takes, newest first, each its sidecar with `take`, `path` (relative to the
episode), `picked`, and `stale` (why it no longer matches the cut's picture; null when it does,
or when it isn't finished). What a block's menu fetches when it opens.

### `GET /seriesmith/fx/shots?ep=…&pass=…`
`{"shots": [{shot, takes, ok, queued, failed, picked}]}`: the shots with effects takes in the
pass, in shot order, from their sidecars alone (no audio read). What the Refs tab's Effects
section lists; a row's takes are `GET /seriesmith/fx` when it opens.

### `GET /seriesmith/sound/gallery?ep=…&pass=…`
The gallery's Sound tab: every finished take of the episode's sound, `{"sections": [{"kind"
("music" | "ambience" | "effects" | "voices" | "lines"), "id" (the cue, `ambience:<place>`,
the shot, `voice:<id>`, the line), "name", "note", "queued", "failed", "items": newest first,
[{"key" (`kind|id|take`), "take", "path" (relative to the episode, for `GET
/seriesmith/file`), "use" (the one in use: a cue's or a shot's effects in the pass's mix; a
bed's, voice's or line's picked one), "model" (a voice or bed take brought in from a file:
the model its sidecar's `target` names, else `"imported"`), "seed", "made", "seconds", and a kind's own:
"theme" (music: the series theme that take is), "text" (a line's words, a voice sample's),
"who" (a line's voice)}], "paid" (music: as `GET /seriesmith/cue`'s)}], "errors": [{"kind", "error"}] (a kind that couldn't be read; the
rest still listed)}`. A cue, place or voice with no take isn't listed. Read from the takes'
records alone (sidecars, picks, `lines.json`, the mix): no audio is decoded. A video take's
own sound isn't here, nor stems made from other sound.

### `GET /seriesmith/sound/gallery/take?ep=…&pass=…&kind=…&id=…&take=…`
What one sound take was made with, fetched when the gallery opens it: `{"prompt" (the words
it was made from: a cue's or a bed's prompt, the effects' words, a line's words; or null),
"rows": [[label, value]] (its model, seed, when it was made, length; a cue's tempo asked,
fitted and heard and its score; an effects take's source take)}`. 404 for a take that isn't
there, 400 for a kind that isn't one.

### `POST /seriesmith/fx/render`
Body `{"ep", "pass", "shots": [...], "target"?, "n"?, "backend"?}`: `n` takes (1-8, default 1)
of each shot, on seriesmith's queue (job kind `fx`, in the Jobs list); `seriesmith.fx` `{ep,
pass, shot, take, status}` as each lands. Answers `{"queued": [{shot, take, job, seed,
target}], "skipped": [{shot, why}]}` (a shot with no take in the cut, or no words to make its
effects from). 400 for a target that isn't a foley one, or when none can be made; 409 without
the queue. When a job starts, a take whose picture changed since it was asked fails, saying so.
A shot's first finished take is picked into the mix when it has none (as a place's first bed
is); later takes wait to be picked.

### `POST /seriesmith/fx/pick`
Body `{"ep", "pass", "shot", "take"}`: the take into the pass's mix (`fx`), the shot's level,
mute, trims, fades and points kept, `keep_stale` dropped; `take: null` takes the shot's effects out. Answers
`{"mix"}`; 409 for a take that isn't finished.

## Music cues (2026-11-01)

A cue is a piece of score written to the cut (seriesmith/cue.py; docs/SOUND.md): its spec in
`<ep>/sound/<cue>/spec.json` (the shape is cue.py's docstring), its takes beside it, and the
picked one as its item on the music track of the pass's mix. A cue's `kind` is `score` (the
default: instrumental, under the picture) or `song` (sung: its sections' lyrics); with no
`model`, a song is made on one that sings (the series config's `sound.song_model`, else
`yue2`) and score on `sound.music_model`, else `stable_audio3`. A song on a model that
can't sing is 400. A cue's `theme` (the leitmotif) is `{"cue"}` (whichever take of another cue
in the episode is in the pass's mix, muted or not, else that cue's best finished take: the best
measured, else the first finished; resolved each time the cue is planned), `{"cue", "take"}`
(another cue's given take, not its own), `{"file"}` (a sound file relative to the episode: .wav, .flac, .mp3,
.ogg, .m4a, .aac, .opus or a video) or `{"theme"}` (one of the series config's `sound.themes`
by name: `{"ep", "cue", "take"}`, a pinned take of a cue in the episode folder of that name
beside this one, or `{"file", "bpm"?, "beats"?}` relative to the series config's folder; and
`role`, `words`, `for`), any of them with `"strength"` (0.5 to 0.99: where a model that renders
from the theme's sound starts; absent, the model's own, 0.86 for Stable Audio 3); a cue that
isn't in the episode is 400 when the spec is written, a take, file or series theme that isn't
there is the plan's warning. A cue with a theme and no `bpm` of its own is asked at the
theme's tempo. A cue is planned against the
pass's cut each time it's asked: its anchors become seconds, the mix's hits in its span are
fitted (the tempo within 8 % of the asked one and the pre-roll that put the must-hits on bar
lines, an accent on a beat), it runs in whole bars from the pre-roll through its out point and
tail, its sections fill them (given, else from the hits), and its music target writes the
prompt.

### `GET /seriesmith/cues?ep=…[&pass=…]`
`{"cues": [{"spec", "takes", "ok", "placed"}]}`: each cue's spec, how many takes it has, how
many finished, and the passes whose mix plays one of its takes (read from the mixes: a take picked
and then taken out of the mix isn't in it). With `pass` (the spotting sheet's list), each
is also planned against that pass's cut: `bpm` (the fitted tempo), `in_mix` (the take its item
in the pass's mix plays, null: none), `stale` (what has moved under that take since it was
rendered, in words; `[]` when nothing has or none is in the mix), `stale_takes` (the finished
takes something has moved under) and `plan_error` (null, or why its anchors aren't in the
cut; `bpm` is then null). `unreadable` lists the cues left out because their spec doesn't check
(`[{"id", "error"}]`: a model this version doesn't have, say). 400 for a pass that isn't one.

### `GET /seriesmith/cue?ep=…&pass=…&cue=…`
`{"spec", "plan", "plan_error", "takes", "themes", "paid"}`. `paid` is where a take of it is
billed, in words (a hosted model on Comfy Router or a provider of yours, or a workflow that
runs a Comfy partner node), or null on your own GPU: the editor asks before it renders or
repaints one. `plan` is what it would be asked now: `target`,
`fps`, `span` (seconds), `hits` (`[{id, name, kind, must, t, at, ends?}]`, `t` seconds from
its in point, `at` the mix's anchor; `ends`: a drop on its out point, the music's end, neither
fitted nor measured),
`fit` (`{bpm, ask_bpm, stretch, errors, worst_must}`: the cue's exact tempo, the whole bpm the
model is asked, the stretch between them, each hit's distance to its line in frames, null for
an end), `alternatives` (`[{bpm, preroll, worst_must, total}]`: the best few tempos within 8 %
of the asked one for its hits, at least a bpm apart, best first, the fit's first unless the
tempo is fixed; `worst_must` and `total` in frames; `[]` with no hits to fit:
core/score.alternatives), `direction` (the series config's score direction, `sound.score`,
put before the cue's style in the prompt; `""` when none), `bars`,
`bar` (seconds), `preroll`, `seconds`, `ask_seconds`, `sections`, `arc` (an energy per bar) and
`prompt` (`{prompt, negative, values}` as the target writes it), and when they apply: `theme`
(`{spec, label, use, warning, from}`: how its model hears the theme; `label` the take or file
("m01 t03": for `{"cue"}` the take it resolved to, the cue alone when it has none finished),
`from` "mix" or "best" for a `{"cue"}` theme (how its take was found), else null; `use` "plan" (YuE2 sings a YuE2
take's own plan), "transcribe" (YuE2 sings SheetSage2's transcription of it, in the same job),
"timbre" (ACE-Step's timbre reference), "audio" (Stable Audio 3 renders from its sound, fitted
to the cue when the takes are queued: played at the cue's tempo from the theme's, its whole bars
looped to the cue's length; `strength` where the sampler starts, `grid` the theme take's
`{bpm, downbeat, beats}`, null for a file that doesn't say its tempo) or null with `warning`:
it isn't there, or the model takes none, and it renders without it), `warnings` (in words), `blocked` (why
it can't render: a YuE2 song with no lyrics) and `song` (`{source, bars, meter, sections}`: a
theme's plan, known before it renders, its sections as a take's `song` has them); null with
`plan_error` when its anchors aren't in the cut. `takes` are the sidecars, best first: `status`, `seed`,
`target`, `prompt`, `plan`, and once back `measured`: `{bpm_heard, tempo_heard, stretch,
downbeat, offset, hit_errors (frames, null: nothing in the music there), worst_must, levels
(dB per bar), shape_error, score}`, and for a take rendered from a theme on Stable Audio 3
with SheetSage2 on this machine's ComfyUI, `melody` (0 to 1: how much of the theme's melody it
kept, core/abc.melody_match of SheetSage2's transcriptions of the take and the theme as
fitted, both in the take's job; the take's as `tNN.melody.abc`) and `on_theme` (`melody` at
least 0.3; a take that lost it is ranked after those that kept it), and `stale`: what has moved in the cut since it was
rendered (its sidecar's `rendered_for`: the span, each hit, the tempo, the theme), in words,
`[]` when nothing has (a `{"cue"}` theme now resolving to another take than the one it was
rendered with is stale: "the theme is m01 t03, not m01 t02"), and `seconds`: a finished take's
length (its `tNN.wav`, read from its header; a YuE2 song runs as long as its plan, past the
cue's grid; null for a take not finished, or one whose wav can't be read). Each take's `placed` is the pass when that pass's
mix plays it, else null: read from the mix, so a take picked and then taken out of the mix isn't. A take rendered with a theme has
`theme` (`{label, use, from?}`: the take or file it heard, and for a `{"cue"}` theme how that
take was found, `strength` and `staged` (`{stretch, bars, seconds}`: how it was fitted) when it
was rendered from; a repaint of it hears the same take, whatever is picked since); a YuE2 take
has `song`: `{file (its plan as sung, tNN.abc), source ("planned", "theme plan", "theme
transcribed"), tempo_written (the plan's own Q: tempo, before the cue's was set), tempo, meter,
key, bars (the plan's, in its meter), plan_seconds (its beats at the tempo asked), raw_seconds
(the take as it came), short (plan_seconds - raw_seconds), first_note (the plan's first sung
note, seconds into the take), sections: [{name, start, seconds (in the take, at the cue's
tempo), at (seconds from the cue's in point), bars, beats, cue_bars}]}`. 404 for no such cue.

### `PUT /seriesmith/cue`
Body `{"ep", "cue"}`: writes the spec; 400 for one that doesn't check (an unknown field, a
model that isn't a music target, a bpm, meter, tail, level or take count out of range).

### `DELETE /seriesmith/cue?ep=…&cue=…`
Deletes a cue: its folder (`sound/<cue>/`: the spec, every take and sidecar) moves whole to
`<ep>/_history/cue-<cue>.<YYYYmmdd-HHMMSS>/` (to put back by hand: move it to `sound/<cue>/`), and
its items (id the cue's, or a file of its folder) come out of every pass's mix, each a mix write
with the old `mix.json` copied to `_history/`. Answers `{"cue", "moved_to"` (relative to the
episode)`, "takes", "mixes"` (the passes it was taken out of)`}`. 404 for no such cue; 409 while a
take of it is queued or rendering on seriesmith's queue (cancel it in Jobs), when another cue
takes it as its theme or one of its takes is a series theme in this episode's series config,
or when a pass's `mix.json` doesn't read (nothing is changed). To silence
a cue but keep it, set its item's `mute` with `PUT /seriesmith/mix` instead.

### `POST /seriesmith/cue/render`
Body `{"ep", "pass", "cue", "takes"?, "backend"?}`: plans the cue and queues `takes` takes
(default: its model's preset's, 8 on the final pass), each its own seed, on seriesmith's queue.
When each comes back it is kept as `tNN_raw`, stretched to the cue's tempo (by what its
measured tempo says when that is within 3 % of the asked, else by the plan's stretch) into
`tNN.wav`, and measured; `seriesmith.cue` `{ep, cue, take, status}` as each lands. A YuE2 take
is one job of two stages: the plan (YuE2GenerateABC, or the theme's plan, or SheetSage2's
transcription of the theme), its `Q:` line set to the plan's whole `ask_bpm` (of the meter's
note), then the song sung to it; both plans come back as text files and the sung one is kept as
`tNN.abc`. A model on a provider is one call a take on that provider's backend, whatever `backend`
says, 409 without its key; one that returns several tracks for a call (`api.tracks`, Suno) keeps each
further one as a take of its own, with `track` and `track_of` in its record, so `takes` counts calls
and `queued` lists only the first of each. A Stable Audio 3 take with a theme renders from it: the theme is fitted to the cue
once for the render (`sound/<cue>/theme_<hash>.wav`), encoded, and sampled from at its strength
(8 even steps of the schedule from it); with SheetSage2 in this machine's ComfyUI
(`models/audio_encoders`) and the `local` backend, the take and the fitted theme are transcribed
in the same job for its melody score. Answers `{"queued": [{take, job, seed}], "plan"}`. 400
when its anchors aren't in the cut, when the plan is `blocked`, or when the theme can't be
fitted; 409 without the queue.

### `POST /seriesmith/cue/pick`
Body `{"ep", "pass", "cue", "take", "gain"?}`: the take becomes the cue's item (id: the cue's)
on the music track of the pass's mix, from its in point (played from where its pre-roll ends)
to its out point with a one-bar fade, and with `gain` (default true) a breakpoint at each bar
fitting its level to the arc, at most 6 dB either way. Answers `{"mix"}`; 409 for a take that
isn't finished.

### `POST /seriesmith/cue/theme`
Body `{"ep", "cue", "take", "name", "role"?, "words"?, "for"?, "everywhere"?}` (`for`: the cast
ids it belongs to, a character's theme): a finished take made a
series theme: `sound.themes.<name>` = `{"ep" (this episode's folder), "cue", "take", "role"?,
"words"?}` written into this episode's series config and, with `everywhere` (default true),
every episode's beside it (each has its own), each as the editor saves the series config (a
history copy in its `_history/`, the file's format kept). Answers `{"theme", "written"
(the episodes whose config was written, by folder), "same" (those that had it already)}`. 400
for a name (1-40 letters, digits, `_` or `-`) or role (`show`, `story`, `runner`) that isn't
one; 409 for a take that isn't finished. `GET /seriesmith/cue` answers the series config's
themes as `themes`: `[{name, label ("porch (ep01 m04 t03)"), role, words, for, error}]` (`error`:
why one can't be used: it doesn't read, or its episode isn't beside this one).

### `POST /seriesmith/cue/number`
Body `{"ep", "cue", "take", "name", "singer"?, "place", "title"?}` (number.py,
[MUSICAL_NUMBERS.md](MUSICAL_NUMBERS.md#made-from-a-take)): a finished take as a musical number,
a new episode `<name>` beside this one (as `POST /seriesmith/episode/new` makes one). Its
`audio/song.wav` and `audio/song_full.wav` are the take; its series config is this episode's
with `audio` set for a music video (`source_track` on `audio/song.wav`, `default_policy: dub`,
`retention: fully_copy`, `dub_from: vocals`); its script one sequence in `place` with a held
stand-in (`target: hold`) per section of the cue, under a `// section:` comment, each with its
share of the take by its bars as its `audio:` window (so it builds before align has run), its
lyrics as `singer`'s sung lines, a grey card its picture (`refs/shots/<shot>/first.png`, as a
storyboard stand-in's); then it's built, and its mix (both passes) is the whole song on the Music
track from `sh010` at 0 dB, no ducking, the Dialogue track muted. Nothing is aligned or rendered: align from the
vocal stem is the next step, and writes the real windows. Answers `{"ep", "name", "shots",
"sections": [{"name", "start", "seconds"}], "recording", "seconds", "check", "build"}`. 400 for a take that isn't
finished, a singer who isn't a character, a place that isn't a location, a sung cue with no singer,
or a name that isn't a folder name; 409 when the folder is already there.

### `GET /seriesmith/structures`
The story structures with a Music table (docs/STORY_STRUCTURES.md, as
`seriesmith/core/structures.json`): `{"structures": [{"id": "5.1", "name": "The Pixar Story
Spine", "beats": [their names as a `// beat:` line writes them, a repeat once]}]}`. The shot
form offers the beats of the script's `// structure:`. Your own come after the built-in ones, with
`"own": true`, and `own_file` is where they're kept.

### `POST /seriesmith/structures/own`
Body `{"name", "beats": [{"beat", "share", "act"?, "guidance"?}], "replace"?}`: a story structure of
your own, for every show on this machine, in `structures.json` beside the settings file. `share` is
any number above zero (they're scaled to the whole story); an empty `act` is the act above it. 400
for a name a built-in structure answers to, or one of yours without `replace`. Answers
`{"structure", "own_file"}`. It's the storyboard's only: it has no Music table, so the score is
unchanged.

### `DELETE /seriesmith/structures/own?name=…`
Forgets one of your own. Scripts that name it keep their beats.

### `GET /seriesmith/storyboard/block?structure=…&duration=…&shot=…`
A story structure and a duration as shots per beat (`core/blocking.py`; docs/PLAN.md, the
storyboard). `structure` is a name or number, `duration` and the optional `shot` (a typical
shot, 3.5 by default) are seconds. Nothing is written. Answers `{"structure", "duration",
"shot_seconds" (the length each shot comes to), "wanted_shots", "shots", "warnings", "acts":
[{"act", "shots", "seconds", "beats": [{"beat", "act", "guidance", "at" | "point", "shots",
"seconds", "first_shot", "thin"}]}]}`; 400 for an unknown structure or a number that isn't above
zero.

### `GET /seriesmith/storyboard?ep=…&structure=…&duration=…&shot=…`
The episode's script against a story structure (`core/board.py`). `structure` and `duration`
(seconds) fall back on the script's `// duration:`; a script that names a `// structure:` always
goes by it, and one without a table (a show's own format) has no targets. Without a structure and a
duration there are no targets. Nothing is written. Answers `{"plan", "hash"}`: `plan` is the outline, acts and beats with
each beat's `runs` of a sequence and their real `shots` (`picture`: its first frame's file, when it
has one of its own; `card`: it's still holding the gray card), its `target_shots`, `target_seconds` and
`in_script`, the structure's beats the script hasn't got yet among them.

### `POST /seriesmith/storyboard/edit`
Body `{"ep", "base_hash", "structure"?, "duration"?, "shot"?, "op", ...}`, saved as the script
editor's saves are: 409 when the script's hash isn't `base_hash`, the old script to history, then a
rebuild. `op` is `add` (`beat: {"plain", "nth"}`, optionally `place`: one held stand-in, or one per `durs` entry (seconds, null a typical shot), its first frame a flat gray card until it's given a picture, at the end
of the beat, its line written first if the script hasn't got it), `fill` (`beats: [{"plain",
"nth"}]`: each up to its target, or up to `each` shots), `place` (`block`, `place`: a sequence's location) or `cast`
(`block`, `who`: on that sequence's empty stand-ins only), `structure` (`name`: the script's
`// structure:` line; its beats stay and match what they match), `rename_beat` (`block`, `name`),
`add_after` (`block`: a shot's, optionally `before`: true), `move_shot` (`block`, `target`, `after`: the script's order; the shot takes
on the sequence it lands in, and its seed with it), `convert` (`shots`, `target`: these shots' `target: hold` to that video model, or no `target` for the series default; other shots are left alone), `delete_shot` (`block`; its takes stay on disk), `add_sequence`
(`block`: the shot it follows, not in the middle of a sequence; `place`), `add_beat` (`beat: {"plain",
"nth"}`, `name`, optionally `act` to open an act of your own), `remove_beat` (`block`: its shots join
the beat before), `lay_out` (`name`: a structure's beats laid over a script that has shots and no
beat lines, as the score draft guesses them; only comment lines are added), `rename_act` and `remove_act` (`block`: the beat opening an act of your own). The first edit also writes the script's
`// structure:` and `// duration:`. Answers as the GET does, with `made` (new shot ids), `check` and
`build`.

### `POST /seriesmith/storyboard/sketch`
Body `{"ep", "shots", "backend"?}`: a first frame for each shot, from its action and refs on the
keyframe image model, live on the shot once made in place of its gray card. A shot that already
has a picture, then or by the time it's done, keeps it. 409 without seriesmith's queue. Answers
`{"queued", "skipped": [{"shot", "reason"}], "errors": [{"shot", "error"}], "step"}`.

### `POST /seriesmith/cue/draft`
Body `{"ep", "pass"?, "write"?, "replace"?, "rendered"?, "keep_sound"?, "structure"?, "mark"?}`: the first-pass score drafted from
the script's `// structure:`, `// beat:`, `// theme:` and `// flashback` lines, that
structure's Music table (docs/STORY_STRUCTURES.md, as `seriesmith/core/structures.json`) or
the series config's `sound.format`, and the pass's cut (scoredraft.py). Without `write`
nothing is written; `rendered` drafts again over the earlier draft's rendered cues too (a
series theme's cue, and one a kept cue takes its theme from, are always kept; a draft cue over a
kept one is trimmed to the longest stretch it leaves free, 8 s or more, else left out: its
`trim`); `structure` (a name or number), for a script with no beat lines: that structure's beats
laid over the cut by each one's place in a story, on the nearest sequence (`laid`), and with
`write` and `mark` written into the script as `// structure:` and `// beat:` lines (the build's
parse unchanged, else 409 and nothing written; the old script to `_history`). Answers `{"draft", "text" (it in words), "written"}`: `draft` is
`{"structure", "beats": [{beat, from (format, structure, other, unknown, unmarked), music, t0,
t1, shot}], "cues": [{kind (cue, sting, bumper, mark), label, id, t0, t1, theme ("story", a
series theme or null), makes ("story": it makes the episode's theme), sections: [{name, words,
from, to, seconds}], hits: [{kind, shot, name}], spec (the cue as it would be written), skip
(why it's left out: a cue of the episode's own plays there)}], "flags": [{kind (in-scene,
montage, card, flashback, theme), shot, text}], "notes", "pass", "missing" (shots with no take,
timed at their shotlist length), "voices_only", "marked" (the script has beat lines), "laid", "structures" ([{id,
name}]: to pick from), "drafted" (the earlier draft's cue ids with no finished take: what `replace`
replaces), "kept" (those with one: the person's now, kept with their hits, a new draft cue never
landing on one)}`. With
`write`: the cues written (ids `d01`..., label `Draft: ...`), their hits in the pass's mix
(`dh01`..., `must: false`; an earlier draft's taken out), and the Dialogue track to voices only
unless `keep_sound`; `written` is `{"cues", "hits", "removed" (the earlier draft's cues, moved
to `_history` as `DELETE /seriesmith/cue` does), "voices_only"}`. 400 for a `sound.format` that
doesn't check; 409 when the episode isn't built, or has a draft already and `replace` isn't set.

### `POST /seriesmith/cue/comp`
Body `{"ep", "pass", "cue", "take", "from", "bars": [a, b]}`: a new take, take `take` with the
cue's bars `a` to `b` (counted from 0, the pre-roll's first; `b` not included) from take `from`,
spliced on bar lines where each take's measured downbeat puts them (both are at the cue's
tempo), with 20 ms equal-power crossfades; kept, measured (not stretched again) and ranked like
any take, its sidecar's `comp` `{base, from, bars}` saying what it was made of. Answers
`{"take"}`; 409 for a take that isn't finished or bars outside the cue (or past the end of
either take).

### `POST /seriesmith/cue/repaint`
Body `{"ep", "pass", "cue", "take", "bars": [a, b], "seed"?, "fresh"?, "backend"?}`: the cue's
bars `a` to `b` (counted from 0, as for a comp) of take `take` made again, the rest kept: a new
take queued on the take's own model, pass and prompt (and its theme, while the cue has it). The
take's file as it came is encoded, a noise mask laid over those bars (`SeriesmithAudioSpanMask`,
seriesmith's node pack), and sampled from `seed` (default: the cue's next); the text encoder at
the seed the take's music was written from, so the same music is played again on the take's
grid, or with `fresh: true` at the new seed too (new music there; over four bars or more it can
leave the beat). When it comes back the take's own audio is spliced back outside the bars with
20 ms equal-power crossfades at the bar lines, it is stretched as the take was, measured and
ranked; its sidecar's `repaint` `{from, bars, codes, fresh, span}` says what it was made from
(`span`: the bars in seconds of the take's file) and `repaint_check` `{beats, on, on_before,
median_ms}` how the new bars sit on the take's beat (onsets within 40 ms of its beats, against
the take's own). Answers `{"queued": {take, job, seed}}`; 409 for a take that isn't finished, a
model that can't repaint (only ACE-Step 1.5 can: docs/SOUND.md "Measured: repaint"; the
targets' `capabilities.repaint`), bars outside the cue, a theme the cue no longer has, or a
ComfyUI without the node (restart it after updating seriesmith).

A spec's `meter` is beats/unit text ("4/4" the default, "3/4", "6/8", "7/8", "12/8": 1 to 16
beats of a 2, 4, 8 or 16; a bare number is that many beats in 4). The tempo counts its beats, so
a bar is beats x 60 / bpm. Stable Audio 3 hears it as written; ACE-Step's time signature input
takes 2, 3, 4 or 6 beats, so it gets the nearest, and the meter as written in its tags.

A spec's `arc` points, when it has any, are the intent: each section's `from` / `to` (and so the
energy words the model hears) are the arc's at its first and last bar, whatever the section
says.

A spec's `orchestra` is the Orchestration grid: `{family: [level per bar]}`, 0 off, 1 under,
2 present, 3 lead (a family off throughout is dropped). The plan folds each section's bars into
its words, strongest first ("strings lead, solo horn present, timpani under"), after the
section's own; a change inside a section can't be followed, so the strongest level there wins.

## Assemble

### `POST /seriesmith/assemble`
Body `{"ep", "pass", "partial": true, "audio"?: "recording"}`. Runs `assemble` off the loop and returns
when it's done (can take minutes). `audio`: the episode's recording as the dialogue, under the mix.
```json
{"ok": true, "output": "renders_proxy/ep05_proxy.mp4", "report": "…stdout…",
 "loudness": {"integrated_lufs": -16.1, "range_lu": 13.7, "true_peak_dbtp": -4.5,
              "threshold_lufs": -26.4, "target_lufs": -16, "true_peak_db": -1, "off_lu": -0.1,
              "on_target": true, "over_peak": false, "mixed": true,
              "verdict": "-16.1 LUFS integrated (on the -16 target), range 13.7 LU, true peak -4.5 dBTP (under the -1 ceiling)"}}
```
`loudness` is the loudness check assemble made on the mp4 it wrote (2026-11-02, docs/SOUND.md
phase 5), as it keeps it beside the cut in `<cut>_loudness.json`: integrated loudness, loudness
range and true peak (EBU R128, loudnorm's measurement) against the target (the pass's mix's,
else the series config's `sound.loudness`, else -16 LUFS / -1 dBTP). `on_target`: within 1 LU;
`mixed`: the mix brought it there (false: the cut's own sound, as it came). It never changes
the sound. Null for the XML, a cut with no sound (`--audio none`), or an older server.
`checks` is the picture's checks on the same mp4 (2026-11-02, docs/FINISHING.md "The export's
checks"), as `<cut>_checks.json` keeps it: `{black, frozen, flashes, explained, rules, ok,
verdict}`, each run `{start, end, seconds, shot, shots}` (seconds in the cut; a flash run also
`flashes`, the most in any one second), `explained` `{black, frozen}` the runs the cut's own
fades and held shots explain (left out). It never changes the cut. Null for the XML, when
skipped, or from an older server. With `"publish": true` both are the assembled cut's.
Phase 13 adds `"upscaled": true` (either pass): each clip plays its take's
fresh upscale, the cut is the upscales' size and is written as `<ep>_up.mp4`, and clips
without one are scaled up (the report names them). `"size": "1920x1080"` sets the cut's
size, letterboxing a clip whose aspect differs. `seriesmith assemble <ep> --upscaled [--size WxH]`
is the same.

`"publish": true` then runs `publish` on the cut: the series intro and outro
(`_titles/INTRO.mp4`, `OUTRO.mp4` in the show folder, or the series config's `publish`
block) around it, the episode's title drawn on, into `<ep>/publish/`. `output` is then the
published file, `cut` the assembled one and `published` the published one (null when
publishing failed: `ok` false, the reason in `error`, the cut still written). The same
as `seriesmith assemble` followed by `seriesmith publish <ep> --input <cut>`.
```json
{"ok": true, "output": "publish/ep05_up.mp4", "cut": "renders/ep05_up.mp4",
 "published": "publish/ep05_up.mp4", "report": "…", "error": ""}
```

`"xml": true` writes the cut as an FCP7 XML timeline instead (`seriesmith assemble --xml`):
`output` is the `.xml`, nothing is encoded, and missing shots are skipped whatever `partial`
says. With `"upscaled": true` its clips are the upscales. Not with `publish` (400).

## Upscale (Phase 13)

An upscale is a version of a take (either pass), not a take: `<stem>.up.mp4` and `<stem>.up.json`
beside it (seriesmith/upscale.py). It re-samples the take at 2x from late in
its own schedule (the target's `start`, 0.875: step 7 of 8) under the take's frozen
shotlist, from its kept latent (Phase 13a) or, without one, its frames and `_h3.wav`
through the VAE. The take's audio is held while it samples and its audio stream is copied
onto the result unchanged. Only a target with an `upscale` block in its target.json
can re-sample (every built-in video target has one):
- mode `resample`: `minimax_h3_ref2va` and `minimax_h3_fl2va` (an external latent upscaler,
  then their own sampler from late in its schedule; FL2VA's size goes to its I2V node,
  which stretches the keyframes to it), and `ltx2_ingredients` (LTX-2.3's own 2x latent
  upsampler, `ltx-2.3-spatial-upscaler-x2-1.1.safetensors`, into the graph's `LTXVAddGuide`,
  which appends the ingredient sheet again at the new size; a kept latent has its guide
  frames cut off first; the KSampler run as the KSamplerAdvanced it is, from the step;
  always 2x);
- mode `second_stage`: `ltx2` (its render graph's second stage run again on the take: its
  own upsampler, the tail of its fixed sigmas; always 2x);
- mode `pixel_refine`: `wan22_i2v`, `wan22_ti2v` and `wan22_vace` (the take's frames through
  the pixel model, `pixel_model` applies, encoded with the Wan VAE, then the target's last
  sampler from late in its schedule; VACE's reference picture encoded in front, as its
  latent has it; always the VAE route: `route: "latent"` is refused).

The `.up.json` records `mode` and the schedule's `steps`. Options' `latent[target]`
`fixed_scale` is the one scale a fixed upsampler makes (the LTX targets: 2), else null, and
`family` what its latents are (its upscaler's class). Options' `through` lists the models any take can be
re-sampled through: `[{id, label, status, family}]`, `status` `not_ready` when its upscaler or model file is missing.

### `POST /seriesmith/upscale`
Body `{"ep", "shots"?: ["sh020"] | null, "takes"?: [{"shot", "take"}], "redo"?: false,
"scale"?: 2, "start_step"?: null, "vae"?: false}`. `shots` upscales the final cut's take
of each (the pick, else the latest usable; null: the whole final cut); `takes` names
that pass's takes directly and wins; `pass` (default `"final"`) says whose. A proxy take
kept no latent by default, so its re-sample goes through the VAE. A take with a fresh
upscale is skipped unless `redo`.
`vae` forces the VAE route; `start_step` is an exact step of the take's schedule.
`through` (a target id with `upscale.any_take`: `minimax_h3_ref2va`, `fasth3_omni`, `h3_singularity`,
`h3_hybrid`, `pika_h3_flex`) re-samples a take its family didn't make through that model: always the VAE route, the prompt
and references compiled for that model from the script, the frames fitted to its grid (`.up.shotlist.json`
beside the upscale, `.up.json`'s `through` and `from_target`). Takes of its family ignore it. A recipe's
section or a shot's recipe takes `through` too.
`method`: `"latent"` (a re-sample: the default where the take's target has an `upscale`
block) or `"pixel"` (an upscale model over the frames: any target, the default for the
rest), null for each take's default. `pixel_model` names the pixel method's model, a file
in ComfyUI's `models/upscale_models` (null: `RealESRGAN_x2.pth` if installed, else the first
2x model), or `"rtx_vsr"` / `"rtx_vsr:<level>"` for NVIDIA RTX Video Super Resolution (its
`RTXVideoSuperResolution` node, ULTRA unless a level is named; listed in options' `pixel.models`
when this ComfyUI has the node, and taken wherever a pixel model is, `then_pixel_model` too); `detail` (0, 1 or 2) starts a re-sample that many steps earlier than the default
(more detail, more change). The pixel method needs no latent, no frozen shotlist and none
of the take's target's models, and a scale only has to land on even sides. `scale` is more
than 1 and at most 4: a pixel scale lands on even sides, an H3 re-sample's on the 32 grid,
an LTX-2 re-sample is 2x only. `then_pixel_model` (with `then_scale`, default 2) adds a
pixel step after a re-sample in the same job: that upscale model takes the re-sampled frames
on (re-sample 2x then `RealESRGAN_x2.pth` 2x = 4x); `width`/`height` in the answer are the
final size, and the `.up.json` records `then_pixel: {model, scale, from: [w, h]}`.
`then_method: "seedvr2"` makes that step SeedVR2 instead (its model from `seedvr2_model`,
7b by default; `then_pixel_model` is not needed): re-sample, then SeedVR2, in one job;
`then_pixel` then has `method: "seedvr2"` and its `model` is the SeedVR2 file.
`deliver` (`"1080p"`, `"1440p"`, `"4k"` or `"WxH"`, both even, 64 to 8192; null: the size
the scale makes) makes the upscale exactly that size, and `fit` (`"crop"`, the default, or
`"pad"`) says how a frame of another shape meets it. The last step that can make any size
(the pixel method, SeedVR2, the then-pixel step) is sized to cover the delivery (crop) or
fit inside it (pad), aspect kept, its scale worked out from what it starts from (`scale` /
`then_scale` are then ignored); a re-sample alone keeps its scale. `SeriesmithSaveUpscale` then
resizes (only when no step made that size), crops or pads to the delivery with ffmpeg. A
pixel step that would have to shrink is an error. The answer's `width`/`height` and the
`.up.json`'s are the delivery; the `.up.json` adds `deliver: {width, height, fit, made:
[w, h]}` (what the last step made), and so does the episode's upscale summary.
`from_upscale: true` runs the pixel method on each take's existing fresh upscale instead of
the take (its `.up.mp4` is the input and is replaced; `scale` applies to the upscale's size;
the take's audio is still what's copied on). The new record keeps the old one as
`on_upscale` (nested for a longer chain); freshness stays tied to the take. A take with no
fresh upscale is an error; with `method: "latent"` it's refused.
`encoder`: `"auto"` (the default: H.264 on NVENC up to 4096 on a side, x264 past that or
without NVENC — always H.264, which the editor's browser plays), `"nvenc"` (forced: H.264
up to 4096, HEVC past it, which NVENC's H.264 can't do and a browser may show black; fails
without NVENC) or `"x264"` (the CPU; its faster preset past 4K). The `.up.json`'s `encoder` is
the one used. `precision`: the upscale model's, `"fp16"` (the default: autocast, about
twice as fast) or `"fp32"`. Options lists both as `encoders` / `precisions`. An upscaled
cut that mixes an HEVC upscale with H.264 clips is re-encoded by assemble, since concat
can't copy mixed codecs.
The finish of anything a pixel model makes (the pixel method, a then-pixel step, the start
of a Wan re-sample): `frequency_split` (default true: colour and tone from a bicubic enlarge
of the source, only the high band from the model), `keep_soft` (0–1, default 0: the
model's detail faded where the source had none, measured once per clip), `grain` (0–0.2,
default 0: monochrome, per frame, seeded by the take's seed; never before a Wan re-sample).
Recorded as the `.up.json`'s `finish`. Queues and
returns at once:
```json
{"queued": [{"shot": "sh020", "take": 3, "route": "latent", "method": "latent",
             "pixel_model": null, "scale": 2.0, "start_step": 7,
             "width": 1920, "height": 1088, "prompt_id": "…"}],
 "skipped": [{"shot": "sh030", "take": 1, "reason": "already upscaled"}],
 "errors": [{"shot": "sh040", "take": 2, "error": "…"}]}
```
409 when the running ComfyUI can't upscale (the reason names what's missing: an
seriesmith node, the latent upscaler pack or its model file, the pack's "Plus" fork, which
has no temporal chunking, or the pixel method's model); 502 when ComfyUI doesn't answer.

**The master recipe (Phase 13e).** `recipe: true` upscales each take by the series
config's `upscale.master` instead of the body's choices (only `pass`, `shots` / `takes`
and `redo` still apply): the take's target's section (its id, else the longest matching
glob, else `"*"`), the shot's own recipe over it, the recipe's `finish`, and the master's
`deliver` / `fit` / `encoder`. A take whose target no section covers is that take's error;
no recipe at all is 409.

```json
"upscale": {"master": {"deliver": "4k", "fit": "crop", "quality": "master",
  "finish": {"frequency_split": true, "keep_soft": 0, "grain": 0},
  "targets": {"minimax_h3_*": {"method": "latent", "then": "RealESRGAN_x2.pth"},
              "wan22_*": {"method": "seedvr2", "seedvr2_model": "7b"},
              "*": {"method": "pixel", "pixel_model": "RealESRGAN_x2.pth"}}}}
```

A section's fields: `method`, `scale`, `detail`, `start_step`, `vae`, `pixel_model`,
`seedvr2_model`, `ltx_lora`, `steppe_model`, `upscaler` and `windowing` (`"pack"`: the node pack's in place of ComfyUI's own), `then` (an upscale model file, or `"seedvr2"`), `then_scale`, `precision`,
`frequency_split`, `keep_soft`, `grain`. `quality` (`review` | `master`) is read by Phase
13e3. The build warns about anything else (upscale.check_recipe).

### `PUT /seriesmith/upscale/recipe`
Body `{"ep", "shot", "recipe": {…} | null}`: one shot's own recipe, kept in the episode's
overrides.json under a top-level `"upscale": {"sh020": {…}}` (not in the shot's override
block, whose objects are per-target). `recipe` takes the upscale request's fields as the
dialog sends them (`then_pixel_model` / `then_method` become `then`); null clears it. 400
on a field or value a recipe doesn't take. Answers `{shot, recipe, text}`.

`quality`: `"review"` (the default) or `"master"`: how the `.up.mp4` is encoded. A master
is x264 CRF 12 on a slow preset (NVENC p7/hq at CQ 14 when `encoder` is `"nvenc"`), still
H.264 8-bit so the editor plays it; the `.up.json` records `quality`.

### `POST /seriesmith/master`
Body `{"ep", "pass"?, "action": "plan" | "queue" | "assemble" | "prores", "conform"?, "allow_gaps"?,
"prores"?, "order"?, "post"?, "audio"?}` (master). `audio`: `"recording"`, as for assemble. `post` is the dialog's **Post-process**: `false`
/ `"off"` (the upscales), `"present"` (each shot's fresh post where it has one, its upscale
otherwise; nothing queued) or `true` / `"recipe"` (see **Post-process** below). `order` (queue only): `"cut"` (the default: the cut's
order) or `"target"` (grouped by what ComfyUI loads: a re-sample's target model, else the
upscale or SeedVR2 model; groups where their first shot is, cut order within). Every answer has `plan`: `{pass, size: [w, h], fit, quality,
counts: {upscale, post, ok, kept, queued, gap}, ready, rows: [{shot, take, target, status, why,
recipe, upscale: {width, height, status, keep} | null}]}`, a row per shot of the cut in
order. `status`: `upscale` (none, from an older take, or failed: queued by the recipe),
`ok` (fresh, the recipe's settings), `kept` (fresh, marked Keep or made with other
settings; `conform: true` makes the unmarked ones `upscale`), `queued`, `gap` (no usable
pick, the other pass's take, no recipe section for its target, or a kept upscale at
another size). `queue` queues the `upscale` rows (409 when this ComfyUI can't) and adds
`queued` / `errors`; `assemble` (409 while any are to upscale or queued, or with gaps
unless `allow_gaps`) writes `master/<ep>_master_<WxH>.mp4` (and `.mov` with `prores`) and
`<ep>_master.json` / `.md` as a **job** (below): the answer adds `job`, and the job's end
has `output`, `mov`, `report`, `titles`. 409 without a recipe, or one without `deliver`. When the episode has an intro or outro (`_titles/INTRO.mp4`,
`OUTRO.mp4` in the show folder, or the series config's `publish` block), the master is
made with them, the episode's title drawn on (publish), and the `.mov` from that:
`titles` is `{"intro", "outro", "picture", "why"}` (the clips used, either null), else null.
`picture` is how publish laid the cut in between them: `"copied"` (only the title clips
encoded) or `"re-encoded"` (the whole cut again, `why` says what stopped the copy: a check
at a join, a cut assemble didn't encode); the report's `Picture:` line says the same. A
master that assembled but couldn't be titled is a failed job saying so; the untitled master
is left in place.

Making the master can take a while (assemble re-encodes the clips that need it — trims,
dialogue windows, gaps scaled up — and copies the upscales beside them when their H.264
headers agree, checking each join; when they don't, every clip is re-encoded, half an hour
for a 300-shot episode), so `assemble` answers at once with the **job** (`kind: "master"`
on the queue's serial `cpu` lane, with align: one at a time, beside the renders): it is
in Jobs (progress, Cancel, Retry), `GET /seriesmith/master/job` has it, and the
`seriesmith.master` events follow it. It is planned again when it starts, as the episode
is then. Cancelled, the tool running is killed and what it made is removed: `failed`,
`"canceled: no master was kept"`. A master made before stays while the cut is assembled
(it is replaced only when the new one is moved in), so a cancel then leaves it; one during
the titles, after that move, leaves none. A server stopping stops the run too (its
subprocess isn't left going); after the restart it is listed failed, "the server stopped
while it ran: retry it", and one still waiting is queued again. Only one master of an
episode is assembled at a time: `<episode>/master/.assembling.json` (`{pid, host, by,
started}`) is held while one runs, whoever started it, the editor or `seriesmith master`, and a
second `assemble` is a 409 `{"error": "a master of this episode is already being
assembled by …", "job"}`. A lock whose process has gone (or another machine's, a day old)
is stale and taken over.

`action: "prores"` makes the ProRes 422 HQ `.mov` of the master already made at the recipe's
size, beside it, and sets the report's `prores` (`seriesmith master <ep> --prores-only`): nothing
is planned, upscaled or assembled; a job like `assemble`'s (`{"job"}`, its end with
`output`, `mov`), 409 at once without a master yet, or while one is being assembled. Every other answer has `existing`: `{"output", "mov"}` (the master
already made and its `.mov`, `mov` null when there is none) or null.

### `GET /seriesmith/master/job?ep=…`
`{"job": {...} | null}`: the master this server is assembling (or waiting to) for the
episode, or the last one it assembled (the queue's finished jobs: until the server
restarts):
```json
{"id": "8f0c…", "ep": "C:\\Shows\\MyShow\\ep01", "pass": "final", "state": "running", "elsewhere": false,
 "by": "the editor", "started": "2026-10-04T08:13:32-05:00", "finished": null,
 "step": "assemble", "stage": "clips", "done": 212, "total": 323, "text": "sh2590",
 "output": null, "mov": null, "report": null, "titles": null, "error": ""}
```
`state`: `running`, `done` (`output`, `mov`, `report`, `titles` as `assemble` answers them)
or `failed` (`error`); `id` is the queue's job. `stage` is `waiting` while another job
has the `cpu` lane. `step` is `assemble` (assemble's stages: `probe` reading each clip,
`clips` writing each, `join`, `prores` when the master has no titles, `verify` counting the
master's frames) or `titles` (publish's: `titles` with `text` intro / outro, `join`,
`verify` checking the joins, `reencode` with a frame count, then `prores`: with titles the
`.mov` is made once, from the titled master); `done` / `total` count what has a count. A run
this ComfyUI didn't start (`seriesmith master`, read from the lock) is `{"state": "running",
"elsewhere": true, "by", "started"}` with nothing else; it sends no events, so ask again.

### `PUT /seriesmith/upscale/keep`
Body `{"ep", "pass"?, "shot", "take", "keep": true | false}`: mark a take's finished upscale
Keep (409 without one). A fresh kept upscale is skipped by a whole-cut request (`shots`
and `takes` null) and by Master, whatever the recipe says; naming the shot or take redoes
it, and the new upscale starts unkept. Every `.up.json` records `recipe` (the settings
that made it: method, scales, start, models, the then step, precision, finish, size, fit)
and `recipe_hash`; the episode's upscale summary adds `keep` and `recipe_match` (`same`,
`different`, `unknown` for one from before, null without a series recipe).

### `GET /seriesmith/upscale/options`
What the editor's Upscale dialog offers on this ComfyUI:
```json
{"pixel": {"status": "ready", "missing": [], "default": "RealESRGAN_x2.pth",
           "models": ["4x-UltraSharp.pth", "RealESRGAN_x2.pth", "RealESRGAN_x4.pth"]},
 "latent": {"minimax_h3_ref2va": {"status": "ready", "missing": []},
            "ltx2": {"status": "ready", "missing": []}, "wan22_i2v": null, "…": null},
 "details": [0, 1, 2]}
```
`method: "seedvr2"` runs SeedVR2 (ComfyUI's own nodes; any take, no prompt): `seedvr2_model`
is `"7b"` (the default), `"3b"` or a file name; it takes `scale`, `from_upscale` and the
finish like the pixel method, and options lists it as `seedvr2: {status, missing, models,
default}`. `method: "ltx"` runs the LTX-2.5 detail pass (ComfyUI-LTXVideo's Tiled Fusion;
any take, a prompt of its own about the look only): `ltx_lora` is `"refine"` (Refine Details,
the default), `"restore"` or a LoRA file name; it takes `scale`, `deliver` and the finish like
SeedVR2 (its size is rounded up onto a 32 grid, then cropped or padded to the delivery), not
`from_upscale`; options lists it as `ltx: {status, missing, loras (of refine and restore, the
installed ones), default}`. Its record has `ltx_lora`, `ltx_files` (the transformer, text
encoder and VAE it loaded), `tiles` and `window` (the frames a temporal window samples).
`method: "steppe"` runs Steppe 2.0's video upscaler (TensorForger's ComfyUI-Steppe; H3 takes
and Wan 2.2 14B takes, no prompt): `steppe_model` is `"fast"` (the default), `"base"` or a file
name; it takes `scale`, `deliver` and the finish like SeedVR2, not `from_upscale`. Its `route`
is `latent` (an H3 take's kept latent) or `vae` (the frames encoded); its record has
`steppe_model` and `passes` (1 up to 2x, 2 past it). Options lists it as `steppe: {status,
missing, default, families ({h3, wan}: {fast, base} file names), targets (the video targets
it upscales: id -> family)}`.
`latent[target]` is null for a target with no latent upscale; otherwise it also has `mode`
(`resample` | `second_stage`), `align` and `fixed_scale` (second_stage's only scale), and
the answer has `max_scale`, `recipe` (with `?ep=`: the episode's master recipe, null
without one: `deliver`, `fit`, `quality`, `encoder`, `targets` (each video target's matching
section as `{key, fields, text}`, null when none covers it), `shots` (the shots' own, as
`{fields, text}`) and `problems`), `delivers` (`[{id, width, height}]`: 1080p, 1440p, 4k) and
`fits` (`["crop", "pad"]`). Each take in `GET /seriesmith/episode` has its `width` and `height`,
so the dialog can show what every scale makes before anything is queued.

### `DELETE /seriesmith/upscale?ep=…&shot=sh020&take=3[&pass=proxy]`
Removes the take's upscale. 404 when it has none; 409 while ComfyUI still has it queued
or running.

## Post-process (post, 2026-10-06)

A take's **post** is its fresh upscale finished: an enhance step (SeedVR2, a pixel model or
SUPIR, at the upscale's size), then each character's face refined, then motion blur. `<stem>.post.mp4` / `.post.json` beside
it, its audio the upscale's; stale when the upscale changes. docs/POST_PROCESSING.md is
the design record. The series config's recipe is `"post": {"master": {"enhance":
"production", "motion_blur": 0.3}}`, a shot's own in overrides.json's top-level
`"post": {"sh020": {…}}`. `enhance` is a tier (`draft`: pixel at 1x; `production`:
SeedVR2 7B in fixed chunks; `cinematic`: SUPIR 0.2), a method (`pixel`, `seedvr2`,
`supir`), an object (`{"tier" | "method", …fields}`) or `"none"`; `faces` true, false or
`{"denoise": 0.05–0.6 (0.4), "subjects": [ids]}` (each character of the shot with a sheet,
by default); `motion_blur` 0–1 of the frame interval (0.5 is a 180° shutter).

### `POST /seriesmith/post`
Body `{"ep", "pass"?, "shots"? | "takes"?, "redo"?, "recipe"?, "enhance"?, "faces"?,
"blur"?, "quality"?}`: queue posts. `shots` (their cut takes; null: the whole cut) or `takes`
(`[{shot, take}]`). `recipe: true`, or none of `enhance`, `faces`, `blur` given: each by the
series' `post.master` with its shot's own over it (409 without one); else `enhance`, `faces`
and `blur` as given. A take whose shot has no character to refine is an error when faces
were all it was asked ("nothing to do"), else its post goes ahead without them and its
`queued` entry's `notes` say so. `quality` (`review` | `master`; default: as each upscale was encoded).
A take needs a fresh upscale (an error per take otherwise); a fresh post with the same
settings is skipped unless `redo`. 409 when this ComfyUI can't run them (`missing`
sentences). `{"queued": [{shot, take, what, width, height, prompt_id, notes?}], "skipped":
[{shot, take?, reason}], "errors": [{shot, take, error}]}`.

### `GET /seriesmith/post/options[?ep=…]`
```json
{"tiers": [{"id": "production", "enhance": {"method": "seedvr2", "seedvr2_model": "7b",
            "chunk": "fit", "overlap": "fit"}, "text": "SeedVR2 7b",
            "readiness": {"status": "ready", "missing": []}}, "…"],
 "methods": ["pixel", "seedvr2", "supir"],
 "blur": {"min": 0, "max": 1, "default": 0.3, "readiness": {"status": "ready", "missing": []}},
 "strength": {"min": 0.05, "max": 0.5, "default": 0.2},
 "faces": {"denoise": {"min": 0.05, "max": 0.6, "default": 0.4},
           "readiness": {"status": "ready", "missing": []}},
 "recipe": {"fields": {"enhance": "production", "motion_blur": 0.3},
            "text": "SeedVR2 7b, then motion blur 0.3", "shots": {}, "problems": []}}
```
`recipe` is null without `?ep=` or without a `post.master`.

### `DELETE /seriesmith/post?ep=…&shot=sh020&take=3[&pass=proxy]`
Removes the take's post. 404 when it has none; 409 while ComfyUI still has it queued or
running.

### A take's `post`
Every take in `GET /seriesmith/episode` has `post`: null (never post-processed), else
`{"status": "queued" | "ok" | "failed", "fresh", "recipe", "width", "height",
"comfy_prompt_id", "mp4", "save_notes"}`. `fresh` is false once its upscale isn't the one
it was made from (the upscale stamped by `SeriesmithSaveUpscale` as the post is saved, so a post
can be queued behind its upscale), or the upscale itself is stale.

### Master with `post: "present"`
Nothing is post-processed and no `post.master` is needed: each shot's `recipe` ends `; its
post` (a fresh one), `; its upscale (its post is stale)`, `; its upscale (a post is on its
way: master again after)` or `; its upscale`, rows have `post`, the plan has `post: true`
and `post_mode: "present"`, and `assemble` uses each fresh post (assemble `--post`) and
each other shot's upscale. For posting only the shots that need it: post them from the take
menu (`POST /seriesmith/post`), then master with `"present"`.

### Master with `post: true` (`"recipe"`)
The plan's `post` is true, `post_mode` `"recipe"`, each row's `recipe` ends `; post: …`, rows have `post: {status,
fresh, recipe} | null`, and `counts` has `post`. A row is `post` when its upscale is good
but its post is missing, from an older upscale or failed. An `upscale` row's post is
queued right behind its upscale (with `order: "target"`, after all the upscales), so one
`queue` takes every shot all the way; `ok`, `kept` (a post made with other settings,
`conform` redoes it), `queued` and `gap` speak for both. `assemble` uses each shot's fresh
post (assemble `--post`) and refuses while any are to upscale or post-process. 409 when
the series config has no `post.master`. A shot whose post recipe is `"none"` is mastered
from its upscale.

### A take's `upscale`
Every take in `GET /seriesmith/episode` has `upscale`: null (a proxy take, or never
upscaled), else `{"status": "queued" | "ok" | "failed", "fresh", "width", "height",
"route", "start_step", "comfy_prompt_id", "mp4", "save_notes"}`. `fresh` is false once
the take's mp4 isn't the one it was made from (re-rendered into the same number).

### Readiness
`GET /seriesmith/targets?ready=1`: a target that can upscale has `upscale: {"status":
"ready" | "not_ready" | "unknown", "missing": [sentences]}` beside its render
readiness, which it never changes.

## Live updates

The page listens on the server's websocket (`/ws`, `{"type", "data"}` per message). The
queue sends `seriesmith.job` (a job's `to_json()`, on every change) and each job's
progress in ComfyUI's shapes — `execution_start`, `progress` (`{prompt_id, value, max}`),
`execution_success`, `execution_error`, `execution_interrupted` — with the job's id as the
`prompt_id`, which is how a take's thumbnail follows its render. The rest:

- **`seriesmith.take`**, sent when a take's job ends and by the routes whenever they
  change a take's status (queued, cancelled, swept):
  `{"ep": "<abs path>", "pass": "proxy", "shot": "sh020", "take": 3,
    "status": "ok", "thumb": "renders_proxy/sh020/sh020_t03.jpg"}`.
- **`seriesmith.episode`**, `{"ep": "<abs path>"}`, sent after a build, pick, cut or override
  change, so every open editor view can refetch.
- **`seriesmith.upscale`** (Phase 13), `{"ep", "shot", "take", "status"}`: "queued" from
  `POST /seriesmith/upscale`, "ok" or "failed" when its job ends and its `.up.json` is
  closed, "deleted" from `DELETE /seriesmith/upscale`.
- **`seriesmith.post`**, `{"ep", "shot", "take", "status"}`: "queued" from `POST /seriesmith/post`
  and Master's `queue`, "ok" or "failed" when its job ends and its `.post.json` is closed,
  "deleted" from `DELETE /seriesmith/post`.
- **`seriesmith.ref`**, `{"ep", "ref", "view", "take", "status"}`: a reference take queued,
  finished, picked, cleared or discarded.
- **`seriesmith.cue`**, `{"ep", "cue", "take", "status"}`: a music cue's take landed ("ok") or
  failed.
- **`seriesmith.fx`**, `{"ep", "pass", "shot", "take", "status"}`: a shot's effects take landed
  ("ok") or failed (Effects).
- **`seriesmith.queue`**, the lanes (`GET /seriesmith/jobs`' `lanes`) after a move or a
  pause.
- **`seriesmith.master`**, the whole job as `GET /seriesmith/master/job` has it: once when an
  `assemble` starts, at every step (each clip written, each title encoded), and once
  more when it is `done` or `failed`.
- **`seriesmith.issues`**, `{"ep", "pass", ...}`, when an issue is added or removed;
  **`seriesmith.align`**, `{"ep", "stage", "pct", ...}`, an alignment's progress (Phase 9c).
- **`seriesmith.notice`**, `{"level", "title", "text", "key"}`: something to tell the user
  once, shown as a toast (the page shows each `key` once). Sent the first time a local
  ComfyUI renders a shot without seriesmith's node pack (`key` `no-pack:<backend>`): the shot
  is lowered to ComfyUI's own nodes as for Comfy Cloud (`cloud.without_pack`), its take noting
  what wasn't kept, and readiness reports the pack's loader and saver as optional
  (`degraded`, the feature "seriesmith's node pack").

## The queue

These are the queue's own routes (`seriesmith/server/queue_views.py`), registered by
`seriesmith serve` and by a ComfyUI whose node pack started the queue (inside ComfyUI the
editor shows Render on, Jobs and Settings once `GET /seriesmith/backends` answers).

### `GET /seriesmith/info`
`{"version", "settings" (as `GET /seriesmith/settings` describes them), "comfy_connected"}`.

### The Features window
`seriesmith/features.py` (the catalog), `seriesmith/installer.py` (the work),
`seriesmith/server/features_views.py` (the routes, on both hosts):

- **`GET /seriesmith/features`** answers:
  `{"groups": [{id, label, about}], "features": [{id, group, label, about, restart, status,
  "items": [{key, kind: "model" | "pack" | "link" | "pip" | "ffmpeg" | "key" | "hub", name, folder?,
  url?, target?, where?, into?, label?, gated?, licence?, manual?, how?, status}]}], "place": {root, custom_nodes,
  python, why_not},
  "hf_token": bool, "job": {running, restart, "tasks": [{key, kind, name, folder, status:
  "queued" | "running" | "done" | "failed" | "canceled", bytes, total, error, note}]}}`.
  - An item's status is `installed`, `missing`, `restart` (a pack in custom_nodes, not
    loaded yet) or `unknown`.
  - A node pack, Python package or key is `manual`: you put it in, not seriesmith. While
    it's missing, `how` says how: ComfyUI-Manager for a pack, the pip command for its
    Python, Settings for a key (`name: "api_key"`, the Comfy API key the hosted models run
    on: `installed` when one is set).
  - A feature's status is `installed`, `partial`, `missing`, `restart`, `unknown` or
    `unavailable`.
  - A target's files count as installed when readiness says so, so a substitute of the
    same family counts.
  - A `hub` item is what a package would otherwise fetch by itself the first time a job
    runs (`seriesmith/hubcache.py`): a Hugging Face repo (`name`, its page as `url`) into the
    Hugging Face cache or a models folder, or a file into torch's hub cache (`name` its
    path there); `into` says where in words. seriesmith downloads it, where that package
    looks, and the job that needs one refuses until it's there: readiness lists a
    target's (target.json `fetches`) as a required file missing (`param: "fetches"`, the
    repo as `want`), align answers 409 for its Whisper model, the foley strip and the vocal
    stem say to download it.
- **`GET /seriesmith/features/sizes`** answers `{"sizes": {url: bytes | null}}`, asked
  of each download's server once (HEAD, with the Hugging Face token).
- **`POST /seriesmith/features/install`** takes `{features?: [id], files?: [file name],
  classes?: [node class]}`.
  - What's already installed is left out, and each item is queued once.
  - Files are taken by name only: the server downloads only URLs the code records. A
    hub item is asked for by its whole name (a repo, `laion/larger_clap_general`).
  - A node pack, Python package or key is never queued: it comes back in `skipped` as
    `"<name>: <how>"`. A node class is looked up by `features.pack_for_class`:
    seriesmith's own pack is queued (linked), another pack comes back with its how, one of
    ComfyUI's own nodes (`features.CORE_CLASSES`) as `"<class>: one of ComfyUI's own
    nodes: update ComfyUI and restart it"`, any other as `"<class>: no known node pack"`.
  - It answers `{"job", "queued": [key], "skipped": [why]}`.
  - It answers 409 with `place.why_not` when a file has nowhere to go (a ComfyUI on
    another machine).
- **`POST /seriesmith/features/cancel`** stops after the current item; a download's
  `.part` is kept and resumes.
- **No ComfyUI** (`place.why_not` set, seriesmith on a page of its own): `GET
  /seriesmith/features` also answers `"setup": [{id, label, for, url, steps: [text]}]`, the
  official ways to get ComfyUI on this system, best first (`seriesmith/comfysetup.py`:
  ComfyUI Desktop, the Windows portable build, comfy-cli, by hand). seriesmith installs
  none of them.
- **`POST /seriesmith/comfyui/find`** (body ignored) looks for a ComfyUI running on this
  computer: the address in Settings, then `http://127.0.0.1:8188` (portable, by hand) and
  `:8000` (ComfyUI Desktop), all at once. It answers `{"found": url | null, "tried": [{url,
  ok, version}], "configured": url | null}`; nothing is changed (the window saves a found
  address through `PUT /seriesmith/settings`, as `comfyui_url`).

### `GET /seriesmith/settings` / `PUT /seriesmith/settings`
This machine's settings (`seriesmith/settings.py`; never the series config). GET answers
`{"settings": {"local_url", "comfyui_url", "cloud_url", "api_key": "set" | null,
"deployments": {target: url}, "path", "paid_limit", "enabled_drafts", "target_limits",
"local_via": "comfyui" | "proxy", "default_targets": {kind: id}, "detected_targets": {kind: id}},
"file", "from_env": {field: env var}, "sdk": {status: "ready" | "missing", command, python}}`
— never the key itself. `sdk` says whether comfy-sdk (Cloud, deployments, Router) is in the
server's Python, with the pip command that puts it there; while it isn't, `GET
/seriesmith/backends` gives those backends a `down` saying so. PUT takes any of
`local_url`, `comfyui_url`, `cloud_url`, `api_key` (null removes it), `deployments`,
`paid_limit` (null: no cap), `enabled_drafts`, `target_limits`, `local_via` (null: straight
to ComfyUI), `default_targets` (`{"video": id, "image": id}`; {} or null clears it: what's
installed decides), `detected_targets` (written by seriesmith itself); saves the file, makes the
backends again from it (a running job keeps its own) and answers as GET. 400 for a value
it can't take. A field the environment sets wins over the file.

### `GET /seriesmith/jobs`
`{"jobs": [job], "lanes": {name: {"paused", "parallel", "down", "waiting": [id], "running": [id]}},
"paid": {"count", "limit"}}`: every job queued or running, then the last 200 finished,
newest first; a lane's `down` is why its ComfyUI doesn't answer ("" while it does): its
jobs wait, unrun, until it answers again; `paid` counts the runs sent to a paid backend this session against
`paid_limit`. A job is
`{"id", "kind" (render | ref | upscale | post | tour), "lane" (its backend), "title",
"after" (the job it waits for, or null), "info" ({ep, pass, shot, take, ref, view, target,
backend, ...; `picture`, once it has succeeded, what it made as a path from the episode for
`GET /seriesmith/thumb`: a take's thumbnail, a ref's picture, an upscaled crop}), "status" (queued | running | succeeded | failed | canceled), "progress" (0-1),
"step", "steps", "created", "started", "finished", "error", "log" (the last 20 lines),
"can_retry"}`.

### `POST /seriesmith/jobs/{action}`
`cancel` `{"id"}` (a waiting job leaves the queue; a running one is asked to stop),
`move` `{"id", "index"}` (a waiting job to that place in its lane; 0 is next), `retry`
`{"id"}` (a finished job again; a render: a new take with the same settings), `cancel-all`
`{"lane"?}` (every waiting and running job, or one lane's: the waiting ones first, so none
starts as the running ones stop; the answer adds `canceled`, how many), `pause`
`{"lane", "paused"}` (a lane stops starting jobs, or resumes), `paid-reset` `{}` (the paid
run count back to 0). Answers with
`GET /seriesmith/jobs`' body; 404 for an unknown job, 409 for one that can't (moving a
running job).

### `GET /seriesmith/backends`
`{"backends": [{"name", "kind", "down" (why it doesn't answer, or null), "where"}],
"api_key": true | false}`: the backends this machine is set up for, each asked whether it
answers, and whether an API key is set (never the key).

## Models

The UI reads ComfyUI's own lists: `GET /models/diffusion_models` (and
`/models/unet` on older installs) for the model picker, `GET /models/loras` for LoRAs,
`GET /object_info/<node>` for a loader's choices. Inside ComfyUI these are ComfyUI's own
routes; `seriesmith serve` passes `/models`, `/models/{folder}` and `/object_info/{node}`
(each also under `/api/`) on to this machine's ComfyUI (503 when it doesn't answer), and
answers `/queue` in ComfyUI's shape with ComfyUI's own queue followed by seriesmith's jobs.
(Later: `GET /seriesmith/models` groups a target's model picker by
model family; see **Model families** at the end.)

## As built (Phase 2): readings of the points above that were ambiguous

- **`POST /seriesmith/cancel`:** 409 if the take isn't `queued`. A finished take is never
  overwritten.
- **Sweep in `GET /seriesmith/episode`:** for a queued take whose job has left the queue,
  `/history` decides:
  - an execution error marks the take `failed` with ComfyUI's exception message;
  - success with the sidecar still `queued` (a save node from before sidecars) closes it
    from disk (`jobs.finish_job`);
  - no history at all falls back to `sweep_queued`.
- **`POST /seriesmith/assemble` and `POST /seriesmith/build`:** a failure is 200 with
  `ok: false` and a top-level `error`. Build with no series config or no script returns
  `{"ok": false, "error", "passes": {}}`. Build always runs both passes.
- **`POST /seriesmith/render`:**
  - `shots: null` renders every shot.
  - `loras` also accepts `"name:strength"` strings.
  - `save_frames` (2026-09-22, optional): also write the take's frames as a PNG sequence in
    `<take>/frames/`, for retouching a shot that is right but for a frame or two. Absent
    leaves the workflow's own value (off in every shipped graph). The editor asks for it per
    render (the redo dialog's "Keep the frames"), never as a setting: it costs ~2.5 s a shot
    (measured; `save_ms.frames`) and 16-50 GB an episode. `render --save-frames` is the
    same switch. A render is reproducible — two renders at one seed gave byte-identical
    frames and mp4 (2026-09-22) — so the frames of a take you already have can be fetched by
    re-rendering it at its own seed.
  - `save_latent` (Phase 13a, 2026-09-26, optional `true` / `false` / `null`): keep the
    take's sampled latent beside it as `<stem>.latent.safetensors`, for an upscale later
    (video and audio streams; about 4 MB per 3 s at 960×544, twice that at 1344×768).
    Absent or null: the series config's `upscale.save_latents` (`"final"`, the default:
    final pass only; `"always"`; `"never"`). Only a target whose binding names its latent
    source (`saver.latent`: `{"class_type", "output"}`, today `minimax_h3_ref2va`) can
    keep one; asked for on another, the take's `notes` say so and nothing is linked. The
    queuer records `save_latent: true` on the sidecar, and SeriesmithSaveTake records the file as
    `latent` (absent if writing it failed, which is never fatal: an upscale can still go
    through the VAE). The editor's redo dialog has "Keep the latent", sent only when
    changed; `render --latent / --no-latent` is the same switch.
  - `skipped` and `errors` entries carry `take` when one was reserved.
  - The `seriesmith.take` event sent at queue time says `queued`.
- **`PUT /seriesmith/override`:**
  - Pass fields on a pass that isn't built answer 409.
  - A shot in no build answers 404.
  - An empty `note` or `model` clears the field.
  - `DELETE` with `pass` keeps the shared `seed` and `note`.
- **`PUT /seriesmith/cut`:** duplicate shots and unknown entry fields answer 400.
- **Not handled yet:** ComfyUI multi-user mode (config always lives in `default/`),
  and a TLS-fronted ComfyUI (self-queueing uses `http://`).
- **Aliases:** every route also answers under `/api/seriesmith/...`, on both hosts (inside
  ComfyUI, ComfyUI serves every route there itself; `seriesmith serve` does the same).

## Round 2 additions

### `GET /seriesmith/browse?path=…`
A folder picker for choosing roots and episodes. On the PC running seriesmith it isn't
limited to the roots, because this is how roots are chosen; from another device it is: no
`path` lists the roots, `parent` is `""` at a root, and a folder outside them is 403. It
lists folder names (and, with `files`, file names and sizes) only, never file contents.
```json
{"path": "C:\Shows\MyShow", "parent": "C:\Shows",
 "episode": false, "truncated": false,
 "dirs": [{"name": "ep05", "path": "C:\…\ep05", "episode": true, "series_config": true}]}
```
- No `path` gives the starting points: the home folder and the drives on Windows.
  `parent` is then `null`; at a drive root it is `""`.
- `episode` means the folder has a `series.json` and a script; `series_config` means it has
  a `series.json`.
- Status is 404 if the folder doesn't exist, 403 if it can't be read.

### Missing references
- **`GET /seriesmith/episode`:** every shot carries `"missing_refs": [{"slot": "Picture 4",
  "kind": "image" | "audio", "path": "refs/_bg/x.png", "subject"?: "dean"}]`. These are
  the references its render needs that aren't on disk (`jobs.missing_refs`); empty
  means ready.
- **`POST /seriesmith/render`** takes `"allow_missing_refs": false` by default.
  - **When false**, a shot with missing refs isn't queued. It appears in `skipped`
    with a `reason` naming the missing refs, plus the same `missing_refs` list.
  - **When true, it renders anyway.** The loader replaces a missing picture with flat
    mid-grey, and a missing voice sample or recording with no audio reference. For H3
    that's close to text-to-video. The take's sidecar lists what was missing in
    `missing_refs` (slots).
  - The prompt still names the missing pictures. Writing a prompt without them is
    model-specific, so it belongs to the Phase 7 target adapters. (Done in Phase 7: see
    **Render anyway, target-aware** below. Grey stand-ins are now the fallback.)
- The CLI equivalent is `render --allow-missing-refs`. Without it, blocked shots are
  listed and skipped.

## References (Phase 5)

A **ref** is any conditioning input a render reads that the pipeline generates or
you supply. Refs are the same thing whatever model consumes them. Each has a `scope`:

| scope | kinds | named in | id |
|---|---|---|---|
| `series` | `character`, `prop`, `vehicle` (series config subjects), `location` (series config locations), `voice` (a subject's `voice_sample`) | the series config | `subject:<id>`, `location:<id>`, `voice:<id>` |
| `shot` | `keyframe`: `first` / `last` frame of one shot, for FL2V and I2V models | the script (a later field) or the editor | `shot:<shot>:first`, `shot:<shot>:last` |

- **Series refs are listed from the series config**, not from `refs_todo`. A character nobody
  uses yet can still be generated. `refs_todo` becomes a filter: "used by this
  episode", and which shots it blocks.
- **Shot keyframes:** Phase 5 builds their storage, takes and pick. Generating them
  (a still from the shot's prompt, or the previous shot's last frame) and feeding
  them to an FL2V target come with that target. Their home is
  `refs/shots/<shot>/<first|last>.png`. (The previous shot's last frame is built: see
  **Continuity keyframes** at the end.)
- A **ref take** is one generated or imported candidate. It lives in
  `refs/_takes/<ref key>/<ref key>[_<view>]_tNN.png`, with a sidecar `…_tNN.json` in
  the video takes' format (status, seed, prompt, model, LoRAs, steps, queued,
  finished, and `source`: `generated` or `imported`). The ref key is the id with `:`
  replaced by `__`.
- A **character** has views (`01_threequarter`, `02_side`, `03_back`, `04_face`, as
  in `kreagen.VIEWS`). Each view has its own takes and pick. Picking a view that
  completes the set stitches the sheet with `mksheet` into the series config's `sheet` path.
- A **wardrobe variant** (a subject with `of:`) is listed like any
  other subject: its own sheet, its own views, its own takes. The listing carries `"of":
  "<the subject it is a variant of>"`, and it has **no `voice:` ref of its own** — it is the
  same character and shares theirs, so a voice picked for it would split one character's
  voice in two. It keeps that character's `name`, because that name goes into every prompt;
  the listing's `of` is what tells them apart on screen. Its views are generated as an edit
  of the base's same view on any target that reads reference images, and on a text-to-image
  target from the base's seed and the variant's words.
- A **crop** (a location with `of`, `crop` and `zoom`: docs/PLATE_VARIANTS.md) carries
  `"crop"` (which part), `"zoom"` (how much closer, 1.6 when the series config leaves it
  out), `"upscaled"` (the upscale model its picture was made with, null when stretched) and
  `"undescribed"` (`[[shot, size]]`: its close shots with no one named in them, when it has no
  description of its own and so speaks with its master's, `build.undescribed`; `[]` otherwise)
  beside its `"of"`; any other ref has none of them. A series location carries `"uncropped"`:
  `[[shot, size]]`, its medium and close shots (ms, mws, cowboy, mcu, cu) on its whole plate
  when that plate is wide (not a crop, no `framing: medium` or `close`), from the built
  episode (`build.uncropped`, what `seriesmith check` warns about); `[]` otherwise.
- **Picking** a take copies it to the path the series config names, which is the file renders
  read. The pick is recorded in `refs/_picks.json`, so the UI knows which take is
  live. Re-picking changes the file's sha1, so video takes that used the old file
  show `ref`-stale.
- **Ref overrides** (prompt, seed, model, LoRAs, steps) live in
  `refs/_overrides.json`, keyed by ref id (and view), in the same shape as shot
  overrides.

### `GET /seriesmith/refs?ep=…`
```json
{"refs": [{
   "id": "subject:dean", "scope": "series", "kind": "character", "name": "Dean",
   "path": "refs/dean/dean_sheet_4panel.png", "exists": true, "sha1": "…", "size": [2048, 512],
   "used_by": {"final": ["sh010", "sh020"], "proxy": ["sh010", "sh020"]},
   "prompt": "…the prompt a generate would use now…",
   "override": {"fields": [], "stale": false},
   "views": [{"view": "01_threequarter", "picked": 2,
              "takes": [{"take": 1, "status": "ok", "seed": "…", "image": "refs/_takes/…_t01.png",
                         "source": "generated", "note": ""}]}],
   "takes": [], "picked": null
 }]}
```
- `size` (2026-10-28) is the live picture's `[width, height]`, read from its header; null
  for a voice's sample or no file.
- Before listing, finished candidates' takes are closed and a ref with no live file takes its
  first finished one (the sweep, `refs.auto_pick`). A server lists first and sweeps after, on
  a thread, sending ref events the page reloads on; `fresh=1` (2026-10-27) sweeps first there
  too, for a caller with no events (`seriesmith mcp`).
- Characters have `views`; every other ref has `takes` and `picked` at top level. They are the
  sheet's four and `05_medium`, the waist up (2026-12-15), which is in no sheet: `view: null`
  doesn't generate it. Each has `file`: `{as, path, exists, sha1}`, the series config's separate
  picture of it (`views`; `as` its name there), or null. Picking a view writes that file; the
  answer's `series_changed` is true when the series config gained it (docs/CHARACTER_VIEWS.md).
- `exists` means the file renders read is on disk.
- A `voice` ref lists `takes` for imported audio only; nothing generates voices yet.

### `POST /seriesmith/refs/generate`
Queues one candidate per call. It returns without waiting, like `/render`.
```json
{"ep": "…", "ref": "subject:dean", "view": "02_side" | null, "count": 1,
 "seed_mode": "auto" | "new" | "same", "seed": null, "prompt": null, "model": null,
 "loras": null, "steps": null, "note": ""}
```
- A character with `view: null` queues all five of its views (the sheet's four and the waist up), sharing one
  seed (as `kreagen` does).
- `count` greater than 1 queues that many candidates, each with a new seed.
- A voice whose model is a video voice model (H3 Ref2VA: the request's `target`, else the
  ref's own, else the episode's voice model when it's a video one) is made as a dub track
  instead (`refs.voice_dub_model`). The shot is the character's longest line in a shot no one
  else speaks in, else its longest line in the episode. It renders tiny, for its sound only,
  the voice made from the character's description (`dub_voice: generate`, missing refs
  allowed), `count` tracks on new seeds. It says `prompt` when given, else that line, in a
  calm, natural, everyday voice whatever the script's delivery note (`jobs.said_instead`:
  the render's `dub_line` and `dub_line_by`, the other speakers' lines dropped, the track as
  long as the words take). A step per track (`voiceref`) lands its sound as a
  candidate (source `imported`) once it's made. The answer is `{"queued": [], "dub_tracks":
  [{shot, take, prompt_id, seed}], "shot", "line", "target", "steps", "errors"}`; **400** for a
  character with no lines in the episode. A voice ref's own `target` override may be such a
  model.
- The workflow is `krea2_refs_t2i.json`, found through `resolve_workflow`. (Phase 7: the
  `krea2` image target's binding; the repo copy is `seriesmith/targets/image/krea2/workflow.json`.)
- Each take is a job (`Runner.enqueue_ref`): the workflow keeps its own `SaveImage`
  (`SaveAudio` for a voice), the take's reference pictures and voice sample go up with it,
  and the file the backend hands back closes the take; `seriesmith.ref`
  `{"ep", "ref", "view", "take", "status"}` says so. A hosted image target
  (`krea_2_router`) is one Router call.
- Returns `{"queued": [{"ref", "view", "take", "prompt_id", "seed", "backend"}],
  "errors": [...]}`. An optional `backend` sends every take there.

**An edit (2026-10-08).** `"edit": {"take": n | null, "with": [{"ref", "view"?, "take"?}],
"wrap": true}` changes a picture the ref already has instead of drawing one
(`refs.plan_edit`):
- The picture is `take` of (`ref`, `view`), or with `take: null` the live picture. That
  includes a plate dropped into `refs/_bg` by hand, which has no take. A character is
  edited one view at a time.
- `prompt` is the instruction, and it is required. It is wrapped by
  `seriesmith/targets/image/common.edit_prompt`, which names whatever the instruction doesn't change
  as fixed. `wrap: false` sends it exactly as typed, for a LoRA with its own trigger
  words (`<mva> left side view, eye-level shot`).
- `with` adds other refs' pictures as image 2 onward. A character comes as its picked
  three-quarter view unless `view` says otherwise; with no view of it picked and no `take`
  (a sheet put in by hand), as its sheet whole.
- The target must be an edit target (`capabilities.mode: "edit"`; 400 otherwise). It is
  the request's, else the first of the ref's own target, the episode's keyframe target
  and its refs target that can edit. The pictures must fit its `max_refs`.
- The picture keeps its size, scaled onto the target's grid and minimum.
- Each candidate gets a new seed unless `seed` is typed.
- The ref's overrides are not read: they are for generating it from its description.
- The take is an ordinary new candidate of the same ref and view, with `source:
  "edited"`. Its sidecar records `edit` (`take`, `view`, `instruction`, `wrap`, `with`)
  and `references`, and `/refs` lists `edit` and `target` on it.
- The CLI is `seriesmith refs <ep> --edit REF[:VIEW][:TAKE] --instruction "…"` (`--with`,
  `--as-typed`, `--target`, `--lora`, `--count`).

**A 360 (P5, 2026-10-08).** `"pano": {"with": [location ids]}` on a location makes
360 panoramas instead of a plate (`refs.plan_pano`):
- **What goes in:** the live plate, then up to two more locations' plates, the most
  important first.
- **How it's made:** Qwen-Image 2.1 (`qwen_image_21`) with the
  `pano360_qwen21_edit_v1.safetensors` LoRA at 1.0. The prompt is the LoRA's trigger
  sentence plus the location's description, cut to one sentence of at most 35 words. The
  text is encoded at 1088, and sampling starts from an empty 2048x1024 latent (`size` can ask for another 2:1 size, e.g. 1536x768, which is faster and softer): the
  `latent: "empty"` value makes the target's switch skip the references' latent.
- **`engine: "klein"`** (the editor's default) is the other way. `seriesmith/helpers/erp.py`
  places the plate on a green 2:1 canvas: a pinhole camera looking straight ahead, 70°
  wide. nomadoor's FLUX.2 Klein 9B 360 ERP outpaint LoRA then paints the 360 round it on
  `klein_erp_360`, which is the author's own graph: the base Klein 9B, LoRA 0.9, 20 steps,
  cfg 5, the canvas as reference and latent. The plate stays where it was taken, where
  Qwen tends to pull the camera back. It takes about a minute. That target's
  `mode: "pano"` keeps it out of the model pickers.
- **Where it lands:** takes of the location's `pano` pseudo-view, listed as `panos`, with
  `source: "pano"`. `PUT /refs/pick` refuses them (400): a 360 is never the plate.
- **In the editor:** the 360 viewer aims a camera into one and saves the view through
  `/refs/import` as an unpicked plate candidate of the location or one of its angles.
  **Save and sharpen** then queues an edit of that candidate with the Sharpen preset, on
  Rapid AIO when installed. A cut view holds only `width × fov/360` panorama pixels
  across, so it comes out soft.

**Turning a character's view (P5).** An edit can start from another of the same character's
views and land on `view`: `edit.from_view`. Add `edit.turn: true` to draw the view by
turning the camera round the figure:
- On Qwen-Image 2.1 (`target: "qwen_image_21"`) it runs with the Multiple-Angles LoRA
  (`refs.TURN_LORA` at 0.9) and the prompt is that view's `<mva> …` phrase
  (`refs.VIEW_TURNS`), sent as typed.
- On any other edit target there is no LoRA, and the prompt is that view's plain-language
  instruction (`refs.VIEW_TURNS_PROSE`: three-quarter turned toward the viewer's left, side
  profile facing the viewer's right, back, face close-up), sent as typed.
- With no `target`, the episode's Turn model (`turn_target`: the editor's Made with ›
  Turns with, else the series config's `refs.turn_target`), else Qwen-Image 2.1 + the LoRA
  when both are among ComfyUI's model lists (`refs.turn_ready`; when they can't be read,
  assumed so), else the episode's Edits model (`edit_target`). The request's `target`
  always wins; the editor's ↻ sends none.
- The editor's ↻ on a view column turns it from the picked three-quarter view, else from
  the first picked view.
- The LoRA renders a whole scene as a diorama, so turning is for characters, not plates.

### `POST /seriesmith/refs/tour` (P5)
Body `{"ep", "ref", "move", "seconds"?: 2–10 (6), "count"?: 1–4, "seed"?}`. A camera tour of
a location on MiniMax H3 (`seriesmith/tour.py`, ported from h3sets):
- **The video:** `seriesmith/workflows/h3_tour.json` (H3 FL2VA image-to-video, the 8-step turbo LoRA at 8 steps, `res_multistep`, as the FL2VA target's final)
  starts from the live plate, at the series config's `refs.tour_size` when it has one (the
  frame scaled and centre-cropped to it), else at about a megapixel; with `refs.tour_steps`
  other than 8, on the full model (no turbo LoRA, res_multistep) at that many steps. The `move` says where the camera goes and where it holds,
  and `tour.TAIL` (only the camera moves, and it holds still) is added to it.
- **The answer:** sent as soon as the videos are queued: `{"queued": [{"tour",
  "comfy_prompt_id"}]}`.
- **After that:** a background thread waits for each video and keeps it in
  `refs/_takes/<key>/_tours/`. It finds the video's held moments with
  `seriesmith/helpers/stills.py`: runs of frames whose motion is below half the median,
  keeping the sharpest frame of each run, with the opening frame always first. That
  helper runs under the running Python and needs numpy, PIL and ffmpeg.
- **The holds:** each becomes a take of the location's `tour` pseudo-view, `source:
  "tour"`, with `seriesmith.ref` sent as each one lands. `/refs` lists the runs as `tours`
  (`status`, `move`, `holds`, `error`) and the frames as `tour_holds`. `PUT /refs/pick`
  refuses a hold where it is (400).
- **The CLI:** `python -m seriesmith.tour EPISODE location:<id> "<move>"`.
- **Turning points:** the stills step also keeps the moments a pan reverses or settles
  without holding still (`turning_points`: a short dip in motion, under 0.35× the most
  within half a second either side). H3 often turns straight back from "turn and hold",
  so these are views a tour does reach.

### `POST /seriesmith/refs/tour-frame` (P5)
Body `{"ep", "ref", "tour", "seconds"}`. Adds any moment of a finished tour's video as a
hold (`tour.grab_frame`). The frame is cut exactly, by index, with ffmpeg; the take is
`source: "tour"` with `hold: null`, and it is added to the run's `holds`. The answer is
the new take. The editor's Tour section has a player for each recent tour, with **Grab
frame**.

### `POST /seriesmith/refs/tour-upscale`
Body `{"ep", "ref", "take", "backend"?}`. A hold redrawn at twice its size on H3
(`tour.plan_hold_upscale`): the hold as a 22-frame still clip through H3's 2x latent upscaler,
then the last 2 of the full model's 20 steps at the new size. A `ref` job; the answer is the new
hold, `queued`, its sidecar's `upscaled_from` the hold it came from. 400 for a hold that is an
upscale already, or one as large as a plate (over 2048 tall once doubled). Needs the latent
upscaler (`models/latent_upscale_models/minimax_h3_latent_upscaler_3d_fp16.safetensors`) and
ComfyUI 0.44 or later.

### `POST /seriesmith/refs/copy-take` (P5)
Body `{"ep", "ref", "view"?, "take", "to"}`. Copies a finished picture take (a tour's hold,
for example) into another ref as a new, unpicked candidate (`refs.copy_take`). The new
take's sidecar records `copied_from`. The answer is the new take. A character is copied
into one of its views, not into the character itself (400).

### `POST /seriesmith/refs/relight`
Body `{"ep", "relight", "sequence"? | "locations"?, "suffix"?, "target"?, "count"?,
"repoint"?, "dry_run"?, "backend"?}`: a sequence relight (`seriesmith/relight.py`). Give a
`sequence` (every plate its shots use: its own location and any `plate:`, from the build) or
a list of `locations`, not both. `relight` is a relight preset's id or the instruction.
Each plate gets a relit location in the series config, written after it: `<id>_<suffix>`
(`suffix` defaults to the preset's id, else `relit`), with `of` the plate, `relight`, the
plate's description plus the new light, and a `plate` path beside the source's. A plate
that is already relit is relit again from its source; one already made with the same
relight is reused. Each gets a generate queued on `target` (an edit model; default the
episode's, as an edit's), an edit of the source's live plate. `repoint` (a sequence only)
rewrites the sequence's `# sqNN <location>` line and its shots' `plate:` lines to the relit
ones and rebuilds. Returns `{"locations": [{"source", "id", "exists", "entry"}], "queued",
"errors", "repointed": [sequence and shot ids]}`; `dry_run` writes and queues nothing. 400
for a source with no plate yet, an unknown sequence or location, a suffix other than
letters, digits and `_`, or an id already taken by another location.

### `POST /seriesmith/refs/upscale-crop`
Body `{"ep", "crops"? | "all"?, "redo"?, "model"?, "creativity"?, "backend"?}`: crops' pictures upscaled
(`seriesmith/plates.py`, docs/PLATE_VARIANTS.md). Give `crops` (location ids of crops in the
episode's series config) or `all: true` (every crop not upscaled yet; `redo` every one). Each is
queued on the backend (`local` by default) as a `ref` job: its part of the master's plate
through Kandinsky ImageSR 2.0 at `creativity` (0, the default, to 8), or what `model` names: Steppe 2.0's
`steppe_ayvae_2d_500M_base.safetensors` (2x) or `steppe_ayvae_2d_500M_1step.safetensors` (4x, then shrunk),
or an upscale model, a file in `models/upscale_models` (`creativity` is Kandinsky's only), at the plate's size, written as the crop's picture with its record.
`seriesmith.ref` (`view` and `take` null) is sent as each is queued and ends. Returns
`{"queued": [{"id", "job"}], "skipped": [{"id", "why"}]}` (a picture of yours, a master with no
plate yet, already upscaled). 404 for an id that isn't a crop; 409 without the queue.

### `POST /seriesmith/refs/from-frame` (step 13)
Body `{"ep", "pass", "shot", "take", "frame", "ref", "view"?, "instruction"?, "target"?,
"views"?, "pick"?}`, or, for a video of your own, `{"ep", "video", "time", "ref", ...}`
(`video` as `/refs/video` answers it, `time` in seconds). The frame becomes a candidate
of `ref` (a character's `view`, default the three-quarter, `source: "frame"`); with an
`instruction` an edit model makes the reference from it; for a character with `views` a
step then draws the other three views from that one, and with `pick` each is picked as
it comes out. Returns `{"frame": take, "edits": [job ids], "step": id | null}`. The
steps are journaled and made again after a restart (`api.STEPS`). A `video` outside the
show's `refs/_videos/` is refused (400).

### `POST /seriesmith/refs/video` and `GET /seriesmith/refs/videos?ep=…` (step 5)
`POST` with `{"ep", "source_path"}` (a file on this machine) or a multipart `file`
(up to the upload limit) keeps a video in the show's `refs/_videos/` to take frames
from: the same bytes under the same name are reused, another file under it gets
`-2`. Answers `{"path" (relative to the episode), "name", "size", "modified",
"copied", "duration"}`; 400 for a file that isn't a video. `GET` lists the kept ones,
newest first: `{"videos": [...]}`. `GET /seriesmith/browse` takes `files=video`.

### Seedance drafts: `GET /seriesmith/drafts?ep=…` and `from_draft` (2026-10-11)
Seedance 2.5's proxy takes are Drafts (`draft: true`, 480p): the take's record keeps
`draft: {task, made, expires}` (BytePlus's task id; a draft lasts 7 days), and the
take summary carries `draft` (with `expired`) and, on a final made from one,
`from_draft: {task, take, pass}`. `GET /seriesmith/drafts` lists the drafts the
proxy cut uses: `{"drafts": [{shot, take, thumb, mp4, expires, expired, finals,
made_from_it, target}]}`. `POST /seriesmith/render` with `pass: "final"` and
`from_draft: {shot: proxy take}` makes those shots' finals from their drafts: the
request is the draft's task id alone, at 1080p (the provider reuses the draft's
prompt, pictures, length, ratio, seed and sound). 400 for a take that isn't a
finished draft, 409 for an expired one. A Router take's record has the size the
video came back at, and `model_request.provider` (its task id, seed, usage).

### `POST /seriesmith/clip/queue` (step 12)
Body `{"ep", "shot", "pass"?, "takes"? (1–8), "backend"?, "still"?, "image_target"?}`.
The pictures the shot still needs are generated (each its own `/refs/generate`
request, so a restart asks for it again as itself), then a step waits on their takes,
makes them live and asks for the renders (or, `still`, the picture). With every
picture there, the renders are asked for at once. Returns `{"refs", "waiting_on",
"step", "renders", "stills"}`.

### `POST /seriesmith/clips/ensure` (step 12)
Body `{"root"?}`. Simple mode's **Clips** project (`clips.ensure_clips`): `Clips/clips/`
in `root` (default the first project root), made the first time. Returns `{"ep", "made"}`
and, when it was made, emits `seriesmith.episode`. 409 when there is no project root yet.

### `POST /seriesmith/clips/new` (step 12)
Body `{"title", "root"?}`. A Simple project of its own (`clips.new_project`), a show
folder named from the title: `Storm at the lighthouse` makes
`Storm_at_the_lighthouse/storm_at_the_lighthouse/` in `root` (default the first project
root), its pictures in the show's `refs/`, its series config the Clips one, titled and
saying `"simple": true`. Returns `{"ep"}` and emits `seriesmith.episode`. 400 for a title
with no letters or digits, 409 when that show folder is already there or there is no
project root yet.

### `PUT /seriesmith/refs/pick`
Body `{"ep", "ref", "view"?, "take"}`. Copies the take into place, stitching the
sheet when all four views are picked. Returns the ref as `/refs` lists it. 409 if the
take isn't usable.

### `POST /seriesmith/series/rename`

`{ep, id, to}`: a series config entry's id changed, with its takes, picks, overrides and live files.
400 when a script or another entry names it, a take is being made, or `to` is invalid or in use.
Answers `{id, build}`.

### `POST /seriesmith/refs/import`
Adds an image (or, for `voice`, an audio file) as a new take with `source:
"imported"`. Body `{"ep", "ref", "view"?, "source_path"}`: a file on the ComfyUI
machine. A multipart upload (`file`) comes later, with drag and drop. Returns the new
take.

### `PUT /seriesmith/refs/override` and `DELETE /seriesmith/refs/override`
Same shape as the shot override routes, keyed by `ref` (and `view`).

**More settings (P4, 2026-10-08).** Besides `prompt`, `seed`, `model`, `loras`, `steps`,
`note` and `target`, a ref's override takes:
- `size`: `"WxH"`, 256–4096 a side. Not for a keyframe (its size is its shot's) or a voice.
  A character view's prompt names it.
- `cfg`: 0–30.
- `negative`: text. It only applies on a target with a `negative` param, where it beats
  negative.txt, the series config and the preset, as source `override`.
- `params`: `{sampler, scheduler, denoise, shift, guidance}`
  (`refs.TUNABLE_PARAMS`). Each is sent only where the image target's binding has that
  param; one it lacks is skipped, with a note on the take.

`null`, `""` or `{}` clears a field. `POST /seriesmith/refs/generate` takes `size`, `cfg` and
`params` too; the request's value beats the override's. `/refs` lists `cfg`, `params` and
the negative in `effective`, and `cfg` and `params` on every take. The editor's **Use
these settings** saves a take's seed, model, LoRAs, steps, cfg, params and size (but not
its prompt) as the ref's override.

**A view's overrides, and whose they are (P9, 2026-09-23).** A character's fields are inherited
by all four views (`ref_override` merges the character's under the view's), which left the
editor unable to say where a value came from or what an edited prompt had replaced. Two
additions to each entry of a character's `views`:

- **`override.own`**: the fields set on **this view**, a subset of `override.fields` (the
  merge). The rest belong to the character and are changed on its row, and
  `DELETE /seriesmith/refs/override` with a `view` drops exactly `own`. Absent on a ref's own
  override block, and on a character's, because there every field is its own.
- **`built_prompt`**: the series config's wording for that view, before any override — what a
  prompt edit is diffed against and what "Series config" puts back. It used to be unavailable
  precisely when it was needed: the editor substituted `""` for an overridden view, so Diff
  and revert had nothing to work with. It is in the words of the target the view renders with
  (`effective.built_prompt`, `refs.target_built_prompt`): an edit model's references, or a
  writer of its own such as Ideogram's JSON captions (docs/IDEOGRAM.md), so it matches what a
  render builds; a ref's top-level `built_prompt` is the same, apart from a character's sheet.

### References: as built (Phase 5), where the text above left room
- **Extra fields on a ref:** `key`, `subject`, `can_generate`, `why_not`, and `effective`
  (prompt, seed, seed_source, model, loras, steps, width, height). `override.values`.
  `views: []` for refs that aren't characters. Each view has its own `prompt`,
  `override` and `effective`.
- **A character's top-level `prompt`** is the 4-panel sheet text (as in `refs_todo`).
  What each view actually generates with is in that view's entry.
- **Extra fields on a ref take:** `view`, `usable`, `audio` (voices: `audio` set,
  `image: null`), `seed_source`, `prompt`, `model`, `loras`, `steps`, `width`,
  `height`, `queued`, `finished`, `comfy_prompt_id`, `save_notes`, `overrides`.
- **Refs live next to the series config.** A series config in the parent folder gives paths like
  `../refs/…`, and `/seriesmith/file` serves those only inside that series config's folder and a
  configured root.
- **Keyframes** are listed once they exist (a live file or a take). Any shot in a build
  can import or pick one; a shot in no build is 404.
- **`seriesmith.ref` status values:** `queued`, `ok`, `failed`, `picked` (after a pick or an auto-pick).
- **Auto-pick:** `GET /seriesmith/refs` gives a ref with NO live file its first finished candidate (`refs.auto_pick`), per view for a character, stitching the sheet once all four views have one. A ref whose file exists is never replaced without an explicit pick. This is `kreagen`'s rule for a missing file.
- **After the reply:** a server (`seriesmith serve`, the ComfyUI host) closes the ref takes whose job is gone and auto-picks after it has answered, on a thread, so the listing never waits for it; what that changes reaches the page as `seriesmith.ref` events, which reload the list. A direct caller (the CLI, tests) has it done first.
- **Ref overrides** have one level: the ref, or a view, not per pass. A character's
  `prompt` override needs a view. The response is `{"override": {...fields, "stale"}}`.
  `base_hash` is the sha1 of the built prompt in the words of the target the override renders
  with (its own `target` and `size` applied), the one a render's staleness check hashes.
- **Generate:**
  - `count` 1–16. Only the first candidate follows `seed_mode` or a typed or pinned
    seed; the rest get new seeds.
  - `auto` keeps the stable seed until the ref has a usable take.
  - `prompt` with a character and `view: null` is 400; voice and keyframe generates are
    400.
  - Pick accepts `force: true`.
- **Import:** images png/jpg/jpeg/webp, audio wav/mp3/flac/ogg/m4a. The take keeps its
  extension, and picking copies the bytes to the series config's path.

### Round 2 contract fixes (after merging the Refs tab)
- **`GET /seriesmith/browse?path=…&files=image|audio`** also lists matching files as
  `files: [{name, path, size}]`, for import. `files` is absent without the parameter;
  an unknown type answers 400.
- **Each ref in `GET /seriesmith/refs`** also carries `override_values` (the same as
  `override.values`) and `built_prompt` (the series config's prompt before any override). The
  UI reads these flat names.
- **Already served, which the UI can use once its TODOs are cleared:** `comfy_prompt_id`
  on ref takes and episode takes, `effective` on refs and on each character view, and
  per-view `prompt`/`override`/`effective`. Ref files beside a parent-folder series config
  come through `/seriesmith/file` as `../refs/…` paths.

## Targets (Phase 7)

Everything model-specific lives in a **target**: `seriesmith/targets/video/<id>/` for a shot model,
`seriesmith/targets/image/<id>/` for a reference-image model (`targets/__init__.py`). Today there is
one of each: `minimax_h3_ref2va` (MiniMax H3 Ref2VA) and `krea2`. A built shotlist
belongs to one video target, the series config's `series.target` (default
`minimax_h3_ref2va`). Episodes that mix targets arrive with Phase 8. (Phase 8: they have;
`ltx2` is the second video target. See **Phase 8 as built** at the end. Today seriesmith
ships two dozen video targets and about twenty image targets, the Comfy Router models
among them, plus the voice models (audio: `ltx2_voice`, `drama3`, `qwen3_tts`,
`moss_tts`, `fishaudio_drama3`, and a provider's); a show adds its own: **Hosted models, limits and
your own workflows**.)

### `GET /seriesmith/targets[?kind=video|image|audio][&ep=…][&ready=1]`
Every target, for pickers. `ep` adds that show's own targets (Phase 12); `ready=1` adds each
one's `readiness` (Readiness, below). Each also carries `graph` (Phase 11: which copy of its
workflow is in force) and, added since the example below, `short`, `family`, `models`,
`capabilities`, `downloads`, `limits`, `draft` / `shipped_draft`, `custom` and `scope`
(the later sections). Otherwise nothing here is per-episode.
```json
{"targets": [{
   "id": "minimax_h3_ref2va", "kind": "video", "label": "MiniMax H3 Ref2VA",
   "default": true,
   "presets": {"final": {"model": "…", "lora": "…", "steps": 8, "width": 1344, "height": 768},
               "proxy": {"model": null, "lora": "…", "steps": 4, "width": 480, "height": 272}},
   "widgets": {"model": {"class_type": "UNETLoader", "field": "unet_name"},
               "loras": {"class_type": "LoraLoaderModelOnly", "name": "lora_name",
                         "strength": "strength_model", "input": "model", "chain": true},
               "steps": {"via": "loader"}, "seed": {"via": "loader"}},
   "workflow": "H3_Ref2VA_Shotlist_v1.json",
   "loader": "SeriesmithShotLoader", "saver": "SeriesmithSaveTake",
   "template": {"fps": 24.0, "frames": {"step": 17, "base": 5, "max": 3592},
                "size_multiple": 32}},
  {"id": "krea2", "kind": "image", "…": "…"}],
 "default": {"video": "minimax_h3_ref2va", "image": "krea2"}}
```
- `presets` are the target's own defaults. The series config's `series` / `proxy` blocks
  and profiles override them per episode; `GET /seriesmith/shot`'s `effective` is what a
  render of that shot would actually use.
- `widgets` is the binding: which node class and widget takes each render parameter.
  `{"via": "loader"}` means the target's loader reads it from the frozen shotlist, so
  the graph isn't patched for it. A picker for a `{"class_type", "field"}` widget can
  list ComfyUI's own choices from `/object_info/<class_type>`.
- `presets.proxy.model: null` means the proxy renders the series model (then the final
  preset's).
- An unknown `kind` answers 400.

### `target` and `profile` on shots and takes
- **`GET /seriesmith/episode`** has a top-level `"target"`. Each shot has `"target"` (the
  video target it renders on) and `"profile"` (the render profile it was built with, or
  `null`). Each take has `"target"` from its sidecar (`null` for a take from before
  sidecars).
- **`GET /seriesmith/shot`** has `"target"` and `"profile"`. `built` carries `profile`, and a
  profile's LoRA list as `loras`, when the shot has them.
- **Take sidecars** record `"target"`: the job's real target id, not a constant. The frozen
  shotlist beside the take records it too, at the top level.
- `overrides.json` is keyed by target already (`shots.<shot>.<target>`); the routes read
  and write the shot's own target's block.

### Render profiles
A profile is a named `{target?, model?, loras?, steps?}` in the series config's
`profiles` block, picked with `profile:` on a sequence or a shot (docs/AUTHORING.md).
Build folds it into the shotlist, so the routes see the result: `model`, `steps`, and
`loras` (a list) or `lora` on the built shot, plus `profile` naming it. Precedence, weakest
first: target preset → series config pass block → sequence profile → sequence lines →
shot profile → shot lines → `overrides.json` → the request.

### Render anyway, target-aware
`POST /seriesmith/render` with `"allow_missing_refs": true` now asks the shot's target to
write the shot **without** the missing refs, when it can:
- **H3 can.** A missing subject picture drops out of the `<Picture N>` slots and the
  subject is described in words (its series config `design`). A missing plate leaves
  `<Picture 4>` unmentioned and describes the location in words; the loader still feeds
  flat grey into that input. A missing voice sample or recording makes the shot
  `generate` (no audio reference; voices come from each `voice` line). The frozen
  shotlist carries this recompiled shot.
- **The recompile needs the build to be current.** It reads `shotlist/shots.json` and the
  series config, and first checks that they still build the exact shot in the shotlist.
  If they don't, or the target can't recompile, the render falls back to grey stand-ins
  with the built prompt (the Phase 5 behaviour).
- **A prompt override still wins:** the text you wrote is rendered as is.
- The take's sidecar says what happened: `missing_refs` (the slots, as before),
  `missing_mode` (`"recompiled"` or `"blank"`), and `missing_note` (why it fell back to
  `blank`). The last two are only present on a take rendered anyway.

## A shot's sound: generate, clone, or dub a track (2026-10-28)

What a shot's next render does for its sound, set in the editor (overrides.json's
top-level `sound`, beside the script's `policy:` and `audio.mode`, which it beats):

```json
{"mode": "generate" | "clone" | "dub",
 "dub": {"from": "track"} | {"from": "take", "pass": "final", "take": 2} | {"from": "dub", "take": 1}}
```

- `generate` / `clone`: the shot is compiled again with that policy when its entry has
  another (`jobs.apply_sound`).
- `dub` from `track`: the shot's window of the recorded track, as `dub_keep_foley` (an
  error for a shot with no window).
- `dub` from a `take` (either pass: a proxy's delivery can dub the final) or a `dub` track:
  that take's sound (its `_h3.wav`, else its mp4's), levelled (`audiocut.levelled`:
  `loudnorm` I -16, true peak -1.5, kept in `_cuts/` beside it), is the shot's own recording
  (`audio_file`) and the shot is compiled again as `dub_keep_foley`: H3 FL2VA anchors it,
  the LTX targets hold it, H3 Ref2VA / FastH3 Omni's Shot Loader reads it whole
  (`targets.describe` `capabilities.dubs_tracks`; any other target: that shot's error). The
  speakers' voice samples aren't needed. When the take is collected its mp4 is given the
  model's whole mix (`jobs.remux_dub`), as a generate or clone take's is, so the cut plays
  the dubbed voice.
- A take's record keeps the `sound` it was made with; one made with another sound than the
  shot's now is stale `sound`.

- A held picture (`hold`) dubs a take, a dub track or its lines too, keeping its own
  length: the sound laid as it is, from the cut. One longer than the hold is cut at its
  end, and the take's notes say so. Where it sits is the cut's to adjust (the clip's
  `audio`: offset, start, gain).

### `PUT /seriesmith/sound`
Body `{"ep", "shots": [...], "sound": {...} | null}` (null: back to the script's). A dub of a
take or a dub track is one shot's. Returns `{shots, sound}`; emits `seriesmith.episode`.

### `POST /seriesmith/hold/voice`
A held shot's lines voiced, then the picture held over them (docs/HOLD_VOICES.md). Body
`{"ep", "pass", "shot", "model"?, "confirm_chars"?, "backend"?}`.

- `model`: a voice model (`TG.voice_targets`); absent, the episode's dub-track model (H3
  Ref2VA unless the episode's voice model is another video one).
- A video model renders the shot tiny for its sound (a dub track, its voices cloned when
  every speaker has a sample, else made from their `voice` words). A step (`dub`) then sets
  the shot's sound to that track and holds it again.
- An audio model makes a take of each of the shot's lines (as `POST /lines/generate`). A
  step (`lines`) then picks those takes, sets the shot to dub its lines, and holds it again.
  A model on a provider is paid: **409** with `chars` until `confirm_chars` matches.
- **400** for a shot that isn't held or has no lines; **404** for one not in the pass.

Returns `{"voice": "dub" | "lines", "model", "queued", "errors", "skipped", "steps"}`.

`POST /seriesmith/render` does the same on its own for a held shot with lines whose sound
isn't set: it isn't held silent but voiced first. Its answer's `voiced` lists those shots
(`{shot, voice, model, queued}`), their steps in `steps`. Setting the hold's sound to anything
keeps it as set: `generate` holds it silent.

### `GET /seriesmith/dubs?ep=…&shot=…`
What the shot can be dubbed to: `{"shot", "sound", "track": {"file", "in", "out"} | null,
"dubs": [{take, status, file, target, seed, note, finished, save_notes, seconds}],
"takes": [{... , "pass"}]}` (its dub tracks, then every finished take with sound in either
pass). `GET /seriesmith/episode` gives each shot with a sound set its `sound` (the setting,
and for a dub its source's `label` and `file`).

## Phase 8 additions: retargeting a shot (contract written before building)

- **`PUT /seriesmith/override`:** `fields.target` sets a shot's video target, e.g.
  `"ltx2"`, or `null` to go back to the built target. It is **shared by both passes**,
  like `seed`. The shot's IR (`shotlist/shots.json`) is recompiled for that target at
  queue time. The target's own prompt, model, LoRA and steps defaults apply. The
  per-pass `prompt` override is ignored for a retargeted shot, because a prompt written
  for one model isn't valid for another. The response and the override view show
  `target`.
- **`POST /seriesmith/render`** takes an optional `"target"` for one run, beating the
  override.
- **`GET /seriesmith/episode`** and **`GET /seriesmith/shot`:** each shot's `target` is the one
  its next render will use: request, then override, then script, then series config.
  `built_target` is what the build compiled it for. Shot detail's `effective` also
  carries `target` and that target's `width`/`height`/`length`.
- **Takes** record the `target` they rendered with (already true since Phase 7).
- **`GET /seriesmith/targets`** is what the UI's target picker lists, video targets only.
  Model and LoRA pickers filter by the chosen target's binding widgets.

## Phase 8 as built

Everything in **Phase 8 additions** above is implemented as written. What the text left
open, and what was added:

- **`PUT /seriesmith/override`:**
  - `fields.target` must name a video target (`GET /seriesmith/targets?kind=video`), else 400.
    Setting the shot's built target, or `null`, clears the retarget.
  - Pass fields (`prompt`, `model`, `loras`, `steps`) and `seed` / `note` go to the block
    of the target the shot renders on **after** the request's `target` change, and are
    stamped against that target's entry (the retargeted one when it is retargeted). So one
    request can retarget a shot and set its LTX steps.
  - The response adds `"target"` (what the next render uses) and `"built_target"` beside
    `"override"`. Each pass's view carries `target` when the shot is retargeted.
  - A pass field on a retargeted shot whose IR no longer compiles (the build is out of date)
    answers 409.
- **`DELETE /seriesmith/override`** without `pass` also clears the retarget. The response adds
  `target` and `built_target`.
- **`POST /seriesmith/render`:**
  - `target` (a video target id or `null`) beats the override for this run; an unknown one is 400.
  - Each shot renders with its own target's workflow, resolved once per request. A target
    whose workflow can't be read no longer fails the whole request with 500: each of its
    shots is reported in `errors`, and shots on other targets still queue.
  - A shot that can't be retargeted (shots.json / the series config no longer build it:
    rebuild) is reported in `errors` with the reason. A build that is only behind (the
    series config or seriesmith changed since; the shot's script IR is the build's own) is
    retargeted as they are now, and the take's notes say so (2026-10-28: it used to refuse,
    and an update to a target's compile made every shot built before it refuse).
  - `queued` entries carry `"target"`.
  - An LTX shot's keyframes (`refs/shots/<shot>/first.png`, `last.png`, when they exist)
    are uploaded to ComfyUI's input folder as `seriesmith/<sha1>.png` (through ComfyUI's own
    `POST /upload/image`, so it works however ComfyUI is installed) before the job is queued.
  - A retargeted shot's takes on its *old* target don't count as done: `redo: false` still
    renders it on the new one.
- **`GET /seriesmith/episode`:**
  - Shots come from every target's shotlist, in script order (`shots.json`), merged with
    `cut.json` as before.
  - Each shot has `target` (the next render's: override, else build) and `built_target`.
    `override.fields` includes `"target"` when the shot is retargeted. `missing_refs` is the
    next render's (an `ltx2` shot needs none: its keyframes are optional).
  - `retarget_error` (a string) is present when the shot is retargeted but its IR can't be
    compiled for that target: rebuild the episode.
  - `length`, `seconds`, `subjects`, `audio_policy`, `size` are still the **built** entry's.
    The next render's length is in shot detail's `effective.length`.
  - A take's `stale` can also hold **`target`**: the take was rendered on another target than
    the shot's next render uses. The other reasons are judged against the entry the take's
    own target would render now.
  - Top-level `target` is the series target (`shotlist.json`'s).
- **`GET /seriesmith/shot`** adds `built_target`. `effective` adds `target`, `width`, `height`,
  `length`, and, when there is something to say, `notes` (e.g. "the prompt override was
  ignored: …", "audio clone renders as generate on LTX-2: …") and `error` (the shot can't
  be rendered on its target). `override` carries `target` when retargeted. `built` stays the
  built entry; for a retargeted shot `effective.prompt` is the new target's prompt.
- **`GET /seriesmith/targets`** adds, per target:
  - `short`: a short label ("H3", "LTX-2").
  - `capabilities`: `{policies, policy_fallback, voice_reference, subject_refs,
    keyframes, prompt ("sections" | "prose"; `minimax_h3_fl2va`: "fields"), negative_prompt, duration ("predict" | "script"),
    audio ("generate" | "none": the Wan targets make no sound)}`.
  - `template` may carry `fps: "series"` (the target renders at the series config's fps),
    `max_size` (`{long_side, pixels}`) and `size_fit: "snap"`.
  - `widgets` values are always single specs (for a param patched into several widgets,
    the first). An `ltx2` widget spec may carry `feeds` ([class, input]: which of several
    nodes of that class; [class, input, title]: feeding a node of that class with that
    title, as a prompt and a negative that both feed a CLIPTextEncode), `all` or `scale`;
    a picker only needs `class_type` and `field`.
    `ltx2` has no `steps` widget: its sampling schedule is fixed in the workflow.
- **Take sidecars** may add `built_target` (retargeted), `inputs` (`{role: name in
  ComfyUI's input folder}` of the keyframes used) and `notes` (a list of strings: audio
  fallbacks, an ignored prompt override, a `steps` value the target doesn't use). An `ltx2`
  take's `refs` lists its keyframes with `role` and `optional: true`, `sha1: null` when the
  file didn't exist.
- **Shot lengths (`dur: model`)**: `capabilities.duration` is `"predict"` (only `ltx2`: the
  model's duration head can choose the length) or `"script"`. Every take sidecar has
  `length_source`: `script` (the build's length), `estimate` (`dur: model` rendered at the
  build's estimate: the target can't predict, or the duration head isn't installed; a
  `notes` entry says which) or `predicted` (the saver's `frames` is the length; `length`
  is the estimate). A `dur: model` entry has `length_estimated: true`, and on a predicting
  target `duration_predict: {min_seconds, max_seconds}`.
- **Files:** an episode that mixes targets has `shotlist/shotlist.<target>.json` and
  `shotlist.<target>_proxy.json` beside `shotlist.json` / `shotlist_proxy.json`, each with a
  top-level `"target"`. `shotlist.json` is always the series target's, even when no shot is
  left on it.

## Continuity keyframes

A shot's first keyframe is usually the previous shot's last frame, so the cut runs on
without a jump. `ltx2` reads `shot:<shot>:first` / `last` (Phase 8), and so does
`minimax_h3_fl2va` (see its section below); `minimax_h3_ref2va` doesn't use keyframes (`GET /seriesmith/targets`: `capabilities.keyframes` is `[]`).

### `POST /seriesmith/refs/keyframe`
Cuts one frame out of a video take with ffmpeg and adds it as a new take of the shot's
keyframe ref.
```json
{"ep": "…", "pass": "proxy", "shot": "sh020", "which": "first",
 "source_shot": null, "source_take": null, "frame": null, "pick": null, "note": ""}
```
- **`which`**: `"first"` (default) or `"last"`: the keyframe written.
- **`source_shot`**: default the neighbouring shot **in the pass's cut order**
  (`cut.json` reconciled with the script, orphans skipped): the previous shot for
  `first`, the next shot for `last`.
- **`source_take`**: default the take that shot's cut entry uses, as `GET /seriesmith/episode`
  reports it in `cut.take`: its pick (a placeholder's take comes from the other pass), else
  its latest usable take. A given `source_take` is a take of `pass`.
- **`frame`**: a frame number (0-based, in decode order; negative counts from the end,
  `-1` being the last), `"first"` or `"last"`. Default `"last"` for `which: first`, `"first"`
  for `which: last`. The frame is exact: ffmpeg's `select` counts decoded frames.
- **`pick`** (added): `null` (default) picks the new take only when the keyframe has no
  live file yet (the auto-pick rule); `true` always picks it; `false` never does.
- **Returns** the ref as `GET /seriesmith/refs` lists it.
- **Events:** `seriesmith.ref` `{ref, view: null, take, status: "ok"}`, then `status: "picked"`
  if it was picked, then `seriesmith.episode`.
- **Errors:** 400 for a shot with no previous (next) shot in the cut, a bad `which` /
  `frame` / `pick`, or a frame outside the take; 404 for a shot in no build or a
  `source_take` that doesn't exist; 409 when the source shot has no usable take, or its cut
  entry names one that isn't usable (queued, failed, no mp4); 500 without ffmpeg / ffprobe
  on ComfyUI's PATH.
- **The take's sidecar** has `source: "frame"` and `source_shot`, `source_take`,
  `source_pass`, `source_frame` (the index used), `source_frames` (the take's frame count),
  `source_mp4` (relative to the episode) and `source_sha1`. `width`/`height` are the
  frame's. `GET /seriesmith/refs` shows such a take with
  `"from": {"shot", "take", "pass", "frame", "frames"}`.
- **Staleness:** video takes record each keyframe's sha1 (`refs` in the sidecar), so
  re-extracting and picking a new frame marks the takes that used the old one `ref`-stale.
  Also new: a take rendered **without** an optional keyframe (sha1 `null`) is `ref`-stale
  once that keyframe exists, because a render would now use it.
- The CLI is `seriesmith keyframe <ep> <shot> [--from-prev | --from <shot>[:take]]
  [--first | --last] [--frame N] [--proxy] [--pick | --no-pick]` (final pass unless
  `--proxy`, like the other edit commands).
- **Not yet:** there is no route to unpick or delete a ref take, so the editor has no
  "Clear" for a keyframe.

### `POST /seriesmith/frame/save` (2026-11-19)
Cuts one frame out of a shot's video take and keeps it as a picture in the episode's
`refs/stills/`, where a script's `first:` / `last:` line, an import into another shot's
keyframe, or a download can use it (`refs.save_frame`).
```json
{"ep": "…", "pass": "final", "shot": "sh2012", "take": 4, "frame": 0, "name": null}
```
- **`take`**: default the take the shot's cut entry uses, as for `/refs/keyframe`'s
  `source_take`.
- **`frame`**: a frame number (0-based, exact, as for `/refs/keyframe`; negative counts from
  the end), `"first"` (the default) or `"last"`.
- **`name`**: the file's stem, default `<shot>_tNN_f<frame>`. Anything but letters, numbers,
  `-`, `_` and `.` becomes `_`, and a folder or an extension is dropped: it is always a PNG
  in `refs/stills/`. A file of that name with other bytes is kept and the new one numbered
  after it (`-2`, `-3`); the same bytes are reused.
- **Returns** `{"path"` (from the episode, for `GET /seriesmith/file`), `"name", "shot",
  "take", "pass", "frame"` (the index used), `"frames", "width", "height", "reused"}`.
- **Errors:** 400 for a bad `frame` or `name`, or a frame outside the take; 404 for a shot
  in no build or a `take` that doesn't exist; 409 when the shot has no usable take; 500
  without ffmpeg / ffprobe.

## The `ltx2_ingredients` target (as built)

A third video target: LTX-2.3 with the IC-LoRA "ingredients", which keeps characters,
props and the set looking like their refs. Nothing new in the routes; what the existing
ones now show:

- **`GET /seriesmith/targets`** lists it: `label` "LTX-2.3 ingredients (character/plate refs)",
  `short` "LTX+refs". `capabilities` gains `reference_sheet` (true only here), and
  `subject_refs` is true for it. `template`: `fps: 24`, `frames: {step: 8, base: 121, max:
  121}` (every shot is 121 frames), `size_multiple: 32`. Presets: final 768×448, proxy
  768×448, both `ltx-2.3-22b-distilled-fp8.safetensors` + `ltx-2.3-22b-ic-lora-ingredients-0.9`
  at 1.0, 8 steps, text encoder `gemma_3_12B_it_fp4_mixed`. Its widgets include `steps`
  (the template's KSampler), and `model` is patched into all three loaders that read the
  checkpoint.
- **Shotlist entries** carry `panels`: the reference sheet, in order, each
  `{"subject", "kind", "path", "view"?: "body" | "face"}` or `{"location", "kind": "plate",
  "path"}`. `prompt` is `"Reference sheet: …\n\nGenerated video: …"` (a shot with no panels:
  plain LTX-2 prose).
- **`missing_refs`** (episode listing, render `skipped`) lists the panels' files that
  aren't on disk, with slots `"sheet panel N"` and `subject` or `location`. They block the
  shot like H3's pictures. `allow_missing_refs: true` recompiles the shot without them
  (`missing_mode: "recompiled"`): they leave the sheet and the `Reference sheet:` half, and
  a shot left with none renders text-only (the take's `notes` say so).
- **Queueing** (`POST /seriesmith/render`, `render`): before the take is reserved, the sheet
  is composed from the live ref files at the render size (no text, one panel per element
  tiling the sheet with thin black lines between them; `seriesmith/helpers/refsheet.py`, run
  as a subprocess of the running Python, which needs PIL: ComfyUI's has it) and uploaded
  as `seriesmith/<sha1>.png`.
  Composing fails clearly when PIL is missing; the shot is reported in `errors`.
- **Take files and sidecar:** the sheet is kept as `<shot>_tNN_refsheet.png` beside the
  mp4. The sidecar's `refs` lists each panel's file with its `sha1` (so re-picking a view
  makes the take `ref`-stale) and then the sheet itself (`slot: "reference sheet"`,
  `role: "sheet"`, its path in the take folder and `sha1`); `inputs` is
  `{"sheet": "seriesmith/<sha1>.png"}`. When a LoRA list from a script line or profile didn't
  name the IC-LoRA, it is put back first and `notes` says so.

## The `minimax_h3_fl2va` target (as built)

A fourth video target: MiniMax H3 first/last-frame to video + audio, on ComfyUI's H3
image-to-video template (`MiniMaxH3ImageToVideo`; with no keyframe it is text-to-video).
Nothing new in the routes; what the existing ones now show:

- **`GET /seriesmith/targets`** lists it: `label` "MiniMax H3 FL2VA (first/last frames)",
  `short` "H3 FL2V". `capabilities`: `keyframes: ["first", "last"]`, `policies:
  ["generate", "dub", "dub_keep_foley"]`, `policy_fallback: "generate"` (clone),
  `subject_refs` / `voice_reference` / `negative_prompt` false, `prompt: "fields"`.
  `template` is H3's (`fps: 24`, `frames: {step: 17, base: 5, max: 3592}`,
  `size_multiple: 32`); the build warns past the model's trained 362 frames. Presets: final
  1344×768, `minimax_h3_fl2va_pruned_int8_convrot` + `minimax_h3_fl2v_turbo_8step_v1.0` at
  8 steps (`res_multistep`); proxy 896×512, the 4-step lightx2v v0.1 LoRA at 4 steps
  (`euler`). `widgets` add `sampler` (KSamplerSelect) and have `steps` (BasicScheduler).
- **Shotlist entries** are like `ltx2`'s: `keyframes` `{first, last}` (the conventional
  paths), no `panels`, no `negative`; `audio_intent` / `audio_note` on a clone shot. The
  `prompt` is H3's base-mode format: `integrated_multimodal_description: [Shot 1] …`,
  `overall_soundscape: …`, `non_diegetic_music: …`, with no `<Picture N>` (subjects in
  words).
- **Keyframes** come from continuity (`POST /seriesmith/refs/keyframe`) or an import, and are
  optional. At queue time the prompt gets H3's alignment line for the frames the render
  has, first line then a blank line: first only "For the target video, at 0.00 seconds
  into the target video, <Picture 1> (from [Shot 1]) is fully referenced."; first and last
  "How the reference pictures align with the target video — Picture 1 (from Shot 1) aligns
  with the 0.00-second mark …; Picture 2 (from Shot 1) aligns with the S.SS-second mark …";
  last only the same with `<Picture 1>` at S.SS. The take's frozen shotlist has that
  prompt; `effective.prompt` in `GET /seriesmith/shot` is the built one.
- **Dub:** a `dub` / `dub_keep_foley` shot's `refs` add `slot: "dialogue recording"` (the
  series config's `audio.track`, or the shot's `audio_file`; `kind: "audio"`, required,
  so a missing file blocks it; rendering anyway recompiles it as `generate`). At queue time
  its `audio_in`–`audio_out` slice is cut (stdlib `wave`; ffmpeg for other formats; mono
  made stereo), uploaded as `seriesmith/<sha1>.wav`, anchored at frame 0 by a
  `MiniMaxH3AddGuide`, and kept as `<shot>_tNN_dub.wav` (`slot: "dialogue slice"`, `role:
  "audio"`). The sidecar's `inputs` then has `audio` beside `first` / `last`.

## Model families

Each target declares the model family every model setting must be (`target.json`
`models`: `{"<param>": {"family", "patterns"}}`, for `model`, `text_encoder`, `video_vae`,
`audio_vae`, `upscaler`, `duration_head` and, on two-stage targets, `model_high` /
`model_low`). A file passes by name (case-insensitive globs, plus the series config's
`model_families`), else by its safetensors header (`targets/modelid.py`: tensor names and
key shapes, `model_version` / other metadata; the weights are never read). Header results
are cached by (path, size, mtime) in `<ComfyUI user dir>/default/seriesmith/modelid_cache.json`.

### `GET /seriesmith/targets`: `models`
Each target has `"models": {"<param>": {"family", "label", "patterns", "folder"}}`, e.g.
`ltx2`'s `"model": {"family": "ltx2.5", "label": "LTX 2.5", "patterns": ["ltx-2.5*",
"*ltx*2.5*", "*ltx*2_5*"], "folder": "diffusion_models"}`. `{}` for a target that declares
none.

### `GET /seriesmith/models?target=ltx2&param=model[&ep=…][&backend=…][&shot=…]`
One model param's files, as ComfyUI lists them (`folder_paths.get_filename_list` of the
param's folder), each checked against the family:
```json
{"target": "ltx2", "param": "model", "family": "ltx2.5", "label": "LTX 2.5",
 "patterns": ["ltx-2.5*", "*ltx*2.5*", "*ltx*2_5*"], "folder": "diffusion_models",
 "class_type": "UNETLoader", "field": "unet_name", "fingerprint": true,
 "files": [
  {"name": "ltx-2.5-22b-distilled-transformer-comfy-int8-convrot.safetensors",
   "match": "name", "mismatch": false, "family": "ltx2.5", "label": "LTX 2.5",
   "confidence": "name", "detail": ""},
  {"name": "wan2.2_i2v_low_noise_14B_fp8_scaled.safetensors", "match": "other",
   "mismatch": true, "family": "wan2.2-i2v-14b-low", "label": "Wan 2.2 I2V 14B low-noise",
   "confidence": "name", "base": "wan2.2-i2v-14b",
   "detail": "wan2.2_i2v_low_noise_14B_fp8_scaled is Wan 2.2 I2V 14B low-noise (tensors + name), but this LTX-2 target's model must be LTX 2.5"},
  {"name": "z_image_turbo_bf16.safetensors", "match": "other", "mismatch": false,
   "family": null, "label": "", "confidence": "unknown", "detail": "…"}]}
```
- `match` is `name` (named like the family; nothing read), `fingerprint` (the header says
  it is the family, or a parent family the header can't narrow, e.g. an H3 merge named
  neither Ref2VA nor FL2VA) or `other`. `files` lists `name`, then `fingerprint`, then
  `other`, each group in ComfyUI's order.
- `mismatch: true`: the header says another family. A render with that file is skipped
  unless the request says `allow_model_mismatch`.
- `confidence` is how the family was found: `metadata`, `tensors`, `name` (the header's
  family narrowed to a variant by the name; `base` is the header's family) or `unknown`.
- `fingerprint: false`: the server couldn't resolve model paths, so only names were checked.
- Headers are read only for files whose name doesn't match, then cached; the handler runs
  off the event loop like every route.
- `param` defaults to `model`. A target that declares no family for the param, or an
  unknown target, answers 400. `ep` (optional, inside a root) adds that series config's
  `model_families` patterns.
- **Where the files are** (2026-10-18): `backend` names whose list it is. A Comfy Cloud
  backend (`cloud`) answers with Cloud's own files, and any the account imported (its
  loader's choices in Cloud's `/api/object_info`), checked by name only
  (`fingerprint: false`). Without `backend`, the episode's decides (`ep`; `shot` for a
  shot's own: overrides, then the series config's `series.backend`, as a render picks
  one). The answer says which: `"backend": "local"` or the Cloud backend's name. Asked
  for a Cloud backend this server hasn't (no Comfy API key): 409; Cloud not answering: 502.

### `POST /seriesmith/render`: `allow_model_mismatch`
- Before a take is reserved, every model file the job loads is checked
  (`jobs.check_models`; paths through ComfyUI's `folder_paths`):
  - name match: nothing to say;
  - no name match, the header says the family: renders, with a note in the sidecar's `notes`;
  - unknown header, or not found: renders, with a note;
  - **another family**: the shot is skipped, `{"shot", "reason": "model mismatch: …
    (pass allow_model_mismatch: true to render anyway)", "model_mismatch": [check, …]}` in
    `skipped`. A check is `{"param", "file", "family", "label", "patterns", "match",
    "found", "message", "block"}`.
- `allow_model_mismatch: true` (a bool; anything else is 400) renders it anyway; the
  sidecar's `notes` say "model mismatch, rendered anyway: …".
- The CLI does the same (`render --allow-model-mismatch`), finding files under
  `$COMFYUI_PATH/models` and caching in the temp folder; without `$COMFYUI_PATH` it checks
  names only, and a name that doesn't match is a note. `--dry-run --check-nodes` lists
  every check.

### The editor
The model picker lists the files of the target's family first, then an "Other files
(unverified)" group. Picking one of those shows the file's `detail`. When it is a
`mismatch`, the redo dialog offers "Render anyway (model mismatch)", which sends
`allow_model_mismatch: true`. A render that skips a shot for a mismatch shows a warning
toast with the reason. A server without `/seriesmith/models` keeps the flat list.

## The Wan 2.2 targets (as built)

Three more video targets, all silent: `wan22_i2v`, `wan22_ti2v`, `wan22_vace`. What the
existing routes now show:

- **`GET /seriesmith/targets`** lists them: `label` "Wan 2.2 14B I2V" / "Wan 2.2 5B TI2V" /
  "Wan 2.2 14B VACE (refs)", `short` "Wan I2V" / "Wan 5B" / "Wan+refs". `capabilities`:
  `audio: "none"`, `policies: ["silent"]`, `policy_fallback: "silent"`, `prompt: "prose"`,
  `negative_prompt: true`, `keyframes` `["first", "last"]` (I2V, VACE) or `["first"]` (5B),
  `subject_refs` true only for VACE. `template`: 14B `fps: 16.0`, `frames: {step: 4, base: 5,
  max: 161}`, `size_multiple: 16`; 5B `fps: 24.0`, `max: 241`, `size_multiple: 32`; all
  `size_fit: "snap"` under 720p. Presets: I2V final 1280×720 / proxy 832×480, 4 steps with
  the lightx2v LoRA pair; 5B final 1280×704 / proxy 832×480, 20 / 12 steps; VACE final
  1280×720 / proxy 832×480, 20 / 10 steps at cfg 3.5. `widgets` add `model_low` (the 14B's
  low noise model), `cfg`, `sampler`, `shift` (and VACE's `vace_strength`); `loras` is the
  high noise stage's spec (a 14B binding has one LoRA chain per stage: `stage` routes a
  LoRA, else its name's `high_noise` / `low_noise`, else both).
- **Shotlist entries** are like `ltx2`'s (`keyframes`, `negative`, a prose `prompt` with
  no sound and the lines as silent acting), with `audio_policy: "silent"` and
  `audio_intent` / `audio_note` on every shot; VACE entries add `panels` (the subjects, as
  `ltx2_ingredients`', without the plate). A shotlist's `defaults` carry `model_low`,
  `loras` (the 14B I2V preset's per-stage list, used when no `lora` names one), `cfg`,
  `split` (the fraction of the steps the high noise model samples) and the rest.
- **`missing_refs`** entries may carry `anyway: false` and `why`: the shot can't render
  without that ref even with `allow_missing_refs: true`. That is `wan22_i2v`'s first frame:
  `{"slot": "first frame", "kind": "image", "path": "refs/shots/sh050/first.png",
  "anyway": false, "why": "Wan 14B I2V needs a first frame: generate one or use continuity
  (or import one), or retarget to wan22_ti2v"}` (Phase 8.5 wording). **`POST /seriesmith/render`** skips such a shot either way,
  with `why` as its `reason`. The editor shows `why` and offers no render-anyway for it.
- **VACE's reference image** is composed when the shot is queued, like the ingredients
  sheet but on white (one panel per subject), uploaded as `seriesmith/<sha1>.png`, and kept as
  `<shot>_tNN_reference.png` (`slot: "reference image"`, `role: "reference"`); its panels'
  files are required refs (`slot: "reference panel N"`). Keyframes become VACE control
  frames.
- **Take sidecars** now carry `fps` on every take (the queuer writes it; the saver writes
  it too once ComfyUI has reloaded the node pack). Wan takes are mute mp4s at their
  target's fps (16 for 14B), with a `notes` entry saying the audio renders silent.
- **`assemble`** (and the `assemble` route) convert every clip to the episode's fps (the
  series config's `series.fps`) with ffmpeg's `fps` filter, timing each converted clip by
  its duration on the cut's running clock, lay silence under mute clips, and scale any clip
  of another size to the cut's.

## Readiness, requirement tiers, and the episode target (contract written before building, 2026-09-19)

### Requirement tiers (`target.json`)
Each model param in a target's `models` block gets a `tier`:

| tier | examples | if no matching file is installed |
|---|---|---|
| `required` | the diffusion model, text encoder, VAEs | the target is **not ready**: its shots are blocked before a take is reserved, naming the file and where to get it |
| `accelerator` | turbo / distilled LoRAs | the job falls back to the pass's **`base`** preset (`presets.<pass>.base`: `steps`, `cfg`, `sampler`, `loras: []`, … in the target's own terms). It is slower but works, and the take notes it. |
| `optional` | LTX duration head, voice ID-LoRA | only that feature is off (e.g. `dur: model` uses the estimate); the take notes it |

An unmarked param is `required`. A target may also declare `nodes` it needs beyond its
workflow's own classes.

### Resolving files by family
At queue time each model param resolves to an **installed** file:
1. the preset's exact file, if installed;
2. otherwise the best installed file of the same family (`targets/modelid.py`): a name match beats a fingerprint match; within a tie, prefer the same precision as the preset (fp8 / int8 / bf16 / fp16), then the shortest name.

A spec with `prefer` (globs, best first: H3's video VAE, Drama 3's model) ranks every installed
file of the family instead, the preset's among them; the series config's `model_families`
patterns for the family rank before the target's. A latent upscale (its record's `video_vae`)
and the face pass choose H3's video VAE the same way.

The sidecar records `resolved: {param: {"want", "using", "how": "exact" | "family" | "base" | "off"}}`.
`want` / `using` are a file name, except for the `loras` param, where both are **lists** of names.
`render --dry-run --check-nodes` prints the same resolution.

### Downloads (`target.json` `downloads`)
`{"<file name>": {"folder": "diffusion_models", "url": "…" | null, "source": "…"}}`. A
URL is only given when it comes from a trustworthy record: a ComfyUI template's embedded
`properties.models` entry, or ComfyUI-Manager's model list. Otherwise `url` is null and
`source` says what to search for. Never guess a URL.

### `GET /seriesmith/targets?ready=1`
Each target gains `readiness` (cached briefly; computed off the event loop from
`/object_info` and the model folders):
```json
{"status": "ready" | "degraded" | "not_ready" | "unknown",
 "missing": [{"param": "loras", "tier": "accelerator", "want": "…safetensors",
              "family": "…", "folder": "loras", "url": "…" | null, "source": "…"}],
 "resolved": {"model": {"want": "…", "using": "…", "how": "exact" | "family"}},
 "features_off": ["dur: model (duration head)"],
 "nodes_missing": ["LTXVDurationPredictor"]}
```
- `degraded`: only accelerators or optional files are missing.
- `unknown`: ComfyUI didn't answer.

### `seriesmith targets [<episode>] [--json]`
The same readiness as a table: status, what's missing, the folder, and the URL when known.

### The episode target
- **`overrides.json`** gains a top-level `"episode": {"target": "<id>"}`. It is the episode's default for every shot that has no target of its own (script `target:`, a profile's target, or a shot override). Precedence: request → shot override → shot/sequence script line or profile → **episode override** → `series.target` → this machine's default (`targets.machine_default`: Settings' choice, else the first installed by `default_rank`, else `minimax_h3_ref2va`). Shots whose resolved target differs from what the build compiled are compiled at queue time, as a retarget is.
- **`PUT /seriesmith/episode-target`**, body `{ep, target: "<id>" | null}`. `null` clears it. Returns the episode's target info and emits `seriesmith.episode`.
- **`GET /seriesmith/episode`** gains:
  - `target`: the episode default now in force;
  - `target_source`: `"editor"` | `"series"` | `"default"`;
  - `series_target`;
  - per shot, `target` (already present) and `target_source`: `"request"` | `"override"` | `"script"` | `"episode"`.
- **`series.json` is never written by the editor.** The UI offers a copyable `"target": "<id>"` snippet for `series.series` to make the choice permanent.

### As built: where the build departs from the contract above

Everything above is implemented. Each point here is marked **[differs]** (the contract
said otherwise), **[added]** (the contract said nothing) or **[settled]** (the contract
left it open).

- **[added] `target.json`**: `models.<param>` may also carry `keep` (regexes whose captured
  word a substitute must share with the wanted file: a LoRA's step count, a Wan noise
  stage, LTX's `distilled` / `dev`), `exclude` (globs a substitute must not match: the H3
  SLA LoRAs), `default` (the file the workflow loads when nothing names one: H3 Ref2VA's
  text encoder and VAEs, krea2's) and `feature` (what an optional file switches on).
  `loras` is a models param (family + tier) on H3 Ref2VA / FL2VA, Wan 14B I2V and
  ingredients. `nodes` is `{class: {"tier", "feature"}}` or a list of required classes.
- **[settled] Tiers**: the accelerators are the H3 turbo LoRAs, the Wan I2V lightx2v pair
  and **the ingredients target's `model`** (the distilled LTX 2.3 checkpoint): its `base`
  names the dev checkpoint, which is then required. The LoRA in a pass's own `lora` slot
  (the preset's, or the series config's pass block's) counts as that target's
  accelerator even when it isn't named like the family (it then resolves exactly or falls
  back to the base). A LoRA from a profile or shot line that isn't installed is required.
- **[settled] Resolving by family**: a substitute must share the `keep` words and match no
  `exclude`; headers are read only when no name matches and the family has a header
  signature (not LoRAs); a header naming only a parent family (an H3 file named neither
  Ref2VA nor FL2VA) is not picked. A file listed in a subfolder of the models folder
  (`LTX-2.3\x.safetensors`) is the exact file. A folder ComfyUI can't list leaves its
  params unresolved, as before.
- **[added] Sidecar**: `resolved.loras` is `{"want": [names], "using": [names], "how",
  "tier"}` (lists); `resolved.<param>.tier`; `"base": true` on a take rendered with the
  base preset (whose `notes` say so). The base's LoRA loaders are removed from the graph
  (at strength 0 ComfyUI would still load the missing file). A `steps` value set for the
  shot (request or override) is kept over the base's, with a note. The frozen shotlist
  carries the base's values (`sampler`, `cfg`, ...) and any substitute file.
- **[settled] A missing required file** (`POST /seriesmith/render`): the shot is in `skipped`
  with `reason` ("model files not installed: text_encoder … is not installed
  (models/text_encoders; download https://…)"), `target`, and `missing_files`: `[{param,
  tier, want, family, folder, url, source}]`. No take is reserved. The CLI says the same
  (`render`: "blocked (model files not installed)"); a job's action is `missing_files`.
- **[added] `GET /seriesmith/targets`** (with or without `ready`): `models.<param>` adds `tier`
  (and `feature`), `presets.<pass>` adds `base`, and each target adds `downloads` (all
  static data from `target.json`). `ready` must be `1` / `0` (or `true` / `false`), else
  400; it combines with `kind`.
- **[added] `readiness`**: `missing[]` entries add `label` (the family's) and `passes`
  (which passes miss the file); an optional one always has `feature`, the same words as
  its `features_off` entry. `resolved` is the final pass's; `by_pass` has each pass's.
  `how` can also be `base` and `off`. An `unknown` readiness has `error`. An optional
  **node** missing (LTX's `LTXVDurationPredictor`) puts its feature in `features_off`
  and the class in `nodes_missing`, with no `missing[]` file entry. The node classes are
  the workflow's as a job keeps them (saver in place, widgets patched, pruned) plus the
  loader, the saver and `nodes`. The cache is per ComfyUI address; an unanswered
  `/object_info` isn't cached.
- **[added] `seriesmith targets [<episode>] [--json] [--kind video|image] [--comfy URL]`**: exit
  1 when ComfyUI doesn't answer. Headers are read for substitutes only with
  `$COMFYUI_PATH` set. With an episode: its series config's pass blocks and
  `model_families` apply, and its episode target is marked.
- **[differs] `overrides.json` `episode`**: before, it was the episode's name (a string).
  Setting a target makes it `{"id": "<the name>", "target": "<id>"}`; clearing it puts the
  plain name back. A string `episode` means no episode target.
- **[settled] Pinning a shot to its built target**: `PUT /seriesmith/override` with
  `fields.target` equal to the built target clears the shot's retarget only while no
  episode target is set. With one, it is kept as the shot's own target
  (`target_source: "override"`); `null` clears it. The CLI's `--target built` does the
  same; `--target none` clears.
- **[differs] `target_source`** (per shot in `GET /seriesmith/episode`, and in `GET /seriesmith/shot`,
  which also has it now): besides request / override / script / episode, a shot on the
  series default is `"series"` (the series config names `series.target`) or `"default"`.
  "script" is judged from `shotlist/shots.json` and the series config's profiles (a
  `target:` line or a profile's target on the shot or its sequence); without a current
  shots.json, a built target other than the series config's counts as the script's.
- **[differs] `GET /seriesmith/episode` top-level `target`** is the episode default in force
  (the editor's, else `series.target`, else the default). It was `shotlist.json`'s target;
  the two are the same unless an episode target is set. `series_target` is `null` when the
  series config names none.
- **[settled] `PUT /seriesmith/episode-target`** returns `{target, target_source,
  series_target}` (the status fields). 400 for a target that isn't a video target, or a
  body without `target`; 404 for an episode with no build. CLI: `seriesmith override <ep>
  --episode-target <id>`; `built` (or `none` / `series`) clears it.

## Phase 8.5: refs, image targets, keyframes as needed refs, negatives (contract written before building, 2026-09-19)

### Image targets
- `seriesmith/targets/image/<id>/`, alongside `krea2`, built from the user's saved workflows:
  - `z_image_turbo`: fast text-to-image;
  - `flux2_klein`: text-to-image, **and** `flux2_klein_edit`: image edit with reference images;
  - `flux_kontext`: edit, one reference;
  - optionally an Illustrious/SDXL text-to-image target.
- Each has presets, `models` tiers, downloads and readiness, like the video targets.
- `capabilities`: `{"mode": "t2i" | "edit", "max_refs": N}`.
- **Series defaults:** the series config's `refs` block, `{"target": "<image id>", "keyframe_target": "<image id>"}`.
  - The defaults are `krea2` and the first of `qwen_image_21` and `flux2_klein_edit` that is ready (else the refs `target`).
  - A per-ref override lives in `refs/_overrides.json` as `target`.
  - A generate request's `target` beats both.
- **`GET /seriesmith/targets?kind=image&ready=1`** lists them, as for video.

### Keyframes as needed refs
- **The build decides which shots need keyframes**, from each shot's resolved video target:
  - `capabilities.keyframes` says a target reads them;
  - `requires_first` (Wan 14B I2V) makes the first keyframe required.
- **Optional script lines** on a shot, or a sequence (as its default):
  - `first:` / `last:` with `continuity | generate | import | none`, or a path;
  - `none` means "don't use one", even when the target could.
- **`GET /seriesmith/refs`** lists keyframe refs for every shot that needs one, or whose script asks for one, even before any take exists. Each carries:
  - `need: "required" | "optional"`;
  - `method`: the script's (a `continuous: first` shot's first is `continuity`), else `generate`;
  - `shot`, `which`, and the `target` that will read it.
  
  The Refs tab's "this episode" filter includes them; "missing" includes only required ones plus any whose script asks.
- **`POST /seriesmith/refs/generate` on a keyframe ref** makes a still with the keyframe image target:
  - **Prompt:** from the shot's IR, with the look, the location description, the subjects' designs, and the action at that moment ("first": how the shot opens; "last": how it ends).
  - **Edit targets** also receive reference images: the picked character views (face or body by shot size) and the plate, up to `max_refs`.
  - **Size:** the shot's render size for its target and pass.
- **`method: continuity`** means "Generate missing" (and the CLI) call `keyframe_from_take` instead, when the previous shot has a usable take; otherwise it falls back to `generate`.
- **`DELETE /seriesmith/refs/pick?ep=…&ref=…[&view=…]` unpicks a ref:**
  - its live file is removed (the take stays);
  - for a keyframe this is **Clear**, and the shot no longer uses a keyframe;
  - for series refs it's allowed, but the UI warns.
  
  It emits `seriesmith.ref` with status `cleared`, then `seriesmith.episode`.

### Negatives
Any target (video or image) with a `negative` param takes, in order: the request's
`negative`, then the shot's `negative` override, then the episode's `negative.txt`, then
the series config's `negative`, then the target preset's.
- The take records `negative_source`.
- H3 targets have no negative param and are unaffected.
- `kreagen --negative-file` still beats everything for its run.
- The negative still has no effect at cfg ≤ 1 (turbo); the take notes that.

### Inspector: the refs a shot uses
**`GET /seriesmith/shot`** gains `refs_used`: `[{id, kind, role ("subject" | "plate" | "first" | "last" | "reference_sheet"), path, exists, need, thumb}]` for the shot's current target. A take's detail gains `reference_image`: the refsheet or VACE reference that the take rendered with, if kept.

### Small items
- **An estimated length** (`dur: model` before a take exists): episode shots carry `length_estimated: true`, and the UI marks them "≈".
- **Wan's `model_low`** gets a picker, like `model`: `GET /seriesmith/models?param=model_low`, and the override field `model_low`.

### Phase 8.5 as built

Everything above is implemented. Each point is marked **[differs]** (the contract said
otherwise), **[added]** (the contract said nothing; the UI agent's ten follow-up points are
here too) or **[settled]** (the contract left it open).

**Image targets**
- **[settled]** Built: `z_image_turbo` (saved `z-image-turbo-t2i.json`), `flux2_klein`
  (`image_flux2_text_to_image_9b.json`), `flux2_klein_edit`
  (`image_flux2_klein_9b_kv_image_edit.json`: its models are installed; the `_9b_base` edit
  needs `flux-2-klein-base-9b-fp8`, which isn't), `flux_kontext`
  (`flux_kontext_image_base.json`, trimmed to the branch its SaveImage reads). No
  Illustrious/SDXL target: the only SDXL workflow (`sdxl_simple_example.json`) is a
  base+refiner img2img canvas. Repo copies are API graphs with titled nodes, known by
  `h3pipe_*.json` names so a canvas can't leak in; the saved canvases' LoRA loaders are left
  out. Each passes `check_graph` against `tests/fixtures/workflows/object_info_image.json`
  (trimmed from the live `/object_info`).
- **[added]** `GET /seriesmith/targets` image entries: `capabilities` `{mode, max_refs,
  negative_prompt}` (krea2, Z-Image, Klein `t2i`/0; Klein edit `edit`/4; Kontext `edit`/1).
  Video entries add `capabilities.requires_first` (true only for `wan22_i2v`).
- **[settled]** Klein and Klein edit: the model is an **accelerator** (the installed
  distilled KV model, 4 steps, cfg 1); `base` is the base 9B at 20 steps, cfg 5 (the saved
  workflows' own). Z-Image and Kontext: all required. Families from the installed files'
  headers: `z-image` (Turbo by name), `flux2-klein-9b`, `flux1` (`-dev` / `-schnell` by
  tensors; `flux1-kontext-dev` by name under dev), `qwen3-4b`, `qwen3-8b`, `qwen3vl-4b`,
  `clip-l`, `t5-xxl`, `flux1-vae`, `flux2-vae`. Files resolve by family at queue time
  (`refs.resolve_job_models`, the video code); a missing required file is an `errors[]`
  entry with `missing_files`.
- **[added]** Reference images reach an edit graph through a chain titled "Reference 1 ..."
  that graph code repeats per image (or cuts out with none); each is uploaded as
  `seriesmith/<sha1>.png`. A character with no picked view gets that panel cut out of its live
  sheet (`h3_refsheet.py`, PIL).
- **[added] Image defaults.** `GET /seriesmith/refs` returns `{"refs": [...], "defaults":
  {"target", "target_source", "keyframe_target", "keyframe_target_source", "edit_target",
  "edit_target_person", "edit_target_source", "turn_target", "turn_target_source", "ambience_target",
  "ambience_target_source", ...}}` (the voice and dub defaults below), sources `"editor"` |
  `"series"` | `"default"` (`ambience_target` is the series config's `refs.ambience_target`
  or the default, never the editor's); an editor choice of the same model the series config's `refs`
  block names is `"series"`). **`PUT /seriesmith/refs/defaults`** `{ep, target?,
  keyframe_target?, edit_target?, turn_target?}` (null clears; a key left out is kept)
  stores `overrides.json` `episode.refs_target` / `episode.keyframe_target` /
  `episode.edit_target` / `episode.turn_target` beside the video `episode.target` and
  returns `{"defaults": ...}`; 400 for a non-image target, an `edit_target` that can't edit
  a picture, or a body with none of the keys.
- **[added 2026-11] The Edits model.** `edit_target` is the image target an edit of a
  picture uses (Edit, Relight, a frame's cut-out, a Turn without Qwen 2.1 + angles): the
  editor's episode choice, else the series config's `refs.edit_target` (an image target
  with `mode: "edit"` and `max_refs` >= 1, else the series config is refused), else
  `qwen_image_21` when it's ready, then `flux3_klein`, then the first of `keyframe_target`
  and `target` that can edit (`null` when neither can). `edit_target_person` is what a
  character's edit uses: the same choice when one is made, else `flux3_klein` when it's
  ready, then `qwen_image_21`, then the same fallback. An edit with no `target`
  (`refs.edit_target_for`) takes the ref's own model if it can edit, then
  `edit_target_person` for a character, then `edit_target`, then the keyframe model, then
  the refs model. Promote moves an episode's
  `edit_target` to `refs.edit_target`. `turn_target` (`turn_target_source`) is Turn's,
  set the same ways (an image target that can edit; `null`: automatic); promote moves it
  to `refs.turn_target`.
  Precedence: request, then the ref's override (`target` in `refs/_overrides.json`, now a
  `PUT /seriesmith/refs/override` field), then the episode's, then the series config's `refs`,
  then built-in. "Ready" for a built-in keyframe default means every required file of
  that target is among ComfyUI's model lists.
- **[added]** Each ref's `effective.target` is the image target a generate would use (a
  character's top-level `effective` is `{target}`; each view's has the rest). Ref-take
  sidecars add `target`, `negative`, `negative_source`, `values`, `resolved`, `notes`, and
  for a keyframe `references` (`[{role, subject|location, name, kind, view?, crop?, path,
  sha1}]`), `inputs`, `render_width`, `render_height`, `video_target`.
- **[added]** `POST /seriesmith/refs/generate` takes `target`, `negative` and `pass` (a
  keyframe's size: default `final`, the larger; the file serves both passes). `queued[]`
  entries carry `target`.

**Keyframes as needed refs**
- **[settled]** Script lines `first:` / `last:` on a shot or a `#` header; IR `first` /
  `last` on shots and sequences, omitted when unset. `none` removes an optional keyframe
  from the built entry's `keyframes` (a required one stays: the shot stays blocked).
- **[settled, changed 2026-10-09]** `method` is `continuity` only for the **first** frame of
  a `continuous: first` shot (docs/CONTINUOUS.md: the shot says it continues; it no longer
  follows from having a previous shot); else `generate`. A path in the script is
  `method: "import"` with `import_path`.
- **[added]** Keyframe refs carry `shot`, `which`, `need`, `method`, `target` (the video
  target), `requested` (the script asks for one), `script` (the raw line), `reads` (whether
  the target reads that end), `import_path`, `cleared`, and with an edit keyframe target
  `edit_refs: [{id, role, view?, crop?, path}]` (exactly what a generate feeds, after
  `max_refs`). Needed keyframes list before any take exists; ones that only exist (a take,
  a live file) list as before, with `need: null`.
- **[differs] Size:** the shot's render size for its target and pass, **scaled up** (same
  aspect, multiples of 16) to the image target's `template.min_pixels` (786432 for the new
  targets; krea2 has none, so exact): a 640x352 proxy frame is generated at 1200x656. Every
  video target scales a keyframe to its frame. The sidecar records both sizes and a note.
- **[settled] Prompt** (`seriesmith/targets/image/common.py keyframe_prompt`): an edit target's
  references named first ("Image 1 is Bolt: draw this character exactly as in image 1 ...",
  "Image 2 is the background plate: ..."); then "The first/last frame of a <size> of
  <location description>, one still picture. Drawn as <look>." and each subject's design;
  then the moment: first = the action's first sentence "at the very start of the action"
  (the rest in parentheses, "not yet shown"); last = its last sentence "after the action is
  over, ... completed". Speakers are "about to speak" / "have just spoken"; no dialogue
  text; "No text, captions, speech bubbles or borders."
- **[added] Reference choice:** characters (script order), then props and vehicles, then the
  plate, each only when its file exists; a character gives `04_face` on a single-subject
  `close`/`cu` shot, else `01_threequarter`: its picked take of that view, else that panel
  of its live sheet.
- **[settled] "Generate missing"** in the CLI: `seriesmith keyframe <ep> --missing [--proxy]
  [--dry-run] [--target T]` fills required keyframes and any the script asks for, not live
  and not cleared: continuity (`keyframe_from_take`) when the previous shot has a usable take
  in the pass's cut, else a still; a script path is imported and picked. `seriesmith keyframe <ep>
  <shot> --generate [--first|--last] [--target T] [--pick|--no-pick] [--dry-run]` makes one
  still. No new route: the UI calls `/refs/keyframe` and falls back to `/refs/generate` on
  409 / 400.

**Clear**
- **[added]** `DELETE /seriesmith/refs/pick` returns the ref as `/seriesmith/refs` lists it;
  `seriesmith.ref` carries the take that was picked (null if none). 400 for a voice.
  `_picks.json` records `"cleared": "<time>"` on the ref (on a character's view,
  `views.<view> = {"cleared"}`, and the stitched sheet is removed); auto-pick (`GET
  /seriesmith/refs`, and `keyframe_from_take` with `pick: null`) skips a cleared ref until
  anything is picked. Every ref and view in the listing carries `cleared`.
- **[added] CLI:** `seriesmith keyframe <ep> <shot> --clear [--first|--last]`; `kreagen --clear
  REF[:VIEW]` (repeatable) for series refs.

**Negatives**
- **[differs] `negative_source` values:** `"request"` | `"override"` | `"negative.txt"` |
  `"series"` | `"preset"` | `"none"` (a target without a negative param: H3, Klein edit).
  `kreagen --negative-file` records `"request"`. The series config's is a top-level
  `"negative": "..."`.
- **[added]** The shot override field `negative` is per pass (like `prompt`; `""` is an
  explicit empty negative, null clears); `POST /seriesmith/render` takes `negative` for one run.
  Video sidecars on a negative-taking target record `negative_source`; a non-preset negative
  lands in the frozen shotlist and, at cfg <= 1, adds a note. Wan's "Negative prompt"
  `CLIPTextEncode` feeds `WanImageToVideo.negative` (checked).
- **[added]** `GET /seriesmith/shot` `effective` adds `negative` (null for `none`) and
  `negative_source`, and `model_low` on a two-stage target.

**Inspector and small items**
- **[settled] `refs_used`** entries also carry `slot`; `role` can also be `"voice"` (a clone
  sample) or `"recording"` (a dub track); `id` is null for a recording or a plate the series
  config doesn't name. `path` and `thumb` are relative to the episode (`../` beside a
  parent-folder series config), `thumb` null when the file isn't on disk. The
  `reference_sheet` entry (ltx2_ingredients, wan22_vace) points at the latest take's kept
  sheet or reference, else null.
- **[added]** A take's `reference_image` is relative to the episode, null when not kept.
- **[settled]** `length_estimated: true` appears only on estimated shots.
- **[added]** `model_low` is a per-pass override field; `GET /seriesmith/models?target=...&param=
  model_low` works for `wan22_i2v` and `wan22_vace` (`target` is required, as for `model`).

## Phase 8.6: look-back (contract written before building, 2026-09-19)

Loose ends from Phases 1-8, finished before Phase 9. Backend and UI build against this in
parallel; the backend writes a "Phase 8.6 as built" section with [differs]/[added]/[settled].

### Discarding takes and ref candidates
Nothing is deleted: a discarded file moves to a `_trash/` folder beside it, keeping its
relative name, so a mistake can be undone by hand. Discarding is refused (409) for a take
that is `queued` (cancel it first).
- **`POST /seriesmith/discard`** `{ep, shot, take, pass}`: moves the take's sidecar and every
  output it names (video, audio, reference image, thumbnails) from
  `renders[_proxy]/<shot>/` to `renders[_proxy]/_trash/<shot>/`. If `cut.json` picks that
  take for that pass, the pick is removed (the cut falls back to the latest usable take).
  Returns `{"shot", "take", "moved": [paths relative to the episode], "cut_changed": bool}`
  and emits `seriesmith.episode`.
- **`POST /seriesmith/refs/discard`** `{ep, ref, view?, take}`: moves the candidate (sidecar and
  image/audio) from `refs/_takes/...` to `refs/_takes/_trash/...`. If it is the ref's (or
  view's) pick, the ref is cleared exactly as `DELETE /seriesmith/refs/pick` does. Returns the
  ref as `GET /seriesmith/refs` lists it and emits `seriesmith.ref`.
- `GET /seriesmith/episode` and `GET /seriesmith/refs` never list anything under `_trash/`.
- **CLI:** `seriesmith discard <ep> <shot> <take> [--proxy]`; `kreagen --discard REF[:VIEW]:TAKE`.

### Generate missing, one route
- **`POST /seriesmith/refs/generate-missing`** `{ep, pass?, kinds?: ["series", "keyframe"],
  target?, keyframe_target?, dry_run?: false, unused?: false}`: queues one candidate for every
  series ref a shot in the pass uses that is missing (no live file, not cleared, no queued
  candidate), and every location a used crop or angle comes from (`of`, up the chain); `unused` adds the pictures no shot uses yet (the guide's **Make the pictures**,
  before a new episode has shots; a voice or a bed still waits for a shot), and fills every needed
  keyframe as `seriesmith keyframe --missing` does (continuity when the previous shot has a usable
  take in the pass's cut, else a still; a script path is imported and picked). Returns
  `{"queued": [{ref, view, take, prompt_id, seed, target, method}], "picked": [{ref, take,
  method}], "skipped": [{ref, reason}], "errors": [...]}`. `dry_run` returns the same
  shape with nothing queued (take/prompt_id null). The UI's "Generate missing" button uses
  this instead of its two-step fallback.

### Uploading a ref (drag and drop)
- **`POST /seriesmith/refs/import`** also accepts `multipart/form-data` with fields `ep`, `ref`,
  `view` (optional), `pick` (optional, `"1"` picks it) and `file` (an image, or audio for a
  voice). Same result as the JSON form: a new take with `source: "imported"`, plus
  `original_name`. 400 for a file type the ref can't use; 413 over 64 MB. The JSON form
  also takes `pick`.

## Supplying references you already have (P8, 2026-09-23)

A picture copied into the folder `series.json` names has always been fully supplied: the
build counts it, renders read it, and `stale: ref` follows it (a take's sidecar records the
path and sha1 it used, which is independent of picks). None of this replaces that. What it
adds is the same thing **through the editor**, for a character, and in bulk.

### The `sheet` pseudo-view
A character's live file is a 4-panel sheet, and until now the only way the tool could write
one was to stitch four picked views. `refs.SHEET_VIEW` (`"sheet"`) is a reserved view that
holds a **ready-made sheet** as an ordinary take:

- `POST /seriesmith/refs/import`, `PUT /seriesmith/refs/pick`, `POST /seriesmith/refs/discard` and
  `DELETE /seriesmith/refs/pick` accept `view: "sheet"` for a character. The takes are
  `<key>_sheet_tNN.png` beside the views'.
- **`POST /seriesmith/refs/generate` refuses it** (400), as does any other path that words or
  generates a view: nothing draws a sheet, it is four views stitched — or one you supply.
- Picking a sheet take **copies it to the live file with no stitching**. The pick is recorded
  in `_picks.json` under `refs.<id>.views.sheet`, beside the four views, which keep their own
  picks: picking all four later stitches over the supplied sheet, and that is allowed.
- `GET /seriesmith/refs` reports a character's sheet takes as the ref's **own** `takes` and
  `picked` (they were always `[]` / `null` before — a character's candidates live in its
  views), plus `sheet_cleared`.
- **`live_from`** on a character says which route wrote the file that is live now, judged
  from the file's own sha1, not from timestamps: `"sheet"`, `"views"`, or `null`. Null covers
  no file *and* a file this tool didn't write — the Explorer route, which is left exactly as
  it is and shown as "put there outside the editor".
- Clearing or discarding a supplied sheet removes the live file **only if that pick still
  wrote it**; a stitch that replaced it is left alone.

### `POST /seriesmith/refs/match`
Body `{"ep", "names": [...]}` (at most `MATCH_LIMIT`, 500), answer
`{"matched": [{"file", "ref", "view", "name", "kind", "audio", "path", "why"}],
"unmatched": [{"file", "why"}]}`. Names only — no file bodies — so the editor can show the
table it is about to act on before uploading a byte. It writes nothing.

`refs.match_files` is the one implementation of the rules, called by this route and by the
CLI, so the two cannot drift. A file matches a slot when its **slug** (basename, no
extension, lower case, every run of non-alphanumerics an underscore) is one of that slot's
names:

| Slot | Names that mean it |
|---|---|
| a character's sheet | the stem of the path `series.json` names (`ada_sheet_4panel`), the id, `<id>_sheet`, `<id>_sheet_4panel`, `<id>_4panel`, `sheet_<id>` |
| one of its views | `<id>_<tag>` / `<tag>_<id>` (`ada_02_side`), and the tag's word (`ada_side`) |
| a prop or vehicle | the path's stem, the id |
| a location | the path's stem, the id, `<id>_plate`, `bg_<id>`, `plate_<id>` |
| a voice | the sample's stem, the id, `<id>_voice`, `<id>_sample`, `voice_<id>` |
| a shot keyframe | `<shot>_first` / `<shot>_last` |

- The extension decides between an image slot and an audio one, so `ada.png` is the sheet and
  `ada.wav` the voice. A file that is neither is refused for its type, not its name.
- A trailing revision marker (`_v2`, `_3`, `_final`, `_copy`, `_new`, `_edit`, `_fixed`) is
  ignored when the rest matches, and `why` says so.
- **Nothing is guessed.** A name that could be two slots, or two files that want one slot,
  leave every file involved unmatched with the reason. Matching is exact, never fuzzy: the
  cost of a wrong guess is a render with the wrong character in it.
- Measured on a real show (Porchlights ep01, 131 refs): all 110 of its own reference file
  names match their own slot, with no ambiguity.

### CLI: `seriesmith supply`
```
seriesmith supply <episode> <file-or-folder>... [--ref id[:view]] [--no-pick] [--dry-run]
```
`refs.supply_files` — a folder is matched by name, `--ref` sends one file to one slot
(`--ref subject:ada:sheet`), each file becomes an imported take and is picked unless
`--no-pick`. `--dry-run` prints the same table and writes nothing. It answers
`{matched, unmatched, supplied, failed}`.

### A live file other episodes read (2026-09-23)

With a series config per episode and `../refs/...` paths, one live file serves the whole
show: in Porchlights ep01 **all 110** of its refs are read by the other nine episodes. So
"this is shared" is not news; who wrote the copy that is there now is. Two fields per ref in
`GET /seriesmith/refs`:

- **`shared_with`**: the other episode folders whose series config resolves a ref to the same
  absolute file (`[]` for the one-folder layout). Computed from the siblings beside the
  episode — a sibling with a series config of its own or sharing the one above, and a script.
- **`live_owner`**: the episode whose pick recorded the sha1 the live file has **now** — this
  one, a sibling, or `null`. Null means nobody's record matches it: it was put there by hand
  or replaced outside the editor, so no candidate anywhere can put it back.

When `live_owner` is a sibling, **`GET /seriesmith/refs/owner-takes?ep=…&ref=…`** gives that
episode's candidates for the ref: `{"owner", "takes"}`, each a take as `takes` lists them
plus `episode` and `picked` (its pick), the image paths relative to this episode
(`../ep01/refs/_takes/...`). Read-only: each episode keeps its own `refs/_takes/`, so this
is what shows which candidate this episode is reading. The editor asks when the ref's row
opens, so the listing never reads every sibling's candidates; `takes` is `[]` when this
episode owns the file, or nothing does.

**`GET /seriesmith/refs/shared-takes?ep=…&ref=…&from=ep01,ep03`** (the gallery, 2026-10-27) is
the same for every episode named in `from` (comma-separated, as `shared_with` lists them):
`{"takes"}`, each with its `episode` and `picked`. This episode, a name given twice and one that
isn't a sibling add nothing. The gallery asks for one ref at a time as its pictures come into
view (~50-200 ms on a show of 40 episodes), never for the whole listing.

A character also says **`panels`**: 4 (its sheet is the four views) or 1 (`sheet_panels: 1`,
one whole picture of them), so a list shows the whole picture rather than a face cropped
from it; and **`panels_conflict`** when it says 1 but its picture is a strip of panels
(2.5:1 or wider, `refs.is_strip`): marked by mistake, and renders send the whole strip.

What touches a shared file, and what doesn't:

| | The shared file |
|---|---|
| **Generate** candidates | untouched. Takes go to the episode's own `refs/_takes/`, and `auto_pick` returns immediately when a live file exists (`seriesmith/refs.py`) |
| **Pick**, upload/supply with `pick`, the fourth view's stitch | overwritten; the other episodes' takes go `stale: ref` |
| **Clear**, discard of the live take | deleted; every episode that needs it is blocked until something is picked |

`refs.shared_context(ep)` builds both maps in one pass and is memoised on the files it read
(each episode's series config and `_picks.json`, by path, mtime and size), so a listing pays
for it once: measured on that 10-episode show, 0.44 s cold and 4 ms warm against a 2.7 s
listing. A neighbour's pick or a new sibling shows up on the next call, with nothing to clear.

Two episodes that picked byte-identical files share one sha1, and this episode wins it —
arbitrary, and moot, since the file they would overwrite is the same file.

**Nothing refuses.** The routes behave exactly as before; reporting is the contract and the
caller decides. The editor confirms before a pick over a file it doesn't own and before any
clear of a shared file (`web/src/lib/shared.ts` holds that rule, with tests), and
`seriesmith/kreagen.py --clear` refuses a shared live file without `--yes`.

### Keyframe polish
- The keyframe prompt states the framing more strongly (a close-up must fill the frame with
  the face; the size word is repeated in the "Drawn as" sentence and as a closing line).
- A single-reference edit target (`max_refs: 1`, Kontext) gets one **composed reference**:
  the characters' reference panels pasted over the plate (side by side, bottom-aligned,
  about two thirds of the frame height), made by `h3_refsheet.py` and uploaded like any
  reference; the sidecar's `references` records `role: "composite"` with its parts.

### Phase 8.6 as built

Everything above is implemented. As for 8.5, each point is **[differs]** (the contract
said otherwise), **[added]** (the contract said nothing) or **[settled]** (the contract
left it open). Nothing here changes a field the contract named.

**Discarding**
- **[settled]** `POST /seriesmith/discard`: `pass` defaults to `proxy`, as on every route; the
  response also carries `pass`. `moved` lists the files' **new** paths (under `_trash/`),
  relative to the episode. What moves: the sidecar, every file sharing the take's stem
  (`.mp4`, `.jpg`, `_strip.jpg`, `.shotlist.json`, `_h3.wav`, a kept `_reference.png` or
  sheet), and any other file the sidecar names in the shot folder. 404 for no such take,
  409 for a queued one ("cancel it first").
- **[settled] The cut:** every `cut.json` entry, in either pass's list, whose take comes
  from the discarded pass and names that take loses its `take`. A placeholder keeps its
  `pass`, so it falls back to the other pass's latest usable take. `cut_changed` says
  whether anything was dropped.
- **[added] Numbers aren't reused.** The next take of that shot (or ref, or view) skips
  every number still in the trash, so `t03` is never two different takes. If a name is
  already in the trash anyway (an explicit `--take N` re-render discarded twice), the
  whole set goes into `_trash/<shot>/<YYYYmmdd-HHMMSS>/`. Nothing is overwritten.
- **[added] `POST /seriesmith/refs/discard`** needs `view` for a character (else 400), and is
  404 for no such take and 409 for a queued one. `seriesmith.ref` carries status
  **`discarded`**, then `cleared` if it was the pick, then `seriesmith.episode`. A voice's take
  is only moved: voices aren't cleared, so a picked voice keeps its live file.
- **[settled] `_trash/` is never listed.** Video takes are listed per shot folder, so
  `renders/_trash/` is never read. Ref takes live under `refs/_takes/<key>/`, and the
  sweep of queued ref takes skips `refs/_takes/_trash/`.
- **[added] CLI:** `seriesmith discard <ep> <shot> <take> [--proxy]` accepts `3` or `t03`.
  `kreagen --discard REF[:VIEW]:TAKE` is repeatable and accepts `location:kitchen:3`,
  `subject:ada:02_side:t2` or `shot:sh020:first:1`. `kreagen --clear` and `--discard` no
  longer need `refs_todo.json`.

**Generate missing**
- **[settled] Which series refs count as missing:** those this episode uses in `pass`
  (`used_by`, which is what the Refs tab's plan used), with no live file and not cleared.
  A ref is skipped if any of its candidates is queued, or has finished and waits to be
  picked (auto-pick takes it on the next `GET /seriesmith/refs`). This is the UI's
  `inFlight` rule. A character missing all four of the sheet's views gets one generate with
  `view: null` (all five share a seed). Otherwise each missing view is queued alone, and
  a skip for one view carries `view`. A ref that can't be generated (a voice) is in
  `skipped` with the reason.
- **[settled] `pass`** defaults to `proxy`, like `/refs/keyframe`. It sets both the cut
  that continuity reads and the render size a keyframe still is made for, as
  `seriesmith keyframe --missing` does. `kinds` defaults to both kinds.
- **[settled] Keyframes:** a keyframe is filled only if it is required or asked for by the
  script, and it must have no live file and not be cleared (`missing_keyframes`, shared
  with the CLI). It is skipped if a candidate is queued or waiting.
  - **Continuity:** the frame is cut, and the result goes into `picked` (it is always
    picked, since the keyframe had no live file). If the frame can't be cut (no usable
    take, or a bad source), a still is queued instead. If ffmpeg is missing, the keyframe
    goes to `errors`.
  - **Still:** it goes into `queued` with `method: "generate"`, and `target` is the image
    target.
  - **Script path:** the file is imported and picked (`method: "import"`).

  The CLI and the route share `refs.keyframe_plan`, `import_keyframe` and
  `missing_keyframes`. The CLI waits for each still; the route doesn't.
- **[added]** `queued[]` entries also carry `seed_source`. In a dry run, `seed` is null
  when a new random seed would be drawn, and continuity and import entries appear in
  `picked` with `take: null`. `errors[]` are `queue_generate`'s, so they include
  `missing_files` when a model isn't installed.
- **[added] Events:** `seriesmith.ref` with status `queued` for each queued candidate, then
  `ok` and `picked` for each picked one, then `seriesmith.episode`. A dry run emits nothing.
- **[added] Errors:** 404 when `pass` has no build. 400 for a bad `kinds`, a `target` /
  `keyframe_target` that isn't an image target, or a `dry_run` that isn't a boolean.

**Upload**
- **[settled]** The aiohttp adapter streams the `file` part to a temporary file, never
  holding it in memory, and deletes it after the handler. The handler takes it through
  the same `import_take` as the JSON form. **413** comes either from a `Content-Length`
  over 65 MB (answered before anything is read), or from passing 64 MB while streaming.
  **400** covers an extension the ref can't use (the type is judged by the upload's file
  name), a `file` field that isn't a file, and a body that is neither JSON nor multipart.
- **[added]** Ref-take sidecars and take entries carry `original_name` only for uploads;
  an upload's sidecar has `source_path: null`. The form also takes `note`.
- **[settled] `pick`:** a form sends `"1"` / `"true"` / `"yes"` / `"on"` or `"0"` /
  `"false"` / `"no"` / `"off"` / `""`; JSON sends `true`, `false` or null. When picked,
  the events are `ok` then `picked`, and the returned take is re-read after the pick. A
  stitch failure is 500, as on `PUT /seriesmith/refs/pick`.

**Keyframe polish**
- **[settled] The wording** (`seriesmith/targets/image/common.py`): after "The first/last frame of a
  <size> of <place>, one still picture." comes a framing sentence:
  - **close-up:** "Framing: a close-up. Ada's face fills the frame, large: from the chin to
    the top of the head, cut off at the shoulders. No full body, no wide view of the
    room." With several characters it reads "Ada and Bo's faces fill"; with only props,
    they fill the frame; with nothing, one detail of the place;
  - **medium shot:** "... seen from the waist up, filling most of the frame's height" (no
    sentence without characters);
  - **wide shot:** "The whole place in view, ... small and full-length in it."

  "Drawn as <look>, framed as a close-up." and a closing "Framing: a close-up." repeat the
  size. The golden outputs don't contain keyframe prompts, so they are unchanged.
- **[settled] When a composite is made:** for a target whose `max_refs` is 1, when more
  than one reference image is on disk.
  - **Parts:** the figures (characters, then props and vehicles, at most 4), then the
    plate. Without a plate, the figures go on white. With one image only, that image is
    sent as it is.
  - **Layout:** the composite is the keyframe's generation size. The plate covers the
    frame. The figures sit side by side, centred, standing on the bottom edge, two thirds
    of the frame tall (scaled down together if they'd be wider than the frame less 3%
    each side), 2% of the width apart. Each is pasted as a rectangle, background included.
- **[added]** The composite is kept at `refs/_takes/<key>/_composites/<sha1>.png`.
  - **Sidecar:** it records `{role: "composite", kind, name, path, sha1, parts: [{role,
    subject | location, name, kind, view?, crop?, path, sha1}]}`.
  - **Listing:** a keyframe's `edit_refs` shows `{id: null, role: "composite", path:
    null, name, parts: [...]}`. There is no file until a generate composes one.
  - **Prompt:** "The image shows Ada, Bo, and the diner kettle in front of the background
    (kitchen): draw each of them exactly as in the image (the same face, body, clothes
    and colours), and use its background's setting, layout, colours and light for the
    scene. The image is only a reference collage: pose and frame each of them for this
    shot."
- **[added] Without PIL:** composing runs `seriesmith/helpers/refsheet.py` as a subprocess of
  the running Python, as the ingredients sheet does. Under ComfyUI (the routes) that
  Python has PIL, and so does a CLI whose Python has it.
  - **Fallback:** when there is no PIL, the job sends one part alone. That is the first
    figure not cut from a sheet, else the plate, else the first figure.
  - **The prompt** is rewritten for that one image, unless it was typed or overridden.
  - **The sidecar's `notes`** say so: "couldn't compose one reference from N (...); sent
    Ada alone".

## Phase 9a: script and series config windows, promote (contract written before building, 2026-09-19)

The editor can now show and edit the episode's two authored files and move overrides into
them. This replaces the old rule "the editor never writes series.json": it writes it only
through these routes, only on an explicit save or promote, and always keeps the previous
version. Backend and UI build against this in parallel; the backend writes "Phase 9a as
built" with [differs]/[added]/[settled].

### Reading and checking
- **`GET /seriesmith/source?ep=…&file=script|series`** → `{"file", "path"` (relative to the
  episode; `../series.json` for a parent-folder series config), `"text", "hash"` (sha1 of the
  bytes), `"mtime", "shots": [{"id", "line", "end_line"}]` (script only; from the parser's
  source spans, empty if it doesn't parse)`}`. `&hash_only=1` returns just `{file, hash,
  mtime}` (the UI polls this on focus to notice edits made outside ComfyUI).
- **`POST /seriesmith/source/check`** `{ep, file, text}`: parses and checks **without writing**.
  A script is checked against the series config on disk; a series config is checked on its
  own (valid JSON, loads) and then with the script on disk. Returns `{"ok", "errors":
  [{"file", "line", "col"?, "message"}], "warnings": [{...same}], "shots": [...]}` — the
  same messages `seriesmith check` prints, with 1-based line numbers into the given text. A JSON
  syntax error carries its line/col.
- **`POST /seriesmith/check`** `{series, script?, parent?}` (2026-10-27): a series config
  and a script that **aren't on disk**, checked together: a show an LLM is drafting, before
  `POST /seriesmith/episode/new` or `POST /seriesmith/import` writes it. The same answer as
  `source/check` gives for the same two texts, every message naming its `file`; `shots` are
  the script's, empty without one (a series config alone is checked on its own). `parent`
  (optional, a folder inside a root, else 403) puts the show's own targets there in force
  (`<show>/targets/`), as an episode's do. 400 when `series` isn't text, or `script` is
  given and isn't. Nothing is written.
- **`POST /seriesmith/shot/preview`** `{ep, pass, text, shot}`: the shot form's preview.
  `text` (the script with one shot as edited) is parsed and compiled for `pass` in memory;
  **nothing is written**. Returns `{"ok": true, "shot", "target", "target_label", "prompt"`
  (what the model is told, one string), `"negative", "frames", "fps", "seconds", "width",
  "height", "audio_policy", "subjects", "background", "pacing", "warnings"}`. `pacing` is
  null without dialogue, else `{"held", "syllables", "rate", "fits", "verdict"` (ok | tight
  | CRAMMED), `"pace", "pace_rate", "ceiling"}` — the numbers `seriesmith build --pace`
  prints; `warnings` are the build's that name this shot. A script or build that refuses
  it is `{"ok": false, "error", "line"}` (200: the form shows it).

### Saving
- **`PUT /seriesmith/source`** `{ep, file, text, base_hash, rebuild: true}`:
  - 409 `{"error": "changed on disk", "hash", "text"}` if the file's hash isn't `base_hash`
    (edited outside meanwhile). The UI offers reload or overwrite (overwrite = resend with
    the new `base_hash`).
  - A series config that isn't valid JSON is refused (400 with line/col). A script with
    errors **is** saved (it's the user's file), and the check result comes back.
  - Before writing, the old file is copied to `<ep>/_history/<name>.<YYYYmmdd-HHMMSS>`
    (the newest 30 per file are kept). The write is atomic (temp file + replace), keeping
    the file's existing line endings and encoding (UTF-8, BOM kept if present).
  - `rebuild: true` runs the same build as `POST /seriesmith/build` after a successful write.
  - A script save that rebuilds cleanly also applies keyframe lines it changed: each
    `first:` / `last:` that now names a picture (a new path, or a path where there was
    none) has that picture imported as a new take of the shot's keyframe and picked, so
    the next render reads it (`refs.sync_script_keyframes`). A line left as it was is
    left alone, so a candidate picked by hand stays live.
  - Returns `{"hash", "check": {...as above}, "build": {...as /build} | null, "keyframes":
    [{"ref", "take"} | {"ref", "error"}]}` and emits `seriesmith.episode` (and
    `seriesmith.ref` for each keyframe picked).

### Promote
Moves overrides that the authored files can express into them, then drops those overrides.
What can't be expressed stays in `overrides.json`, with the reason.
- **`GET /seriesmith/promote?ep=…[&shot=…]`** → a plan:
  `{"items": [{"id", "scope": "shot" | "episode" | "ref", "shot"?, "ref"?, "view"?,
  "field", "value", "dest": "script" | "series", "line"? , "summary"}], "left": [{"scope",
  "shot"?, "ref"?, "field", "reason"}], "diffs": {"script": "<unified diff>", "series":
  "<unified diff>"}, "hashes": {"script", "series"}}`.
- **`POST /seriesmith/promote`** `{ep, items: [ids] | "all", hashes: {script, series}}`: 409 as
  for `PUT /seriesmith/source` if either file changed since the plan. Writes the files (with
  `_history/` copies), removes exactly the promoted override fields, rebuilds, and returns
  `{"promoted": [ids], "left": [...], "hashes", "build"}`; emits `seriesmith.episode` (and
  `seriesmith.ref` for promoted ref overrides).
- **What maps where** (the backend confirms each against the parser and the series config
  loader, and lists anything else under `left`):
  - Shot `target` → a `target:` line in that shot's block.
  - Shot `model` / `loras` / `steps` → `model:` / `lora:` / `steps:` lines, only when the
    script line would mean the same thing (e.g. the value is the same in both passes, or the
    script line only affects the pass the override is for); else `left` with the reason.
  - Shot `prompt` (compiled text), `seed`, `negative`, `note` → `left` (compiled text has no
    script form; a seed is kept by picking the take; a negative is per target/pass).
  - Episode `target` → the series config's series-wide target; `refs_target` /
    `keyframe_target` → its `refs` block.
  - Ref overrides → the matching subject/location/view fields of the series config where
    the loader has one (design sentences, per-view prompts, `target`); else `left`.
- Script edits are line-level: an existing `key:` line in the shot's own block (not the
  sequence header's) is replaced, else a new line is inserted after the `key:` lines that
  open the shot's block (or right after `## shot`), never below its dialogue. Nothing else in the file changes. Series config
  edits rewrite the JSON with 2-space indent, keeping key order and non-ASCII text; if the
  file wasn't already formatted that way the diff says so.

### Phase 9a as built

Everything above is implemented (`seriesmith/source.py`: read, check, save; `seriesmith/promote.py`: the
plan and apply, and `seriesmith promote`). Each point is **[differs]**, **[added]** or
**[settled]**, as for 8.6. No field the contract named changes shape except where marked
[differs].

**Reading**
- **[settled]** `text` always has LF line endings and no BOM; `hash` is the sha1 of the
  bytes on disk (BOM and CRLF included), so it is what `base_hash` must be. `mtime` is
  seconds since the epoch (a float, `os.stat`). A file that isn't UTF-8 is a 500 naming
  the byte.
- **[settled]** `shots` comes from the parser against the series config on disk; it is
  `[]` when either doesn't parse. `path` is `../series.json` for a parent-folder series
  config, as the contract said. An unknown `file` is 400; no script (or no way to tell
  which `.md` it is) or no series config is 404.

**Checking**
- **[settled]** `errors` / `warnings` entries are `{"file": "script" | "series", "line":
  <1-based> | null, "message"}`, plus `"col"` for a JSON syntax error only. A parser error
  gives its own line, and `message` is its text **without** the `line N:` prefix and the
  echoed `| line` (the line is in `line`). A build error or warning about a shot
  (`shot sh020: …`, `sh020: …`, `sh040 overrides steps: 10`) points at the line the
  message is about when it names one in that shot's block (`target:`, `profile:`, `dur:`,
  `retention:`, `policy:`, `plate:`, `with:`, `model:`, `lora:`, `steps:`), else at the
  shot's `##` line; `sequence sq04: …` at the `#` line. A series config message points at
  the key it names (`profile 'x'`, `refs.x`, `series.x`, `proxy.x`, a missing block's
  name) and is `line: null` when it names none (e.g. "series.json has no `subjects`
  block").
- **[settled]** The check is `seriesmith check`'s: parse, pick targets, compile the **final**
  pass of every target the episode uses (`build.compile_groups`, which the build now
  uses too), in memory. Warnings are the report's `!` lines, each once. The build stops at
  its first error, so `errors` has at most one entry. `--pace` isn't repeated: its
  CRAMMED/tight verdicts are already warnings.
- **[settled]** Checking a series config: JSON, then the loader; if it loads, the script
  on disk is checked with it, and those messages carry `"file": "script"` and lines into
  the script on disk. `shots` is `[]` for `file: series`.

**Saving**
- **[settled] Line endings:** the file keeps the ending most of its lines use (CRLF or LF;
  a mixed file comes out uniform) and its BOM if it had one. A BOM at the start of the sent
  text is dropped (the file's own rule decides).
- **[settled]** Text that would write the same bytes writes nothing (no history copy, the
  hash unchanged); `check` still comes back, and `build` too when `rebuild` is true.
- **[settled] History:** `<ep>/_history/<file name>.<YYYYmmdd-HHMMSS>`, with `-2`, `-3`…
  when a copy that second exists; the newest 30 per file name are kept. A parent-folder
  series config's copies also go in the **episode's** `_history/` (the episode finder
  skips `_` folders).
- **[settled]** The JSON refusal is 400 `{"error", "line", "col"}` and writes nothing. A
  series config that is JSON but doesn't load is saved, with the check's errors.
- **[added]** The 409 body also has `"file"` (which file changed). `rebuild` defaults to
  true; `base_hash` is required (400 without it).
- **[settled]** The write is a temp file beside the file, then `os.replace` (retried
  briefly while Windows reports the file busy).

**Promote: the plan**
- **[settled] Item ids:** `shot:<shot>:<field>` (`target`, `model`, `loras`, `steps`),
  `episode:<field>` (`target`, `refs_target`, `keyframe_target`) and
  `ref:<ref id>:prompt`. `value` is the override's value (`loras` is the list); `summary`
  shows the line or key as it will be written, e.g. ``sh030: `lora: x.safetensors:0.5` (the
  override of both passes)``. `line` (script items) is the line **in the promoted script**
  (every item of the plan applied).
- **[differs] A character's prompt is one item, not one per view:** the design sentence
  is every view's, so it promotes only when all four views have a prompt override and all
  four change the design the same way; the item has no `view`. (Props, vehicles and
  locations have one prompt and one item.)
- **[added]** `left` entries may carry `"pass"` (a per-pass field left in one pass: a
  prompt, a negative, `model_low`) and `"ref"` / `"view"` for ref overrides.
- **[settled]** `diffs.script` / `diffs.series` are `""` when that file doesn't change.
  When the series config wasn't already in the promote's format (2-space indent, key order
  and non-ASCII kept; e.g. the fixture's one-line arrays), `diffs.series` starts with one
  line, `# series.json wasn't formatted with a 2-space indent: promoting rewrites the whole
  file that way`, before the `---`/`+++` header.
- **[settled] `&shot=`** narrows the plan to that shot's overrides: no episode or ref items.
- **[settled]** A script or series config that doesn't parse, load or build is 400 (fix it
  first): a plan needs both.

**Promote: what maps where (the final rules)**
- Shot **`target`** (the retarget) → `target: <id>` in the shot's block.
- Shot **`model` / `loras` / `steps`**, from the override block of the target the shot
  renders on now → `model:` / `lora:` / `steps:`. A script line sets **both passes** (the
  compilers layer it above the pass preset for final and proxy alike), so the item needs
  the same value in both passes: both overridden alike, or one pass overridden and the
  other already rendering that value. `loras` → `lora: name` (strength 1), `lora:
  name:0.6`, or `lora: none` for `[]`; a stack of two or more is `left` (a script line
  holds one LoRA: use a profile's `loras`).
- **left, always, for shots:** `prompt` (compiled text), `seed` (keep it by picking the
  take), `note`, `negative` (per target and pass), `model_low` (no script line); and every
  field of an override block written for a target the shot doesn't render on now (a script
  line would give it to the other model).
- Episode **`target`** → the series config's `series.target`, **unless** its `series` /
  `proxy` blocks set `model`, `lora` or `steps` for the old series target: as the series
  target, the new one would inherit them (`Target.preset` applies the pass blocks to the
  series target only), so it is `left`, naming the keys.
- Episode **`refs_target` / `keyframe_target`** → `refs.target` / `refs.keyframe_target`.
- A ref's **`prompt`** → the subject's `design` or the location's `description`, when the
  override is the built prompt with only that sentence replaced (it occurs once in the
  built prompt, and the override keeps everything around it); a character needs all four
  views, agreeing (above). The summary lists the shots that show it: their compiled
  prompts use the same sentence and change too.
- **left, always, for refs:** `seed`, `model`, `loras`, `steps`, `note`, `target` (the
  series config has no per-ref settings; `refs.target` is every ref's), a keyframe's
  prompt (written from its shot) and a voice's.
- **The check (every plan):** the promoted files are parsed and compiled in memory, and
  every shot must render with the same target, model, LoRAs and steps in both passes as it
  does now (jobs' precedence: the shot compiled for its effective target, then the
  override for that target), and each promoted line must parse back as written. Each item
  is checked alone, then all together; one that fails goes to `left` with what would
  change (`sh010 would render differently (final: steps 9 → 8)`). A ref item is checked by
  generating its prompt from the changed series config with no override: it must equal the
  override's text, in every view. `tests/test_phase9a.py` asserts the end-to-end version
  through `jobs.plan_job` on disk, before and after a promote.

**Promote: apply**
- **[settled]** `items` must be ids the plan (for the same `shot`, if given) offers; an
  unknown id is 400 ("ask for the plan again"). The chosen subset is checked again on its
  own; anything that no longer passes comes back in `left`, unpromoted.
- **[added]** An optional `shot` in the body narrows the plan as `&shot=` does.
- **[settled]** 409 is `{"error": "changed on disk", "file", "hash", "text"}` for the first
  file (script, then series) whose hash isn't the plan's; nothing is written. `hashes` is
  required (400 without it).
- **[settled] Order:** the script, then the series config (each only if it changes, each
  with a `_history/` copy), then `overrides.json` (the promoted fields in both passes of
  that target's block, the retarget, the episode fields), then `<series
  home>/refs/_overrides.json` (the promoted prompts and their `base_hash`), then the build.
  `hashes` in the answer are the files' new hashes; `build` is null when nothing was
  promoted.
- **[added]** `seriesmith.ref` for a promoted ref override has `"status": "promoted"`,
  `view: null`, `take: null`; `seriesmith.episode` follows any promote.
- **[settled] Known side effects:** a take rendered with a promoted model/LoRA/steps
  override shows `preset` stale afterwards (a take's `preset_hash` is of the built values,
  which now include the promoted ones), although a render uses the same values. A promoted
  design changes the compiled prompts of the shots that show that subject or location
  (listed in the summary), so their takes go `script` stale. An episode item whose series
  config is shared by a parent folder says so in its summary: every episode that uses it
  changes.

**CLI**
- **[added]** `seriesmith promote <ep> [<shot>]` prints the plan (items, `left` with
  reasons, both diffs) and writes nothing; `--all` or `--item ID` (repeatable) promotes and
  rebuilds; `--dry-run` shows the plan even with those.

## Phase 9b: timeline editing (contract written before building, 2026-09-19)

`cut.json` already holds order, trims and locks, `PUT /seriesmith/cut` writes them, and assemble
and Play all honour them; the editor just never wrote them. 9b adds the editing, the
waveforms, and play-through polish. Backend and UI build in parallel; the backend writes
"Phase 9b as built".

### Cut edits (backend)
- **`PUT /seriesmith/cut`** (as before) also: 400 for a negative or non-integer trim, and for
  trims that leave less than one frame of a take whose frame count is known; the previous
  `cut.json` goes to `<ep>/_history/cut.json.<stamp>` (newest 30), as source saves do. Emits
  `seriesmith.episode`.
- **`POST /seriesmith/cut/reset`** `{ep, pass, what: "order" | "trims" | "all"}`: script order
  (picks, locks and notes kept) and/or zero trims. Returns `{"cut"}`.
- **`POST /seriesmith/cut/copy`** `{ep, from, to, what: "order" | "trims" | "all"}`: copies one
  pass's order/trims onto the other (trims converted by frame rate when the passes' fps
  differ; picks never copied). Returns `{"cut"}`.
- **`GET /seriesmith/episode`**: each shot's `cut` also carries `order` (its index in the pass's
  cut), `script_index`, and `out_of_order` (true when it's not where script order would put
  it); top level adds `track`: `{"path", "duration", "rate"}` or null (the series config's
  recorded dialogue, `audio.track`), and each shot with a dialogue window carries
  `audio_in` / `audio_out` (seconds on that track) if it doesn't already.
- **`locked`** entries: `PUT /seriesmith/pick` answers 409 for a locked shot unless `force`;
  the UI also refuses to move, trim, leave out or put back them.
- **CLI:** `seriesmith cut <ep> [--proxy] (--show | --order sh010,sh030,... | --move SH (--before|
  --after) SH | --trim SH IN OUT | --lock SH | --unlock SH | --out SH | --in SH | --flag SH | --unflag SH |
  --mark-faces SH | --unmark-faces SH | --clear-faces SH | --reset order|trims|all |
  --copy-from final|proxy [order|trims|all])`.

### Waveforms (backend)
- **`GET /seriesmith/peaks?ep=…&path=…&bins=N[&start=S&end=E]`**: `path` is a media file relative
  to the episode (a take's mp4 or wav, or the `track`). Returns `{"duration", "bins",
  "peaks": [0..255, ...]}` — max absolute amplitude per bin, mono, over `start..end` seconds
  (default the whole file); `peaks: []` and `"silent": true` for a file with no audio
  stream. Computed once per file at 200 bins/second (stdlib `wave` for PCM wav, else
  `ffmpeg -ac 1 -ar 8000 -f s16le`), cached in `<ep>/_cache/peaks/<sha1 of path+size+
  mtime>.json`, then resampled to `bins`. 404 for a missing file, 400 for a path outside
  the episode (and its parent-folder series config's folder).
- **`POST /seriesmith/levels`** `{ep, pass, clips: [{shot, path, from, to}]}`: Play all's
  levelling (docs/LEVELLING.md). Each clip is the file Play all plays for its lines (`path` as
  `/seriesmith/file` takes it: the take's mp4, its voice stem, its own audio source) and the
  seconds of it the cut plays (`to` null: to its end). Answers `{limit_db, middle, gains:
  {shot: dB}, unmeasured: [shot]}`: the pass's mix.json `level.limit_db` (0: off, no gains),
  and each clip of a shot with lines moved to the median of their speech levels within it, as
  the export's mix moves it (the same readings and arithmetic, `levels.py`). A file's speech
  readings (its power every 50 ms) are measured once, cached in `<ep>/_cache/levels/<sha1 of
  path+size+mtime>.json`: a finished take's as it finishes, a voice stem's as it's split off,
  an episode's cut's (what it lacks) when `GET /seriesmith/episode` opens it, at most once a
  minute; anything else here, on the spot. 400 for a path outside the episode or a bad span,
  404 for a missing file.
- **Takes** in `GET /seriesmith/episode` carry `audio`: the file whose sound the cut plays for
  that take (the mp4 if it has an audio stream, else its `_h3.wav`, else null) — the same
  rule as assemble's `--audio auto`.

### Timeline (UI)
- **Reorder:** drag a clip between clips (drop marker; Esc cancels); Alt+←/→ moves the
  selected clip. Clips can move across sequences; an out-of-order clip gets a badge. Menu:
  "Reset order", "Clear trims", "Copy order/trims from the other pass".
- **Trims:** drag a clip's left/right edge (frame-snapped; tooltip shows frames and seconds;
  at least one frame stays); I / O set trim-in / trim-out at the playhead while Play all is
  on that clip; numeric trims in the Inspector's cut section. The thumbnail strip shows the
  trimmed part dimmed.
- **Undo/redo** (Ctrl+Z / Ctrl+Shift+Z) of cut edits for the session; each edit is one
  `PUT /seriesmith/cut`.
- **Locked** clips show a lock and refuse moves, trims and re-picks (unlock from the menu).
- **Flags:** M flags (or unflags) the clip on screen in Play all, which keeps playing, or the
  selected clip; Shift+M, or the timeline's "N flagged" count, goes to the next one. A clip
  with open issue notes shows a note icon.
- **Play-through:** click or drag in the ruler to seek (starts Play all paused there if it
  isn't open); Space play/pause; J / K / L; the playhead follows. With a `track`, an
  "Audio: clips | recording" toggle plays the recording under the cut instead (the clip
  audio muted), as `assemble --audio master` does; it warns when trims or reordering
  make the recording drift.
- **Waveforms:** a toggleable lane under the clips: each clip's own audio (`take.audio`),
  or, for a shot with a dialogue window when the audio toggle is on "recording", its slice
  of the track (`audio_in`..`audio_out`, trims applied). Peaks are fetched per clip at the
  zoom's resolution and cached.

### Phase 9b as built

The backend parts above are implemented (`edit`: the cut edits, the status fields and
`seriesmith cut`; `seriesmith/peaks.py`: sound detection, durations and peaks; the routes stay thin).
Each point is **[differs]**, **[added]** or **[settled]**, as for 9a. No field the contract
named changes shape.

**`PUT /seriesmith/cut`**
- **[settled] The one-frame check** is against the take the entry would use (its `take` from
  its `pass`, else the latest usable one), counting its `frames` (the sidecar's) in the
  pass's cut frames; a take at another rate (Wan 14B's 16 fps) counts by duration,
  `round(frames × cut fps / take fps)`. A take whose length isn't known (nothing rendered, a
  picked take that isn't usable, a sidecar without `frames`) isn't checked. A shot with a
  dialogue window counts from the window's frames (the smaller of that and the take's), as
  assemble cuts to the window before trimming, so it is checked even before it has a take
  (changed after merging: first built without the window). The 400 names the shot. A float, a string or a boolean trim is 400 too.
- **[settled] History:** `<ep>/_history/cut.json.<YYYYmmdd-HHMMSS>` (`-2`, `-3`… within a
  second), the newest 30, through the same helper as source saves. A write that would change
  nothing writes nothing and makes no copy; there is no copy when there was no `cut.json`.
  PUT, reset, copy and `seriesmith cut` make copies; **picks and discards don't** (they would push
  the edits out of the 30).
- **[settled]** The server doesn't refuse moving or trimming a locked entry in a PUT (the UI
  does; `seriesmith cut` refuses without `--force`).

**`POST /seriesmith/cut/reset` and `/cut/copy`**
- **[settled]** Both write the pass's full list (every shot named, as a pick does), answer
  `{"cut"}` and send `seriesmith.episode`. 400 for a bad `what` or pass, or `from` = `to`; 404
  when a pass they touch isn't built.
- **[settled] Reset order** is the script order of the pass's build (every target's
  shotlists); orphans go after the script's shots, in their current order.
- **[differs] A locked entry keeps its trims** on "trims" / "all" resets and on a copy of
  trims: the lock protects them as it protects the pick. Its place in the order still
  changes.
- **[settled] Copy order:** the target pass's entries sorted by their place in the source
  pass's cut; a shot only the target has stays right after the entry it follows now. Picks,
  placeholder passes, locks and notes stay the target's own.
- **[settled] Copy trims:** each pass counts in assemble's cut rate (the series config's
  `series.fps`, else that pass's shotlist's `defaults.fps`, else 24), so they differ only
  when the series config sets no `fps`; trims are then `round(trim × to fps / from fps)`.
  Trims that would leave less than one frame of the target's take (when its length is known)
  are cut down, `trim_out` first, rather than refused.

**`GET /seriesmith/episode`**
- **[settled]** `cut.order` is the 0-based index in the pass's resolved cut (orphans
  included); `cut.script_index` the index in the pass's script order (every target's shots),
  null for an orphan. `cut.out_of_order` is true for the entries outside the longest run
  that is in script order: moving one shot flags just that shot; swapping two neighbours
  flags one of them. Orphans are never flagged.
- **[added] `track.exists`.** `track` is `{"path", "duration", "rate", "exists"}` from the
  series config's `audio.track` (relative to the episode, as `align` writes it). `path` is
  relative to the episode with forward slashes (`../audio/x.wav` above it; absolute on another
  drive, which `/seriesmith/peaks` can't serve). `duration` (seconds) and `rate` (Hz) are null
  when the file is missing or unreadable (an empty placeholder). `track` is null when the
  series config names no track.
- **[settled]** `audio_in` / `audio_out` are the build's window (the shotlist entry's), in
  seconds on the track; a shot with no window has neither key.
- **[settled] `take.audio`** is a path relative to the episode, or null. Whether an mp4 has
  sound is read from its boxes (`moov/trak/mdia/hdlr` of type `soun`), not ffprobe, and cached
  per (path, size, mtime) for the process; an empty or unreadable mp4 counts as silent.
  **assemble now uses the same functions** (`peaks.clip_audio` for `--audio auto` and
  `mp4`, `peaks.has_audio`), so its check moved from ffprobe to that box read too
  (ffprobe remains the fallback for files that aren't mp4/mov/m4a or wav).

**`PUT /seriesmith/pick`**
- **[added]** The locked 409's body also has `"locked": true`; its message says to unlock
  or force. The lock is per pass (a final lock doesn't stop a proxy pick). `force: true`
  passes both the not-usable and the locked 409s. A discard still clears a locked entry's
  pick of the take it discards (the take is gone).

**`GET /seriesmith/peaks`**
- **[added] `start` / `end`** in the answer: the range actually used (clamped to the file).
  A silent file answers `{"duration", "bins": 0, "peaks": [], "silent": true, "start",
  "end"}`; `duration` is the container's (null if nothing can tell).
- **[settled] `bins`** is optional: the default is the cached resolution over the range (200
  a second). 1 to 100000, else 400. `start` / `end` are optional, ≥ 0, clamped to the file;
  `end` ≤ `start` is 400. Each output bin is the max of the cached bins it overlaps; with
  more bins than the range has, a bin repeats the nearest one.
- **[settled] Scale:** `round(|sample| / 32767 × 255)`. The stdlib path (PCM wav, 8/16/24/
  32-bit integer) takes the max over the channels; ffmpeg's path is the `-ac 1` mix. A float
  wav, or any wav `wave` can't open, goes through ffmpeg.
- **[settled] No audio stream** is judged from the mp4 boxes or the wav header, else ffprobe;
  with no ffprobe, a file that is neither counts as silent. A file with sound and no ffmpeg on
  PATH is 500 naming ffmpeg; an ffmpeg failure is 500 with its message.
- **[settled] Cache:** `<ep>/_cache/peaks/<sha1 of "path|size|mtime_ns">.json`, where `path`
  is the requested path with forward slashes and no empty or `.` parts. It holds `{"version":
  1, "path", "duration", "rate": 200, "silent", "peaks": <hex, one byte a bin>}`. Old
  entries aren't pruned. An episode folder that can't be written still gets its answer.
- **[settled] Paths:** 400 for a path that is absolute or climbs out, and also for one that
  leads out through a link (`/seriesmith/file` answers 403 there; the contract said 400 here).
  `../` is allowed into a parent-folder series config's folder, as for `/seriesmith/file`. 404
  for a missing file.

**`seriesmith cut`**
- **[settled]** With no action it shows the cut (`--show`): order, take, trims, frames and
  flags (`locked`, `picked`, `placeholder(pass)`, `OUT OF ORDER`, `orphan`). After each edit it
  shows the cut again.
- **[settled]** `--order SH,SH,…` puts those shots first, in that order; the rest follow in
  their current order. `--copy-from PASS [WHAT]` (default `all`) copies onto the pass
  `--proxy` picks (final without it). `--move` and `--trim` refuse a locked shot without
  `--force`. A refusal exits 1, a usage error 2.

## Phase 9c: audio — a recording from the editor, and generated voice refs (contract written before building, 2026-09-19)

Two halves, built in parallel. **A: recordings.** The timeline's "Audio: clips | recording"
toggle only works for an episode whose series config sets `audio.track`, and nothing in the
editor can set one; `seriesmith/align.py` already attaches a recording and writes the `audio:` windows
from the command line. **B: voice refs.** Voice references are import-only today. ComfyUI can
generate speech locally with the installed LTX-2 audio models (`LTXVAudioOnlyModel`,
`LTXVAudioOnlyEmptyVideoLatent`, `LTXVEmptyLatentAudio`, `LTXVReferenceAudio`,
`LTXVAudioVAEDecode`, both audio VAEs), so a voice ref becomes a generated take like any
other. Each half writes its own "as built" section.

### A. Attaching and aligning a recording
- **`GET /seriesmith/align/ready`** → `{"ready", "ffmpeg", "missing": ["faster-whisper", …],
  "python", "install": "…pip line…", "models": {"default": "medium.en"}}`. `align` needs
  ffmpeg, numpy and faster-whisper (or openai-whisper); none of the whisper packages is
  installed on this machine, so the editor must say what to install and where (the Python
  that runs the pipeline).
- **`POST /seriesmith/track`** `{ep, source_path}` or multipart (`file`, as `/refs/import`):
  puts the recording at `<ep>/audio/<name>` (an existing file is used in place when
  `source_path` is already inside the episode), sets the series config's `audio.track` and
  `audio.mode: "source_track"` through the Phase 9a save path (history copy, atomic write),
  rebuilds, and returns `{"track": {…as `GET /seriesmith/episode`'s…}, "hash", "build"}`.
  `{ep, track: null}` clears it (the mode goes back to what it was, or `generate`).
- **`POST /seriesmith/align`** `{ep, track?, model?: "medium.en", snap?: true, dry_run?: false}`:
  runs `align` in a subprocess. 409 `{"missing": [...]}` when a dependency is missing.
  Progress arrives as `seriesmith.align` `{"ep", "stage": "transcribe" | "match" | "write",
  "pct", "text"}`. Returns `{"ok", "report", "changes": [{"shot", "audio_in", "audio_out",
  "note"}], "script_hash", "series_hash", "build"}`. `dry_run` writes nothing.
  `align`'s `.bak` files are replaced by the Phase 9a `_history/` copies, so the editor and
  the command line keep one history.
- **`GET /seriesmith/episode`:** `track` gains `words` (whether a cached transcript sits beside
  the recording) and `aligned` (how many shots carry a window).

### B. Voice refs, generated
- **A new target kind, `audio`** (`seriesmith/targets/audio/<id>/`), built exactly like the image
  targets: `target.json` (label, capabilities, models with tiers, presets, downloads),
  binding, prompt writer, workflow, `check_graph` against `/object_info`, family-based file
  resolution, readiness. **`GET /seriesmith/targets?kind=audio[&ready=1]`**; `capabilities` is
  `{"mode": "t2a" | "voice_clone", "reference_audio": bool, "max_seconds"}`.
  - First target: **`ltx2_voice`** — LTX-2 audio-only, with `LTXVReferenceAudio` used when
    the ref has a sample to copy (`identity_guidance_scale` a preset value); the `base`
    preset is the dev model, the accelerator preset the distilled one.
- **`POST /seriesmith/refs/generate` on a voice ref** queues a candidate wav, like an image
  candidate: `{ep, ref: "voice:bolt", count, seed_mode, seed, prompt, target, note,
  seconds?}`. The default prompt (`seriesmith/targets/audio/common.py voice_prompt`) is the character's
  series config `voice` line, their design in one sentence, and what to say: an opener
  ("Hello, this is Mia speaking.", or "And this is how I sound." when the generate continues
  the character's sample), then the character's lines in this episode's script, longest
  first, as many as fill the length, in script order (else a fixed neutral sentence); the
  sidecar records them. The opener is what a clone continues (the sample's held head), so it
  is never a line a shot asks for: a continuation skips words its head has just said. Without
  `seconds` (2026-10-28) the sample is the target's default length, or as long as the
  character's lines take when they have less to say (never under the target's minimum), so
  no time is left over for the model to fill. The take is a wav under `refs/_takes/voice:<id>/`, saved by a
  new `H3SaveRefAudio` node (like `H3SaveRefTake`), and `seriesmith.ref` reports it as usual.
- **Picking** a voice candidate copies it to the series config's `voice_sample` path for that
  character; when the character has none, it writes `refs/voices/<id>.wav` **and** sets
  `voice_sample` in the series config through the 9a save path (history copy), saying so in
  the response: `{"ref", "path", "series_changed": true}`.
- **`POST /seriesmith/refs/voice-from-take`** `{ep, ref, shot, take, pass, start, end}`: cuts
  `start..end` seconds out of that take's audio (`peaks.clip_audio` picks the file) into a
  new candidate with `source: "from_take"`, recording the shot, take and span. This is the
  no-model path: a line the model already spoke in a take becomes the voice sample.
- **Defaults:** `PUT /seriesmith/refs/defaults` and `GET /seriesmith/refs`'s `defaults` gain
  `voice_target` / `voice_target_source`; the series config's `refs.voice_target` and a
  per-ref `target` override layer as for images.
- **[changed 2026-11-02] The voice model is one list** (`targets.voice_targets`): the audio
  targets and the video targets whose target.json sets `capabilities.dub_track` (H3 Ref2VA,
  FastH3 Omni, LTX-2.5; `GET /seriesmith/targets` says it as `capabilities.dub_track`).
  `refs.voice_target` and `PUT /seriesmith/refs/defaults`' `voice_target` take any of them.
  An audio one is `defaults.voice_target` (what voice samples are made on); a video one is
  the new `defaults.dub_target` / `dub_target_source` (what a dub track renders on when the
  request names no target, and the Sound dialog's default), and voice samples then stay on
  `ltx2_voice` (`voice_target_source: "default"`): a video model makes dub tracks, not
  samples. Without a video choice `dub_target` is H3 Ref2VA (`"default"`).
- **CLI:** `kreagen` (and `seriesmith refs`) generate voice refs too, with `--voice-target` and
  `--from-take SHOT:TAKE:START-END`.
- **UI:** a voice ref row gets Generate (count, prompt, seconds), a candidate list with a
  player and the waveform (`GET /seriesmith/peaks`), pick / clear / discard / upload as for
  images, and "Use a line from a take…" — pick a shot and take, drag the span on its
  waveform, preview, then save it as a candidate.

### Phase 9c-A as built

Part A above is implemented: `seriesmith/track.py` (the readiness check, the recording, running
align), `seriesmith/align.py` writing through source, `edit.track_info` and three thin routes.
Each point is **[differs]**, **[added]** or **[settled]**, as for 9a and 9b. No field the
contract named changes shape except where marked [differs].

**`GET /seriesmith/align/ready`**
- **[settled]** `{"ready", "ffmpeg", "missing", "python", "install", "models"}` as the
  contract wrote them. `ffmpeg` is the path `shutil.which` finds (null when it isn't on
  PATH); `missing` lists `ffmpeg`, `numpy` and `faster-whisper` by their pip names, in that
  order; `install` is the pip line for the missing **packages** only, quoting the
  interpreter (`"…\python_embeded\python.exe" -m pip install faster-whisper`), and `""`
  when only ffmpeg is missing.
- **[settled] The interpreter** is `sys.executable`: inside ComfyUI that is its embedded
  Python, which is also what runs align (`edit.run_tool`'s rule), so the answer is about
  the Python that would really transcribe. Either Whisper counts: `openai-whisper` alone
  makes it ready.
- **[added] `packages`** `{"numpy", "faster-whisper", "openai-whisper"}`: the installed
  version (`""` when the package is there but has no metadata), null when it isn't
  installed. **[added] `ffmpeg_hint`** (a line to show when ffmpeg is missing) and
  **[added] `models.choices`** (the model names align takes) beside `models.default`.
- **[settled] The probe** runs `importlib.util.find_spec` and `importlib.metadata.version`
  in a subprocess of that interpreter, so it sees what align will; the answer is cached
  for 30 seconds per interpreter (`track.PROBE_TTL`), and if the subprocess can't run at
  all this process's own view is used instead. Nothing is imported, so the check is cheap
  and can't crash on a broken install.

**`POST /seriesmith/track`**
- **[settled]** `{ep, source_path}` (a file on this machine) or multipart `file`, as
  `/refs/import`: over `MAX_UPLOAD` is 413, a `file` in a JSON body is 400. The recording
  lands at `<ep>/audio/<name>`; a `source_path` already inside the episode is used where it
  is (`copied: false`), anywhere in the episode, not only `audio/`.
- **[settled]** The series config's `audio.track` (relative to the episode, forward slashes)
  and `audio.mode: "source_track"` are written through the Phase 9a save path — a copy in
  `<ep>/_history/`, an atomic write, the file's line endings and BOM kept — then the episode
  is rebuilt and `seriesmith.episode` goes out.
- **[added]** The answer is `{"track", "hash", "build", "path", "copied", "reformatted"}`:
  `path` is the recording's path relative to the episode, `copied` whether it was copied in,
  `reformatted` whether the whole series config was rewritten in the promote's format
  (2-space indent, key order kept) because it wasn't in it. **[added]** An optional `pass`
  (default `proxy`, as everywhere) picks which pass `track.aligned` counts.
- **[added] The name** is the upload's (or the source file's) basename, with anything
  outside `A-Za-z0-9 ._()-` turned into `_`, at most 120 characters, and the extension
  lowercased: it must be one of `.wav .mp3 .flac .ogg .m4a .aac .opus`, else 400 ("not a
  recording"). A missing file is 404. Nothing is written when the file is refused.
- **[added] An existing name** is never clobbered: the same bytes (size and sha1) are reused
  in place, other bytes go to `<stem>-2`, `-3`… So attaching the same file twice is a no-op,
  and a second `take 1.wav` from another folder keeps both.
- **[added] Clearing** (`{ep, track: null}`): `audio.track` goes, and the mode goes back to
  the one the series config had when the editor attached the recording. That mode is
  remembered in **overrides.json** (`{"audio": {"mode_before_track": "clone"}}`) — the
  editor's own state file, so the authored one carries no bookkeeping — and is dropped once
  it is used. With nothing remembered the mode becomes `generate`; a remembered `""` (the
  series config had no `mode` at all) removes the key again. The recording itself stays on
  disk.
- **[settled]** A series config that isn't valid JSON is 400 and nothing is written (the 9a
  rule).
- **[added, worth knowing]** Attaching a recording to a script that has no `audio:` windows
  yet makes the **final** build fail ("shot sh020: policy dub_keep_foley needs an `audio:
  in-out` window…"): `source_track` turns every dialogue shot into a dub. That is expected —
  aligning is the next step — so the route answers 200 with that `build` rather than
  refusing, and the editor can show it as "align to finish".

**`POST /seriesmith/align`**
- **[settled]** `{ep, track?, model?, snap?: true, dry_run?: false}` runs `align` in a
  subprocess (this Python, through `edit.RUN_SCRIPT`, with the episode as the working
  directory). `track` is a path relative to the episode (`/seriesmith/file`'s rules: 400 for one
  that climbs out or leads out through a link, 404 for a missing one); without it align
  takes the series config's `audio.track`. `snap: false` passes `--no-snap`, `model` passes
  `--model`. A non-boolean `snap` / `dry_run` or a non-string `model` is 400.
- **[settled] 409** when a dependency is missing, before anything runs: `{"error",
  "missing", "install", "python", "ffmpeg"}` (`GET /seriesmith/align/ready`'s fields).
- **[differs] A Whisper is only needed when there is nothing to read.** When the recording
  already has a transcript beside it (`<recording>.words.json`, newer than the recording),
  align never transcribes, so the 409 leaves the whisper out of `missing` and the run
  goes ahead; ffmpeg and numpy are still required. The body carries **[added] `words`**
  (whether that cache was found), so the editor can say "re-aligning needs no download".
  Re-aligning after a script edit is the common case, and on this machine — no Whisper
  installed — it is the only one that can run.
- **[settled] Progress** is `seriesmith.align` `{"ep", "stage", "pct", "text"}`, from align's
  own `--progress` lines: `transcribe` (10) when it starts transcribing or reads the cache,
  `match` (65) with the word and line counts, `write` (90) and `write` (100). A dry run's
  last event is `write` 100, "dry run — nothing written".
- **[added] The answer** is `{"ok", "dry_run", "report", "report_path", "changes", "notes",
  "recording", "duration", "words", "script_hash", "series_hash", "track", "build", "log"}`.
  `report` is align_report.md's **text** (a dry run has it too, though it writes no file);
  `report_path` is `align_report.md`, or null on a dry run. `changes` is one entry per shot
  in script order, `{"shot", "audio_in", "audio_out", "note"}`, with `audio_in` /
  `audio_out` null for a shot that keeps its `dur:`, and `note` carrying the report's lines
  about that shot (`keeps its dur:` when there is no other reason). `notes` is the report's
  whole list, `log` everything align printed (progress lines removed).
- **[settled]** `script_hash` / `series_hash` are the files' hashes after the write (what
  `PUT /seriesmith/source` wants as `base_hash`), null on a dry run. A dry run rebuilds nothing
  (`build: null`) and sends no `seriesmith.episode`; a real run does both.
- **[added]** align failing is 500 with its own last `!!` line as the message and the full
  `log` in the body. A run that outlives `track.ALIGN_TIMEOUT` (3600 s) is killed and says
  so.
- **[changed, refactor 3.3] A job.** After the checks above (400s, the 409), align is
  queued (`kind: "align"`, the serial `cpu` lane, with masters) and the route answers at
  once `{"job": {"id", "ep", "state": "running", "dry_run", "stage", "pct", "text",
  "result": null, "error", "started", "finished"}}`; a second align of the episode while
  one waits or runs is 409 `{"error", "job"}`. The `seriesmith.align` events carry `job`
  (its id), open with `stage: "start"` and close with `stage: "done"`, `state: "done"`,
  `result` (the answer above) or `state: "failed"`, `error` (align's failure, or
  `"canceled"` from Jobs: its subprocess is killed). **`GET /seriesmith/align/job?ep=`**
  is `{"job": {...} | null}`, the same object, for a page opened (or reloaded) while it
  runs. Stopped by a restart it is listed failed for Retry; one still waiting is queued
  again. Without a queue (a ComfyUI whose queue didn't start) it runs in the request and
  answers as before.
- **[added 2026-11-02] `vocals: true`** (default false) runs `align --vocals`: the
  recording's vocal stem is transcribed and cut instead of the mix. When no fresh stem
  sits beside the recording, the job first queues one (a `vocals` job on the local
  backend's lane, below) and waits for it; its progress says `stage: "vocals"`. The 409's
  "a transcript is already there" reads the stem's (`<recording>.vocals.wav.words.json`).
- **[added 2026-11-02] The vocal stem** (vocals.py, docs/SOUND.md phase 7; optional, off
  by default). **`POST /seriesmith/vocals`** `{ep, redo?}` queues the episode recording's
  stem on the local backend (`kind: "vocals"`: LoadAudio -> `SeriesmithVocals` ->
  SaveAudio, written as `<recording>.vocals.wav`) and answers `{"job": id, "stem": null}`,
  or `{"job": null, "stem": name}` when a fresh one is already there and `redo` isn't set;
  409 without a recording. **`seriesmith.vocals`** `{ep, recording, status: "ok" |
  "failed", error}` says how it ended. **`POST /seriesmith/track/dub_from`** `{ep,
  dub_from: "vocals" | "recording", pass?}` writes the series config's `audio.dub_from`
  (`recording`, the default, takes the key out), rebuilds, and answers as `POST
  /seriesmith/track`. The `track` object (episode status, these routes) gains `vocals`
  (a fresh stem is there), `vocals_words` (the stem's transcript) and `dub_from`.

**align itself**
- **[settled] No more `.bak`.** The script and the series config are written through
  `source` (`Source` / `write_source`): the old bytes go to
  `<episode>/_history/<name>.<stamp>` (the newest 30), the write is atomic and keeps the
  file's line endings and BOM — so a CRLF script stays CRLF, where the old write made it LF.
  The series config is rewritten in the promote's format (2-space indent, key order and
  non-ASCII kept), which is what it already did apart from the final newline. The console
  lines name `_history/` instead of `.bak`.
- **[added] `--progress`** prints one `##align {json}` line per stage and **[added]
  `--json PATH`** writes the run as the route reads it. Everything else about the CLI is
  unchanged: the same arguments, report, console output and exit codes, and `seriesmith
  align <ep> …` still passes its flags straight through.
- **[settled]** A cached `<recording>.words.json` newer than the recording is still used
  instead of transcribing — which is what makes all of this testable without Whisper.

**`GET /seriesmith/episode`: `track`**
- **[settled] `words`** is whether a usable transcript sits beside the recording: the cache
  exists **and** is newer than the recording, align's own rule, so a recording replaced
  after its transcript reads false (align would transcribe it again). It is false for a
  recording that isn't there.
- **[settled] `aligned`** is how many of the pass's shots carry a dialogue window
  (`audio_in`), counted from the build, so it stays 0 until the script has `audio:` lines
  and the episode is rebuilt. `edit.track_info(ep, pass)` gives the same dict to the two
  routes above without a full episode status.

**Tests**
- `tests/test_phase9c_track.py` (28): the readiness answers with a faked probe (and the real
  probe against this interpreter), the track route (by path, upload, in place, the `-2`
  rule, refusals, clearing and the remembered mode), the align route against a **stub
  align** that speaks the `--progress` / `--json` protocol (events, dry run, 409, a
  failure, a hang, the command line), and the real `align` driven by a **hand-made
  `<recording>.words.json` beside a generated wav** — no Whisper anywhere, since none is
  installed on this machine. The last group needs ffmpeg and numpy and skips without them.
### Phase 9c-B as built

Everything in **B. Voice refs, generated** is implemented. Each point is marked
**[differs]** (the contract said otherwise), **[added]** (the contract said nothing) or
**[settled]** (the contract left it open). Part A (recordings, `/track`, `/align`) writes
its own section.

**The `audio` target kind**
- **[settled]** `seriesmith/targets/audio/<id>/`, built exactly like the image targets: `TG.KINDS`
  gains `"audio"`, `TG.DEFAULT_AUDIO_TARGET` is `ltx2_voice`, and `GET /seriesmith/targets`'s
  `default` is now `{"video", "image", "audio"}` (it was `{"video", "image"}`).
  `GET /seriesmith/targets?kind=audio[&ready=1]` works as for the other kinds; `kind` must be
  one of the three, else 400. Readiness, requirement tiers, family resolution, `downloads`
  and `nodes` are the video/image code unchanged (`edit.readiness`).
- **[settled] `capabilities`** for an audio target: `{"mode": "t2a" | "voice_clone",
  "reference_audio": bool, "max_seconds": float, "negative_prompt": bool}`
  (`negative_prompt` **[added]**, as for the image targets).
- **[added]** `Target.seconds_range()` → `(default, max, min)` seconds and
  `Target.snap_seconds(s)` → `(seconds, frames, fps)`: an audio target declares a frame
  grid (`template.frames`) and a length range (`template.default_seconds` /
  `min_seconds` / `max_seconds`), and a request in seconds is clamped into the range and
  snapped onto the grid. `Target.voice_prompt()` / `Target.voice_line()` are the audio
  kind's code hooks, as `ref_prompt` is the image kind's.
- **[added] `series.json` `refs.voice_target`** joins `target` and `keyframe_target`
  (`targets.refs_block`, `targets.audio_target`); each key is validated against targets of
  its own kind, so `refs.target: "ltx2_voice"` is an error and so is
  `refs.voice_target: "krea2"`. `overrides.json`'s `episode` gains `voice_target`
  (`takes.EPISODE_FIELDS`). A per-ref `target` override on a voice ref must be an audio
  target (`PUT /seriesmith/refs/override`), and the same for an image ref.

**The `ltx2_voice` target**
- **[settled]** LTX-2.5 audio-only, on the same stack as the `ltx2` video target: the
  distilled 22B transformer through `LTXVAudioOnlyModel`, the LTX-2.5 gemma text encoder,
  `LTXVAudioOnlyEmptyVideoLatent` + `LTXVEmptyLatentAudio` concatenated
  (`LTXVConcatAVLatent`), `LTXVDualCFGGuider`, `LTXVScheduler` + `SamplerCustomAdvanced`,
  then `LTXVSeparateAVLatent` → `LTXVAudioVAEDecode`. `H3SaveRefAudio` takes `SaveAudio`'s
  place. No saved canvas has an audio-only LTX graph, so the workflow was written for this
  target (`seriesmith/targets/audio/ltx2_voice/workflow.json`, an API graph with titled nodes, known
  as `seriesmith_ltx2_voice.json`) and is resolved repo-first.
- **[settled] The model is the accelerator**, as the contract asks: the preset is the
  distilled transformer at 8 steps and audio cfg 1; `presets.final.base` is the LTX-2.5
  **dev** transformer at 30 steps and audio cfg 6 (both have real download records in
  ComfyUI-Manager's model list). A substitute must keep the wanted file's `distilled` /
  `dev` word. The text encoder and the audio VAE are required. `LTXVAudioVAELoader` is
  **not** used: it reads `models/checkpoints`, and the audio VAEs are installed in
  `models/vae`, which `VAELoader` lists.
- **[differs] `capabilities.reference_audio` is `false`.** The contract expected
  `LTXVReferenceAudio` to be used "when the ref has a sample to copy". The node is
  installed and the graph code wires it in (`seriesmith/targets/audio/ltx2_voice/target.py`
  `patch_graph`: `LoadAudio` + `LTXVReferenceAudio` between the model/conditioning and the
  guider, `identity_guidance_scale` from the preset), but **with the installed LTX-2.5
  transformers it produces silence**. Three live runs on 2026-09-19, identical to a run
  that gave 6.0 s of speech at peak 211/255, came back at peak 4/255 and 0/255 with no
  energy above the noise floor: a mono 5 s reference at `identity_guidance_scale` 3.0, the
  same at 0.0 (which only sets `ref_audio` on the conditioning, no extra pass), and a
  stereo 5 s reference at 3.0. ComfyUI's node is named "LTXV Reference Audio (ID-LoRA)"
  and only attaches reference tokens; the model has to carry the audio ID-LoRA weights to
  use them, and no such file is installed or recorded in ComfyUI-Manager's model list on
  this machine. So the path ships off, the two node classes are declared `optional` with
  the feature `"voice cloning (LTXVReferenceAudio)"` (a ComfyUI without them is
  `degraded`, not blocked), and turning it on is one `capabilities` flag plus a `models`
  entry for the weights.
  **Since 2026-10-28 `reference_audio` is `true`, by another path:** the sample's head is
  *held* at the start of the clip (a noise mask of 0, `targets/held_audio.py`) and LTX
  continues it; no ID-LoRA, and `LTXVReferenceAudio` is no longer used. The staged input is
  `{"reference_audio": name, "reference_seconds": s}`, the head cut between words
  (`audiocut.voice_clip`); the optional nodes are now the five core ones that hold it,
  feature `"voice cloning (a held voice sample)"`. docs/PLAN.md, "Voices across models".
- **[added] Live validation.** The repo's workflow was queued on the running ComfyUI
  0.36.0 (`POST /prompt`, polled on `/history`) with `SaveAudio` in the saver's place,
  because the live ComfyUI runs main's node pack. An 8.0 s request produced
  `h3voice/t8_00001.flac`, 402455 bytes, 8.01 s at 48 kHz, peak 216/255, 39 % of the
  envelope above the noise floor, median spectral centroid 4.1 kHz and ~6 envelope
  mean-crossings a second (a speech-shaped envelope). A control run with a "complete
  silence" prompt at the same settings gave peak 1/255. The graph `refs` itself builds
  (planned through `plan_generate` / `graph_for` on a scratch copy of the kitchen_sink
  fixture, its `H3SaveRefAudio` swapped back to `SaveAudio`) passed `check_graph` against
  the live `/object_info` and produced 6.01 s at peak 186/255.

**Generating**
- **[settled] `POST /seriesmith/refs/generate` on a voice ref** takes `seconds` as well as
  `count`, `seed_mode`, `seed`, `prompt`, `target` and `note`; `seconds` on anything but a
  voice ref is 400, and so is a length outside the target's range or a `target` of the
  wrong kind. The take is a wav under `refs/_takes/voice__<id>/`, and `seriesmith.ref` reports
  it as usual.
- **[settled] The brief** (`seriesmith/targets/audio/common.py voice_prompt`): "A clean voice
  recording of one speaker, close to the microphone, in a quiet room: one voice only, no
  music, no background noise, no other voices, no sound effects." then `<Name> is
  <the first sentence of their design>.`, `Voice: <the series config's voice line>.`,
  `About N seconds of speech.` (whole seconds, however the grid snapped it) and
  `<Name> says: "<line>"`. The line is the character's **longest** line in this episode's
  script (`longest_line`), else `NEUTRAL_LINE`.
- **[added] The sidecar** of a voice take records `seconds`, `frames`, `fps`, `line` and
  `line_source` (`"script"` | `"neutral"` | `"request"` | `"override"`), `target`, and
  `width`/`height` null. `GET /seriesmith/refs` take entries carry `seconds`, `line`,
  `line_source` and `target` (the model that made it; an imported take's when it was recorded)
  beside the existing `audio` path; a ref's `effective` carries `seconds`,
  `line`, `line_source` and `max_seconds`.
- **[added] A voice ref for every character.** `GET /seriesmith/refs` used to list
  `voice:<id>` only for subjects the series config already gave a `voice_sample`; it now
  lists one for every subject of kind `character` (props and vehicles never speak). A
  character with no sample has `path: null` and `exists: false` and can still generate.
- **[added]** A generated voice is closed by `H3SaveRefAudio` (below). When a graph keeps
  ComfyUI's own `SaveAudio` instead, `finish_from_history` fetches the file and **keeps
  its extension** (ComfyUI writes flac, not wav), renaming the take.

**Picking**
- **[settled]** `PUT /seriesmith/refs/pick` on a voice copies the candidate to the series
  config's `voice_sample` path. When the character has none it writes
  `refs/voices/<id>.wav` (under the ref's home, keeping the candidate's own extension)
  **and** sets `subjects.<id>.voice_sample` in the series config through the Phase 9a save
  path — a `_history/` copy, then an atomic write keeping the file's line endings and BOM,
  the JSON rewritten as a promote writes it (`promote.dump_series`: 2-space indent, key
  order kept). The answer adds `series_changed: true` beside the usual ref JSON (whose
  `path` is the new one).
- **[added]** `refs.set_voice_sample` is that write, and it is a no-op returning `False`
  when the line is already what it would set. It is the only thing outside
  `PUT /seriesmith/source` and the promote that writes `series.json`.
- **[differs] Clearing a voice** used to be 400 ("imported audio isn't picked"). A voice
  with a sample named can now be cleared like any ref: its live file goes, `_picks.json`
  records the clear, and the series config's `voice_sample` line is **left alone** (the
  editor never unwrites it), so the ref still lists and a later pick puts a file back. A
  voice the series config names no sample for is still 400 (there is nothing to clear).
  Discarding a voice candidate that is the pick clears it, as for images.
- **Auto-pick takes a voice with no sample** (changed 2026-11-02; it used to skip voices): a
  character whose voice has no live sample (none named in the series config, or its file
  missing) takes its first finished voice when `GET /seriesmith/refs` runs, the series config
  gaining its `voice_sample` (a `_history` copy kept). A live sample is never replaced, and a
  cleared one stays cleared; later voices wait to be picked.

**`POST /seriesmith/refs/voice-from-take`** (the no-model path)
- **[settled]** `{ep, ref, shot, take, pass, start, end, pick?, note?}`. `peaks.clip_audio`
  picks the file (the mp4 when it carries sound, else the take's `_h3.wav`), ffmpeg cuts
  `start..end` into a 16-bit PCM wav, and it becomes a candidate with `source:
  "from_take"`. The sidecar records `source_shot`, `source_take`, `source_pass`,
  `source_start`, `source_end`, `source_file`, `source_sha1` and `seconds`; the take JSON
  shows them as `from: {shot, take, pass, start, end}`.
- **[added]** The span must be between 0.2 s and 30 s and must start inside the take
  (400); a take with no sound at all is 409; a ref that isn't a voice is 400; ffmpeg
  missing is 500. The answer is the ref as `GET /seriesmith/refs` lists it plus `picked`,
  `take` and `source`. `pick` defaults to "only if the voice has no live file", as
  `/refs/keyframe` does — and that pick can write the series config, as above.

**`H3SaveRefAudio`** (`comfy_nodes/shot.py`)
- **[settled]** The audio twin of `H3SaveRefTake`: inputs `audio` (AUDIO) and `sidecar`
  (STRING). It writes a 16-bit PCM wav with the stdlib (`save_audio`, not torchaudio, for
  the reason `SeriesmithSaveTake` gives) beside the sidecar, named by the sidecar's `image` field
  and always given a `.wav` extension, then sets `status`, `finished`, `image`,
  `duration`, `sample_rate`, `channels` and `save_notes` atomically and sends `seriesmith.ref`.
  Only the first clip of a batch is kept; a failure is recorded, never raised.

**Defaults and the CLI**
- **[settled]** `GET /seriesmith/refs`'s `defaults` and `PUT /seriesmith/refs/defaults` gain
  `voice_target` / `voice_target_source` (`"editor"` | `"series"` | `"default"`), stored
  in `overrides.json` as `episode.voice_target`. `PUT /seriesmith/refs/defaults` with none of
  the three keys is 400, and a target of the wrong kind is 400.
- **[settled] `kreagen` (and `seriesmith refs`)**: `--voices` includes the voice refs in a run
  (**[differs]**: off by default, so an existing image run is unchanged),
  `--voice-target <id>`, `--voice-seconds N`, and `--from-take SHOT:TAKE:START-END` with
  `--pass final|proxy` (default proxy). `--from-take` needs the run narrowed to exactly
  one voice ref with `--only voice:<id>`, and says so otherwise; `--pick` forces the pick.
  A voice's row in the listing shows its length instead of a picture size, and the banner
  names the audio target on its own line.

### Phase 9c: fixes after merging

- **[fixed] `align_report.md` is skipped when looking for the episode's script** (`edit.SCRIPT_SKIP`, `seriesmith`). Without it, an episode whose script isn't `<folder>.md` had two `.md` files after an align, and every later build, `GET /seriesmith/source` and promote failed with "can't tell which .md".
- **[added] Audio `capabilities`** also carry `min_seconds` and `default_seconds`, so a picker can offer the range a generate accepts (outside it is 400).
- **[fixed] `GET /seriesmith/browse?files=audio`** lists `.aac` and `.opus` too, the same set `POST /seriesmith/track` accepts.
- **[added] The interpreter alignment runs in** (`track.align_python`): `SERIESMITH_ALIGN_PYTHON`, else this process's, else a `python` on PATH — the first that has numpy and a Whisper. The editor runs in ComfyUI's embedded Python, which usually has neither, while the system Python does; align is a subprocess either way. `GET /seriesmith/align/ready` reports (and its pip line names) that interpreter.
- **Known, not changed:** `POST /seriesmith/refs/voice-from-take` answers `picked` as a boolean (the refs listing's `picked` is a take number) and `source` as an object `{shot, take, pass, start, end, file}`; the editor refetches `/refs` instead of using it.

## Phase 9d: a shot's audio from elsewhere (contract written before building, 2026-09-19)

A clip in the cut plays its own take's sound, or the recording when the player/assemble is
in master mode. There is no way to say "this take's picture, that take's sound", which is
what a fluffed line in an otherwise perfect take needs. 9d adds a per-entry audio source.

### `cut.json`
A cut entry gains `audio`, absent or null meaning "this take's own sound" (today's
behaviour):
```json
{"shot": "sh020", "take": 3,
 "audio": {"source": "take", "shot": "sh020", "take": 1, "pass": "final",
           "offset": 0.0, "start": 0.0, "gain": 1.0}}
{"shot": "sh030", "audio": {"source": "file", "path": "audio/line_sh030.wav",
                            "offset": 0.0, "start": 0.0, "gain": 1.0}}
{"shot": "sh040", "audio": {"source": "none"}}
```
- `source`: `"take"` (any shot's take, either pass — its mp4's sound, else its `_h3.wav`,
  the `peaks.clip_audio` rule), `"file"` (a media file inside the episode, or beside a
  parent-folder series config), or `"none"` (silence under this clip).
- `start`: seconds into the source where the audio begins. `offset`: seconds it is shifted
  against the picture (positive = later; the gap is silence). `gain`: a linear multiplier,
  1.0 unchanged.
- The audio is cut or padded with silence to the clip's length on the cut's clock (after
  the dialogue window and the trims), so a clip's length never changes.

### Backend
- **`PUT /seriesmith/cut`** takes `audio` per entry: 400 for an unknown key, a `take` that
  doesn't exist or has no sound, a `path` outside the episode or with no audio stream, a
  negative `start`, or a `gain` outside 0–4.
- **`POST /seriesmith/cut/reset`** `what` also takes `"audio"` (and `"all"` clears it);
  **`/cut/copy`** copies `audio` with `"all"`.
- **`GET /seriesmith/episode`:** each shot's `cut` carries `audio` (as stored) plus
  `audio_file` (what will actually play, relative to the episode, null for `none`) and
  `audio_why` (short text for the badge, e.g. "sh020 t01" or "line_sh030.wav").
- **`assemble`:** lays the chosen audio under each clip instead of the take's, at
  `gain`, cut or padded to the clip. `--audio master` still wins, and now warns naming
  the clips whose own audio source it is overriding. `--audio none` is unchanged.
  `--audio h3`/`mp4` apply to clips without a source.
- **`seriesmith cut`:** `--audio SH take SHOT:TAKE[:PASS] [--at SECONDS] [--from SECONDS]
  [--gain G]`, `--audio SH file PATH [...]`, `--audio SH none`, `--audio SH own` (clear).
- **`GET /seriesmith/peaks`** already serves any episode file, so the editor can draw the
  source.

### Editor
- A clip's context menu gains **"Replace audio…"**: a window with the take's own audio at the
  top, a shot+take picker (takes with sound; the clip's own shot first), a file picker
  (browse `files=audio`, upload as `/refs/import` does), and "silent".
  - Both waveforms are drawn, the clip's picture length against the source, with the
    `start` and `offset` handles draggable and as number fields; a preview plays the clip
    with the chosen audio.
- A clip whose audio isn't its own shows a small speaker badge with `audio_why`; the
  Inspector's Cut section shows and clears it.
- In recording mode the badge is dimmed and the toggle says per-clip audio is ignored.

### Phase 9d as built

The backend parts above are implemented (`takes`: the `audio` field, its shape and what it
resolves to; `edit`: the checks, the status fields, reset/copy and `seriesmith cut --audio`;
`assemble`: the sound under the clip; the routes stay thin). Each point is **[differs]**,
**[added]** or **[settled]**, as for 9b. No field the contract named changes shape. The
"which file is a take's sound" rule stays in `peaks.clip_audio`, which assemble, the status
and the checks all call.

**`cut.json`**
- **[settled] The stored form is normalised** (`takes.audio_spec`): defaults are dropped, so
  `start`, `offset` and `gain` only appear when they aren't 0, 0 and 1. A take source always
  carries its `pass` (the entry's list pass when the writer left it out), so a copy between
  passes stays pointed where it was. `source: "none"` keeps nothing else: the knobs mean
  nothing under silence, and a picker may still send them.
- **[settled] `offset` may be negative** (only `start` is refused below 0): the sound is pulled
  earlier, which eats into the source exactly as a larger `start` would.
- **[added] The bounds on the numbers.** `gain` is 0–4 (`GAIN_MAX`), as the contract says.
  `start` is 0 to `SECONDS_MAX` (86400, a day) and `offset` is −`SECONDS_MAX` to
  `SECONDS_MAX`; NaN and infinity are 400. **That is a sanity bound, not a clamp to the
  clip**: the backend does not know or care how long the clip is, and an `offset` or `start`
  past the clip's end simply leaves silence there — the clip's length never changes either
  way. The editor's own clamp (|`offset`| ≤ the clip's length) is a nicety on top, and the
  backend will accept a source the UI would not have offered.
- **[settled] `shot` is required on a take source** (with `take`); `pass` is optional and
  defaults to the entry's list pass. A `shot` on a file or `none` source is 400.
- **[settled] `audio` is a known entry field** (`takes.ENTRY_FIELDS`), not an `extra`, and
  `resolve_cut` / `cut_entry_to_json` round-trip it. An `audio` in a hand-edited `cut.json`
  that `audio_spec` won't take is ignored, and dropped by the next write.
- **[settled] A take source is read from its pass's standard folder** (`renders/`,
  `renders_proxy/`); `assemble --subfolder` moves the pictures, not the audio sources.

**`PUT /seriesmith/cut`**
- **[settled] Every check is in `edit.check_audio`**, which `replace_cut` (the route) and
  `set_cut_entry` (the CLI) both run, so the CLI refuses exactly what the route refuses; it
  rewrites each entry's `audio` into its stored form as it goes. The 400s: an unknown key, an
  unknown `source`, a take source without a shot or a take, a `take` that isn't a number ≥ 1,
  an unknown `pass`, a key that belongs to another source (a `path` on a take source, a `take`
  on a file source, anything on `none`), a take that doesn't exist, a take with no sound
  (`clip_audio` finds neither an mp4 with an audio stream nor a `_h3.wav`), a path that isn't
  relative or climbs out of the episode, a file that isn't there, a file with no audio stream,
  a negative `start`, a `gain` outside 0–4, and a number that is NaN or infinite. Each names
  the shot.
- **[settled] `../` into a parent-folder series config's folder is allowed**, as for
  `/seriesmith/file` and `/seriesmith/peaks`; anything else that leaves the episode (including through
  a link) is 400. The path is stored with forward slashes.
- **[added] A locked entry** refuses an audio change the way it refuses a trim: `Locked` from
  `set_cut_entry` (`seriesmith cut --audio` without `--force`). As in 9b the server doesn't refuse
  it in a `PUT` — the UI does.
- **[settled] History** is the 9b one: a PUT that changes the audio copies the old `cut.json`
  to `_history/` and emits `seriesmith.episode`.

**`POST /seriesmith/cut/reset` and `/cut/copy`**
- **[settled] `what` gained `"audio"`** (`E.CUT_WHAT` is now `order, trims, audio, all`), and
  `"all"` clears or copies it with the rest. A **locked entry keeps its audio**, as it keeps
  its trims.
- **[settled] `/cut/copy` carries `audio` only under `"all"`** (and under the added
  `"audio"`): `what: "order"` and `what: "trims"` leave the target pass's audio sources
  exactly as they were.
- **[added] `/cut/copy` takes `what: "audio"` too**, copying only the audio sources; the
  contract only promised them inside `"all"`.
- **[settled] A copied source is copied as it stands** — a take source keeps the pass it
  names, so "sh020's final t01" is still that in the proxy cut. Nothing is re-checked: both
  passes see the same files.

**`GET /seriesmith/episode`**
- **[settled]** Each shot's `cut` carries `audio` (the stored object, or null), `audio_file`
  (relative to the episode, forward slashes) and `audio_why`. With no source all three are
  null. `audio_why` is `"sh020 t01"`, `"sh020 t01 (proxy)"` when the take is from the other
  pass, the file's base name, or `"silent"`.
- **[added] `audio_dub: true`**: the entry has no `audio` of its own and the shot's sound is
  dub (overrides.json `sound`), so the cut and export play the dub: `audio` is that dub as a
  source (`takes.cut_dub_spec`), `audio_why` `"dub: …"`. The editor never saves it into
  cut.json; an entry's own `audio` wins over it.
- **[added] `" (missing)"`** is appended to `audio_why`, and `audio_file` is null, when the
  source's file has gone (a discarded take, a deleted file). Nothing rewrites the entry: the
  badge says so, and assemble warns and lays silence.
- **[settled]** `audio_file` is exactly what `/seriesmith/peaks` takes as its `path`, so the
  editor can draw the source without resolving anything itself.

**`assemble`**
- **[settled] The order of precedence**: `--audio none` and `--audio master` ignore every
  source (master says which clips it is overriding, naming them); otherwise a clip with a
  source uses it, and `auto` / `mp4` / `h3` apply to the clips without one.
- **[settled] The clip's length never changes.** The source is written to a wav of exactly the
  clip's length first (`clip_track`): `atrim` for `start` (plus any negative `offset`),
  `volume` for `gain`, `adelay` for a positive `offset`, then `apad` bounded by `-t` — never
  `-shortest`, which drops a video frame. A source shorter than the clip is padded, a longer
  one cut. The wav is then muxed in (`normalise`) or fed to the re-encode (`conform`, with the
  new `ready` flag so a `trim_in` doesn't cut the sound a second time — it is already cut to
  the finished clip). Because both the wav and the picture are counted in the cut's frames, a
  placeholder from the other pass and a clip converted from another rate (a 16 fps take in a
  24 fps cut) line up like any other clip; both are tested.
- **[added] The made-up track matches the clips that are copied.** `normalise` takes a
  `layout` — the sample rate and channel count of the first clip that keeps its own sound and
  is stream-copied — and writes the silence, the wav and the encode at it (`-ar`/`-ac`). With
  nothing copied (a re-encoded cut, or `--audio h3`) there is no layout and ffmpeg's own choice
  applies to every clip alike, as before. This is what lets a sourced clip sit in a cut the
  concat demuxer still copies; it also fixes a latent mismatch that predates 9d.
- **[settled] An audio source does not force a re-encode.** Only the 9b reasons do (dialogue
  windows, trims, placeholders, rate or size changes).
- **[added 2026-10-04] Those reasons re-encode only their own clips.** The cut has a standard:
  how conform writes a clip of it (its size, rate and quality), read from a few frames conformed
  (`standard_sig`: codec, profile, level, pixel format, size, rate, time base, pixel aspect and
  the H.264 headers). A clip already encoded that way is copied; every other one is conformed to
  it — a derived take's 1:1 pixel tag, an NVENC upscale beside x264 ones. conform writes every
  clip untagged (`setsar=0`), as a render saves its takes, so a scaled clip matches too. When
  nothing needs re-encoding and the clips all agree, they are copied as they are, standard or
  not. The re-encoded clips are written in the copies' audio layout, and a copy whose own sound
  is in another layout is remuxed (`normalise`). Afterwards every re-encoded clip's headers must
  be the standard's, the picture's length its frames', and the frames either side of each join
  next to a re-encoded clip must decode to what went in. Any check failing re-encodes every
  clip, as before; so does `--reencode-all`, and so does a cut where nothing matches. A master's upscales are
  x264 CRF 12 slow, as conform's `master` is, so ep01 (18 trimmed clips of 323) re-encodes 18
  (assembly 2 minutes instead of 12).
- **[added 2026-10-04] Sound never runs past a copied clip's picture.** The concat demuxer starts
  the next clip where the longer stream ends, so a clip whose sound overruns its picture (ep01's
  sh1360 upscale: 22 ms) left a hole in the picture's timing and every later frame late. Such a
  clip is remuxed with its sound cut to the picture (`normalise` bounds its sound with `atrim`),
  in a copied cut too; the joined picture's length from its header must equal its frames
  (`timing_gap`). publish joins a picture-only copy of the cut for the same reason, checks the
  same length, and seeks by the picture's offset from the file's start (`picture_offset`): its
  join check had double-counted the start time on a cut whose picture starts after its sound,
  which is why every real master's titles fell back to re-encoding the whole cut.
- **[added] A source whose file is gone or has no sound is a warning, not a failure**: the clip
  goes silent and assemble prints `sh010: line.wav is not there or has no sound`. The run also
  lists which clips take their sound from elsewhere.
- **[added] `--check` and the `_shots.txt`** name the source (`audio sh020 t01`,
  `audio line.wav MISSING`, `audio silent`).

**`POST /seriesmith/audio/import`** (added after the contract, for the editor's file picker)
- **[added]** `{ep, source_path}` (a file on this machine) or multipart (`ep` + `file`), the
  same plumbing as `/refs/import` and `/track`. It saves the media into `<ep>/audio/` through
  `track.import_audio` (a thin wrapper on `place_recording`, so the naming rules are the
  track's: the name sanitised to `[A-Za-z0-9 ._()-]` and the extension lower-cased, `-2`,
  `-3`… on a clash, identical bytes reused rather than copied again, and a file already in the
  episode left where it is). It answers `{"path", "copied"}`, where `path` is relative to the
  episode with forward slashes and goes straight into a cut entry's `audio.path`.
- **[added]** The same allow-list as `/track` (`track.AUDIO_EXT`: `.wav .mp3 .flac .ogg
  .m4a .aac .opus`) and the same failures: 400 for another extension, a name that is only an
  extension, or neither `source_path` nor a multipart `file`; 403 for an episode outside the
  roots; 404 for a `source_path` that isn't there; 413 over `MAX_UPLOAD` (64 MB).
- **[added] The file is only a file.** It does **not** become the episode's dialogue
  recording (the series config isn't touched) and it is **not** a ref candidate; nothing is
  rebuilt and no event is sent, because nothing in the episode points at it until a
  `PUT /seriesmith/cut` does.

**`seriesmith cut --audio`**
- **[settled]** `--audio SH take SHOT:TAKE[:PASS]`, `--audio SH file PATH`, `--audio SH none`
  and `--audio SH own` (clear), with `--from SECONDS` (`start`), `--at SECONDS` (`offset`) and
  `--gain G`. The take may be written `3` or `t03`; the pass defaults to the cut's. `own` takes
  no knobs. A usage error exits 2, a refusal (no such take, no sound, a path outside the
  episode, a locked entry) exits 1. After the edit it shows the cut, where a clip with a source
  carries an `audio: <why>` flag.

**Known, not changed**
- **Discarding a take doesn't clear an audio source that names it** (it clears a *pick* of it,
  as before). The source then reads as `"… (missing)"` in the status, and assemble warns and
  lays silence, which is visible; rewriting other shots' entries on a discard is not.

## Phase 11: the graph handoff — the workflow a target renders with (as built, 2026-09-21)

A target's graph is looked up by name (`binding.workflow_name`), and a workflow **saved in
the running ComfyUI** under that name beats the repo's `workflow.json`
(`jobs.resolve_workflow`). Nothing in the editor used to say which one was in force, and
readiness judged the repo's copy while renders used the saved one. Phase 11 makes the
source visible, lets the editor hand a target's graph to ComfyUI for editing and take it
back, and points readiness at the graph that actually renders.

### Which graph is in force

`jobs.workflow_candidates(explicit, name, comfy_url, env, prefer_repo)` is now the one
place that knows the order — an explicit path, `$ENV`, the running ComfyUI's saved
workflows, `$COMFYUI_PATH/user/default/workflows`, then the repo's copy — and
`resolve_workflow` walks it, unchanged in behaviour.

`jobs.target_graph_source(target, comfy_url, with_graph=False)` classifies it:

```json
{"name": "H3_Ref2VA_Shotlist_v1.json",
 "source": "comfy",
 "where": "http://127.0.0.1:8188 (user seriesmith/workflows/H3_Ref2VA_Shotlist_v1.json)",
 "env": "SERIESMITH_MINIMAX_H3_REF2VA_WORKFLOW", "env_set": false,
 "installed": true, "differs": false,
 "repo": "…/targets/video/minimax_h3_ref2va/workflow.json", "error": ""}
```

- `source`: `env` | `comfy` | `saved` ($COMFYUI_PATH) | `repo` | `none` (nothing of that
  name: renders fail).
- `installed`: a copy is saved in the running ComfyUI under `name`, whether or not it wins
  (`$ENV` beats it).
- `differs`: the graph in force is not the repo's copy. **What a job patches is ignored**:
  `jobs.neutral_graph` blanks every widget the binding names (model, LoRAs, prompt, size,
  sampler, the model files, ...) and the loader's and saver's own inputs
  (`project_root`, the frozen shotlist, take, sidecar) before
  `jobs.graph_fingerprint` compares class-and-widget sets. Without that, a canvas that
  once rendered an episode looks edited because it still holds that episode's
  `project_root` — which is exactly what the first run on this machine reported.
  Node ids and canvas layout never count; adding or removing a node, or changing a widget
  no param covers (`UNETLoader.weight_dtype`, `BlockSparseAttention.min_tokens`) does.
- `error` collects a candidate that couldn't be read; the rest of the answer still applies.
- At most one request to ComfyUI: the walk stops once the answer can't change. For a caller
  asking about every target (`edit.target_graphs`, the route, `seriesmith targets`), ComfyUI's
  saved workflows are **listed once** (`saved_names`), so a machine that has saved none of
  them costs one request instead of one per target: 15 targets answer in about 0.1 s.
- `prefer_repo` (audio targets) only moves `$COMFYUI_PATH` after the repo copy. A workflow
  saved in the running ComfyUI wins for every kind.

### The ComfyUI client

`jobs.Comfy` gained the write side of ComfyUI's user folder, beside `userdata()`:

- `list_userdata(folder="workflows")` → the files in it, relative paths, recursive
  (`GET /api/userdata?dir=workflows&recurse=true`).
- `put_userdata(path, data, overwrite=True)` → `POST /api/userdata/<url-encoded path>` with
  the file as the raw body; returns its path relative to the user folder. With
  `overwrite=False` an existing file raises a `RuntimeError` naming 409 and writes nothing.
- `delete_userdata(path)` → `DELETE`; `False` when there was nothing to delete (404).

`_json` now goes through `_open`, which keeps the "ComfyUI `<code>` on `<path>`: `<body>`"
message, so callers can tell 404 / 409 apart by status.

### `GET /seriesmith/targets`

Every target gains `graph`, the block above **without** the graph itself (the editor never
needs the nodes). It is computed for all targets at once and cached per ComfyUI address for
`READY_TTL` (30 s), like readiness, and an install or a revert drops both caches.

### `POST /seriesmith/workflow/install`

```json
{"target": "minimax_h3_ref2va", "name": null, "overwrite": false}
```
Writes the target's repo `workflow.json` into the running ComfyUI's saved workflows, **byte
for byte** (a canvas save keeps its layout and `extra`), under `binding.workflow_name`.
From then on that saved copy is what the target's renders use — that is the point: open it
in ComfyUI, edit, save.

- `name` saves a scratch copy under another name instead; the answer's `renders` is then
  `false`, because no render looks that name up. It must end in `.json` and hold no `..`
  segment (400); `""` means "the name the binding looks up", as omitting it does.
- 409 when a workflow of that name is already saved and `overwrite` isn't true. The editor
  asks before replacing it, since the file may hold the user's edits.
- 400 for an unknown target, or one that ships no `workflow.json`; 502 when ComfyUI refuses
  the write.
- Answer: `{"ok": true, "target", "installed": "<name>", "renders": true|false, "graph": {…}}`.

### `DELETE /seriesmith/workflow/install?target=<id>[&name=…]`

Deletes that saved copy, so the target renders the repo's graph again.
`{"ok": true, "target", "deleted": true|false, "name", "graph": {…}}` — `deleted: false`
when ComfyUI had none. **`$ENV` is never written or deleted**: when it is the source, the
editor disables both buttons and names the variable instead.

### When a graph is re-read

seriesmith holds no long-lived copy of a workflow. **`POST /seriesmith/render` resolves it per
request** (`base_for`'s cache is local to the handler), so saving a workflow in ComfyUI is
picked up by the very next render — no restart, no cache to clear. `render` resolves once
per run, for the same reason. What it reads is the **saved file**, not the canvas: an edit
nobody saved is invisible.

The only caches are for display and readiness, both keyed so an edit can't hide in them: the
`graph` block is kept `READY_TTL` (30 s) per ComfyUI address, and the node check's key
carries a digest of the graph's own shape (`edit._graph_key`), because a saved workflow
keeps its name when it is edited — keying on the name alone would answer for the graph as it
was when ComfyUI started.

### Readiness judges the graph in force

`edit.target_nodes(t, graph=None, where="")` takes the graph a render would use (cached
per target *and* `where`), and `edit.readiness(..., graph_of=…)` takes a
`graph_of(target) -> (graph, where)`; `edit.target_graphs(targets, comfy_url)` builds
them and `edit.graph_lookup` turns them into that callable. The routes and
`seriesmith targets` pass one, so a saved graph with a node this ComfyUI lacks makes the target
`not_ready` with that class in `nodes_missing` — previously invisible, because only the
repo's copy was read. Without `graph_of` the repo copy is still used, as before.

### CLI

`seriesmith targets` prints a `graph` line per target (the workflow name, where it comes from,
`edited here`, and "a saved copy exists but doesn't win"), and `--json` gains `graphs`.
Two new flags, both needing a reachable ComfyUI:

- `--install-workflow <target> [--name X] [--force]`
- `--revert-workflow <target> [--name X]`

### The editor

The What's missing window (now the **Models** window) is where a target's detail already lives, so the **Graph** card
sits at the top of it: the workflow name, where it comes from, an "edited here" chip when
`differs`, and one button — **Copy to ComfyUI** (with a confirm before replacing a saved
file) or **Revert to the repo's copy** when a saved copy is in force. `$ENV` shows the
variable and no buttons. The all-targets table gains a Graph column (`repo` / `ComfyUI` /
`$VAR` / `missing`, plus `· edited`).

### Found on the way

On this machine `H3_Ref2VA_Shotlist_v1.json` was already saved in ComfyUI, so every H3
render from the editor had been using that canvas copy rather than the repo's, and
`krea2_refs_t2i.json` the same for reference images. Both agree with the repo's copies, but
nothing said so. That is the case Phase 11 exists to make visible.

## H3 reference cost, and `ref_image_size` per pass (measured 2026-09-22)

(Measured with `H3SLAAttention`; every H3 model uses Spark since 2026-12-16,
docs/SPARSE_ATTENTION.md.) What a shot costs on `minimax_h3_ref2va` is its **sequence length**, and the sparse-attention
node (`H3SLAAttention`) makes that worse than linear: reference and prompt tokens are
**pinned** — kept dense while video tokens are sparsified — so a token of conditioning costs
several times a token of video.

Measured on one shot (sh008, 73 frames, 4 references), fitting S = tokens-per-latent-frame ×
(latent frames + references) + prompt:

| render size | tokens per latent frame (= per reference) | S | pinned blocks |
|---|---|---|---|
| 672×384 (`match`) | 338 | 8,370 | — |
| 864×480 (`match`) | ~522 | ~12,600 | ~50 |
| 864×480 (`max`) | ~1,825 a reference | 17,808 | 140 |
| 1344×768 (either) | 1,325 | 31,074 | 140 |

Three things follow, all of them checked against renders rather than reasoned about:

- **A reference costs exactly one latent frame** — four frames of video. Four references on a
  73-frame shot are ~22% of the sequence.
- **Under `match`, the file's own size is irrelevant.** A 4096×1024 character strip and a
  1024×1024 filler both cost 833 tokens at 864×480: the node puts every reference on the
  render's latent grid. So `panel_mode` is an identity lever, not a speed one.
- **`max` only costs extra below full resolution.** At 1344×768 the cap binds and `max` and
  `match` are the same; at 864×480 `max` is 3.5× per reference, because the video shrinks with
  the pass and the references don't. A reduced-resolution pass on `max` is the worst case.

So `ref_image_size` is a **binding param** (`MiniMaxH3ReferenceToVideo.ref_image_size`) with a
value in each preset: `max` on `final`, `match` on `proxy`. The compile writes it into the
shotlist's `defaults`, so it is frozen per take and no longer depends on what a saved canvas
holds. The goldens moved for it on 2026-09-22 (proxy graphs and both shotlists' `defaults`).

### Where a take's own time goes (`save_ms`, 2026-09-22)

`SeriesmithSaveTake` times each thing it writes and records it in the take's sidecar:

```json
"save_ms": {"audio": 120, "mp4": 1840, "thumb": 60, "strip": 410, "total": 2430}
```

Only the steps that ran appear (`frames` just with `save_frames`, `audio` only when the model
made some, and `dub_keep_foley`'s Demucs pass is inside `audio`); `total` is their sum, in
whole milliseconds. **What it found straight away** (73 frames at 864x480): the thumbnail and
the timeline's contact strip are 85 ms together, the wav is 2 ms, and the mp4 was **4.5 s** —
because the encoder wrote the whole clip out as PNGs to feed ffmpeg. It now pipes raw RGB
instead (`_encode`), measured at 3.9 s -> 1.1 s for the same file, so a take saves ~2.8 s and a
240-shot proxy pass about 11 minutes. `save_frames` still feeds ffmpeg the PNG sequence it
wrote, since those files are wanted anyway. ComfyUI reports only the whole graph's "Prompt executed in", so this is
what tells an ffmpeg encode from the strip's eight full-frame LANCZOS resizes when a take
feels slow — the pipeline's saver writes an mp4, a wav, a thumbnail and the timeline's contact
strip where a stock graph writes one mp4. `time.perf_counter` costs ~100 ns a call, so the
measuring is free. The same fields reach `takes`' sidecar contract.

**Unused subject sockets are empty** (2026-09-22). The loader used to pad them with the plate
(`while len(refs) < 3`), so a one-subject shot sent the same picture three times. Tested
first, because the fix depended on it: `MiniMaxH3ReferenceToVideo` accepts `None` on an
optional reference socket **and does not renumber the rest** — the plate stays `<Picture 4>`
whatever comes before it. (The ComfyUI canvas collapses the visible input list when a link is
removed, which is what made padding look necessary; the API graph keeps the names.) So no
prompt changed, no golden moved, and no override needed migrating.

Measured on a one-subject shot at 864x480, same seed, same frozen shotlist:

| | S | kept blocks | pinned | take |
|---|---|---|---|---|
| padded (4 pictures) | 12,942 | 93/203 | 63 | 17.6 s |
| empty sockets (2 pictures) | 11,306 | 64/177 | 38 | **14.0 s** |

3.6 s a shot — more than the tokens alone imply, because fewer pinned references also let SLA
sparsify harder (54% -> 64%). On a 229-shot episode (156 one-subject, 64 two-subject) that is
379 references it no longer sends, about 11 minutes of a proxy pass.

**Correction (2026-10-05): the node does renumber.** `MiniMaxH3ReferenceToVideo` drops a `None`
socket, and the text encoder labels only the pictures it is given, counting from 1
(`comfy/text_encoders/minimax.py`, unchanged since H3 support landed on 2026-08-03): the
table's "2 pictures" were `<Picture 1>` and `<Picture 2>`. So from 2026-09-22 a shot with fewer
than three subjects sent its plate as `<Picture n+1>` under a prompt naming `<Picture 4>`
(ep01-ep03 of Porchlights: 833 of 879 shots), and the plate reached H3 unnamed; the room still
came out right from the prompt's words. Unused sockets now hold a 32x32 grey placeholder
(`PLACEHOLDER_SIZE`): H3's smallest canvas, never enlarged, so each costs a 2x2 latent and a
few vision tokens, and the plate is `<Picture 4>` again. No prompt or golden changed.

## Phase 12: a show's own targets, from any ComfyUI workflow (as built, 2026-09-21)

A target was code plus data in this repo. Now a show can have targets of its own — data
only, in `<show>/targets/<id>/target.json` — and seriesmith can propose that file by reading a
workflow. This is the contract.

### 12a: the builtin prose compile, and a second target root

- **`seriesmith/targets/generic/video_prose.py`** is the compile every loader-less prose video target
  uses: the story IR to shotlist entries, ref slots, keyframes, the graph helpers. It was
  `seriesmith/targets/video/wan/common.py`, moved and parameterised; `wan/common.py` is now a thin
  binding that gives it Wan's wording (`Style`) and re-exports the helpers the three Wan
  targets' `patch_graph` use. Golden output is unchanged.
  - `Style(build_prompt, silent_dialogue)`: the prose writer and the `--check` line about
    dialogue a silent model can't voice. `style_for(target)` picks it when a caller doesn't:
    a target that makes no sound gets the Wan writer (dialogue as silent acting), one that
    does gets the ltx2 writer (soundscape, spoken lines). `recipe.prompt: "prose_silent"`
    asks for the silent writer on a target that *could* make sound.
  - The silent warnings and the shotlist's default `audio_policy` now come from the target
    (`capabilities.audio`, `recipe.policies`) instead of being Wan's constants.
- **`"code": "builtin:<name>"`** in target.json imports `targets.generic.<name>` instead of
  a module beside target.json (`Target.module`). A custom target with no `code` defaults to
  `builtin:video_prose` (`Target.default_code`), so it ships no Python at all.
- **`"code": "builtin:router_video"`** (2026-10-12): a video model on Comfy Router described
  by data. Its `router.inputs` says where each part of a shot goes in the model's own
  request: a field (a dotted path: `prompt`, `parameters.seed`, `instances.0.prompt`) or a
  list it's appended to, with an item template (`$prompt`, `$url`). Inputs: the prompt,
  the negative, the length (`min`/`max` or `values`, whole seconds, `as: "str"`), the
  resolution (names like `720p` / `2K`, sizes like `1280x720`, or by height), the ratio
  (`values`; `with_frames` for frame mode), the seed (`max`), the sound (`on`/`off` when
  it isn't true/false), the references (`max`) and the first and last frames. `via` says
  how pictures go in (`seedance`: the virtual library); `router.draft` turns on
  Seedance's Draft -> Final. A character's 4-panel sheet goes up as the one panel the
  shot wants. Seedance 2.5 is this module plus data.
  `router.provider` asks another provider for the model (fal, higgsfield, runware,
  wavespeed: Router translates the model's own arguments to its input) and
  `router.fallback: false` stops Router trying another when it's down; they're sent as
  Router's `model_provider` / `fallback_provider` query on the queued submit (comfy-sdk
  0.4 sends them on `run` only), and the take's record says who served it
  (`model_request.served_by`, from `X-Comfy-Router-Fallback-Provider`).
- **A show's own targets** live in `<show>/targets/<id>/target.json`, where `<show>` is the
  folder holding series.json — the episode folder, else its parent (`TG.show_folder`). The
  kind is read from the file (there is no kind folder). `TG.load_target(id, kind, root=…)`
  and `TG.list_targets(kind, root=…)` take a show; `TG.use_roots(...)` (a context manager)
  and `TG.add_thread_root(root)` put one in force for the current thread, so the deep
  callers that only have an id — planning, a retarget, readiness — see them unchanged.
  Targets are cached per folder, so two shows may each have a `my_wan`.
  - **Where the roots are set:** `build` (its `-o` root), `render` (each episode),
    `seriesmith targets <ep>`, and `api.check_ep` — which registers the episode's show
    after validating it. The `handler` decorator clears the thread's roots before and after
    every handler, so one request can't inherit another show's targets (the routes run
    handlers on pooled threads).
  - A custom target that takes a built-in's id is **ignored** (the built-in is what
    renders); `TG.shadowed_custom(root)` finds such folders, and saving one is refused.
- **Keyframes without code:** `binding.inputs` is the declarative form of the graph surgery
  a target would otherwise write in Python:
  ```json
  "inputs": {"first": {"class_type": "LoadImage", "field": "image",
                       "disconnect": {"class_type": "Wan22ImageToVideoLatent",
                                      "input": "start_image"}}}
  ```
  With a staged keyframe the loader gets its name; without one the `disconnect` input is
  popped, so the graph renders from the prompt alone and `prune` drops the loader. This is
  exactly what `wan22_ti2v`'s hand-written `patch_graph` does, and the two agree node for
  node (`tests/test_phase12.py`).

### 12b: proposing a target.json from a workflow

**`seriesmith/inspector.py`** reads a graph and proposes the target.json that would drive it. Nothing
in it writes.

```
inspect_graph(data, object_info, model_list, target_id=, label=, workflow_name=, extra=)
  -> {"proposal", "matched", "ambiguous", "warnings", "models", "nodes", "unbound",
      "problems"}
```

| what | how it is found |
|---|---|
| saver | the terminal node, matched against the savers the shipped targets replace (`CreateVideo`, `SaveVideo`, `SaveImage`, `SaveAudio`), taken from the targets themselves so it can't drift |
| prompt / negative | walk each sampler's or guider's `positive` / `negative` conditioning back to the node holding the text; a node with several text fields (a StringConcatenate after a system prompt) takes it in the last, and says so. Two such nodes of one class are told apart by their titles, else by what they feed and that node's title (the Positive / Negative Prompt encoders) |
| widgets | by name: `seed`/`noise_seed`, `steps`, `cfg`, `sampler_name`, `scheduler`, `shift`, `denoise`, `width`, `height`, `length`, `fps`. Several of one class with equal values become `all: true`; several that disagree are an **ambiguity** for the author. A widget fed by another node still counts — a render cuts that link (LTX's resolution picker) — and says so |
| the saver's own | `fps`, `shot_id`, `audio_policy` are bound to the saver whenever it has them |
| models | every combo widget whose choices are a models folder's files. The **folder** is found by asking which folder lists that file, the **param name** from the loader class (then the folder, then the widget name), the **family** by running the file name through the patterns every shipped target declares (`known_families`). Two loaders of one class are told apart by what they feed (`feeds`: a VAE into `VAEDecodeAudio` is the audio VAE) or by their titles (Wan's high / low noise). One file loaded by several nodes becomes one param with a list of widgets (LTX 2.3) |
| template | `size_multiple` from the width widget's `step`, `frames.step` from the length widget's, `frames.base` from its default, `fps` from the video node, `max_size` from the size the graph is set to |
| audio | `generate` only when something that outputs AUDIO actually reaches the saver: a `CreateVideo` with nothing in its `audio` input is a mute video |
| keyframes | one `LoadImage` becomes `binding.inputs.first`, its `disconnect` inferred from what it feeds |
| presets | `final` is the values the graph holds now; `proxy` the same at half the long side |
| downloads | the canvas save's own `properties.models` (real URLs, never a guess) |
| nodes | classes whose `python_module` is not ComfyUI's own, so readiness reports a missing pack |

`frames.max` is the one thing no graph states: it is a guess, always in `warnings`, and the
probe render is what catches it. Widgets no param covers are listed in `unbound` — they keep
the graph's value for every shot.

**Measured against the shipped targets** (their own workflows, their own hand-written
bindings): 17/17 params recovered for `wan22_ti2v`, 18/18 for `wan22_i2v`, 15/15 for
`minimax_h3_fl2va`, 18/19 for `wan22_vace` (its VACE strength is model-specific), and 12/15
for `ltx2` (its multi-widget specs and an uninstalled upscaler).

Routes:

- **`GET /seriesmith/workflows`** — the workflows saved in this ComfyUI; `target: true` marks one
  an seriesmith target already drives.
- **`POST /seriesmith/targets/inspect`** `{workflow | graph, ep?, id?, label?}` → the answer
  above plus `can_save`. 404 for a name ComfyUI hasn't got, 400 for a graph with no saver.
- **`PUT /seriesmith/targets/custom`** `{ep, target}` validates (`IN.validate_spec`) and writes
  `<show>/targets/<id>/target.json`. Validation resolves every binding param against the
  graph **as a job prepares it** (the saver takes its node's place first), so a spec that
  would fail at queue time fails here. 400 lists every problem in `problems`. With
  `{ep, id, draft}` instead it only flips the draft flag.
- **`DELETE /seriesmith/targets/custom?ep=…&id=…`** removes one.
- **`GET /seriesmith/targets`** takes `ep` (a show's own targets are included) and each target
  gains `custom` and `draft`.

CLI: **`seriesmith target-from-workflow <workflow> [<episode>] [--id X] [--label X] [--save]
[--every-show] [--json]`** prints the proposal, what it matched, what it guessed, and with
`--save` writes it: into the episode's show, or with `--every-show` beside the settings,
for every show (no episode needed).

### 12c: the editor

The What's missing window (now the **Models** window) — where a target's detail already lives — gains **This show's own
targets**: each one with `draft` / `ready`, its workflow, and buttons for **Probe render**,
**Enable for shots**, **Back to draft** and **Remove**. **Add a target from a workflow…**
opens a wizard: pick one of ComfyUI's saved workflows, Read it, then confirm the handful of
fields no graph states (id, name, the frame grid, the size multiple, fps, sound, prompt
style), settle any ambiguity from a list of candidate widgets, and Save as a draft.

A **draft** is saved but not offered: `videoTargets()` leaves it out of the shot and episode
pickers, so a target nobody has rendered with can't quietly become an episode's model. The
probe render queues the episode's first shot on it at the proxy pass; look at the take, then
**Enable for shots**.

### 12d: deferred, on purpose

Subject references for custom targets. Sheet composition, panel choice and backgrounds are
code (`seriesmith/helpers/refsheet.py`, per-target recipes), and a JSON DSL for them would be
the wrong abstraction — the same call the plan's decision table makes about prompt formats.
A custom target that needs subject refs gets a repo folder.

## Hosted models, limits and your own workflows (as built, 2026-10-12)

Comfy Router models as data (video: `builtin:router_video`; image: `builtin:router_image`),
seriesmith's limits form for every model, models for every show, and workflows that end in
any save node, video or image. The editor's side: EDITOR.md, "The Models window" on.

### Where models live

`seriesmith/targets/<kind>/<id>/` (built-in), `<settings dir>/targets/<id>/` (every show's:
`scope: "user"`) and `<show>/targets/<id>/` (one show's). `GET /seriesmith/targets` gives
each target `scope` (`builtin` | `user` | `show`), `limits` (a video or hosted image
target's, below), `draft` (true while not offered for shots or refs) and `shipped_draft`
(a built-in that ships as a draft). The Router built-ins are written by
`tools/make_router_targets.py` from `tests/fixtures/router_schemas/` and its limit
corrections; `tests/test_router_inspect.py` checks they're current.

Settings (`settings.json`, beside which the user folder sits): `enabled_drafts` (built-in
drafts switched on for every show) and `target_limits` (`{id: limits}`: this machine's
changes to built-ins, applied as each loads).

### `GET /seriesmith/router/models[?ep=…]`

Router's catalog for the wizard's picker, read with the account's key and kept an hour:
`{models: [{id, provider, model, kind: "video" | "image" | "other", text_only, added?}]}`.
`kind` is a guess from the name (`router_inspect.kind_of`); `text_only` when the name says
text-to-video; `added` the target that already drives it. 409 without a key, 502 when
Router can't be read.

### `POST /seriesmith/targets/router-inspect`

`{model, ep?}` → `{proposal, mapped, unplaced, warnings, shared, limits}`. An image model
(by `kind_of`) is read by `router_inspect.propose_image`, a video one by `propose`, which
refuses one that takes no picture (400). `shared`: `{limits section: [{input, field,
text}]}`, the schema fields written for several models at once — this model's limit is in
their prose. `limits`: the proposal's (`seriesmith.limits.describe`).

### `POST /seriesmith/targets/router-dryrun`

`{ep, target: target.json | id, limits?, pass?, shot? | ref?, view?}` → what a Router
target would send, nothing uploaded or paid: `{ok: true, shot, model, arguments,
routing?, prompt_chars: {written}}`, each picture as `{file, via?}`; or `{ok: false, shot,
why}` (a first-frame model on a shot with no first keyframe). A video target is tried on a
shot (default the first with a subject); an image target on a ref (default the first
character; a keyframe shows its pictures going in), planned as a hosted edit model plans it.
`limits` are written in first (the wizard's changes).

### `POST /seriesmith/targets/prompt-preview`

What a video model's prompt comes to on one shot, with the templates as they stand in the editor.
Nothing is saved, uploaded or paid for. Body `{ep, id, shot?, ref?, view?, pass?, template?, request?,
inputs?, arguments?, required?, target?, limits?, count?}`: `template` and `request` stand in for the
saved ones (`""` is the model's own), `inputs` (`{value: where it goes, or null}`) and `arguments` for
a hosted model's mapping, `target` is a hosted model's target.json not saved yet, in place of `id`,
and `limits` the limit changes to apply to it. `required` (the schema's) adds `unfilled`, and `count`
adds `takes_on_model` and `samples` (a shot of each kind to try: dialogue, voiceover, several
subjects, silent, with a first frame, without one). An image model takes `ref` and `view` in place
of `shot`, a voice model `ref` (a character with a voice), and a hosted music model `ref` as one of
the episode's cues (default: its first song, else its first cue; 404 with none): the cue is planned
on the model as a render plans it (on the other pass when this one isn't built), `shot` is the cue's
id, and `cues` lists the episode's (`[{id, label, kind}]`).

Returns `{ok, why?, id, label, scope, hosted, shot, pass, editable, changed, template, request,
shipped: {template, request, inputs, arguments}, problems: {template, request}, parts, request_parts,
prompt, sent, limit, overridden, entry, model, arguments, routing, request_error, inputs,
fixed_arguments, rows, unfilled, takes_on_model, samples}`. `rows` is one per value a hosted model takes:
`{role, what, spec, field, now}`. `editable` is
false for a model that writes its own prompt. A wrong template is listed in `problems`, and the
rest is worked out without it. 404: no such model or shot, or no build yet.

### `PUT /seriesmith/targets/prompt`

How a model's prompt is written and where a hosted model's values go, for this show. Body `{ep, id,
template?, request?, inputs?, arguments?}`; empty or left out is the model's own, so all empty is Back
to shipped. A built-in or every-show model's change goes in `<show>/targets/overrides.json`, a show's
own model's in its target.json. Build the episode afterwards: its shots hold their prompts. 400: a
wrong template (`problems`), a required field nothing fills (when the schema can be read), or a model
that writes its own prompt. Returns `{ok, id, path, changed}`.

### `GET /seriesmith/providers`

The providers on this machine: `{providers: [{id, label, base_url, source, untested, has_key,
key_from_env, env_name, endpoints, docs, definition}]}`. A key is never returned.

### `PUT /seriesmith/providers`

Add or replace a provider's definition on this machine. Body `{definition}`. 400: what's wrong with
it (`hosts`, the other hosts the key goes to, are host names: `host` or `host:port`). Returns
`{ok, id, path, key_dropped, providers}`: `key_dropped` when the definition sends the key to a host
the one it replaces didn't, so the key saved for it was removed (typed again to use it there).

### `DELETE /seriesmith/providers`

Remove this machine's definition. Query `{id}`. Returns `{ok, deleted, providers}`.

### `PUT /seriesmith/providers/key`

Set a provider's key, write-only; `key: null` removes it. Body `{id, key}`. Returns `{ok, id, providers}`.

### `POST /seriesmith/providers/draft`

A provider set up from what its docs give; nothing is saved or sent to it. Body `{text, answer?, poll?,
poll_answer?, path?}`: `text` is the cURL that starts a generation, an OpenAPI document, or an address: that document's, or a docs page whose HTML shows either, or whose Markdown source beside it (`<page>.md`) has the example and a JSON Schema. That source's example answers fill in `answer` and `poll_answer` unless given.
Or `{form}`: a form as edited. Returns `{form, definition, problems, notes?, model?, paths?}`. A key in
a pasted cURL isn't kept, only how it was sent.

### `POST /seriesmith/providers/check`

Whether a provider can be reached with a key, by one read that starts nothing: asking after a job that
doesn't exist. Body `{definition, key?}`: `key`, else the one saved, but only when this definition
sends it to no host the saved definition doesn't (400 otherwise: type the key). The key isn't kept. Returns
`{reached, key_ok, status, says}`. A 401 or 403 can be the key or a firewall in front of it.

### `GET /seriesmith/lines`

An episode's lines from a voice model (`seriesmith/lines.py`), costing nothing. Query `ep`, `target?` (default:
the voice model). Returns `{available, why?, label, service, paid, lines: [{id, shot, who, name, text, chars,
status: missing | ok | changed, speaker, picked, takes}], characters: [{who, name, lines, chars, speaker, source,
to_make}], to_make: {lines, chars}, no_speaker, recording, can_lay}`.

### `POST /seriesmith/lines/generate`

Queues a take of each line in `lines`, else of each without one matching the script, of one character with
`who`. Paid on a provider; on a local voice model (LTX's) it's your GPU, from the character's description,
continuing its sample if it has one, else its first line. Body `{ep, confirm_chars, target?, lines?, who?,
backend?, retry?}`: `confirm_chars` is the total shown, and any other is **409**. A
character with no speaker is **400**. Nothing is sent in either case. Returns `{queued, errors}`;
`seriesmith.lines` follows each. Each finished take is checked (seriesmith/linecheck.py, a thread of
the runner's): `takes[].checks` `{v, seconds, expected, gap, words: {heard, match, model} | {why},
flags}`, `flags` of `words` (under takecheck.WORDS_MATCH), `long` (over 2 x the line's spoken length +
2 s) and `gap` (2 s or more under -20 dB of its loudest, between its first and last sound: a
pause between sentences is 1-1.4 s). `retry: {tries: 1-5,
paid?}` makes another take of a line whose take is flagged, `tries` times (on a provider or a partner
node only with `paid`), then picks the best of them (no flags, then the words heard, then the shortest
silence).

### `POST /seriesmith/lines/character`

A character's whole file (multipart `file`, or `source_path`) kept in `audio/lines/sources/<who>.wav` and queued
to be cut into a take per line, costing nothing. Body `{ep, who}`. Whisper hears it, unless `<file>.words.json`
is beside it (**409**, as align's, when Whisper isn't here). Returns `{job}`; the plan's `characters[].source`
follows it, with `{status, lines, cut, unheard, notes}`.

### `POST /seriesmith/lines/pick`

Which finished take of a line is used. Body `{ep, line, take}`.

### `POST /seriesmith/lines/lay`

Costs nothing. Lays each line's picked take in script order, with the pauses silent shots give, into
`audio/lines/lines_recording.wav`, writes its timings beside it, and attaches it as the dialogue track. Body
`{ep}`. Returns `{path, seconds, lines, timed, guessed, notes}`. Then `POST /seriesmith/align` as for any recording.

### `POST /seriesmith/sound/line_up`

Queues sliding a shot's dub so its first word lands on the first word of the take the cut plays. Whisper hears both, and
nothing is rendered. Body `{ep, pass, shot}`. Returns `{job}`. The slide is `GET /seriesmith/dubs`' `offset`.

### `PUT /seriesmith/sound/model`

For a take rendered to its shot's dub: whether the cut plays what the model gave back with it (`on` true), not the dub.
Body `{ep, shot, on}`. Changes no render.

### `PUT /seriesmith/sound/offset`

Sets that slide by hand, in seconds, or 0 to put it back. Body `{ep, shot, offset}`. Changes no render, so nothing goes stale.

### `GET /seriesmith/providers/voices`

The speakers a provider has, costing nothing. Query `service`, `list?` (an id from the provider row's
`voices.lists`), `search?`, `after?`. A list marked `free` is read with no key when there isn't one, and
then has no search or further pages; any other needs the key (**400**). Returns `{voices: [{id, name,
preview, about, category, labels}], next}`; **502** with what the provider said. A ref row for a voice
carries the speakers picked as `speakers`.

### `PUT /seriesmith/refs/provider-voice`

Gives a subject a provider's speaker, in the series config (`subjects.<id>.voices.<service>`), or takes
it away with a null `id`. Body `{ep, subject, service, id, name?, preview?}` (`preview`: the provider's clip, to hear it again). Returns `{ok, changed}`. A variant
shares its base's voice (**400**). A hosted voice take without a speaker is refused before it's queued.

### `POST /seriesmith/providers/read-spec`

A model's API reference read into a proposed target, nothing saved or sent to the provider. Body
`{service, model, kind? (video, image, audio (a voice) or music), text, path?}`: `text` is an OpenAPI document or its address, an example
cURL, an example request's JSON, or a docs page's address. Returns `{proposal, mapped, unplaced,
warnings, form, paths, schema, auth?, limits, model}`. An OpenAPI document with several requests and
no `path` returns `proposal: null` and the `paths` to choose from. A key in a pasted cURL isn't kept,
only how it's sent. A reference's fixed `X-` header is kept in the form's `headers`. With `model` empty, a docs page's address and a provider whose first step has
`{model}` in its address, the page's request gives the id, returned as `model`.

### `POST /seriesmith/targets/schema`

The fields a Router model's schema has, read with the account's key and kept an hour; reading one is
free. Body `{model}`. Returns `{available, why?, required, fields: [{path, type, required, values?,
min?, max?, about?}]}`.

### `PUT /seriesmith/targets/limits`

`{ep?, id, limits}` changes a video or hosted image target's limits: a built-in's on this
machine (settings `target_limits`; `limits: null` puts it back as shipped), a user or show
target's in its own target.json (validated). A local workflow's pictures and sound are its
graph's: only its length, size and `pictures.needs_first` change (400 otherwise); a local
image workflow's not at all. → `{ok, id, path, target}` (the target as listed again).

Limits (`seriesmith/limits.py`): video `{length: {frames: {step, base, max}, fps, trained?,
seconds?: {min, max} | {values}}, size: {multiple, fit, long_side?, pixels?, sizes?,
resolutions?}, prompt: {max_chars?}, pictures: {references, first, last, needs_first,
via?}, sound, editable}`; hosted image `{size: {ratios?, resolutions?, sizes?, min_pixels?,
max_pixels?}, prompt, pictures: {references, via}, editable}`. A listed built-in whose
limits are changed here adds `overridden: true` and `shipped` (what it shipped with).

### `PUT /seriesmith/targets/custom`, additions

`scope: "user"` saves for every show (`"show"`, the default, in the show's folder);
`limits` are written into the target first. `{ep, id, draft}` on a built-in that ships as a
draft switches it on or off for every show (settings `enabled_drafts`), its target.json
untouched; on a user target, saved where it lives. `DELETE` finds a user target too.

### `POST /seriesmith/targets/inspect`, additions

`kind`: `auto` (the default: `inspector.guess_kind` — a video node, a frame count or a video
save makes it video), `video` or `image`. An image workflow is proposed as an image model
(`builtin:workflow_image`): its LoadImage nodes are `binding.references`, so with any it's
an edit model (`capabilities.mode` / `max_refs`). The saver is read from `/object_info`
(`inspector.generic_saver`: the graph's output nodes, a video file before an animation
before frames, a save before a preview; a node taking a finished video has the node making
it replaced), its other outputs in `saver.drop`, never read for params. The answer adds
`notes: [{level: "error" | "warning" | "info", text}]` (errors first; `warnings` stays).

### Takes and jobs

A hosted take's record: `remote` (Router's state while it runs: "waiting at Router (#2 in
line)" / "running on Router"; the take's `status` stays `queued` until it's collected);
`model_request.provider.cost` (a video take) or `provider.cost` (a ref take) when the result
carries one, in the provider's own units. The job (`GET /seriesmith/jobs`): `info.remote`,
the same words.

## LTX-2.5: the quality profile and ingredients references (as built, 2026-09-19)

Two additions to the `ltx2` target. Both are decided **at queue time**, from the model file
the job loads and the ref files on disk, so a build is byte-for-byte what it always was:
`shotlist.ltx2[_proxy].json` gains no key, and the `tests/golden` shotlists, reports and
`refs_todo` are unchanged. No route changed either; what the existing ones now show is
below.

### 1. The quality profile: the dev transformer

`ltx2`'s presets are the **distilled** LTX-2.5 transformer, distilled for the workflow's
fixed 8-step base schedule at `video_cfg` 1 — which is why `steps` has always been recorded
and not patched. The **dev** (non-distilled) transformer takes real steps and guidance, so
`target.json` `recipe.sampling` gives each transformer its own schedule and the job picks
one by the file name (`match`, case-insensitive globs):

| mode | picked by | what patch_graph does |
|---|---|---|
| `distilled` (the recipe's `default`) | `*distilled*`, and anything unmatched | nothing: the workflow's own 8 + 3 step ManualSigmas at cfg 1. A `steps` set for the shot earns a take note saying it can't bite. |
| `dev` | `*dev*` | the base stage's ManualSigmas becomes an **LTXVScheduler** at the job's `steps` (30 unless the shot set another), `max_shift` 2.05 / `base_shift` 0.95 / stretch / terminal 0.1, fed the base stage's own video latent; both guiders get `video_cfg` / `audio_cfg` 4.0 and 1.0; both `KSamplerSelect`s get `euler_ancestral`. The refine keeps the workflow's 3-step 0.85 schedule at cfg 1. |

- **Selecting it** needs nothing new: it is the shot's `model`. A series config profile
  (`{"target": "ltx2", "model": "ltx-2.5-22b-dev-transformer-comfy-int8-convrot.safetensors"}`)
  picked with `profile:` on a shot or a sequence, a `model:` line, the series config's
  `series` block for a whole episode, `PUT /seriesmith/override` `fields.model` for one shot, or
  `POST /seriesmith/render` `model` for one run. Precedence is the usual one.
- **Turning it off** is naming the distilled file again (or clearing the override).
- **The take records it.** `steps` on the sidecar is the real count, and the frozen
  shotlist carries `cfg`, `audio_cfg`, `sampler`, `refine_cfg` and `refine_sampler`
  (`job.values`, as the `base` preset's settings are). `notes` gets "the quality profile
  (LTX-2.5 dev transformer): 30 steps, video_cfg 4.0, audio_cfg 4.0, euler_ancestral".
- **Readiness**: `models.quality_model` is an **optional** param whose `default` is the dev
  file and whose `feature` is "the quality profile (LTX-2.5 dev transformer)". It has no
  widget of its own — `model` is the widget — so it exists only so `wanted_files` /
  `GET /seriesmith/targets?ready=1` / `seriesmith targets` can say whether the extra is installed.
  Without it the target is `degraded`, never `not_ready`, and the distilled default renders.
  `LTXVScheduler` is an optional node with the same feature.

### 2. Reference sheets with the 2.5 ingredients IC-LoRA

When a shot's subjects and plate have picked refs on disk **and**
`ltx-2.5-22b-ic-lora-ingredients-0.9.safetensors` is installed, `ltx2` now composes the
same reference sheet `ltx2_ingredients` composes (its `sheet_spec` / `h3_refsheet.py`, from
`ltx2`'s own `recipe.reference_sheet`) and conditions the clip on it. Otherwise the shot
renders exactly as `ltx2` always did.

- **The panels come from the shotlist entry**, not from a new build key: the entry's
  `subjects` (characters first, then props and vehicles) against the shotlist's `subjects`
  map (`kind`, `sheet`), then `background` as the plate. A character contributes the face
  panel of its 4-panel sheet on a one-character `close` / `cu` shot and the three-quarter
  body panel otherwise, as on H3 and `ltx2_ingredients`.
- **`GET /seriesmith/targets`**: `capabilities.reference_sheet` and `capabilities.subject_refs`
  are now true for `ltx2`. `capabilities.prompt` stays `"prose"` — the *built* prompt is
  prose; the two-part one is written at queue time (as `minimax_h3_fl2va` writes its
  alignment line then).
- **Ref slots** (`GET /seriesmith/shot`, the sidecar's `refs`): the keyframes as before, then
  `sheet panel N` for each panel, with `subject` where there is one. **All of them are
  `optional`**, so they never appear in `missing_refs` and never block a shot — a missing
  file only leaves that element off the sheet. They carry no `role`, so `stage_inputs`
  doesn't upload them one by one; their `sha1` in the sidecar is what makes a take
  `ref`-stale when a view is re-picked.
- **At queue time** (`jobs.stage_inputs` → the target's `stage_inputs`): the sheet is
  composed at the render size, uploaded as `seriesmith/<sha1>.png`, kept in the take as
  `<shot>_tNN_refsheet.png` (`slot: "reference sheet"`, `role: "sheet"`), and `inputs` is
  `{"sheet": "seriesmith/<sha1>.png"}`. The take's frozen shotlist gains `panels` (what was
  actually on the sheet) and its `prompt` becomes the IC-LoRA's two labelled parts,
  written by `ltx2_ingredients`' prompt writer: `Reference sheet: …\n\nGenerated video: …`,
  with a subject that is on the sheet named but no longer described. A **prompt override is
  never rewritten**. If the build is out of date the built prose prompt renders with the
  sheet and a note says so.
- **Nothing here can stop a render.** Unlike `ltx2_ingredients`, where composing is fatal,
  a ref that isn't a readable image, or a Python without PIL, leaves the shot rendering
  from the prompt alone with a note.
- **The graph**, wired as ComfyUI's LTX-2.5 ingredients template wires it: `LoadImage` →
  `ResizeAndPadImage` (**the stage's own size** — the base stage samples at half the output,
  so the guide must match) → `RepeatImageBatch` (the clip's frame count) →
  `LTXAddVideoICLoRAGuide` at `frame_idx` 0, whose `latent_downscale_factor` is the second
  output of `LTXICLoRALoaderModelOnly` (the IC-LoRA at strength 1.0, the model card's
  default). Only the guided stage's guider reads the patched model, and one `LTXVCropGuides`
  per stage takes the guide frames back off (shared with the last-keyframe patch, so a shot
  with both gets one crop per stage, not two).
- **Length**: the reference video is exactly the clip's length. The model card asks for
  ≥ 121 frames, but `LTXAddVideoICLoRAGuide` refuses a guide longer than the latent
  ("Conditioning frames exceed the length of the latent sequence"), so a shorter shot
  renders with a note that identity may weaken. A 121-frame (5.04 s) shot is the bucket.
- **Turning it off** is `lora: none` on the shot, the sequence, a profile (`"loras":
  ["none"]`) or the series config's pass block — an empty LoRA list means no sheet. That is
  the opposite of `ltx2_ingredients`, where the IC-LoRA is put *back* into a list that
  doesn't name it, because that target is pointless without it.
- **Readiness**: `models.reference_lora` is an **optional** param (family
  `ltx2.5-ic-lora-ingredients`, folder `loras`, loader `LTXICLoRALoaderModelOnly`) whose
  `default` is the IC-LoRA and whose `feature` is "reference sheets (LTX-2.5 ingredients
  IC-LoRA)"; `LTXICLoRALoaderModelOnly`, `LTXAddVideoICLoRAGuide`, `RepeatImageBatch` and
  `ResizeAndPadImage` are optional nodes with the same feature. Missing → `degraded`, and
  the shot renders without a sheet. When `resolve_models` hasn't run (a dry run, or ComfyUI
  not asked) the target's own file is assumed, as every other unresolved param is.
- **`ltx2_ingredients` is untouched.** It still renders LTX-2.3 with the 2.3 IC-LoRA, its
  panels are still required, and its sheet still blocks a shot that is missing one. The two
  functions `ltx2` reuses from it, `panel_view` and `sheet_spec`, took an optional
  `sheet` argument so each target reads its own `reference_sheet` recipe.

### Where the numbers came from (live, 2026-09-19)

About twenty 97-frame (4.04 s) 768×512 runs of one scratch shot on this machine's ComfyUI,
one job at a time, seed 12345 throughout. Two settings are **not** in any published template
and were decided here:

1. **`scheduler.latent`.** `LTXVScheduler` assumes 4096 tokens when nothing feeds its
   optional `latent`, and shifts as if the latent were far bigger than a 384×256×97 base
   latent (1248 tokens) really is. Unwired, every dev run came out soft and painterly with
   mangled hands at cfg 3 and 4. Wired to the base stage's video latent **before any guide
   widens it** (a reference sheet doubles the sequence), it is right.
2. **`euler_ancestral`.** ComfyUI's LTX-2 dev templates use plain `euler`, but they run the
   dev checkpoint with the distilled LoRA on it. On the bare 2.5 dev transformer `euler`
   stayed soft at every cfg tried; `euler_ancestral` — which the distilled 2.5 workflow
   itself uses — came out crisp. cfg 3, 4 and 5 were all good; 4 is the shipped middle.
   20 steps was flatter than 30 for 6 s less, so 30 stands.

With a reference sheet the dev transformer wants other settings again
(`recipe.sampling.modes.dev.with_sheet`): the IC-LoRA reads the sheet as frames *in context*
with the clip, and an ancestral sampler re-injects noise over those frames too — on the dev
model at real guidance that speckled the figure and made it come and go over three runs.
Plain `euler` holds it, and guidance comes down to 3.0 (ComfyUI's ingredients graph advises
cfg near 1; the dev model needs more than 1 to resolve at all, and at cfg 1 it was a blur).
**Distilled + sheet is still the cleaner picture of the two**, and the take says which it
used.

Measured, same prompt, same seed, 97 frames at 768×512, 24 fps, audio present in all four:

| what | model | steps / cfg / sampler | time | mp4 |
|---|---|---|---|---|
| today's default, no sheet | distilled | 8 / 1 / euler_ancestral | 39 s | 1.06 MB |
| the quality profile, no sheet | dev | 30 / 4 / euler_ancestral | 39 s | 1.30 MB |
| the new default, with a sheet | distilled | 8 / 1 / euler_ancestral | 30 s | 0.59 MB |
| the quality profile with a sheet | dev | 30 / 3 / euler | 39 s | 0.99 MB |

The sheet's effect is unmistakable: without it the shot invented its own kitchen and its own
version of the character; with it, the plate's kitchen (tiles, ceiling panels, floor) and
the sheet's character (bob, glasses, apron, trousers, shoes) are both reproduced.

**Verdict on the quality profile (the user, looking at the clips, 2026-09-20): distilled
won every pairing, with a sheet and without.** So the profile stays opt-in and unused by
default, and "dev is crisper without a sheet" (this section's earlier claim, an agent's own
reading of the frames) is withdrawn. Keep it only as a lever to re-test if LTX ships new
dev guidance, and change the default only on fresh side-by-sides. The sheet itself is a
separate matter and is on by default: nobody disputed it.

## Presets as pictures (2026-10-19)

What the editor offers to pick from, each preset filling a text that stays editable
(`seriesmith/presets/`: `relight.json`, `look.json`, and their sample pictures under `img/`,
made by `tools/make_preset_samples.py`).

### `GET /seriesmith/presets[?kind=relight|look|framing|camera|look_builder|cue]`
```json
{"relight": [{"id": "rain", "label": "Rain", "group": "weather", "for": ["place", "subject"],
              "texts": {"place": "Change only the weather: it is raining steadily, …",
                        "subject": "Change only the light and the weather on the figure: …"},
              "images": {"place": "relight/rain-place.jpg", "subject": "relight/rain-subject.jpg"}}],
 "look": [{"id": "neon_noir", "label": "Neon noir", "group": "live action",
           "text": "a live-action neo-noir thriller shot on 35mm anamorphic lenses: …",
           "image": "look/neon_noir.jpg"}]}
```
- A relight preset's `texts` are the edit instruction by what is edited: `place` for a location
  plate, `subject` for a character's view or a prop (`for` lists the ones it has; the portrait
  lights are `subject` only). It goes to `POST /seriesmith/refs/generate` as the `prompt` of an
  `edit`, like any instruction.
- A look's `text` is a `style.look` line, and its `parts` the same look in the look builder's
  rows (`{"medium": "live_action", "lens": "anamorphic", …}`).
- `look_builder` (the series form's): the rows, in order, each `{"id", "label", "camera_row",
  "options": [{"id", "label", "clause", "drawn"?, "image"?}]}`. The line is the medium's clause
  then each picked row's, joined by semicolons; a `drawn` medium leaves out the `camera_row`
  rows (`presets.compose_look`, and the editor's `lib/lookBuilder.ts` alike). The picks are
  kept in the series config's `style.look_parts`.
- `framing` (the shot form's): `{"id": "cu", "label": "Close-up", "group": "close", "hint":
  "the face", "image": "framing/cu.jpg"}`; the `id` is the `size:` value.
- `camera` (the shot form's): `{"id": "push_in", "label": "Push in", "group": "dolly", "move":
  "pushes in", "image": "camera/push_in.mp4"}`; `move` is how the `camera:` line starts, and
  the sample is a short silent clip.
- `cue` (the cue window's Preset; `cue.json`, no pictures): `{"id": "lullaby_waltz", "label":
  "Lullaby waltz", "group": "Score" | "Song", "hint": "when to use it", "fields": {"kind":
  "score" | "song", "style", "bpm", "meter"?: "3/4", "key"?: "G major", "shape": [{"name",
  "share", "words", "from", "to", "orchestra"?: {"music box": 3}}]}}`. The shares are the
  sections' fractions of the cue (summing to 1), `from` / `to` their energies (1-5), and
  `orchestra` each family's level in the section (0 off to 3 lead). The editor turns it into the
  cue's spec (`lib/cue.ts` applyPreset): whole bars from the shares over the cue's bars at the
  preset's tempo, the orchestra per bar, the arc cleared, then one `PUT /seriesmith/cue`.
- `images` / `image` name a sample picture only once it is made. `group` is for grouping the
  tiles. `kind` answers with that list alone; another kind is 400.
- Your own looks and relights follow the shipped ones, in the group `yours` with `"own":
  true`; their pictures are named `own/<kind>/<id>.jpg?v=<time>`. One whose picture is being
  rendered has `"rendering": true`, one whose render failed `"picture_error"`; listing them
  makes a finished render the tile.

### `POST /seriesmith/presets/own`
Body `{"kind": "look" | "relight", "label", "id"?, "text"?, "parts"?, "place"?, "subject"?,
"picture"?: {"ep", "ref", "view"?, "take"?}}`: keep one of your own presets for every show on
this machine (`presets.save_own`), in `presets.json` beside the settings file. A look needs
`text` (and may carry its builder `parts`); a relight its instruction for a `place`, a
`subject` or both. `id` replaces that one of yours; without it the id comes from the label,
made unique against the shipped presets and yours. `picture` (a ref's take, or its live
picture without `take`) becomes its tile, a JPEG 480 px on its long side. Returns the preset
as the list gives it. 400 for another kind, no name, no text or instruction, or an `id` you
don't have; 404 for an unknown ref.

### `POST /seriesmith/presets/own/picture`
A picture for one of your presets (`preset_pictures.py`): `{"kind", "id", "from": {"ep", "ref",
"view"?, "take"?}}` (a ref's take, or its live picture), `{"kind", "id", "from": {"ep", "pass",
"shot", "take", "time"}}` (the frame at `time` seconds into a shot's take), or multipart
`kind`, `id` and `file` (a picture of yours: png, jpg, webp). Kept as a JPEG 480 px on its
long side. Returns the preset as the list gives it. 400 for a preset you don't have or no
picture given; 404 for an unknown ref.

### `POST /seriesmith/presets/own/render`
Body `{"kind", "id", "target", "backend"?}`: render the picture of one of your presets on the
sample scene, as the shipped ones are: a look drawn on the woman in red at the tram stop, on
`target` (an image model); a relight as an edit of the sample street (a `place` wording) or
of the woman on it (a `subject` one), on `target` (an edit model; another is 400). It runs on
the queue in a scratch episode beside the settings (`presets/_work`); the list gives the
preset `rendering: true` until it lands. Nothing renders unless this is asked. Returns the
queued take.

### `POST /seriesmith/presets/own/delete`
Body `{"kind", "id"}`: forget one of your own presets and its picture. 400 when you have no
such preset.

### `GET /seriesmith/presets/image?name=look/neon_noir.jpg`
The sample (a JPEG about 480 px wide; a camera move's a silent H.264 clip about 360 px wide,
`video/mp4`), by the name the list gave. A name that isn't one made: 404.
