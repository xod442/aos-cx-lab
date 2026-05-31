"""
AOS-CX SSH CLI server — runs alongside the FastAPI REST sim on port 2222.
Provides an interactive AOS-CX-like terminal for hands-on practice.
"""

import asyncio
import asyncssh
import ipaddress
import random
import time


# ── Session (one per connected client) ────────────────────────────────────────

class AosCXSession(asyncssh.SSHServerSession):

    BANNER = (
        "\r\n"
        "  ___  ___  ___    _______  __  __ \r\n"
        " / _ |/ _ \\/ __/  / ___/ /_/_  / / \r\n"
        "/ __ / , _/\\ \\   / /___  __// /_  \r\n"
        "/_/ |_/_/|_/___/  \\___/ /_/  \\__/  \r\n"
        "\r\n"
        "             AOS-CX Network OS\r\n"
        "\r\n"
    )

    def __init__(self):
        self._chan      = None
        self._buf       = ""
        self._mode      = "exec"
        # exec | config | config-vlan | config-if | config-bgp
        self._context   = None
        self._last_char = None

    # ── asyncssh hooks ────────────────────────────────────────────────────────

    def connection_made(self, chan):
        self._chan = chan

    def pty_requested(self, term_type, term_size, term_modes):
        return True

    def shell_requested(self):
        return True

    def session_started(self):
        self._chan.write(self.BANNER)
        self._chan.write(self._prompt())

    def eof_received(self):
        self._chan.close()

    def data_received(self, data, datatype):
        for char in data:
            if char in ("\r", "\n"):
                if char == "\n" and self._last_char == "\r":
                    self._last_char = char
                    continue
                self._last_char = char
                self._chan.write("\r\n")
                cmd = self._buf.strip()
                self._buf = ""
                if cmd:
                    result = self._dispatch(cmd)
                    if result:
                        self._chan.write(result)
                try:
                    self._chan.write(self._prompt())
                except Exception:
                    pass

            elif char == "\x03":            # Ctrl-C
                self._buf = ""
                self._chan.write("^C\r\n")
                self._mode    = "exec"
                self._context = None
                self._chan.write(self._prompt())

            elif char in ("\x7f", "\x08"):  # backspace / del
                if self._buf:
                    self._buf = self._buf[:-1]
                    self._chan.write("\x08 \x08")

            elif char == "\t":              # tab — ignore
                pass

            else:
                self._buf += char
                self._chan.write(char)

    # ── Prompt ────────────────────────────────────────────────────────────────

    def _prompt(self):
        import main as m
        name = m.SYSTEM_INFO["hostname"]
        if self._mode == "exec":
            return f"{name}# "
        if self._mode == "config":
            return f"{name}(config)# "
        if self._mode == "config-vlan":
            return f"{name}(config-vlan-{self._context})# "
        if self._mode == "config-if":
            return f"{name}(config-if)# "
        if self._mode == "config-bgp":
            return f"{name}(config-router)# "
        return f"{name}# "

    # ── Command dispatch ──────────────────────────────────────────────────────

    def _dispatch(self, cmd):
        tokens = cmd.split()
        if not tokens:
            return ""

        verb = tokens[0].lower()

        if verb in ("exit", "quit"):
            if self._mode == "exec":
                self._chan.write("\r\nGoodbye\r\n")
                self._chan.close()
                return ""
            if self._mode in ("config-vlan", "config-if", "config-bgp"):
                self._mode    = "config"
                self._context = None
            else:
                self._mode = "exec"
            return ""

        if verb == "end":
            self._mode    = "exec"
            self._context = None
            return ""

        if verb == "?":
            return self._help()

        if self._mode == "exec":
            return self._exec(tokens)
        if self._mode == "config":
            return self._config(tokens)
        if self._mode == "config-vlan":
            return self._vlan_cfg(tokens)
        if self._mode == "config-if":
            return self._if_cfg(tokens)
        if self._mode == "config-bgp":
            return self._bgp_cfg(tokens)

        return f"% Unknown command: {cmd}\r\n"

    # ── EXEC mode ─────────────────────────────────────────────────────────────

    def _exec(self, tokens):
        verb = tokens[0].lower()

        if verb == "enable":
            return ""

        if verb in ("configure", "conf"):
            self._mode = "config"
            return ""

        if verb == "show":
            return self._show(tokens[1:])

        if verb == "ping":
            return self._ping(tokens[1:])

        if verb == "traceroute":
            return self._traceroute(tokens[1:])

        if verb == "write":
            if len(tokens) > 1 and tokens[1].lower() == "memory":
                return "\r\nCopying configuration: [OK]\r\n\r\n"
            return "% Incomplete command\r\n"

        if verb == "copy":
            rest = " ".join(t.lower() for t in tokens[1:])
            if "running-config" in rest and "startup-config" in rest:
                return "\r\nCopying configuration: [OK]\r\n\r\n"
            return "% Incomplete command\r\n"

        return "% Unknown command. Type ? for help.\r\n"

    # ── Show commands ─────────────────────────────────────────────────────────

    def _show(self, tokens):
        import main as m
        if not tokens:
            return "% Incomplete command\r\n"
        sub = tokens[0].lower()

        if sub == "version":
            return self._fmt_version(m.SYSTEM_INFO)

        if sub == "system":
            return self._fmt_system(m.SYSTEM_INFO)

        if sub in ("interface", "interfaces"):
            rest = tokens[1:]
            if rest and rest[0].lower() == "brief":
                return self._fmt_iface_brief(m.INTERFACES)
            if rest:
                name = " ".join(rest)
                if name in m.INTERFACES:
                    return self._fmt_iface_detail(name, m.INTERFACES[name])
                return f"% Interface {name} not found\r\n"
            return self._fmt_ifaces_all(m.INTERFACES)

        if sub == "vlan":
            rest = tokens[1:]
            if rest:
                try:
                    vid = int(rest[0])
                    if vid in m.VLANS:
                        return self._fmt_vlan_detail(m.VLANS[vid])
                    return f"% VLAN {vid} not found\r\n"
                except ValueError:
                    pass
            return self._fmt_vlans(m.VLANS)

        if sub == "lldp":
            if len(tokens) > 1 and tokens[1].lower() == "neighbors":
                return self._fmt_lldp(m.INTERFACES)
            return "% Incomplete command\r\n"

        if sub in ("running-config", "running"):
            return self._fmt_running(m.SYSTEM_INFO, m.INTERFACES, m.VLANS,
                                     m.ROUTES, m.BGP_CONFIG)

        if sub == "ip":
            if len(tokens) < 2:
                return "% Incomplete command\r\n"
            sub2 = tokens[1].lower()
            if sub2 == "interface":
                return self._fmt_ip_iface(m.INTERFACES)
            if sub2 == "route":
                return self._fmt_routes(m.ROUTES, m.INTERFACES, m.BGP_CONFIG)
            return f"% Unknown show ip command: {sub2}\r\n"

        if sub == "bgp":
            if len(tokens) < 2:
                return "% Incomplete command\r\n"
            sub2 = tokens[1].lower()
            if sub2 == "summary":
                return self._fmt_bgp_summary(m.BGP_CONFIG)
            if sub2 == "neighbors":
                target = tokens[2] if len(tokens) > 2 else None
                return self._fmt_bgp_neighbors(m.BGP_CONFIG, target)
            return f"% Unknown show bgp command: {sub2}\r\n"

        if sub == "log":
            return self._fmt_log(m.SYSTEM_INFO, m.INTERFACES)

        return f"% Unknown show command: {sub}\r\n"

    # ── Ping ──────────────────────────────────────────────────────────────────

    def _ping(self, tokens):
        if not tokens:
            return "% Usage: ping <host>\r\n"
        host = tokens[0]
        rng  = random.Random(host)
        times = [round(rng.uniform(0.4, 2.5), 3) for _ in range(5)]
        rows  = [f"\r\nPING {host} 56 data bytes"]
        for i, ms in enumerate(times, 1):
            rows.append(f"64 bytes from {host}: icmp_seq={i} ttl=64 time={ms} ms")
        mn  = min(times)
        mx  = max(times)
        avg = round(sum(times) / len(times), 3)
        mdev = round(sum(abs(t - avg) for t in times) / len(times), 3)
        rows += [
            "",
            f"--- {host} ping statistics ---",
            f"5 packets transmitted, 5 received, 0% packet loss",
            f"rtt min/avg/max/mdev = {mn}/{avg}/{mx}/{mdev} ms",
            "",
        ]
        return "\r\n".join(rows) + "\r\n"

    # ── Traceroute ────────────────────────────────────────────────────────────

    def _traceroute(self, tokens):
        if not tokens:
            return "% Usage: traceroute <host>\r\n"
        host = tokens[0]
        rng  = random.Random(host + "tr")
        rows = [f"\r\ntraceroute to {host}, 30 hops max, 60 byte packets"]
        hops = rng.randint(1, 3)
        for h in range(1, hops + 1):
            dest = host if h == hops else f"10.{rng.randint(0,255)}.{rng.randint(0,255)}.{rng.randint(1,254)}"
            t1, t2, t3 = [round(rng.uniform(0.3, 2.0), 3) for _ in range(3)]
            rows.append(f" {h}  {dest}  {t1} ms  {t2} ms  {t3} ms")
        rows.append("")
        return "\r\n".join(rows) + "\r\n"

    # ── CONFIG mode ───────────────────────────────────────────────────────────

    def _config(self, tokens):
        import main as m
        verb = tokens[0].lower()

        if verb == "hostname":
            if len(tokens) < 2:
                return "% Incomplete command\r\n"
            m.SYSTEM_INFO["hostname"] = tokens[1]
            return ""

        if verb == "vlan":
            if len(tokens) < 2:
                return "% Incomplete command\r\n"
            try:
                vid = int(tokens[1])
            except ValueError:
                return f"% Invalid VLAN ID: {tokens[1]}\r\n"
            if vid not in m.VLANS:
                m.VLANS[vid] = {"id": vid, "name": f"VLAN{vid}", "admin": "up", "description": ""}
            self._mode    = "config-vlan"
            self._context = vid
            return ""

        if verb in ("interface", "int"):
            if len(tokens) < 2:
                return "% Incomplete command\r\n"
            name = " ".join(tokens[1:])
            if name not in m.INTERFACES:
                return f"% Interface {name} not found\r\n"
            self._mode    = "config-if"
            self._context = name
            return ""

        if verb == "ip" and len(tokens) >= 4 and tokens[1].lower() == "route":
            prefix   = tokens[2]
            next_hop = tokens[3]
            distance = int(tokens[4]) if len(tokens) > 4 else 1
            m.ROUTES[prefix] = {"next_hop": next_hop, "distance": distance, "metric": 0}
            return ""

        if verb == "router" and len(tokens) >= 3 and tokens[1].lower() == "bgp":
            try:
                asn = int(tokens[2])
            except ValueError:
                return "% Invalid AS number\r\n"
            if m.BGP_CONFIG["asn"] is None:
                m.BGP_CONFIG["asn"] = asn
            elif m.BGP_CONFIG["asn"] != asn:
                return f"% BGP AS {m.BGP_CONFIG['asn']} already configured\r\n"
            self._mode    = "config-bgp"
            self._context = asn
            return ""

        if verb == "no":
            if len(tokens) < 2:
                return "% Incomplete command\r\n"
            sub = tokens[1].lower()

            if sub == "vlan" and len(tokens) >= 3:
                try:
                    vid = int(tokens[2])
                    if vid == 1:
                        return "% Cannot delete default VLAN\r\n"
                    m.VLANS.pop(vid, None)
                    return ""
                except ValueError:
                    return "% Invalid VLAN ID\r\n"

            if sub == "ip" and len(tokens) >= 4 and tokens[2].lower() == "route":
                prefix = tokens[3]
                m.ROUTES.pop(prefix, None)
                return ""

            if sub == "router" and len(tokens) >= 3 and tokens[2].lower() == "bgp":
                m.BGP_CONFIG.update({"asn": None, "router_id": None,
                                     "neighbors": {}, "networks": []})
                return ""

        return f"% Unknown config command: {tokens[0]}\r\n"

    # ── VLAN config mode ──────────────────────────────────────────────────────

    def _vlan_cfg(self, tokens):
        import main as m
        verb = tokens[0].lower()
        vlan = m.VLANS.get(self._context, {})

        if verb == "name":
            vlan["name"] = " ".join(tokens[1:]) if len(tokens) > 1 else ""
            return ""
        if verb == "description":
            vlan["description"] = " ".join(tokens[1:])
            return ""
        if verb == "shutdown":
            vlan["admin"] = "down"
            return ""
        if verb == "no" and len(tokens) >= 2 and tokens[1].lower() == "shutdown":
            vlan["admin"] = "up"
            return ""

        return f"% Unknown VLAN config command: {tokens[0]}\r\n"

    # ── Interface config mode ─────────────────────────────────────────────────

    def _if_cfg(self, tokens):
        import main as m
        verb  = tokens[0].lower()
        iface = m.INTERFACES.get(self._context, {})

        if verb == "shutdown":
            iface["admin_state"] = "down"
            iface["link_state"]  = "down"
            return ""

        if verb == "no":
            if len(tokens) < 2:
                return "% Incomplete command\r\n"
            sub = tokens[1].lower()
            if sub == "shutdown":
                iface["admin_state"] = "up"
                return ""
            if sub == "ip" and len(tokens) >= 3 and tokens[2].lower() == "address":
                iface["ip4_address"] = None
                iface["vlan_mode"]   = "access"
                return ""
            if sub == "description":
                iface["description"] = ""
                return ""
            return f"% Unknown no command: {tokens[1]}\r\n"

        if verb == "description":
            iface["description"] = " ".join(tokens[1:])
            return ""

        if verb == "ip" and len(tokens) >= 3 and tokens[1].lower() == "address":
            iface["ip4_address"] = tokens[2]
            iface["vlan_mode"]   = "routed"
            iface["vlan_tag"]    = None
            return ""

        if verb == "vlan" and len(tokens) >= 3 and tokens[1].lower() == "access":
            vid = tokens[2]
            iface["vlan_mode"] = "access"
            iface["vlan_tag"]  = {vid: f"/rest/v10.04/system/vlans/{vid}"}
            iface["ip4_address"] = None
            return ""

        if verb == "mtu":
            try:
                iface["mtu"] = int(tokens[1])
            except (IndexError, ValueError):
                return "% Invalid MTU\r\n"
            return ""

        if verb == "routing":
            iface["vlan_mode"]  = "routed"
            iface["vlan_tag"]   = None
            return ""

        if verb == "no" and len(tokens) >= 2 and tokens[1].lower() == "routing":
            iface["vlan_mode"]   = "access"
            iface["vlan_tag"]    = {"1": "/rest/v10.04/system/vlans/1"}
            iface["ip4_address"] = None
            return ""

        return f"% Unknown interface config command: {tokens[0]}\r\n"

    # ── BGP config mode ───────────────────────────────────────────────────────

    def _bgp_cfg(self, tokens):
        import main as m
        verb = tokens[0].lower()

        if verb == "bgp":
            if len(tokens) >= 3 and tokens[1].lower() == "router-id":
                m.BGP_CONFIG["router_id"] = tokens[2]
                return ""
            return "% Incomplete command\r\n"

        if verb == "neighbor":
            if len(tokens) < 4 or tokens[2].lower() != "remote-as":
                return "% Usage: neighbor <ip> remote-as <asn>\r\n"
            ip  = tokens[1]
            try:
                asn = int(tokens[3])
            except ValueError:
                return "% Invalid AS number\r\n"
            m.BGP_CONFIG["neighbors"][ip] = {"remote_as": asn, "added_at": time.time()}
            return ""

        if verb == "network":
            if len(tokens) < 2:
                return "% Incomplete command\r\n"
            prefix = tokens[1]
            if prefix not in m.BGP_CONFIG["networks"]:
                m.BGP_CONFIG["networks"].append(prefix)
            return ""

        if verb == "no":
            if len(tokens) < 2:
                return "% Incomplete command\r\n"
            sub = tokens[1].lower()
            if sub == "neighbor" and len(tokens) >= 3:
                m.BGP_CONFIG["neighbors"].pop(tokens[2], None)
                return ""
            if sub == "network" and len(tokens) >= 3:
                try:
                    m.BGP_CONFIG["networks"].remove(tokens[2])
                except ValueError:
                    pass
                return ""
            if sub == "bgp" and len(tokens) >= 3 and tokens[2].lower() == "router-id":
                m.BGP_CONFIG["router_id"] = None
                return ""

        return f"% Unknown BGP config command: {tokens[0]}\r\n"

    # ── Formatters ─────────────────────────────────────────────────────────────

    def _fmt_version(self, info):
        return (
            "\r\n"
            f"  AOS-CX Operating System\r\n"
            f"  Version   : {info['software_version']}\r\n"
            f"  Platform  : {info['platform_name']}\r\n"
            f"  Hostname  : {info['hostname']}\r\n"
            "\r\n"
        )

    def _fmt_system(self, info):
        import main as m
        elapsed = int(time.time() - m.UPTIME_START)
        days    = elapsed // 86400
        hours   = (elapsed % 86400) // 3600
        mins    = (elapsed % 3600)  // 60
        cpu     = random.randint(4, 18)
        mem_free = random.randint(2100, 2800)
        return (
            "\r\n"
            f"                AOS-CX\r\n"
            f"  Platform      : {info['platform_name']}\r\n"
            f"  Hostname      : {info['hostname']}\r\n"
            f"  Version       : {info['software_version']}\r\n"
            f"  Uptime        : {days} days {hours} hours {mins} minutes\r\n"
            f"  CPU Util      : {cpu}%\r\n"
            f"  Memory Total  : 3976 MB\r\n"
            f"  Memory Free   : {mem_free} MB\r\n"
            f"  Temperature   : Normal (32C)\r\n"
            f"  Fan Status    : OK\r\n"
            f"  Power Supply  : OK\r\n"
            "\r\n"
        )

    def _fmt_log(self, info, interfaces):
        import main as m
        from datetime import datetime, timedelta
        now    = datetime.utcnow()
        start  = now - timedelta(seconds=int(time.time() - m.UPTIME_START))
        host   = info["hostname"]

        def ts(offset_secs):
            t = start + timedelta(seconds=offset_secs)
            return t.strftime("%b %d %H:%M:%S")

        entries = [
            f"{ts(0)}  {host}  kernel: system started",
            f"{ts(2)}  {host}  ops-sysd: system initialization complete",
        ]
        offset = 4
        for name, iface in sorted(interfaces.items(), key=lambda x: _sort_iface(x[0])):
            if iface.get("type") == "oobm":
                continue
            if iface.get("admin_state") == "up":
                entries.append(f"{ts(offset)}  {host}  ops-portd: Interface {name} admin state set to up")
                offset += 1
        for name, iface in sorted(interfaces.items(), key=lambda x: _sort_iface(x[0])):
            if iface.get("link_state") == "up" and iface.get("neighbor"):
                n = iface["neighbor"]
                entries.append(f"{ts(offset)}  {host}  ops-lldpd: Neighbor detected on {name}: {n['switch']} port {n['port']}")
                offset += 2
        if m.BGP_CONFIG["asn"]:
            entries.append(f"{ts(offset)}  {host}  ops-bgpd: BGP process started, AS {m.BGP_CONFIG['asn']}")
            offset += 1
            for ip in m.BGP_CONFIG["neighbors"]:
                entries.append(f"{ts(offset)}  {host}  ops-bgpd: BGP neighbor {ip} state -> Established")
                offset += 3

        rows = [f"\r\n------ Messages 1 through {len(entries)} of {len(entries)} ------"]
        rows.extend(entries)
        rows.append("")
        return "\r\n".join(rows) + "\r\n"

    def _fmt_iface_brief(self, interfaces):
        hdr  = f"{'Interface':<16} {'Admin':<8} {'Link':<8} {'Mode':<10} {'IP Address':<20} Description"
        rows = ["\r\n", hdr, "-" * 80]
        for name, iface in sorted(interfaces.items(), key=lambda x: _sort_iface(x[0])):
            if iface.get("type") == "oobm":
                continue
            admin = iface.get("admin_state", "down")
            link  = iface.get("link_state",  "down")
            mode  = iface.get("vlan_mode") or ""
            ip    = iface.get("ip4_address") or ""
            if not ip and mode == "access":
                tag  = next(iter(iface.get("vlan_tag") or {}), "")
                ip   = f"vlan {tag}" if tag else ""
            desc  = (iface.get("description") or "")[:20]
            rows.append(f"{name:<16} {admin:<8} {link:<8} {mode:<10} {ip:<20} {desc}")
        rows.append("")
        return "\r\n".join(rows) + "\r\n"

    def _fmt_ifaces_all(self, interfaces):
        rows = []
        for name, iface in sorted(interfaces.items(), key=lambda x: _sort_iface(x[0])):
            rows += [
                f"\r\nInterface {name}",
                f"  Admin State : {iface.get('admin_state','unknown')}",
                f"  Link State  : {iface.get('link_state','unknown')}",
                f"  Type        : {iface.get('type','system')}",
                f"  MTU         : {iface.get('mtu',9198)}",
                f"  Description : {iface.get('description','')}",
            ]
            if iface.get("ip4_address"):
                rows.append(f"  IP Address  : {iface['ip4_address']}")
            if iface.get("neighbor"):
                n = iface["neighbor"]
                rows.append(f"  Neighbor    : {n['switch']} port {n['port']}")
        rows.append("")
        return "\r\n".join(rows) + "\r\n"

    def _fmt_iface_detail(self, name, iface):
        rows = [
            f"\r\nInterface {name}",
            f"  Admin State : {iface.get('admin_state','unknown')}",
            f"  Link State  : {iface.get('link_state','unknown')}",
            f"  Type        : {iface.get('type','system')}",
            f"  MTU         : {iface.get('mtu',9198)}",
            f"  VLAN Mode   : {iface.get('vlan_mode') or ''}",
            f"  Description : {iface.get('description','')}",
        ]
        if iface.get("ip4_address"):
            rows.append(f"  IP Address  : {iface['ip4_address']}")
        if iface.get("neighbor"):
            n = iface["neighbor"]
            rows.append(f"  Neighbor    : {n['switch']} port {n['port']}")
        rows.append("")
        return "\r\n".join(rows) + "\r\n"

    def _fmt_vlans(self, vlans):
        rows = ["\r\n", f"{'VLAN':<6} {'Name':<24} Status", "-" * 40]
        for vid, v in sorted(vlans.items()):
            rows.append(f"{str(vid):<6} {v['name']:<24} {v['admin']}")
        rows.append("")
        return "\r\n".join(rows) + "\r\n"

    def _fmt_vlan_detail(self, vlan):
        return (
            f"\r\n"
            f"  VLAN        : {vlan['id']}\r\n"
            f"  Name        : {vlan['name']}\r\n"
            f"  Status      : {vlan['admin']}\r\n"
            f"  Description : {vlan.get('description','')}\r\n"
            "\r\n"
        )

    def _fmt_lldp(self, interfaces):
        hdr  = f"{'Local Port':<16} {'Neighbor':<20} {'Remote Port':<16} Capabilities"
        rows = ["\r\n", hdr, "-" * 72]
        found = False
        for name, iface in sorted(interfaces.items(), key=lambda x: _sort_iface(x[0])):
            n = iface.get("neighbor")
            if n:
                rows.append(f"{name:<16} {n['switch']:<20} {n['port']:<16} B, R")
                found = True
        if not found:
            rows.append("  No LLDP neighbors found")
        rows.append("")
        return "\r\n".join(rows) + "\r\n"

    def _fmt_ip_iface(self, interfaces):
        rows = ["\r\n", f"{'Interface':<16} {'IP Address':<22} {'Status'}", "-" * 55]
        found = False
        for name, iface in sorted(interfaces.items(), key=lambda x: _sort_iface(x[0])):
            ip = iface.get("ip4_address")
            if ip:
                admin = iface.get("admin_state", "down")
                link  = iface.get("link_state",  "down")
                rows.append(f"{name:<16} {ip:<22} {admin}/{link}")
                found = True
        if not found:
            rows.append("  No L3 interfaces configured")
        rows.append("")
        return "\r\n".join(rows) + "\r\n"

    def _fmt_routes(self, routes, interfaces, bgp_config):
        rows = [
            "\r\n",
            "Codes: K - kernel, C - connected, S - static, B - BGP",
            "",
        ]
        # Kernel default
        rows.append("K    0.0.0.0/0 [0/0]")
        # Connected routes from interfaces with IP addresses
        for name, iface in sorted(interfaces.items(), key=lambda x: _sort_iface(x[0])):
            ip = iface.get("ip4_address")
            if ip and iface.get("admin_state") == "up":
                try:
                    net = str(ipaddress.ip_interface(ip).network)
                except Exception:
                    net = ip
                rows.append(f"C    {net} is directly connected, {name}")
        # Static routes
        for prefix, r in sorted(routes.items()):
            rows.append(f"S    {prefix} via {r['next_hop']} [{r['distance']}/0]")
        # BGP originated networks
        if bgp_config.get("asn"):
            for prefix in bgp_config.get("networks", []):
                rows.append(f"B    {prefix} is locally originated [200/0]")
            for ip, nb in bgp_config.get("neighbors", {}).items():
                # Simulate one received route per neighbor
                rows.append(f"B    (from {ip} AS{nb['remote_as']}) [20/0]")
        if len(rows) == 3:
            rows.append("  No routes found")
        rows.append("")
        return "\r\n".join(rows) + "\r\n"

    def _fmt_bgp_summary(self, bgp_config):
        if not bgp_config.get("asn"):
            return "\r\n% BGP is not configured\r\n\r\n"
        asn       = bgp_config["asn"]
        router_id = bgp_config.get("router_id") or "0.0.0.0"
        neighbors = bgp_config.get("neighbors", {})
        rows = [
            "\r\n",
            f"BGP router identifier {router_id}, local AS number {asn}",
            f"BGP table version is 1",
            f"",
            f"{'Neighbor':<16} {'AS':<10} {'MsgRcvd':<10} {'MsgSent':<10} {'Up/Down':<12} State/PfxRcd",
            "-" * 72,
        ]
        if not neighbors:
            rows.append("  No BGP neighbors configured")
        for ip, nb in sorted(neighbors.items()):
            age     = int(time.time() - nb["added_at"])
            h, m, s = age // 3600, (age % 3600) // 60, age % 60
            updown  = f"{h:02d}:{m:02d}:{s:02d}"
            rcvd    = random.Random(ip).randint(80, 200)
            rows.append(f"{ip:<16} {nb['remote_as']:<10} {rcvd:<10} {rcvd:<10} {updown:<12} Established (4)")
        rows.append("")
        return "\r\n".join(rows) + "\r\n"

    def _fmt_bgp_neighbors(self, bgp_config, target=None):
        if not bgp_config.get("asn"):
            return "\r\n% BGP is not configured\r\n\r\n"
        neighbors = bgp_config.get("neighbors", {})
        if target and target not in neighbors:
            return f"\r\n% Neighbor {target} not found\r\n\r\n"
        to_show = {target: neighbors[target]} if target else neighbors
        if not to_show:
            return "\r\n  No BGP neighbors configured\r\n\r\n"
        rows = []
        for ip, nb in sorted(to_show.items()):
            age     = int(time.time() - nb["added_at"])
            h, m, s = age // 3600, (age % 3600) // 60, age % 60
            updown  = f"{h:02d}:{m:02d}:{s:02d}"
            rcvd    = random.Random(ip).randint(80, 200)
            rows += [
                f"\r\nBGP neighbor is {ip}, remote AS {nb['remote_as']}",
                f"  BGP state = Established, up for {updown}",
                f"  Hold time is 90 seconds, keepalive interval is 30 seconds",
                f"  Neighbor capabilities: route-refresh, 4-byte-AS",
                f"  Message statistics:",
                f"    Opens:         1          1",
                f"    Notifications: 0          0",
                f"    Updates:       {rcvd:<10} {rcvd}",
                f"    Keepalives:    {rcvd:<10} {rcvd}",
                f"  Prefixes received: 4",
                f"  Prefixes advertised: {len(bgp_config.get('networks', []))}",
            ]
        rows.append("")
        return "\r\n".join(rows) + "\r\n"

    def _fmt_running(self, info, interfaces, vlans, routes, bgp_config):
        rows = ["\r\nCurrent configuration:", "!", f"hostname {info['hostname']}", "!"]

        for vid, v in sorted(vlans.items()):
            rows += [f"vlan {vid}", f"    name {v['name']}"]
        rows.append("!")

        for name, iface in sorted(interfaces.items(), key=lambda x: _sort_iface(x[0])):
            if iface.get("type") == "oobm":
                continue
            rows.append(f"interface {name}")
            if iface.get("description"):
                rows.append(f"    description {iface['description']}")
            if iface.get("admin_state") == "down":
                rows.append("    shutdown")
            if iface.get("ip4_address"):
                rows.append(f"    ip address {iface['ip4_address']}")
            elif iface.get("vlan_mode") == "access":
                tag = next(iter(iface.get("vlan_tag") or {}), None)
                if tag and tag != "1":
                    rows.append(f"    vlan access {tag}")
            if iface.get("mtu") and iface["mtu"] != 9198:
                rows.append(f"    mtu {iface['mtu']}")
        rows.append("!")

        for prefix, r in sorted(routes.items()):
            rows.append(f"ip route {prefix} {r['next_hop']}" +
                        (f" {r['distance']}" if r["distance"] != 1 else ""))
        if routes:
            rows.append("!")

        if bgp_config.get("asn"):
            rows.append(f"router bgp {bgp_config['asn']}")
            if bgp_config.get("router_id"):
                rows.append(f"    bgp router-id {bgp_config['router_id']}")
            for ip, nb in sorted(bgp_config["neighbors"].items()):
                rows.append(f"    neighbor {ip} remote-as {nb['remote_as']}")
            for prefix in bgp_config.get("networks", []):
                rows.append(f"    network {prefix}")
            rows.append("!")

        rows += ["end", ""]
        return "\r\n".join(rows) + "\r\n"

    def _help(self):
        if self._mode == "exec":
            return (
                "\r\n"
                "  configure terminal              Enter configuration mode\r\n"
                "  show version                    Software version and platform\r\n"
                "  show system                     System status (uptime, CPU, memory)\r\n"
                "  show interfaces [brief|<name>]  Interface status\r\n"
                "  show vlan [<id>]                VLAN table\r\n"
                "  show lldp neighbors             LLDP neighbor table\r\n"
                "  show ip interface               L3 interface summary\r\n"
                "  show ip route                   Routing table\r\n"
                "  show bgp summary                BGP peer summary\r\n"
                "  show bgp neighbors [<ip>]       BGP neighbor detail\r\n"
                "  show running-config             Running configuration\r\n"
                "  show log                        System log\r\n"
                "  ping <host>                     Send ICMP echo\r\n"
                "  traceroute <host>               Trace path to host\r\n"
                "  write memory                    Save configuration\r\n"
                "  copy running-config startup-config  Save configuration\r\n"
                "  exit                            Disconnect\r\n"
                "\r\n"
            )
        if self._mode == "config":
            return (
                "\r\n"
                "  hostname <name>                 Set hostname\r\n"
                "  vlan <id>                       Create/enter VLAN\r\n"
                "  no vlan <id>                    Delete VLAN\r\n"
                "  interface <name>                Enter interface config\r\n"
                "  ip route <prefix> <next-hop>    Add static route\r\n"
                "  no ip route <prefix>            Remove static route\r\n"
                "  router bgp <asn>                Enter BGP config\r\n"
                "  no router bgp <asn>             Remove BGP config\r\n"
                "  exit / end                      Return to exec mode\r\n"
                "\r\n"
            )
        if self._mode == "config-vlan":
            return (
                "\r\n"
                "  name <name>                     Set VLAN name\r\n"
                "  description <text>              Set VLAN description\r\n"
                "  shutdown / no shutdown          Toggle VLAN admin state\r\n"
                "  exit / end                      Return to config mode\r\n"
                "\r\n"
            )
        if self._mode == "config-if":
            return (
                "\r\n"
                "  description <text>              Set interface description\r\n"
                "  shutdown / no shutdown          Toggle admin state\r\n"
                "  ip address <addr>/<prefix>      Assign IP address\r\n"
                "  no ip address                   Remove IP address\r\n"
                "  vlan access <id>                Set access VLAN\r\n"
                "  mtu <bytes>                     Set MTU\r\n"
                "  routing / no routing            Enable/disable L3 mode\r\n"
                "  exit / end                      Return to config mode\r\n"
                "\r\n"
            )
        if self._mode == "config-bgp":
            return (
                "\r\n"
                "  bgp router-id <ip>              Set BGP router ID\r\n"
                "  neighbor <ip> remote-as <asn>   Add BGP peer\r\n"
                "  no neighbor <ip>                Remove BGP peer\r\n"
                "  network <prefix>                Advertise network\r\n"
                "  no network <prefix>             Remove network advertisement\r\n"
                "  exit / end                      Return to config mode\r\n"
                "\r\n"
            )
        return "\r\n  exit / end  Return to previous mode\r\n\r\n"


# ── Auth ───────────────────────────────────────────────────────────────────────

class AosCXSSHServer(asyncssh.SSHServer):
    def password_auth_supported(self):
        return True

    def validate_password(self, username, password):
        from main import VALID_USERS
        return VALID_USERS.get(username) == password

    def session_requested(self):
        return AosCXSession()


# ── Sort helper ────────────────────────────────────────────────────────────────

def _sort_iface(name: str):
    """Natural sort: mgmt last, 1/1/x numerically."""
    if name == "mgmt":
        return (999, 999, 999)
    try:
        parts = name.split("/")
        return tuple(int(p) for p in parts)
    except ValueError:
        return (0, 0, 0)


# ── Server startup ─────────────────────────────────────────────────────────────

_HOST_KEY_PATH = "/etc/ssh/ssh_host_rsa_key"

async def start(port: int = 2222):
    import os
    if os.path.exists(_HOST_KEY_PATH):
        key = asyncssh.read_private_key(_HOST_KEY_PATH)
    else:
        key = asyncssh.generate_private_key("ssh-rsa")
    await asyncssh.create_server(
        AosCXSSHServer,
        "",
        port,
        server_host_keys=[key],
    )
