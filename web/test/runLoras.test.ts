import { describe, expect, it } from "vitest";
import { loraForm, runLoras } from "../src/lib/runLoras";

const TURBO = { name: "minimax_h3_ref2v_turbo_8step.safetensors", strength: 1 };
const WAN = [
  { name: "wan2.2_i2v_lightx2v_4steps_lora_v1_high_noise.safetensors", strength: 1 },
  { name: "wan2.2_i2v_lightx2v_4steps_lora_v1_low_noise.safetensors", strength: 1 },
];

describe("the new-take dialog's LoRAs", () => {
  it("opens checked on the model's own LoRA, and sends nothing when left alone", () => {
    const f = loraForm(null, [TURBO]);
    expect(f.lorasOn).toBe(true);
    expect(f.loras.map((r) => r.name)).toEqual([TURBO.name]);
    expect(runLoras(f, true)).toBeNull();
  });

  it("unchecked is no LoRA at all, for both of a two-stage model's", () => {
    expect(runLoras({ ...loraForm(null, [TURBO]), lorasOn: false }, true)).toEqual([]);
    expect(runLoras({ ...loraForm(null, WAN), lorasOn: false }, true)).toEqual([]);
  });

  it("sends the rows once they're changed", () => {
    const f = loraForm(null, [TURBO]);
    expect(runLoras({ ...f, loras: [{ name: TURBO.name, strength: "0.5" }] }, true)).toEqual([{ name: TURBO.name, strength: 0.5 }]);
    expect(runLoras({ ...f, loras: [] }, true)).toEqual([]);
  });

  it("an override's or a take's own list is sent as it is", () => {
    const f = loraForm([TURBO], [TURBO]);
    expect(f.lorasInherited).toBe(false);
    expect(runLoras(f, true)).toEqual([TURBO]);
  });

  it("an override of no LoRA opens unchecked", () => {
    const f = loraForm([], [TURBO]);
    expect(f.lorasOn).toBe(false);
    expect(runLoras(f, true)).toEqual([]);
  });

  it("the model's own unknown: checked, no rows, nothing sent", () => {
    const f = loraForm(undefined, null);
    expect(f.lorasOn).toBe(true);
    expect(runLoras(f, true)).toBeNull();
  });

  it("a model with no LoRAs (a hosted one) sends none", () => {
    expect(runLoras({ ...loraForm(null, [TURBO]), lorasOn: false }, false)).toBeNull();
  });
});
