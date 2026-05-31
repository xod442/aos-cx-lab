"""
AOS-CX Lab Topology Controller

Reads topology.yaml, deploys switch pods into Kubernetes, then wires
ports together by calling each switch's REST API to set link_state and
neighbor on both ends of every defined link.
"""

import os
import sys
import time
import yaml
import logging
import requests
from kubernetes import client, config

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s  %(levelname)-8s  %(message)s",
    datefmt="%H:%M:%S",
)
log = logging.getLogger(__name__)

TOPOLOGY_FILE  = os.getenv("TOPOLOGY_FILE",  "/config/topology.yaml")
NAMESPACE      = os.getenv("NAMESPACE",       "aos-cx-lab")
SIM_IMAGE      = os.getenv("SIM_IMAGE",       "xod442/aos-cx-sim:latest")
SWITCH_USER    = os.getenv("SWITCH_USER",     "admin")
SWITCH_PASS    = os.getenv("SWITCH_PASS",     "admin")
READY_TIMEOUT  = int(os.getenv("READY_TIMEOUT",  "120"))   # seconds to wait for pods
WIRE_RETRIES   = int(os.getenv("WIRE_RETRIES",   "10"))
WIRE_RETRY_GAP = int(os.getenv("WIRE_RETRY_GAP", "5"))


# ── Kubernetes helpers ─────────────────────────────────────────────────────────

def load_k8s():
    try:
        config.load_incluster_config()
        log.info("Loaded in-cluster kubeconfig")
    except config.ConfigException:
        config.load_kube_config()
        log.info("Loaded local kubeconfig")


def ensure_namespace(core: client.CoreV1Api):
    existing = {ns.metadata.name for ns in core.list_namespace().items}
    if NAMESPACE not in existing:
        core.create_namespace(
            client.V1Namespace(metadata=client.V1ObjectMeta(name=NAMESPACE))
        )
        log.info("Created namespace %s", NAMESPACE)
    else:
        log.info("Namespace %s already exists", NAMESPACE)


def deploy_switch(apps: client.AppsV1Api, core: client.CoreV1Api, switch: dict):
    name  = switch["name"]
    label = {"app": name, "role": "aos-cx-sim"}

    deployment = client.V1Deployment(
        metadata=client.V1ObjectMeta(name=name, namespace=NAMESPACE),
        spec=client.V1DeploymentSpec(
            replicas=1,
            selector=client.V1LabelSelector(match_labels=label),
            template=client.V1PodTemplateSpec(
                metadata=client.V1ObjectMeta(labels=label),
                spec=client.V1PodSpec(
                    containers=[
                        client.V1Container(
                            name="sim",
                            image=SIM_IMAGE,
                            image_pull_policy="Never",
                            ports=[client.V1ContainerPort(container_port=80)],
                            env=[
                                client.V1EnvVar(name="SWITCH_NAME", value=name)
                            ],
                            readiness_probe=client.V1Probe(
                                http_get=client.V1HTTPGetAction(
                                    path="/docs", port=80
                                ),
                                initial_delay_seconds=3,
                                period_seconds=3,
                            ),
                            volume_mounts=[
                                client.V1VolumeMount(
                                    name="ssh-host-key",
                                    mount_path="/etc/ssh/ssh_host_rsa_key",
                                    sub_path="ssh_host_rsa_key",
                                    read_only=True,
                                )
                            ],
                        )
                    ],
                    volumes=[
                        client.V1Volume(
                            name="ssh-host-key",
                            secret=client.V1SecretVolumeSource(
                                secret_name="ssh-host-key",
                                default_mode=0o400,
                            ),
                        )
                    ],
                ),
            ),
        ),
    )

    nodeport     = switch.get("nodeport")
    ssh_nodeport = switch.get("ssh_nodeport")

    rest_port = client.V1ServicePort(name="rest", port=80, target_port=80)
    if nodeport:
        rest_port.node_port = nodeport

    ssh_port = client.V1ServicePort(name="ssh", port=2222, target_port=2222)
    if ssh_nodeport:
        ssh_port.node_port = ssh_nodeport

    service = client.V1Service(
        metadata=client.V1ObjectMeta(name=name, namespace=NAMESPACE),
        spec=client.V1ServiceSpec(
            type="NodePort",
            selector=label,
            ports=[rest_port, ssh_port],
        ),
    )

    # Create or update deployment
    try:
        apps.create_namespaced_deployment(NAMESPACE, deployment)
        log.info("Created deployment: %s", name)
    except client.exceptions.ApiException as e:
        if e.status == 409:
            apps.replace_namespaced_deployment(name, NAMESPACE, deployment)
            log.info("Updated deployment: %s", name)
        else:
            raise

    # Create service — skip if it already has the right NodePort, replace otherwise
    try:
        existing = core.read_namespaced_service(name, NAMESPACE)
        existing_np = (existing.spec.ports or [{}])[0].node_port if existing.spec.ports else None
        if existing_np == nodeport:
            log.info("Service unchanged: %s  (REST:%s SSH:%s)", name, nodeport, ssh_nodeport)
        else:
            core.delete_namespaced_service(name, NAMESPACE)
            time.sleep(1)
            core.create_namespaced_service(NAMESPACE, service)
            log.info("Replaced service: %s  (REST:%s SSH:%s)", name, nodeport or "auto", ssh_nodeport or "auto")
    except client.exceptions.ApiException as e:
        if e.status == 404:
            core.create_namespaced_service(NAMESPACE, service)
            log.info("Created service: %s  (REST:%s SSH:%s)", name, nodeport or "auto", ssh_nodeport or "auto")
        else:
            raise


