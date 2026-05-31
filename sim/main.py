import asyncio
import os
import uuid
import time
from fastapi import FastAPI, Request, HTTPException, Depends
from fastapi.responses import JSONResponse
import uvicorn

app = FastAPI(title="AOS-CX Simulator", version="10.04")


@app.on_event("startup")
async def _start_ssh():
    import ssh_server
    SSH_PORT = int(os.getenv("SSH_PORT", "2222"))
    await ssh_server.start(port=SSH_PORT)
    asyncio.get_event_loop().create_task(asyncio.sleep(0))  # yield to let server bind

SWITCH_NAME = os.getenv("SWITCH_NAME", "aos-cx-sim")

# ── Session store ─────────────────────────────────────────────
SESSIONS: dict = {}
SESSION_TTL = 3600
VALID_USERS = {"admin": "admin"}

def require_session(request: Request):
    token = request.cookies.get("id") or request.headers.get("x-auth-token")
    if not token or token not in SESSIONS:
        raise HTTPException(status_code=401, detail="Not authenticated")
    if time.time() - SESSIONS[token] > SESSION_TTL:
        del SESSIONS[token]
        raise HTTPException(status_code=401, detail="Session expired")
    return token

# ── Initial state ─────────────────────────────────────────────
def default_interfaces():
    ifaces = {}
    for i in range(1, 53):  # 48 copper + 4 SFP uplinks (49-52)
        name = f"1/1/{i}"
        ifaces[name] = {
            "name": name,
            "type": "system",
            "admin_state": "up",
            "link_state": "down",
            "description": "",
            "mtu": 9198,
            "vlan_mode": "access",
            "vlan_tag": {"1": "/rest/v10.04/system/vlans/1"},
            "ip4_address": None,
            "neighbor": None,  # set by topology controller when port is connected
            "ospf_area": None,
            "ospf_cost": None,
        }
    ifaces["mgmt"] = {
        "name": "mgmt",
        "type": "oobm",
        "admin_state": "up",
        "link_state": "up",
        "description": "Management interface",
        "mtu": 1500,
        "vlan_mode": None,
        "vlan_tag": None,
        "neighbor": None,
    }
    return ifaces

def default_vlans():
    return {
        1:   {"id": 1,   "name": "DEFAULT_VLAN_1", "admin": "up", "description": ""},
        10:  {"id": 10,  "name": "MGMT",           "admin": "up", "description": "Management VLAN"},
        20:  {"id": 20,  "name": "DATA",            "admin": "up", "description": "Data VLAN"},
        100: {"id": 100, "name": "SERVERS",         "admin": "up", "description": "Server VLAN"},
    }

INTERFACES  = default_interfaces()
VLANS       = default_vlans()
SYSTEM_INFO = {
    "hostname": SWITCH_NAME,
    "platform_name": "X86-64",
    "software_version": "FL.10.04.0001",
    "software_info": {"build_id": "FL.10.04.0001"},
    "mgmt_intf_status": {"ip": "0.0.0.0", "default_gateway": ""},
    "capacities": {"max_vlans": 4094},
}

UPTIME_START        = time.time()
COUNTER_RESET_TIME  = UPTIME_START   # updated by "clear interface counters"

# Static routes: {prefix: {"next_hop": str, "distance": int, "metric": int}}
ROUTES: dict = {}

# OSPF configuration
OSPF_CONFIG: dict = {
    "process_id": None,
    "router_id": None,
    "passive_interfaces": [],
    "redistribute": [],   # ["connected", "static", "bgp"]
}

# BGP configuration
BGP_CONFIG: dict = {
    "asn": None,
    "router_id": None,
    "neighbors": {},   # {ip: {"remote_as": int, "added_at": float}}
    "networks":  [],   # [prefix, ...]
}

# ═══════════════════════════════════════════════════════════════
# AUTH
# ═══════════════════════════════════════════════════════════════

@app.post("/rest/v10.04/login")
async def login(request: Request):
    ct = request.headers.get("content-type", "")
    if "application/json" in ct:
        body = await request.json()
    else:
        form = await request.form()
        body = dict(form)
    if VALID_USERS.get(body.get("username")) != body.get("password"):
        raise HTTPException(status_code=401, detail="Invalid credentials")
    token = str(uuid.uuid4())
    SESSIONS[token] = time.time()
    response = JSONResponse({"status": "OK", "message": "Logged in"})
    response.set_cookie("id", token, httponly=True)
    response.headers["x-auth-token"] = token
    return response

@app.post("/rest/v10.04/logout")
async def logout(token: str = Depends(require_session)):
    SESSIONS.pop(token, None)
    response = JSONResponse({"status": "OK", "message": "Logged out"})
    response.delete_cookie("id")
    return response

# ═══════════════════════════════════════════════════════════════
# SYSTEM
# ═══════════════════════════════════════════════════════════════

@app.get("/rest/v10.04/system")
async def get_system(_: str = Depends(require_session)):
    return SYSTEM_INFO

