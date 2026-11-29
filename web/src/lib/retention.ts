// A dub shot's retention (the script's `retention:`): how closely the model copies the
// recording it lip-syncs to (docs/AUTHORING.md, the shot keys; H3's audio markers).

export const RETENTIONS: { value: string; label: string; about: string }[] = [
  { value: "fully_copy", label: "copy it exactly",
    about: "fully_copy: the recording is the shot's whole soundtrack, so the mouths have to follow it (no model sound effects)" },
  { value: "partially_copy", label: "copy the voices",
    about: "partially_copy: the voices are copied and the model adds its own sound; it may sing or speak its own version, and the mouths follow that" },
  { value: "reference", label: "borrow the voice only",
    about: "reference: only the voice's timbre and timing are borrowed; the model speaks the lines itself" },
];

/** "copy it exactly (fully_copy)" for a retention value; the value itself when unknown. */
export function retentionText(v: string | null | undefined): string {
  if (!v) return "";
  const r = RETENTIONS.find((x) => x.value === v);
  return r ? `${r.label} (${v})` : v;
}

/** What a policy means, in a few words. */
export function policyText(v: string | null | undefined): string {
  switch (v) {
    case "dub": return "dub (lip-synced to its recording)";
    case "dub_keep_foley": return "dub, keeping the model's sound effects";
    case "clone": return "clone (its lines in each speaker's voice sample)";
    case "generate": return "generate (the model makes all of it)";
    default: return v ?? "";
  }
}
