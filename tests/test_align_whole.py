"""
align's windows with the series config's `audio.keep_whole` (a musical number: docs/MUSICAL_NUMBERS.md):
the shots before the first line start at the recording's start and those after the last end at its
end, where without it they keep about their scripted length (align.build_windows).
"""
from __future__ import annotations

import os
import sys
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.dirname(HERE))
from seriesmith import align as AL  # noqa: E402


def shots() -> list[dict]:
    """An intro of 9 s scripted, a sung shot from 31 s to 40 s, an outro of 5 s scripted."""
    snap = lambda n: n  # noqa: E731
    return [{"id": "sh010", "lines": [], "dur": 9.0, "snap": snap},
            {"id": "sh020", "lines": [{"start": 31.0, "end": 40.0}], "dur": 9.0, "snap": snap},
            {"id": "sh030", "lines": [], "dur": 5.0, "snap": snap}]


class KeepWholeTest(unittest.TestCase):
    def windows(self, whole: bool) -> list:
        ss, notes = shots(), []
        AL.build_windows(ss, [0] * 10, 80.0, 24.0, False, notes, whole=whole)
        return [s["window"] for s in ss]

    def test_without_it_the_intro_and_outro_keep_their_length(self):
        w = self.windows(False)
        self.assertGreater(w[0][0], 20.0)                 # the picture starts well into the song
        self.assertLess(w[2][1], 60.0)                    # and ends well before its end

    def test_with_it_the_picture_runs_the_whole_song(self):
        w = self.windows(True)
        self.assertEqual(w[0][0], 0.0)
        self.assertAlmostEqual(w[2][1], 80.0)
        self.assertAlmostEqual(w[0][1], w[1][0])          # still end to end
        self.assertAlmostEqual(w[1][1], w[2][0])

    def test_a_song_that_ends_on_a_line_runs_it_to_the_end(self):
        ss, notes = shots()[:2], []
        AL.build_windows(ss, [0] * 10, 80.0, 24.0, False, notes, whole=True)
        self.assertEqual(ss[1]["window"][1], 80.0)


if __name__ == "__main__":
    unittest.main()