@app.put("/rest/v10.04/system")
async def update_system(request: Request, _: str = Depends(require_session)):
    body = await request.json()
    SYSTEM_INFO.update({k: v for k, v in body.items() if k in SYSTEM_INFO})
    return SYSTEM_INFO

# ═══════════════════════════════════════════════════════════════
# INTERFACES
# ═══════════════════════════════════════════════════════════════

@app.get("/rest/v10.04/system/interfaces")
async def list_interfaces(depth: int = 1, _: str = Depends(require_session)):
    if depth == 1:
        return {n: f"/rest/v10.04/system/interfaces/{n.replace('/', '%2F')}" for n in INTERFACES}
    return INTERFACES

@app.get("/rest/v10.04/system/interfaces/{iface_id:path}")
async def get_interface(iface_id: str, _: str = Depends(require_session)):
    name = iface_id.replace("%2F", "/")
    if name not in INTERFACES:
        raise HTTPException(status_code=404, detail=f"Interface {name} not found")
    return INTERFACES[name]

@app.put("/rest/v10.04/system/interfaces/{iface_id:path}")
async def replace_interface(iface_id: str, request: Request, _: str = Depends(require_session)):
    name = iface_id.replace("%2F", "/")
    if name not in INTERFACES:
        raise HTTPException(status_code=404, detail=f"Interface {name} not found")
    body = await request.json()
    INTERFACES[name].update(body)
    INTERFACES[name]["name"] = name
    return INTERFACES[name]

@app.patch("/rest/v10.04/system/interfaces/{iface_id:path}")
async def patch_interface(iface_id: str, request: Request, _: str = Depends(require_session)):
    name = iface_id.replace("%2F", "/")
    if name not in INTERFACES:
        raise HTTPException(status_code=404, detail=f"Interface {name} not found")
    body = await request.json()
    INTERFACES[name].update(body)
    return INTERFACES[name]

# ═══════════════════════════════════════════════════════════════
# VLANs
# ═══════════════════════════════════════════════════════════════

@app.get("/rest/v10.04/system/vlans")
async def list_vlans(depth: int = 1, _: str = Depends(require_session)):
    if depth == 1:
        return {str(vid): f"/rest/v10.04/system/vlans/{vid}" for vid in VLANS}
    return {str(k): v for k, v in VLANS.items()}

@app.get("/rest/v10.04/system/vlans/{vlan_id}")
async def get_vlan(vlan_id: int, _: str = Depends(require_session)):
    if vlan_id not in VLANS:
        raise HTTPException(status_code=404, detail=f"VLAN {vlan_id} not found")
    return VLANS[vlan_id]

@app.post("/rest/v10.04/system/vlans", status_code=201)
async def create_vlan(request: Request, _: str = Depends(require_session)):
    body = await request.json()
    vlan_id = body.get("id")
    if not vlan_id:
        raise HTTPException(status_code=400, detail="VLAN id required")
    if vlan_id in VLANS:
        raise HTTPException(status_code=409, detail=f"VLAN {vlan_id} already exists")
    if not (1 <= vlan_id <= 4094):
        raise HTTPException(status_code=400, detail="VLAN id must be 1-4094")
    VLANS[vlan_id] = {
        "id": vlan_id,
        "name": body.get("name", f"VLAN{vlan_id}"),
        "admin": body.get("admin", "up"),
        "description": body.get("description", ""),
    }
    return VLANS[vlan_id]

@app.put("/rest/v10.04/system/vlans/{vlan_id}")
async def replace_vlan(vlan_id: int, request: Request, _: str = Depends(require_session)):
    if vlan_id not in VLANS:
        raise HTTPException(status_code=404, detail=f"VLAN {vlan_id} not found")
    body = await request.json()
    VLANS[vlan_id] = {
        "id": vlan_id,
        "name": body.get("name", f"VLAN{vlan_id}"),
        "admin": body.get("admin", "up"),
        "description": body.get("description", ""),
    }
    return VLANS[vlan_id]

@app.patch("/rest/v10.04/system/vlans/{vlan_id}")
async def patch_vlan(vlan_id: int, request: Request, _: str = Depends(require_session)):
    if vlan_id not in VLANS:
        raise HTTPException(status_code=404, detail=f"VLAN {vlan_id} not found")
    body = await request.json()
    VLANS[vlan_id].update(body)
    return VLANS[vlan_id]

@app.delete("/rest/v10.04/system/vlans/{vlan_id}", status_code=204)
async def delete_vlan(vlan_id: int, _: str = Depends(require_session)):
    if vlan_id not in VLANS:
        raise HTTPException(status_code=404, detail=f"VLAN {vlan_id} not found")
    if vlan_id == 1:
        raise HTTPException(status_code=400, detail="Cannot delete the default VLAN")
    del VLANS[vlan_id]

if __name__ == "__main__":
    uvicorn.run("main:app", host="0.0.0.0", port=80, reload=False)
