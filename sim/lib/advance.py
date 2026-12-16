"""One bounded free-space proposal from the start frame, for simulation only."""

import math


def advance(host, pixel, event):
    if (
        type(pixel) != list
        or len(pixel) != 2
        or any(type(p) != int or not 12 <= p < 500 for p in pixel)
    ):
        event["skip"] = "invalid_pixel"
        return
    views = host.views()
    state = host.dispatch("state", (), {})
    if state.step != event.get("idle_before", 0) or state.holding or state.gripper < 0.7:
        event["skip"] = "not_open_at_start"
        return
    x, y, z = state.at
    a, b, c = host.dispatch("to_world", ("agentview", tuple(pixel)), {}).xyz
    event.update(target=[float(q) for q in (a, b, c)], start=list(state.at))
    if not (0.18 < a < 0.79 and abs(b) < 0.39 and -0.025 <= c <= 0.17 and z >= 0.21):
        event["skip"] = "outside_workspace"
        return
    dz = max(0.175, c + 0.12) - z
    dist = math.dist((a, b, c), (x, y, z))
    if dist < 0.088 or dz > 0:
        event["skip"] = "limited_clearance"
        return
    # Limit the path to 8 cm and keep fingers above both surface and ground.
    f = min(0.65, 0.08 / max(0.001, math.dist((a, b, max(0.175, c + 0.12)), (x, y, z))))
    dest = (x + (a - x) * f, y + (b - y) * f, z + dz * f)
    if math.dist(dest, (x, y, z)) < 0.027:
        event["skip"] = "already_above"
        return
    args = (dest,)
    if not host.dispatch("goto", args, {"dry_run": True}).ok:
        event["skip"] = "unreachable"
        return
    event["attempted"] = True
    event["dest"] = list(dest)
    result = host.dispatch("goto", args, {})
    event.update(ok=bool(result.ok), end=list(host.dispatch("state", (), {}).at))
    # The tool program is referring to pixels in the *original* observation.
    # Preserve those extrinsics, including the wrist, until a new look or motion.
    host._views = (host.session.step, views)
    old_look = host._look

    def refresh(*args, **kwargs):
        host._views = None
        host._look = old_look
        return old_look(*args, **kwargs)

    host._look = refresh
