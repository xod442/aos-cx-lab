"""
AOS-CX SSH CLI server — runs alongside the FastAPI REST sim on port 2222.
Provides an interactive AOS-CX-like terminal for hands-on practice.
"""

import asyncio
import asyncssh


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
        self._mode      = "exec"      # exec | config | config-vlan | config-if
        self._context   = None        # current vlan id (int) or iface name (str)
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
                    continue  # skip bare \n following \r — already handled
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
        return f"{name}# "

    # ── Command dispatch ──────────────────────────────────────────────────────

    def _dispatch(self, cmd):
        tokens = cmd.split()
        if not tokens:
            return ""

        verb = tokens[0].lower()

        # Universal
        if verb in ("exit", "quit"):
            if self._mode == "exec":
                self._chan.write("\r\nGoodbye\r\n")
                self._chan.close()
                return ""
            if self._mode == "config":
                self._mode = "exec"
            else:
                self._mode = "config"
                self._context = None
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
        return "% Unknown command. Type ? for help.\r\n"

    # ── Show commands ─────────────────────────────────────────────────────────

    def _show(self, tokens):
        import main as m
        if not tokens:
            return "% Incomplete command\r\n"
        sub = tokens[0].lower()

        if sub == "version":
            return self._fmt_version(m.SYSTEM_INFO)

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
            return self._fmt_running(m.SYSTEM_INFO, m.INTERFACES, m.VLANS)

        if sub == "ip" and len(tokens) > 1 and tokens[1].lower() == "interface":
            return self._fmt_ip_iface(m.INTERFACES)

        return f"% Unknown show command: {sub}\r\n"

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

        if verb == "no":
            if len(tokens) >= 3 and tokens[1].lower() == "vlan":
                try:
                    vid = int(tokens[2])
                    if vid == 1:
                        return "% Cannot delete default VLAN\r\n"
                    m.VLANS.pop(vid, None)
                    return ""
                except ValueError:
                    return "% Invalid VLAN ID\r\n"

        if verb in ("interface", "int"):
            if len(tokens) < 2:
                return "% Incomplete command\r\n"
            name = " ".join(tokens[1:])
            if name not in m.INTERFACES:
                return f"% Interface {name} not found\r\n"
            self._mode    = "config-if"
            self._context = name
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
        if verb == "no" and len(tokens) >= 2 and tokens[1].lower() == "shutdown":
            iface["admin_state"] = "up"
            return ""
        if verb == "description":
            iface["description"] = " ".join(tokens[1:])
            return ""
        if verb == "vlan" and len(tokens) >= 3 and tokens[1].lower() == "access":
            vid = tokens[2]
            iface["vlan_mode"] = "access"
            iface["vlan_tag"]  = {vid: f"/rest/v10.04/system/vlans/{vid}"}
            return ""
        if verb == "mtu":
            try:
                iface["mtu"] = int(tokens[1])
            except (IndexError, ValueError):
                return "% Invalid MTU\r\n"
            return ""

        return f"% Unknown interface config command: {tokens[0]}\r\n"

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

    def _fmt_iface_brief(self, interfaces):
        hdr = f"{'Interface':<16} {'Admin':<8} {'Link':<8} {'Mode':<10} {'VLAN':<6} Description"
        rows = ["\r\n", hdr, "-" * 72]
        for name, iface in sorted(interfaces.items(), key=lambda x: _sort_iface(x[0])):
            if iface.get("type") == "oobm":
                continue
            admin = iface.get("admin_state", "down")
            link  = iface.get("link_state", "down")
            mode  = iface.get("vlan_mode") or ""
            tag   = next(iter(iface.get("vlan_tag") or {}), "")
            desc  = (iface.get("description") or "")[:28]
            rows.append(f"{name:<16} {admin:<8} {link:<8} {mode:<10} {tag:<6} {desc}")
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
            f"  Description : {iface.get('description','') }",
        ]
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
        hdr = f"{'Local Port':<16} {'Neighbor':<20} {'Remote Port':<16} Capabilities"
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

    def _fmt_running(self, info, interfaces, vlans):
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
            tag = next(iter(iface.get("vlan_tag") or {}), None)
            if iface.get("vlan_mode") == "access" and tag:
                rows.append(f"    vlan access {tag}")
        rows += ["!", "end", ""]
        return "\r\n".join(rows) + "\r\n"

    def _fmt_ip_iface(self, interfaces):
        rows = ["\r\n", f"{'Interface':<16} {'IP Address':<20} Status", "-" * 50,
                f"{'mgmt':<16} {'0.0.0.0/0':<20} up/up", ""]
        return "\r\n".join(rows) + "\r\n"

    def _help(self):
        if self._mode == "exec":
            return (
                "\r\n"
                "  configure terminal     Enter configuration mode\r\n"
                "  show version           Software version and platform\r\n"
                "  show interfaces        All interface status\r\n"
                "  show interfaces brief  Interface summary table\r\n"
                "  show interfaces <name> Single interface detail\r\n"
                "  show vlan              VLAN table\r\n"
                "  show vlan <id>         Single VLAN detail\r\n"
                "  show lldp neighbors    LLDP neighbor table\r\n"
                "  show running-config    Running configuration\r\n"
                "  show ip interface      IP interface summary\r\n"
                "  exit                   Disconnect\r\n"
                "\r\n"
            )
        if self._mode == "config":
            return (
                "\r\n"
                "  hostname <name>        Set hostname\r\n"
                "  vlan <id>              Create/enter VLAN\r\n"
                "  no vlan <id>           Delete VLAN\r\n"
                "  interface <name>       Enter interface config\r\n"
                "  exit / end             Return to exec mode\r\n"
                "\r\n"
            )
        if self._mode == "config-vlan":
            return (
                "\r\n"
                "  name <name>            Set VLAN name\r\n"
                "  description <text>     Set VLAN description\r\n"
                "  shutdown / no shutdown Toggle VLAN admin state\r\n"
                "  exit / end             Return to config mode\r\n"
                "\r\n"
            )
        if self._mode == "config-if":
            return (
                "\r\n"
                "  description <text>     Set interface description\r\n"
                "  shutdown               Disable interface\r\n"
                "  no shutdown            Enable interface\r\n"
                "  vlan access <id>       Set access VLAN\r\n"
                "  mtu <bytes>            Set MTU\r\n"
                "  exit / end             Return to config mode\r\n"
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
