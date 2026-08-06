"""
Example: List all interfaces on an AOS-CX switch via REST API.

Usage:
    python3 get_interfaces.py
    python3 get_interfaces.py --host localhost:18882   # aos-cx-2
    python3 get_interfaces.py --host localhost:18883   # aos-cx-3
"""

import argparse
import requests

DEFAULT_HOST = "localhost:18881"
USERNAME     = "admin"
PASSWORD     = "admin"


def get_interfaces(host: str) -> list[dict]:
    base = f"http://{host}/rest/v10.04"
    session = requests.Session()

    # Login
    r = session.post(f"{base}/login", json={"username": USERNAME, "password": PASSWORD})
    r.raise_for_status()

    # Fetch all interfaces with full detail
    r = session.get(f"{base}/system/interfaces", params={"depth": 2})
    r.raise_for_status()
    interfaces = r.json()

    session.post(f"{base}/logout")
    return interfaces


def print_interfaces(interfaces: dict):
    # Sort: mgmt last, data ports numerically
    def sort_key(name):
        if name == "mgmt":
            return (999, 999, 999)
        try:
            return tuple(int(p) for p in name.split("/"))
        except ValueError:
            return (0, 0, 0)

    header = f"{'Interface':<16} {'Admin':<8} {'Link':<8} {'Neighbor Switch':<16} {'Neighbor Port'}"
    print(header)
    print("-" * 70)

    for name in sorted(interfaces, key=sort_key):
        iface    = interfaces[name]
        admin    = iface.get("admin_state", "?")
        link     = iface.get("link_state",  "?")
        neighbor = iface.get("neighbor") or {}
        nb_sw    = neighbor.get("switch", "")
        nb_port  = neighbor.get("port",   "")
        print(f"{name:<16} {admin:<8} {link:<8} {nb_sw:<16} {nb_port}")


def main():
    parser = argparse.ArgumentParser(description="List AOS-CX interfaces via REST API")
    parser.add_argument("--host", default=DEFAULT_HOST,
                        help=f"Switch host:port (default: {DEFAULT_HOST})")
    args = parser.parse_args()

    print(f"Connecting to {args.host} ...\n")
    interfaces = get_interfaces(args.host)
    print_interfaces(interfaces)
    print(f"\n{len(interfaces)} interfaces total")


if __name__ == "__main__":
    main()
