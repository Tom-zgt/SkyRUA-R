"""OpenAI-compatible chat completion stream reassembly."""

import json
from time import monotonic as clock


def read_events(res, deadline, on_delta, entry, t0, returned):
    calls = {}
    text = []
    usage = {}
    finish = None
    model = None
    for line in res:
        if clock() >= deadline:
            raise TimeoutError("stream")
        if not line.startswith(b"data:"):
            continue
        raw = line[5:].strip()
        if raw == b"[DONE]":
            break
        if not raw:
            continue
        chunk = json.loads(raw)
        if "error" in chunk:
            raise RuntimeError("stream error")
        if chunk.get("model"):
            model = chunk["model"]
        if chunk.get("usage"):
            usage = chunk["usage"]
        for c in chunk.get("choices", []):
            if c.get("finish_reason"):
                finish = c["finish_reason"]
            d = c.get("delta") or {}
            if not d:
                continue
            if d.get("content") or d.get("tool_calls"):
                entry.setdefault("first_s", round(clock() - t0, 4))
                entry["chunks"] = entry.get("chunks", 0) + 1
            for tc in d.get("tool_calls") or []:
                x = calls.setdefault(
                    tc.get("index", 0),
                    dict(id="", type="function", function={"name": "", "arguments": ""}),
                )
                if tc.get("id"):
                    x["id"] = tc["id"]
                for k in ["name", "arguments"]:
                    x["function"][k] += (tc.get("function") or {}).get(k) or ""
            if d.get("content"):
                text.append(d["content"])
            if on_delta:
                on_delta(d)
    if not finish or not (calls or text):
        raise RuntimeError("incomplete stream")
    msg = {"role": "assistant", "content": "".join(text) or None}
    if calls:
        msg["tool_calls"] = [calls[k] for k in sorted(calls)]
    return dict(
        model=model or returned,
        choices=[dict(index=0, message=msg, finish_reason=finish)],
        usage=usage,
    )
