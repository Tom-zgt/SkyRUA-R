"""Pair a start-frame pixel prediction with a full plan. One socket writer."""

import json
import time
from concurrent.futures import ThreadPoolExecutor
from queue import Empty, Queue


def aim(body, model):
    prompt = (
        "One 512x512 LIBERO robot frame. Identify the FIRST object to grasp or operate in the instruction below. "
        "For a drawer use its handle. Select a visible pixel well inside the object, not the destination. "
        "If ambiguous, obstructed, or no object, return []. Otherwise JSON [x,y] only. 0..511, top left origin, x right, y down. No explanation.\n"
    )
    obs = body["payload"]["messages"][-1]["content"]
    text = next(x["text"] for x in obs if x.get("type") == "text" and "Instruction" in x["text"])
    task = next(line for line in text.splitlines() if "Instruction" in line)
    img = next(x for x in obs if x.get("type") == "image_url")
    return {
        "payload": {
            "messages": [
                {"role": "user", "content": [{"type": "text", "text": prompt + task}, img]}
            ],
            "max_tokens": 128,
            "model": model,
        }
    }


def lead(ask, body, left, tag, on_delta, on_point, serial=False, fast_model=None):
    start = time.monotonic()
    events = Queue()

    def point():
        try:
            reply = ask(aim(body, fast_model), min(left, 20), tag + "/point", None)
            text = reply["choices"][0]["message"]["content"]
            pixel = json.loads(
                text.strip().removeprefix("```json").strip().removesuffix("```").strip()
            )
        except Exception:
            pixel = []
        events.put(("point", pixel))

    def full():
        try:
            reply = ask(
                body,
                left - (time.monotonic() - start),
                tag + "/plan",
                lambda d: events.put(("delta", d)),
            )
            events.put(("end", reply))
        except Exception as exc:
            events.put(("error", exc))

    pool = ThreadPoolExecutor(max_workers=2)
    pool.submit(point)
    if not serial:
        pool.submit(full)
    try:
        while True:
            try:
                key, value = events.get(timeout=max(0.01, left - (time.monotonic() - start)))
            except Empty:
                raise TimeoutError()
            if key == "point":
                if not on_delta.done:
                    on_point(value)
                if serial:
                    pool.submit(full)
            elif key == "delta":
                on_delta(value)
            elif key == "end":
                return value
            elif key == "error":
                raise value
    finally:
        pool.shutdown(wait=False)