def wait_for_switches(core: client.CoreV1Api, names: list[str]) -> bool:
    deadline = time.time() + READY_TIMEOUT
    log.info("Waiting up to %ds for %d switch pods to become ready...", READY_TIMEOUT, len(names))
    remaining = set(names)
    while time.time() < deadline and remaining:
        for name in list(remaining):
            pods = core.list_namespaced_pod(
                NAMESPACE, label_selector=f"app={name}"
            ).items
            if pods and all(
                c.ready
                for p in pods
                for c in (p.status.container_statuses or [])
            ):
                log.info("  [ready] %s", name)
                remaining.remove(name)
        if remaining:
            time.sleep(3)
    if remaining:
        log.error("Timed out waiting for: %s", ", ".join(remaining))
        return False
    log.info("All switches ready.")
    return True


# ── Switch REST API ────────────────────────────────────────────────────────────

def switch_url(name: str) -> str:
    """DNS name inside the cluster for a switch service."""
    return f"http://{name}.{NAMESPACE}.svc.cluster.local"


class SwitchSession:
    def __init__(self, name: str):
        self.name    = name
        self.base    = switch_url(name)
        self.session = requests.Session()
        self.token   = None

    def login(self):
        r = self.session.post(
            f"{self.base}/rest/v10.04/login",
            json={"username": SWITCH_USER, "password": SWITCH_PASS},
            timeout=10,
        )
        r.raise_for_status()
        self.token = r.headers.get("x-auth-token")
        self.session.headers["x-auth-token"] = self.token
        log.debug("Logged in to %s", self.name)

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

    load_k8s()
    core = client.CoreV1Api()
    apps = client.AppsV1Api()

    log.info("Deploying switch pods...")
    for sw in switches:
        deploy_switch(apps, core, sw)

    names = [sw["name"] for sw in switches]
    if not wait_for_switches(core, names):
        sys.exit(1)

    # Brief settle time after readiness probe passes
    time.sleep(2)

    log.info("Wiring %d links...", len(links))
    for link in links:
        a, b = link["endpoints"]
        switch_a, port_a = a["switch"], a["port"]
        switch_b, port_b = b["switch"], b["port"]
        wire_link(switch_a, port_a, switch_b, port_b)

    log.info("Topology wired. Lab is up.")


if __name__ == "__main__":
    main()
