"""Language-only scheduling. Send only the initial instruction, before any update."""

PROMPT = """Decide if an instruction for a tabletop robot calls for deliberate inspection before advancing.
Choose INSPECT when identifying the pickup target needs packaging or label distinctions among consumer products, the initial pickup target is inside an enclosing compartment, or multiple distinct items need to be picked up. A destination inside a receptacle does not make the pickup hidden. Opening a compartment by itself does not require inspecting its contents.
Choose DIRECT for a single visible common shape, a simple handle or switch, including one pickup followed by another operation. Use only the original command. If uncertain choose INSPECT. Output exactly one word, DIRECT or INSPECT.
Command: """


def classify(ask, instruction, model, label):
    request = {
        "payload": dict(
            model=model, messages=[dict(role="user", content=PROMPT + instruction)], max_tokens=128
        )
    }
    try:
        reply = ask(request, 12, label, None)
        text = reply["choices"][0]["message"]["content"].strip()
    except Exception as err:
        text = type(err).__name__
    return dict(direct=(text == "DIRECT"), answer=text)
