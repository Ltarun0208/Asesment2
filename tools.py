"""Read-only, allow-listed system inspection. The LLM picks a tool name; it never writes a command."""
import glob, json, os, subprocess

SAMPLES = None  # set by --sample: read recorded output instead of running commands

# name -> exact argv. Nothing from the user or the model is ever added to these.
COMMANDS = {
    "lscpu": ["lscpu", "-J"],
    "free": ["free", "-b"],
    "lsblk": ["lsblk", "-J", "-b", "-d", "-o", "NAME,MODEL,SIZE,ROTA,TRAN,TYPE"],
    "lspci": ["lspci", "-mm"],
    "dmi16": ["sudo", "-n", "/usr/sbin/dmidecode", "-t", "16"],
    "dmi17": ["sudo", "-n", "/usr/sbin/dmidecode", "-t", "17"],
}

class Unavailable(Exception):
    pass

def run(key):
    if SAMPLES:
        path = os.path.join(SAMPLES, key + ".txt")
        if not os.path.exists(path):
            raise Unavailable(f"no sample data for {key}")
        with open(path) as f:
            return f.read()
    try:
        p = subprocess.run(COMMANDS[key], capture_output=True, text=True, timeout=10,
                           env={**os.environ, "LC_ALL": "C"})
    except FileNotFoundError:
        raise Unavailable(f"{COMMANDS[key][0]} is not installed")
    except subprocess.TimeoutExpired:
        raise Unavailable(f"{key} timed out")
    if p.returncode != 0:
        if COMMANDS[key][0] == "sudo":
            raise Unavailable("needs root: run 'sudo sh setup_root.sh' once")
        raise Unavailable(p.stderr.strip() or f"{key} failed")
    return p.stdout

def gb(n):
    return round(n / 1024**3, 1)

def get_cpu():
    fields = {}
    def walk(items):
        for i in items:
            fields[i["field"].rstrip(":")] = i["data"]
            walk(i.get("children", []))
    walk(json.loads(run("lscpu"))["lscpu"])
    return {"model": fields.get("Model name"), "logical_cpus": fields.get("CPU(s)"),
            "cores_per_socket": fields.get("Core(s) per socket"),
            "architecture": fields.get("Architecture")}

def size_gb(text):
    """'16 GB' / '8192 MB' / '2 TB' -> GB, or None."""
    parts = text.split()
    units = {"MB": 1 / 1024, "GB": 1, "TB": 1024}
    if len(parts) == 2 and parts[0].isdigit() and parts[1] in units:
        return int(parts[0]) * units[parts[1]]
    return None

def dmi_blocks(text, title):
    blocks = []
    for chunk in text.split("\n\n"):
        lines = chunk.splitlines()
        if title in [l.strip() for l in lines]:
            blocks.append(dict(l.strip().split(": ", 1) for l in lines if ": " in l))
    return blocks

def get_memory():
    result = {}
    try:
        for line in run("free").splitlines():
            if line.startswith("Mem:"):
                p = line.split()
                result["usable_to_os_gb"] = gb(int(p[1]))
                result["available_now_gb"] = gb(int(p[6]))
    except Unavailable as e:
        result["usage_error"] = str(e)
    try:
        arrays = dmi_blocks(run("dmi16"), "Physical Memory Array")
        devices = dmi_blocks(run("dmi17"), "Memory Device")
        sizes = [size_gb(d.get("Size", "")) for d in devices]
        used = [s for s in sizes if s]
        maxima = [size_gb(a.get("Maximum Capacity", "")) for a in arrays]
        if devices:
            result.update(slots_total=len(devices), slots_used=len(used),
                          slots_free=len(devices) - len(used), installed_gb=sum(used),
                          module_sizes_gb=used,
                          module_types=sorted({d["Type"] for d, s in zip(devices, sizes) if s and "Type" in d}))
        if maxima and all(maxima):
            result["board_max_gb"] = sum(maxima)
            if devices:
                result["estimated_max_per_slot_gb"] = sum(maxima) / len(devices)
        result["upgrade_caveat"] = ("Firmware-reported values can be wrong and some RAM is soldered; "
                                    "confirm with the laptop maker before buying.")
    except Unavailable as e:
        result["slot_info_error"] = str(e)
    return result

