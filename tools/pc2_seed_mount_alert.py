"""Report a failed Docker restart without ever changing a stopped worker's state."""
import json
import re


class SeedMountAlerts:
    def __init__(self):
        self.failures = {}
        self.reported = {}

    def observe(self, rows):
        current = {}
        for name, row in rows.items():
            if not re.fullmatch(r"pc2-seed-[1-8]", name):
                continue
            state = row["State"]
            error = str(state.get("Error") or "").lower()
            if (state.get("Status") != "exited" or state.get("Running") is not False
                    or not state.get("ExitCode") or state.get("OOMKilled")
                    or "bind mount source stat" not in error
                    or not any(reason in error for reason in ("host is down", "stale file handle"))):
                continue
            identity = (row["Id"], state.get("FinishedAt"))
            current[name] = identity
            if self.failures.get(name) == identity and self.reported.get(name) != identity:
                print(json.dumps({"event": "worker_mount_start_failed", "service": name, "container_id": row["Id"],
                                  "finished_at": identity[1], "action": "verify_mount_and_operator_intent"}), flush=True)
                self.reported[name] = identity
        self.failures = current
        self.reported = {name: key for name, key in self.reported.items() if current.get(name) == key}
