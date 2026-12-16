import sys
from pathlib import Path

import numpy as np
import torch

root = Path(sys.argv[1]).resolve() / "libero/libero/init_files"
dest = Path(sys.argv[2]).resolve()
dest.mkdir(exist_ok=True, parents=True)
count = 0
for path in sorted(root.glob("libero_*/*.pruned_init")):
    if path.parent.name not in ["libero_spatial", "libero_object", "libero_goal", "libero_10"]:
        continue
    with torch.serialization.safe_globals(
        [
            np.core.multiarray._reconstruct,
            np.ndarray,
            np.dtype,
            type(np.dtype(np.float64)),
            type(np.dtype(np.float32)),
        ]
    ):
        data = np.asarray(torch.load(path, map_location="cpu", weights_only=True))
    assert len(data) == 50 and np.isfinite(data).all()
    np.save(dest / (path.name + ".npy"), data, allow_pickle=False)
    count += 1
print("converted official pruned states", count)
if count == 0:
    raise SystemExit("Missing init_files under LIBERO checkout")
