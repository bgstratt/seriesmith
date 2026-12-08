// The new-take dialog's LoRAs: the box on lists the LoRAs the take will use (starting from the
// ones it would use anyway), the box off is no LoRA at all.

import type { Lora } from "../types";
import { loraRow, parseLoras, type LoraRow } from "./overrideForm";

export interface RunLoraFields {
  loras: LoraRow[];
  /** off = no LoRA at all; on = exactly the rows */
  lorasOn: boolean;
  /** the rows as the form opened */
  lorasInit: LoraRow[];
  /** the rows are the model's own (nothing set them): left as they are, nothing is sent */
  lorasInherited: boolean;
}

/** The form's LoRA fields. `own`: an override's or a parent take's list (null or undefined:
 * none set, so the model's own, `preset`, when the target says what they are). The box starts
 * on unless `own` is an empty list (no LoRA). */
export function loraForm(own: Lora[] | null | undefined, preset: Lora[] | null): RunLoraFields {
  const inherited = own == null;
  const rows = ((inherited ? preset : own) ?? []).map(loraRow);
  return { loras: rows, lorasOn: inherited || rows.length > 0, lorasInit: rows, lorasInherited: inherited };
}

function sameRows(a: LoraRow[], b: LoraRow[]): boolean {
  return JSON.stringify(a) === JSON.stringify(b);
}

/** What the render is sent: [] for the box off (no LoRA: a speed-up LoRA turned off renders
 * at the model's base settings), null for the model's own left as they were (so a saved
 * override doesn't pin them), else exactly the rows. `pickable` false: the model has no LoRAs
 * (a hosted one), null. Throws on a bad strength. */
export function runLoras(f: RunLoraFields, pickable: boolean): Lora[] | null {
  if (!pickable) return null;
  if (!f.lorasOn) return [];
  if (f.lorasInherited && sameRows(f.loras, f.lorasInit)) return null;
  return parseLoras(f.loras);
}
