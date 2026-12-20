"""Judge one pod snapshot. Stage progress paths carry the attempt generation from run_stage.sh.

Everything in the snapshot comes from the polled machine: it is read up to SNAPSHOT_LIMIT bytes, stage
names must be plain names, and every other field reaches the terminal, the alert log and the notifier
only as visible text, without control characters or line breaks (AUD-020-SEC008, AUD-021-SEC003).
A snapshot that breaks these rules or cannot be read ends with a non-zero exit, and watch_pods.sh
alerts on it."""
import json
import re
import sys

SNAPSHOT_LIMIT = 1 << 20
STAGE = re.compile(r"[A-Za-z0-9][A-Za-z0-9_.-]{0,63}")


def shown(value, limit=300):
    """A remote value as one line of visible text: controls and line breaks become escapes."""
    text = "".join(c if c.isprintable() else repr(c)[1:-1] for c in str(value))
    return text if len(text) <= limit else text[:limit] + "..."


def stage_name(value):
    if not isinstance(value, str) or not STAGE.fullmatch(value):
        sys.exit(f"invalid stage name in the snapshot: {shown(value, 80)}")
    return value


name, stall = sys.argv[1], int(sys.argv[2])
startup_age = int(sys.argv[3]) if len(sys.argv) > 3 else 0
expected = sys.argv[4] if len(sys.argv) > 4 else ""
run_id = sys.argv[5] if len(sys.argv) > 5 else ""


def parse(snapshot):
    lines = snapshot.decode().splitlines()
    now = int(lines[0])
    stages, progress = [], {}
    for line in lines[1:]:
        kind, _, rest = line.partition(" ")
        if kind == "STATUS":
            state = json.loads(rest)
            stage_name(state["stage"])
            if (not expected or state["stage"] == expected) and (not run_id or state.get("run_id") == run_id):
                stages.append(state)
        elif kind == "PROGRESS":
            mtime, path, body = rest.split(" ", 2)
            generation, _, filename = path.partition("/")
            if filename:
                progress.setdefault(generation, []).append((int(mtime), filename, json.loads(body)))
    return now, stages, progress


snapshot = sys.stdin.buffer.read(SNAPSHOT_LIMIT + 1)
if len(snapshot) > SNAPSHOT_LIMIT:
    sys.exit(f"the snapshot is larger than {SNAPSHOT_LIMIT} bytes")
try:
    now, stages, progress = parse(snapshot)
except (ValueError, KeyError, TypeError, IndexError, AttributeError) as error:
    sys.exit(f"unreadable snapshot: {shown(error, 120)}")

if not stages and startup_age >= stall:
    print(f"ALERT|startup: {name} has no status for {expected or 'any stage'} after {startup_age} minutes")
elif not stages:
    print(f"INFO|waiting for first stage status ({startup_age} min)")
else:
    print("CLEAR|startup")

for s in stages:
    stage, state = s["stage"], shown(s["state"], 40)
    reason = shown(s.get("reason"))
    stop_failed = state == "stop_failed" or "COULD NOT STOP THE POD" in str(s.get("reason", ""))
    print(f"ALERT|stop-{stage}: {stage}: {reason}" if stop_failed else f"CLEAR|stop-{stage}")
    failed = state == "failed" or s.get("outcome") == "failed"
    print(f"ALERT|failed-{stage}: {stage}: {reason}" if failed else f"CLEAR|failed-{stage}")
    print(f"INFO|{stage}: {state}, attempt {shown(s.get('attempt'), 20)}/{shown(s.get('tries'), 20)}, {reason}")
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
        print(f"INFO|{stage}: {shown(last[2].get('done'), 40)} {shown(last[2].get('what', ''))}, {age} min ago")
    if state in ("running", "retrying") and waiting is None and age >= stall:
        reason = "since last completed work" if last else "without a first completed unit"
        print(f"ALERT|stalled-{stage}: {stage} spent {age} minutes {reason}")
    else:
        print(f"CLEAR|stalled-{stage}")
