"""Judge one pod snapshot. Stage progress paths carry the attempt generation from run_stage.sh."""
import json
import sys

name, stall = sys.argv[1], int(sys.argv[2])
startup_age = int(sys.argv[3]) if len(sys.argv) > 3 else 0
expected = sys.argv[4] if len(sys.argv) > 4 else ""
run_id = sys.argv[5] if len(sys.argv) > 5 else ""
lines = sys.stdin.read().splitlines()
now = int(lines[0])
stages, progress = [], {}
for line in lines[1:]:
    kind, _, rest = line.partition(" ")
    if kind == "STATUS":
        state = json.loads(rest)
        if (not expected or state["stage"] == expected) and (not run_id or state.get("run_id") == run_id):
            stages.append(state)
    elif kind == "PROGRESS":
        mtime, path, body = rest.split(" ", 2)
        generation, _, filename = path.partition("/")
        if filename:
            progress.setdefault(generation, []).append((int(mtime), filename, json.loads(body)))

if not stages and startup_age >= stall:
    print(f"ALERT|startup: {name} has no status for {expected or 'any stage'} after {startup_age} minutes")
elif not stages:
    print(f"INFO|waiting for first stage status ({startup_age} min)")
else:
    print("CLEAR|startup")

for s in stages:
    stage, state = s["stage"], s["state"]
    stop_failed = state == "stop_failed" or "COULD NOT STOP THE POD" in s.get("reason", "")
    print(f"ALERT|stop-{stage}: {stage}: {s.get('reason')}" if stop_failed else f"CLEAR|stop-{stage}")
    failed = state == "failed" or s.get("outcome") == "failed"
    print(f"ALERT|failed-{stage}: {stage}: {s.get('reason')}" if failed else f"CLEAR|failed-{stage}")
    print(f"INFO|{stage}: {state}, attempt {s.get('attempt')}/{s.get('tries')}, {s.get('reason')}")
    entries = progress.get(s.get("generation"), [])
    waiting = next((body.get("until") for _, f, body in entries if f == "stage.json"), None)
    if state == "waiting":
        waiting = s.get("peer_deadline")
    if state in ("downloading", "stopping"):
        waiting = s.get("deadline")
    elif state not in ("running", "waiting"):
        waiting = None
    if waiting is not None and now > waiting:
        print(f"ALERT|late-{stage}: {stage} exceeded its wait deadline")
    else:
        print(f"CLEAR|late-{stage}")
    steps = [(t, f, body) for t, f, body in entries if f != "stage.json"]
    last = max(steps, key=lambda item: item[0]) if steps else None
    since = last[0] if last else s["updated"]
    age = (now - since) // 60
    if last:
        print(f"INFO|{stage}: {last[2].get('done')} {last[2].get('what', '')}, {age} min ago")
    if state in ("running", "retrying") and waiting is None and age >= stall:
        reason = "since last completed work" if last else "without a first completed unit"
        print(f"ALERT|stalled-{stage}: {stage} spent {age} minutes {reason}")
    else:
        print(f"CLEAR|stalled-{stage}")
