// The episode dropdown's groups: one show folder lists as it always did; a show split into
// folders (an arc each, every episode under the one series title) lists under each folder.
import { describe, expect, it } from "vitest";
import { episodeGroups, showFolder } from "../src/components/ShotsTab";
import type { EpisodeSummary } from "../src/types";

const ep = (path: string, title = "", series = "Junior & Boone: What's Your 20?"): EpisodeSummary => ({
  ep: path, name: path.split(/[\\/]/).pop()!, series, title,
  built: { proxy: false, final: true }, shots: 20, script: "ep.md",
});

describe("episodeGroups", () => {
  it("leaves one folder's episodes ungrouped", () => {
    const eps = [ep("F:\\show\\ep01", "Breaker 19"), ep("F:\\show\\ep02", "The Heiress")];
    expect(episodeGroups(eps)).toEqual([{ label: null, items: eps }]);
  });

  it("groups episodes under their folders when there are several", () => {
    const a1 = [ep("F:\\wy20\\01_miss_vivians_lake\\ep01", "Breaker 19"), ep("F:\\wy20\\01_miss_vivians_lake\\ep02")];
    const a2 = [ep("F:/wy20/02_pickett_hollow_1957/ep01", "Them Ants")];
    const groups = episodeGroups([...a1, ...a2]);
    expect(groups.map((g) => g.label)).toEqual([
      "Junior & Boone: What's Your 20? · 01_miss_vivians_lake",
      "Junior & Boone: What's Your 20? · 02_pickett_hollow_1957",
    ]);
    expect(groups[0].items).toEqual(a1);
    expect(groups[1].items).toEqual(a2);
  });

  it("names a group by its folder alone when its episodes have no series title", () => {
    const groups = episodeGroups([ep("C:\\a\\ep01", "", ""), ep("C:\\b\\ep01", "", "")]);
    expect(groups.map((g) => g.label)).toEqual(["a", "b"]);
  });

  it("reads the show folder from either slash", () => {
    expect(showFolder("F:\\wy20\\02_pickett_hollow_1957\\ep03")).toBe("02_pickett_hollow_1957");
    expect(showFolder("/home/me/show/ep01/")).toBe("show");
  });
});
