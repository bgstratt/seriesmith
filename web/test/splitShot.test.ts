// docs/SPLITTING.md: where the magnet lands a split (the nearest beat, word or hit inside the clip
// under the playhead, a word winning a tie), and Ctrl+K reaching the split.
import { describe, expect, it, vi } from "vitest";
import { cutKey, setSplitHere } from "../src/cutActions";
import type { PlayItem } from "../src/lib/playlist";
import { snapSplit, type SnapPoint } from "../src/splitActions";

function clip(shot: string, start: number, dur: number): PlayItem {
  return {
    shot, index: 0, pass: "final", take: 1, mp4: `${shot}.mp4`, why: "", start, dur, inT: 0, outT: dur, trimIn: 0, trimOut: 0,
    total: dur * 24, audioIn: null, audioOut: null, fadeIn: 0, fadeOut: 0, dissolveIn: 0, dissolveOut: 0,
  };
}

const ITEMS = [clip("sh010", 0, 4), clip("sh020", 4, 4)].map((x, i) => ({ ...x, index: i }));

describe("a split's snap", () => {
  const pts: SnapPoint[] = [
    { t: 1.0, what: "a beat" },
    { t: 1.6, what: "before “night”" },
    { t: 1.8, what: "a downbeat" },
    { t: 4.0, what: "a downbeat" },
  ];

  it("takes the nearest point within reach", () => {
    expect(snapSplit(ITEMS, 1.1, pts)?.t).toBe(1.0);
    expect(snapSplit(ITEMS, 1.75, pts)?.t).toBe(1.8);
    expect(snapSplit(ITEMS, 2.5, pts)).toBeNull();
  });

  it("prefers a word when two are as near", () => {
    expect(snapSplit(ITEMS, 1.7, pts)?.what).toBe("before “night”");
  });

  it("never snaps to the clip's own edge", () => {
    expect(snapSplit(ITEMS, 3.9, pts)).toBeNull();
    expect(snapSplit(ITEMS, 4.1, pts)).toBeNull();
  });
});

describe("Ctrl+K", () => {
  it("splits, Alt the magnet the other way", () => {
    const fn = vi.fn();
    setSplitHere(fn);
    const key = { key: "k", ctrlKey: true, metaKey: false, shiftKey: false, altKey: false, target: null };
    expect(cutKey(key)).toBe(true);
    expect(cutKey({ ...key, altKey: true })).toBe(true);
    expect(cutKey({ ...key, repeat: true })).toBe(true);
    expect(fn.mock.calls).toEqual([[false], [true]]);
    expect(cutKey({ ...key, ctrlKey: false })).toBe(true);    // plain K: the shuttle's stop
    expect(fn).toHaveBeenCalledTimes(2);
    setSplitHere(null);
  });
});