def get_disks():
    disks = []
    for d in json.loads(run("lsblk"))["blockdevices"]:
        if d.get("type") != "disk" or d["name"].startswith(("loop", "ram", "zram")):
            continue
        tran = d.get("tran")
        rota = d.get("rota") in (True, "1", 1)
        disks.append({"name": d["name"], "model": d.get("model"), "size_gb": gb(int(d["size"])),
                      "interface": tran or "unknown",
                      "is_nvme": True if tran == "nvme" or d["name"].startswith("nvme") else (False if tran else None),
                      "kind_reported": "HDD" if rota else "SSD/flash"})
    return {"disks": disks}

def pci(classes):
    import shlex
    found = []
    for line in run("lspci").splitlines():
        p = shlex.split(line)
        if len(p) >= 4 and any(c in p[1] for c in classes):
            found.append({"slot": p[0], "class": p[1], "vendor": p[2], "device": p[3]})
    return found

def get_gpu():
    return {"gpus": pci(["VGA", "3D controller", "Display controller"])}

def get_network():
    return {"network_adapters": pci(["Ethernet", "Network controller"])}

def read(path):
    try:
        with open(path) as f:
            return f.read().strip()
    except OSError:
        return None

def get_battery():
    if SAMPLES:
        return json.loads(run("battery"))
    batteries = []
    for d in glob.glob("/sys/class/power_supply/BAT*"):
        full = read(d + "/energy_full") or read(d + "/charge_full")
        design = read(d + "/energy_full_design") or read(d + "/charge_full_design")
        health = round(100 * int(full) / int(design)) if full and design and int(design) else None
        batteries.append({"charge_percent": read(d + "/capacity"), "status": read(d + "/status"),
                          "health_percent": health})
    return {"batteries": batteries} if batteries else {"error": "no battery information exposed"}

def get_system():
    if SAMPLES:
        return json.loads(run("system"))
    info = {"vendor": read("/sys/class/dmi/id/sys_vendor"), "product": read("/sys/class/dmi/id/product_name"),
            "kernel": os.uname().release}
    for line in (read("/etc/os-release") or "").splitlines():
        if line.startswith("PRETTY_NAME="):
            info["os"] = line.split("=", 1)[1].strip('"')
    if "microsoft" in info["kernel"].lower():
        info["warning"] = "Running inside WSL: this is a virtual machine, not the physical hardware."
    return info

# name -> (function, description, keywords for no-LLM mode)
TOOLS = {
    "get_memory": (get_memory, "RAM installed, free, slots, maximum capacity, upgrade options", ["ram", "memory", "slot", "upgrade"]),
    "get_cpu": (get_cpu, "Processor model and core count", ["cpu", "processor", "core"]),
    "get_disks": (get_disks, "Drives: size, model, NVMe or SATA, SSD or HDD", ["ssd", "disk", "nvme", "storage", "drive", "hdd"]),
    "get_gpu": (get_gpu, "Graphics card(s)", ["gpu", "graphic", "video card"]),
    "get_network": (get_network, "Wi-Fi and Ethernet hardware", ["wifi", "wi-fi", "network", "ethernet"]),
    "get_battery": (get_battery, "Battery charge and health", ["battery"]),
    "get_system": (get_system, "Laptop maker, model, OS and kernel", ["model of", "laptop", "linux", "kernel", "os version"]),
}

def call(name):
    if name not in TOOLS:
        return {"error": "unknown tool, refused"}
    try:
        return TOOLS[name][0]()
    except Unavailable as e:
        return {"error": str(e)}
    except (ValueError, KeyError, IndexError) as e:
        return {"error": f"could not parse output: {type(e).__name__}"}
