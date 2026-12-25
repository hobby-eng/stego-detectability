# Sourced on the laptop by fetch_results.sh, watch_pods.sh and vast_transfer.sh. The ssh address of a
# Vast.ai instance changes when the instance is stopped and started. `vastai ssh-url` keeps the first
# address it found in a cache file and returns it after a restart, so the address is read here from the
# instance's current record, with the rule of ssh-url itself: the host port mapped to 22 on its public
# address, else Vast's ssh proxy.
# vast_address ID [SECONDS]: prints "HOST PORT" of a running instance, or fails, within SECONDS (60).
vast_address() {
  timeout "${2:-60}" vastai show instance "$1" --raw < /dev/null 2> /dev/null | python3 -I -c '
import json, sys
d = json.load(sys.stdin)
d = d.get("instances", d) if isinstance(d, dict) else d  # the envelope is not documented
d = d[0] if isinstance(d, list) and d else d
if not isinstance(d, dict) or d.get("actual_status") != "running":
    sys.exit(1)
mapped = (d.get("ports") or {}).get("22/tcp")
if mapped:
    host, port = d["public_ipaddr"], int(mapped[0]["HostPort"])
else:
    host, port = d["ssh_host"], int(d["ssh_port"]) + ("jupyter" in (d.get("image_runtype") or ""))
print(host, port)' 2> /dev/null
}
# vast_state ID: the instance's actual_status from the provider's record (running, stopped, exited, ...),
# or "unknown" when there is no record or the status is not a plain word.
vast_state() {
  timeout 60 vastai show instance "$1" --raw < /dev/null 2> /dev/null | python3 -I -c '
import json, re, sys
d = json.load(sys.stdin)
d = d.get("instances", d) if isinstance(d, dict) else d
d = d[0] if isinstance(d, list) and d else d
state = d.get("actual_status") if isinstance(d, dict) else None
print(state if isinstance(state, str) and re.fullmatch("[a-z_]{1,32}", state) else "unknown")' 2> /dev/null || echo unknown
}
