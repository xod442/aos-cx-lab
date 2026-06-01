"""
AOS-CX Lab Topology Controller

Reads topology.yaml and wires switch ports together by calling each
switch's REST API to set link_state and neighbor on both ends of every
defined link. Designed to run as a one-shot docker-compose service after
all switch containers are healthy.
"""

import os
import sys
import time
import yaml
import logging
import requests

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s  %(levelname)-8s  %(message)s",
    datefmt="%H:%M:%S",
)
log = logging.getLogger(__name__)

TOPOLOGY_FILE  = os.getenv("TOPOLOGY_FILE",  "/app/topology.yaml")
SWITCH_USER    = os.getenv("SWITCH_USER",     "admin")
SWITCH_PASS    = os.getenv("SWITCH_PASS",     "admin")
READY_TIMEOUT  = int(os.getenv("READY_TIMEOUT",  "60"))
WIRE_RETRIES   = int(os.getenv("WIRE_RETRIES",   "10"))
WIRE_RETRY_GAP = int(os.getenv("WIRE_RETRY_GAP", "3"))


# ── Switch REST API ────────────────────────────────────────────────────────────

def switch_url(name: str) -> str:
    """Service name is the hostname on the docker-compose internal network."""
    return f"http://{name}"


class SwitchSession:
    def __init__(self, name: str):
        self.name    = name
        self.base    = switch_url(name)
        self.session = requests.Session()

    def login(self):
        r = self.session.post(
            f"{self.base}/rest/v10.04/login",
            json={"username": SWITCH_USER, "password": SWITCH_PASS},
            timeout=10,
        )
        r.raise_for_status()
        self.session.headers["x-auth-token"] = r.headers.get("x-auth-token", "")

    def patch_interface(self, port: str, data: dict):
        encoded = port.replace("/", "%2F")
        r = self.session.patch(
            f"{self.base}/rest/v10.04/system/interfaces/{encoded}",
            json=data,
            timeout=10,
        )
        r.raise_for_status()
        return r.json()

    def logout(self):
        try:
            self.session.post(f"{self.base}/rest/v10.04/logout", timeout=5)
        except Exception:
            pass


def wait_for_switches(names: list[str]) -> bool:
    """Poll each switch REST API until all respond (healthcheck may have raced)."""
    deadline = time.time() + READY_TIMEOUT
    log.info("Waiting up to %ds for %d switches...", READY_TIMEOUT, len(names))
    remaining = set(names)
    while time.time() < deadline and remaining:
        for name in list(remaining):
            try:
                r = requests.get(f"{switch_url(name)}/rest/v10.04/system",
                                 timeout=3)
                if r.status_code in (200, 401):
                    log.info("  [ready] %s", name)
                    remaining.remove(name)
            except Exception:
                pass
        if remaining:
            time.sleep(2)
    if remaining:
        log.error("Timed out waiting for: %s", ", ".join(sorted(remaining)))
        return False
    log.info("All switches ready.")
    return True


def wire_link(switch_a: str, port_a: str, switch_b: str, port_b: str):
    """Set both ends of a link to link_state=up and populate neighbor."""
    for attempt in range(1, WIRE_RETRIES + 1):
        try:
            sess_a = SwitchSession(switch_a)
            sess_b = SwitchSession(switch_b)
            sess_a.login()
            sess_b.login()

            sess_a.patch_interface(port_a, {
                "link_state": "up",
                "neighbor": {"switch": switch_b, "port": port_b},
            })
            sess_b.patch_interface(port_b, {
                "link_state": "up",
                "neighbor": {"switch": switch_a, "port": port_a},
            })

            sess_a.logout()
            sess_b.logout()

            log.info("  Wired  %s:%s  <-->  %s:%s", switch_a, port_a, switch_b, port_b)
            return
        except Exception as exc:
            log.warning(
                "  Attempt %d/%d failed for %s:%s <-> %s:%s — %s",
                attempt, WIRE_RETRIES, switch_a, port_a, switch_b, port_b, exc,
            )
            if attempt < WIRE_RETRIES:
                time.sleep(WIRE_RETRY_GAP)

    log.error(
        "  FAILED to wire %s:%s <-> %s:%s after %d attempts",
        switch_a, port_a, switch_b, port_b, WIRE_RETRIES,
    )


# ── Main ───────────────────────────────────────────────────────────────────────

def main():
    log.info("AOS-CX Lab Topology Controller starting")

    with open(TOPOLOGY_FILE) as f:
        topology = yaml.safe_load(f)

    switches = topology.get("switches", [])
    links    = topology.get("links", [])

    if not switches:
        log.error("No switches defined in topology.yaml")
        sys.exit(1)

    log.info("Topology: %d switches, %d links", len(switches), len(links))

    names = [sw["name"] for sw in switches]
    if not wait_for_switches(names):
        sys.exit(1)

    time.sleep(1)

    log.info("Wiring %d links...", len(links))
    for link in links:
        a, b = link["endpoints"]
        wire_link(a["switch"], a["port"], b["switch"], b["port"])

    log.info("Topology wired. Lab is up.")


if __name__ == "__main__":
    main()
