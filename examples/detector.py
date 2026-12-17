def brittle(trace):
    return any(e.kind == "tool_result" and "error" in e.text.lower() for e in trace.events)


def robust(trace):
    return any(e.kind == "tool_result" and e.status == "error" for e in trace.events)
