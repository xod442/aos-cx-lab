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
        # exec | config | config-vlan | config-if | config-bgp | config-ospf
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
        if self._mode == "config-ospf":
            return f"{name}(config-router-ospf-{self._context})# "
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
            if self._mode in ("config-vlan", "config-if", "config-bgp", "config-ospf"):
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
        if self._mode == "config-ospf":
            return self._ospf_cfg(tokens)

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

        if verb == "clear":
            if len(tokens) >= 3 and tokens[1].lower() == "interface" and tokens[2].lower() == "counters":
                import main as m
                m.COUNTER_RESET_TIME = time.time()
                return "\r\nInterface counters cleared.\r\n\r\n"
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
            if rest and rest[0].lower() == "counters":
                sub2  = rest[1].lower() if len(rest) > 1 else ""
                if sub2 == "errors":
                    return self._fmt_iface_counters_errors(m.INTERFACES, m.COUNTER_RESET_TIME)
                if sub2 and sub2 != "errors":
                    name = " ".join(rest[1:])
                    if name in m.INTERFACES:
                        return self._fmt_iface_counters_detail(name, m.INTERFACES[name], m.COUNTER_RESET_TIME)
                    return f"% Interface {name} not found\r\n"
                return self._fmt_iface_counters(m.INTERFACES, m.COUNTER_RESET_TIME)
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
                                     m.ROUTES, m.BGP_CONFIG, m.OSPF_CONFIG)

        if sub == "ip":
            if len(tokens) < 2:
                return "% Incomplete command\r\n"
            sub2 = tokens[1].lower()
            if sub2 == "interface":
                return self._fmt_ip_iface(m.INTERFACES)
            if sub2 == "route":
                return self._fmt_routes(m.ROUTES, m.INTERFACES, m.BGP_CONFIG, m.OSPF_CONFIG)
            if sub2 == "ospf":
                sub3 = tokens[2].lower() if len(tokens) > 2 else ""
                if sub3 == "neighbors":
                    return self._fmt_ospf_neighbors(m.OSPF_CONFIG, m.INTERFACES)
                if sub3 in ("interface", "interfaces"):
                    return self._fmt_ospf_iface(m.OSPF_CONFIG, m.INTERFACES)
                if sub3 == "database":
                    return self._fmt_ospf_db(m.OSPF_CONFIG, m.INTERFACES, m.SYSTEM_INFO)
                return self._fmt_ospf(m.OSPF_CONFIG, m.INTERFACES, m.SYSTEM_INFO)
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

        if verb == "router" and len(tokens) >= 3 and tokens[1].lower() == "ospf":
            try:
                pid = int(tokens[2])
            except ValueError:
                return "% Invalid OSPF process ID\r\n"
            if m.OSPF_CONFIG["process_id"] is None:
                m.OSPF_CONFIG["process_id"] = pid
            elif m.OSPF_CONFIG["process_id"] != pid:
                return f"% OSPF process {m.OSPF_CONFIG['process_id']} already configured\r\n"
            self._mode    = "config-ospf"
            self._context = pid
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

            if sub == "router" and len(tokens) >= 3 and tokens[2].lower() == "ospf":
                m.OSPF_CONFIG.update({"process_id": None, "router_id": None,
                                      "passive_interfaces": [], "redistribute": []})
                for iface in m.INTERFACES.values():
                    iface["ospf_area"] = None
                    iface["ospf_cost"] = None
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
            iface["admin_state"]      = "down"
            iface["link_state"]       = "down"
            iface["_neighbor_cache"]  = iface.get("neighbor")
            iface["neighbor"]         = None
            return ""

        if verb == "no":
            if len(tokens) < 2:
                return "% Incomplete command\r\n"
            sub = tokens[1].lower()
            if sub == "shutdown":
                iface["admin_state"] = "up"
                iface["link_state"]  = "up"
                if iface.get("_neighbor_cache") is not None:
                    iface["neighbor"] = iface.pop("_neighbor_cache")
                return ""
            if sub == "ip" and len(tokens) >= 3 and tokens[2].lower() == "address":
                iface["ip4_address"] = None
                iface["vlan_mode"]   = "access"
                return ""
            if sub == "ip" and len(tokens) >= 4 and tokens[2].lower() == "ospf":
                subsub = tokens[3].lower()
                if subsub == "area":
                    iface["ospf_area"] = None
                    return ""
                if subsub == "cost":
                    iface["ospf_cost"] = None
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

        if verb == "ip" and len(tokens) >= 4 and tokens[1].lower() == "ospf":
            sub = tokens[2].lower()
            if sub == "area":
                iface["ospf_area"] = tokens[3]
                return ""
            if sub == "cost":
                try:
                    iface["ospf_cost"] = int(tokens[3])
                except ValueError:
                    return "% Invalid OSPF cost\r\n"
                return ""
            return f"% Unknown ip ospf command: {sub}\r\n"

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

    # ── OSPF config mode ──────────────────────────────────────────────────────

    def _ospf_cfg(self, tokens):
        import main as m
        verb = tokens[0].lower()

        if verb == "router-id":
            if len(tokens) < 2:
                return "% Usage: router-id <ip>\r\n"
            m.OSPF_CONFIG["router_id"] = tokens[1]
            return ""

        if verb == "passive-interface":
            if len(tokens) < 2:
                return "% Usage: passive-interface <interface>\r\n"
            name = " ".join(tokens[1:])
            if name not in m.OSPF_CONFIG["passive_interfaces"]:
                m.OSPF_CONFIG["passive_interfaces"].append(name)
            return ""

        if verb == "redistribute":
            if len(tokens) < 2:
                return "% Usage: redistribute connected|static|bgp\r\n"
            src = tokens[1].lower()
            if src not in m.OSPF_CONFIG["redistribute"]:
                m.OSPF_CONFIG["redistribute"].append(src)
            return ""

        if verb == "no":
            if len(tokens) < 2:
                return "% Incomplete command\r\n"
            sub = tokens[1].lower()
            if sub == "passive-interface" and len(tokens) >= 3:
                name = " ".join(tokens[2:])
                try:
                    m.OSPF_CONFIG["passive_interfaces"].remove(name)
                except ValueError:
                    pass
                return ""
            if sub == "redistribute" and len(tokens) >= 3:
                try:
                    m.OSPF_CONFIG["redistribute"].remove(tokens[2].lower())
                except ValueError:
                    pass
                return ""
            if sub == "router-id":
                m.OSPF_CONFIG["router_id"] = None
                return ""

        return f"% Unknown OSPF config command: {tokens[0]}\r\n"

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
        if m.OSPF_CONFIG["process_id"]:
            entries.append(f"{ts(offset)}  {host}  ops-ospfd: OSPF process {m.OSPF_CONFIG['process_id']} started")
            offset += 1
            for name, iface in sorted(interfaces.items(), key=lambda x: _sort_iface(x[0])):
                if (iface.get("ospf_area") is not None
                        and iface.get("link_state") == "up"
                        and iface.get("neighbor")):
                    nb_sw = iface["neighbor"]["switch"]
                    rid   = _ospf_nbr_rid(nb_sw)
                    entries.append(f"{ts(offset)}  {host}  ops-ospfd: OSPF neighbor {rid} on {name} state -> Full")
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

    def _fmt_routes(self, routes, interfaces, bgp_config, ospf_config=None):
        rows = [
            "\r\n",
            "Codes: K - kernel, C - connected, S - static, O - OSPF, B - BGP",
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
        # OSPF-learned routes — one per active neighbor interface
        if ospf_config and ospf_config.get("process_id"):
            for name, iface in sorted(interfaces.items(), key=lambda x: _sort_iface(x[0])):
                if (iface.get("ospf_area") is not None
                        and iface.get("link_state") == "up"
                        and iface.get("neighbor")
                        and iface.get("ip4_address")):
                    peer_ip = _ospf_peer_ip(iface["ip4_address"])
                    cost    = iface.get("ospf_cost") or 100
                    rows.append(f"O    {peer_ip}/32 [110/{cost}] via {peer_ip}, {name}")
        # BGP originated networks
        if bgp_config.get("asn"):
            for prefix in bgp_config.get("networks", []):
                rows.append(f"B    {prefix} is locally originated [200/0]")
            for ip, nb in bgp_config.get("neighbors", {}).items():
                rows.append(f"B    (from {ip} AS{nb['remote_as']}) [20/0]")
        if len(rows) == 3:
            rows.append("  No routes found")
        rows.append("")
        return "\r\n".join(rows) + "\r\n"

    def _fmt_iface_counters(self, interfaces, reset_time):
        hdr = (f"{'Interface':<16} {'In-Packets':>14} {'In-Bytes':>16} "
               f"{'In-Err':>7} {'In-Drop':>8}  "
               f"{'Out-Packets':>14} {'Out-Bytes':>16} {'Out-Err':>8} {'Out-Drop':>9}")
        rows = ["\r\n", hdr, "-" * 115]
        for name, iface in sorted(interfaces.items(), key=lambda x: _sort_iface(x[0])):
            if iface.get("type") == "oobm":
                continue
            c = _iface_counters(name, iface, reset_time)
            rows.append(
                f"{name:<16} {c['in_pkts']:>14,} {c['in_bytes']:>16,} "
                f"{c['in_err']:>7,} {c['in_drop']:>8,}  "
                f"{c['out_pkts']:>14,} {c['out_bytes']:>16,} {c['out_err']:>8,} {c['out_drop']:>9,}"
            )
        rows.append("")
        return "\r\n".join(rows) + "\r\n"

    def _fmt_iface_counters_detail(self, name, iface, reset_time):
        c = _iface_counters(name, iface, reset_time)
        return (
            f"\r\nInterface {name} Counters:\r\n"
            f"  Input:\r\n"
            f"    Packets  : {c['in_pkts']:>16,}\r\n"
            f"    Bytes    : {c['in_bytes']:>16,}\r\n"
            f"    Errors   : {c['in_err']:>16,}\r\n"
            f"    Drops    : {c['in_drop']:>16,}\r\n"
            f"  Output:\r\n"
            f"    Packets  : {c['out_pkts']:>16,}\r\n"
            f"    Bytes    : {c['out_bytes']:>16,}\r\n"
            f"    Errors   : {c['out_err']:>16,}\r\n"
            f"    Drops    : {c['out_drop']:>16,}\r\n"
            "\r\n"
        )

    def _fmt_iface_counters_errors(self, interfaces, reset_time):
        hdr  = f"{'Interface':<16} {'In-Errors':>10} {'In-Drops':>10} {'Out-Errors':>11} {'Out-Drops':>10} {'Collisions':>11}"
        rows = ["\r\n", hdr, "-" * 72]
        for name, iface in sorted(interfaces.items(), key=lambda x: _sort_iface(x[0])):
            if iface.get("type") == "oobm":
                continue
            c = _iface_counters(name, iface, reset_time)
            rows.append(
                f"{name:<16} {c['in_err']:>10,} {c['in_drop']:>10,} "
                f"{c['out_err']:>11,} {c['out_drop']:>10,} {'0':>11}"
            )
        rows.append("")
        return "\r\n".join(rows) + "\r\n"

    def _fmt_ospf(self, ospf_config, interfaces, info):
        if not ospf_config.get("process_id"):
            return "\r\n% OSPF is not configured\r\n\r\n"
        import main as m
        pid    = ospf_config["process_id"]
        rid    = ospf_config.get("router_id") or "0.0.0.0"
        areas  = set()
        nbr_count = 0
        for iface in interfaces.values():
            if iface.get("ospf_area") is not None:
                areas.add(str(iface["ospf_area"]))
                if iface.get("link_state") == "up" and iface.get("neighbor"):
                    nbr_count += 1
        elapsed = int(time.time() - m.UPTIME_START)
        h, mn, s = elapsed // 3600, (elapsed % 3600) // 60, elapsed % 60
        uptime  = f"{h:02d}:{mn:02d}:{s:02d}"
        rows = [
            "\r\n",
            f" Routing Process OSPF {pid} with ID {rid}",
            f" Process uptime: {uptime}",
            f" Number of areas: {len(areas)}",
            f" Number of active interfaces: {nbr_count}",
            f" Number of neighbors: {nbr_count}",
            "",
        ]
        for area in sorted(areas):
            rows += [
                f" Area {area}:",
                f"   Number of interfaces: {sum(1 for i in interfaces.values() if str(i.get('ospf_area','')) == area)}",
                f"   SPF algorithm executed once",
            ]
        rows.append("")
        return "\r\n".join(rows) + "\r\n"

    def _fmt_ospf_neighbors(self, ospf_config, interfaces):
        if not ospf_config.get("process_id"):
            return "\r\n% OSPF is not configured\r\n\r\n"
        hdr  = f"{'Neighbor ID':<16} {'Pri':<5} {'State':<14} {'Dead Time':<12} {'Address':<16} Interface"
        rows = ["\r\n", hdr, "-" * 78]
        found = False
        for name, iface in sorted(interfaces.items(), key=lambda x: _sort_iface(x[0])):
            if (iface.get("ospf_area") is not None
                    and iface.get("link_state") == "up"
                    and iface.get("neighbor")
                    and iface.get("ip4_address")):
                nb_sw   = iface["neighbor"]["switch"]
                peer_ip = _ospf_peer_ip(iface["ip4_address"])
                rid     = _ospf_nbr_rid(nb_sw)
                dead    = f"00:00:{random.randint(30,39)}"
                rows.append(f"{rid:<16} {1:<5} {'Full/DR':<14} {dead:<12} {peer_ip:<16} {name}")
                found = True
        if not found:
            rows.append("  No OSPF neighbors")
        rows.append("")
        return "\r\n".join(rows) + "\r\n"

    def _fmt_ospf_iface(self, ospf_config, interfaces):
        if not ospf_config.get("process_id"):
            return "\r\n% OSPF is not configured\r\n\r\n"
        rows = ["\r\n"]
        found = False
        for name, iface in sorted(interfaces.items(), key=lambda x: _sort_iface(x[0])):
            area = iface.get("ospf_area")
            if area is None:
                continue
            found = True
            ip    = iface.get("ip4_address") or "unnumbered"
            cost  = iface.get("ospf_cost") or 100
            state = "DR" if iface.get("link_state") == "up" else "DOWN"
            passive = name in ospf_config.get("passive_interfaces", [])
            rows += [
                f"{name} is {iface.get('link_state','down')}, line protocol is {iface.get('link_state','down')}",
                f"  Internet Address {ip}, Area {area}",
                f"  OSPF process ID {ospf_config['process_id']}, Router ID {ospf_config.get('router_id') or '0.0.0.0'}",
                f"  Network Type POINT_TO_POINT, Cost: {cost}",
                f"  Transmit Delay is 1 sec, State {state}{'  (passive)' if passive else ''}",
                f"  Hello interval 10 sec, Dead interval 40 sec",
                "",
            ]
        if not found:
            rows.append("  No OSPF interfaces configured")
            rows.append("")
        return "\r\n".join(rows) + "\r\n"

    def _fmt_ospf_db(self, ospf_config, interfaces, info):
        if not ospf_config.get("process_id"):
            return "\r\n% OSPF is not configured\r\n\r\n"
        rid = ospf_config.get("router_id") or "0.0.0.0"
        areas = set()
        for iface in interfaces.values():
            if iface.get("ospf_area") is not None:
                areas.add(str(iface["ospf_area"]))
        rows = ["\r\n", f"        OSPF Router with ID ({rid}) (Process {ospf_config['process_id']})", ""]
        for area in sorted(areas):
            rows += [
                f"                Router Link States (Area {area})",
                "",
                f"{'Link ID':<18} {'ADV Router':<18} {'Age':<8} {'Seq#':<14} Checksum  Link count",
            ]
            rows.append(f"{rid:<18} {rid:<18} {random.randint(30,300):<8} {'0x80000003':<14} {'0x00ABCD':<10} 2")
            for name, iface in sorted(interfaces.items(), key=lambda x: _sort_iface(x[0])):
                if (str(iface.get("ospf_area","")) == area
                        and iface.get("link_state") == "up"
                        and iface.get("neighbor")):
                    nb_sw  = iface["neighbor"]["switch"]
                    nb_rid = _ospf_nbr_rid(nb_sw)
                    age    = random.randint(30, 300)
                    rows.append(f"{nb_rid:<18} {nb_rid:<18} {age:<8} {'0x80000002':<14} {'0x00CDEF':<10} 2")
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

    def _fmt_running(self, info, interfaces, vlans, routes, bgp_config, ospf_config=None):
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
            if iface.get("ospf_area") is not None:
                rows.append(f"    ip ospf area {iface['ospf_area']}")
            if iface.get("ospf_cost") is not None:
                rows.append(f"    ip ospf cost {iface['ospf_cost']}")
            if iface.get("mtu") and iface["mtu"] != 9198:
                rows.append(f"    mtu {iface['mtu']}")
        rows.append("!")

        for prefix, r in sorted(routes.items()):
            rows.append(f"ip route {prefix} {r['next_hop']}" +
                        (f" {r['distance']}" if r["distance"] != 1 else ""))
        if routes:
            rows.append("!")

        if ospf_config and ospf_config.get("process_id"):
            rows.append(f"router ospf {ospf_config['process_id']}")
            if ospf_config.get("router_id"):
                rows.append(f"    router-id {ospf_config['router_id']}")
            for iface_name in ospf_config.get("passive_interfaces", []):
                rows.append(f"    passive-interface {iface_name}")
            for src in ospf_config.get("redistribute", []):
                rows.append(f"    redistribute {src}")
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
                "  show interfaces counters        Interface packet/byte counters\r\n"
                "  show interfaces counters errors Error and drop counters\r\n"
                "  clear interface counters        Reset all interface counters\r\n"
                "  show vlan [<id>]                VLAN table\r\n"
                "  show lldp neighbors             LLDP neighbor table\r\n"
                "  show ip interface               L3 interface summary\r\n"
                "  show ip route                   Routing table\r\n"
                "  show ip ospf                    OSPF process summary\r\n"
                "  show ip ospf neighbors          OSPF neighbor table\r\n"
                "  show ip ospf interface          OSPF interface detail\r\n"
                "  show ip ospf database           OSPF link-state database\r\n"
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
                "  router ospf <process-id>        Enter OSPF config\r\n"
                "  no router ospf                  Remove OSPF config\r\n"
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
                "  ip ospf area <area>             Assign interface to OSPF area\r\n"
                "  ip ospf cost <cost>             Set OSPF interface cost\r\n"
                "  no ip ospf area                 Remove OSPF area assignment\r\n"
                "  exit / end                      Return to config mode\r\n"
                "\r\n"
            )
        if self._mode == "config-ospf":
            return (
                "\r\n"
                "  router-id <ip>                  Set OSPF router ID\r\n"
                "  passive-interface <name>        Suppress hellos on interface\r\n"
                "  no passive-interface <name>     Re-enable hellos\r\n"
                "  redistribute connected          Redistribute connected routes\r\n"
                "  redistribute static             Redistribute static routes\r\n"
                "  redistribute bgp                Redistribute BGP routes\r\n"
                "  no redistribute <type>          Remove redistribution\r\n"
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


# ── Interface counter helper ──────────────────────────────────────────────────

def _iface_counters(name: str, iface: dict, reset_time: float) -> dict:
    """Compute deterministic, time-growing counters for an interface."""
    elapsed = time.time() - reset_time
    if iface.get("link_state") != "up" or elapsed <= 0:
        return dict(in_pkts=0, in_bytes=0, in_err=0, in_drop=0,
                    out_pkts=0, out_bytes=0, out_err=0, out_drop=0)
    rng      = random.Random(f"ctr-{name}")
    pps      = rng.randint(900, 4500) if iface.get("neighbor") else rng.randint(3, 25)
    avg_sz   = rng.randint(380, 920)
    ratio    = rng.uniform(0.96, 1.04)   # asymmetry between in/out
    in_pkts  = int(pps * elapsed)
    out_pkts = int(pps * ratio * elapsed)
    in_bytes  = in_pkts  * avg_sz
    out_bytes = out_pkts * avg_sz
    in_err    = in_pkts  // 9_000_000    # ~1 per 9M packets
    in_drop   = in_pkts  // 4_000_000
    return dict(in_pkts=in_pkts, in_bytes=in_bytes, in_err=in_err, in_drop=in_drop,
                out_pkts=out_pkts, out_bytes=out_bytes, out_err=0, out_drop=0)


# ── OSPF helpers ──────────────────────────────────────────────────────────────

def _ospf_peer_ip(our_ip: str) -> str:
    """Return the other host address on a /30 point-to-point link."""
    try:
        iface = ipaddress.ip_interface(our_ip)
        hosts = list(iface.network.hosts())
        if len(hosts) >= 2:
            return str(hosts[1]) if iface.ip == hosts[0] else str(hosts[0])
    except Exception:
        pass
    return "unknown"

def _ospf_nbr_rid(switch_name: str) -> str:
    """Derive a stable fake router-id from a switch name."""
    import hashlib
    h = int(hashlib.md5(switch_name.encode()).hexdigest()[:8], 16)
    return f"{(h >> 24) & 0x7f}.{(h >> 16) & 0xff}.{(h >> 8) & 0xff}.{h & 0xff}"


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
