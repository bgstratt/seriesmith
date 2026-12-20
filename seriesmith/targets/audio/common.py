"""
What every audio target shares (targets/audio/<id>/): the wording of a voice
reference, and the line the voice is asked to say.

A voice ref (`voice:<subject>`) used to be import-only: someone recorded a
person and dropped the wav in. An audio target generates it instead, as an
image target generates a character sheet. The brief is written once, here, so
switching the voice target changes the model, not the brief:

    A clean voice recording of one speaker ... <Name> is <design>.
    Voice: <the series config's `voice` line>. <Name> says: "<line>"

`line` is what the voice should say: the character's own lines in this
episode's script, longest first, as many as fill the sample's length
(`voice_line`), said in script order, so the sample is in their own words with
nothing left over for the model to fill with invented ones (a short line in an
8 s sample came back padded, seen live 2026-10-28); with less dialogue than
that, the sample is made as long as what there is (`spoken_seconds`). A
character with no dialogue yet gets NEUTRAL_LINE. Lines from the script are
opened with OPENER ("Hello, this is Mia speaking."): a model continuing a held
sample won't say again what the sample's head just said (Charming's sample
opened with "Cindy... the selection is over." and a continuation asked for it
skipped it, live 2026-10-28), so the head is a sentence no shot asks for. A
generate continuing a held sample opens with OPENER_HELD instead: its head has
just said OPENER, which the continuation skips, and the take (picked, the next
sample) must still open with a sentence no shot asks for. The take's sidecar records the
sentence (`line`), so a candidate can be judged against what it was asked to
say.

Stdlib only.
"""
from __future__ import annotations

# A character who says nothing in this episode still needs something to say:
# one sentence, plain words, a wide spread of vowels and consonants.
NEUTRAL_LINE = ("Hello — this is how I sound when I am just talking, calmly and "
                "clearly, one sentence after another.")

# What a sample from the script opens with: about 1.8 s, so the head a model
# continues (audiocut.voice_clip, 1.5-2.5 s) ends in the pause after it.
OPENER = "Hello, this is {name} speaking."
OPENER_HELD = "And this is how I sound."

# What a voice sample must not be. An audio target with a `negative` widget
# takes it from its preset; this is the wording they share.
NEGATIVE = ("music, song, singing, instrumental, score, crowd, applause, second voice, "
            "noise, static, hum, distortion, clipping, heavy reverb, echo, silence")


def _clean(text: str) -> str:
    return " ".join((text or "").split())


def _sentence(text: str) -> str:
    text = _clean(text)
    if not text:
        return ""
    text = text[0].upper() + text[1:]
    return text if text[-1] in ".!?\"'" else text + "."


def longest_line(story, subject: str) -> str | None:
    """The longest thing `subject` says anywhere in an episode's story IR, as
    one line of text; None when they say nothing (or there is no story)."""
    best = ""
    for sq in (story.sequences if story is not None else []):
        for sh in sq.shots:
            for d in sh.dialogue:
                if d.speaker != subject:
                    continue
                text = _clean(getattr(d, "line", "") or "")
                if len(text) > len(best):
                    best = text
    return best or None


def lines_of(story, subject: str) -> list[str]:
    """Everything `subject` says in an episode's story IR, in script order,
    each line once."""
    out: list[str] = []
    for sq in (story.sequences if story is not None else []):
        for sh in sq.shots:
            for d in sh.dialogue:
                text = _clean(getattr(d, "line", "") or "") if d.speaker == subject else ""
                if text and text not in out:
                    out.append(text)
    return out


def spoken_seconds(text: str, pace: str = "normal") -> float:
    """How long `text` takes to say at `pace` (core.speech), with air either side."""
    from seriesmith.core import speech as SP
    return (SP.syllables(text) / SP.SPEECH_RATE.get(pace, SP.SPEECH_RATE["normal"])
            + SP.HEAD_AIR + SP.TAIL_AIR)


def voice_line(story, subject: str, seconds: float | None = None,
               pace: str = "normal", name: str | None = None,
               held: bool = False) -> tuple[str, str]:
    """(the words to say, where they came from: "script" | "neutral"): an
    opener first (OPENER_HELD continuing a `held` sample, else OPENER with
    `name`); then the longest line, and the next longest while they all still
    fit `seconds` (None: the longest alone), in script order."""
    lines = lines_of(story, subject)
    if not lines:
        return NEUTRAL_LINE, "neutral"
    head = ([OPENER_HELD] if held else
            [OPENER.format(name=_clean(name))] if _clean(name or "") else [])
    chosen = [max(lines, key=len)]
    if seconds:
        for ln in sorted(lines, key=len, reverse=True)[1:]:
            if spoken_seconds(" ".join(head + chosen + [ln]), pace) <= float(seconds):
                chosen.append(ln)
    return " ".join(head + [ln for ln in lines if ln in chosen]), "script"


def words_line(story, subject: str, seconds: float | None = None, pace: str = "normal",
               name: str | None = None, held: bool = False) -> tuple[str, str]:
    """voice_line for a model that's sent the words alone (a provider's
    speaker, or a local model that clones a clip): the character's own lines
    with no opener, as there's no held head for a continuation to skip."""
    return voice_line(story, subject, seconds, pace, None, False)


def words_prompt(name: str, voice: str = "", design: str = "", line: str = "",
                 seconds: float | None = None) -> str:
    """voice_prompt for such a model: the words and nothing else (a
    description would be read aloud)."""
    return _clean(line) or NEUTRAL_LINE


def voice_description(name: str, voice: str = "", design: str = "") -> str:
    """How a character sounds, for a model told it apart from the words (Qwen
    VoiceDesign's instruct): the first sentence of their design, as
    voice_prompt has it, and the series config's `voice` line."""
    parts = []
    who = _clean(design).rstrip(".")
    if who:
        parts.append(_sentence(f"{_clean(name) or 'The speaker'} is {who.split('. ')[0]}"))
    if _clean(voice):
        parts.append(_sentence(f"Voice: {_clean(voice)}"))
    return " ".join(parts)


def delivery_instruction(delivery: str) -> str:
    """How a line is said, its script note (`NAME (excited): ...`), as an instruction for a model
    that takes one beside the words: "" for none."""
    d = _clean(delivery).rstrip(".")
    return _sentence(f"Delivery: {d}") if d else ""


def voice_prompt(name: str, voice: str = "", design: str = "", line: str = "",
                 seconds: float | None = None) -> str:
    """The brief for one generated voice sample. `name` is the character's,
    `voice` the series config's `voice` line, `design` their design (its first
    sentence: what they look like matters only as far as it says how they
    sound), `line` what they should say."""
    line = _clean(line) or NEUTRAL_LINE
    parts = [f"A clean voice recording of one speaker, close to the microphone, in a "
             f"quiet room: one voice only, no music, no background noise, no other "
             f"voices, no sound effects."]
    who = _clean(design).rstrip(".")
    if who:
        # one sentence of the design: the rest is about how they look
        who = who.split(". ")[0]
        parts.append(_sentence(f"{name} is {who}"))
    if _clean(voice):
        parts.append(_sentence(f"Voice: {_clean(voice)}"))
    if seconds:
        # whole seconds: the brief says how long, not how long to the frame
        parts.append(f"About {round(float(seconds)):g} seconds of speech.")
    parts.append(f"{name} says: \"{line}\"")
    return " ".join(p for p in parts if p)
