"""
hidream_o1_dev: HiDream-O1-Image Dev, the distilled checkpoint (target.json
beside this file). The same graph as hidream_o1's, at 28 steps and cfg 1 on
the LCM sampler, so its graph code is hidream_o1's.

Stdlib only.
"""
from __future__ import annotations

from seriesmith.targets.image.common import keyframe_prompt, ref_prompt  # noqa: F401
from seriesmith.targets.image.hidream_o1.target import patch_graph  # noqa: F401
