#!/usr/bin/env python3
"""Optional static IPv4 SOCKS exit for the standard GoldCage gateway."""
import argparse
import copy
import getpass
import ipaddress
import json
import os
from pathlib import Path
import subprocess
import sys
from concurrent.futures import ThreadPoolExecutor

ROOT = Path(__file__).resolve().parents[1]
BASE = ROOT / "proxy/sing-box.json"
PRIVATE = Path.home() / ".config/goldcage"
PROFILE = PRIVATE / "isp.json"
CHECKS = ("https://checkip.amazonaws.com/", "https://api.ipify.org/",
          "https://www.cloudflare.com/cdn-cgi/trace")


def make_profile(base, host, port, username, password):
    """Retain the original SOCKS server as transport for the new exit."""
    config = copy.deepcopy(base)
    address = ipaddress.IPv4Address(host)
    if not address.is_global or address.is_multicast or not 1 <= port <= 65535:
        raise ValueError("Expected a public IPv4 and a valid port")
    if not all(1 <= len(v.encode()) <= 255 for v in (username, password)):
        raise ValueError("Missing or oversized SOCKS5 credentials")
    (relay,) = config["outbounds"]
    tag = relay["tag"]
    dns = config["dns"]
    if (relay["type"] != "socks" or tag != "upstream-proxy" or "detour" in relay
            or config["route"]["final"] != tag
            or not any(d["tag"] == dns["final"] and d.get("detour") == tag
                       for d in dns["servers"])):
        raise ValueError("Unrecognized base configuration")
    relay["tag"] = "local-transport"
    # Keep DNS and the default route pointing at the authenticated exit.
    config["outbounds"].insert(0, {
        "type": "socks", "tag": tag, "version": "5", "server": str(address),
        "server_port": port, "username": username, "password": password,
        "detour": relay["tag"],
    })
    return config


def write_profile(profile):
    PRIVATE.mkdir(parents=True, mode=0o700, exist_ok=True)
    target = PRIVATE.resolve()
    if (PRIVATE.is_symlink() or PRIVATE.stat().st_uid != os.getuid()
            or PRIVATE.stat().st_mode & 0o077 or target == ROOT or ROOT in target.parents):
        raise PermissionError("Use a private directory outside the checkout")
    # Never follow a symlink or overwrite an existing credential file.
    fd = os.open(PROFILE, os.O_CREAT | os.O_WRONLY | os.O_EXCL, 0o600)
    with os.fdopen(fd, "w") as f:
        json.dump(profile, f, indent=2)
        f.write("\n")


def read_address(body):
    fields = dict(line.split("=", 1) for line in body.splitlines() if "=" in line)
    return ipaddress.ip_address(fields.get("ip", body.strip()))


def probe(url):
    args = ["docker", "compose", "exec", "-T", "-u", "abc", "desktop",
            "curl", "-q", "--noproxy", "*", "-4fsS", "--connect-timeout", "12",
            "--max-time", "20", "--max-filesize", "8192", url]
    try:
        result = subprocess.run(args, cwd=ROOT, capture_output=True, timeout=26,
                                check=True, text=True)
        return read_address(result.stdout)
    except (OSError, ValueError, subprocess.SubprocessError):
        return None


def verdict(expected, results):
    # A single unexpected address wins over successes. A timeout is inconclusive.
    if any(value is not None and value != expected for value in results):
        return 1
    return 0 if results.count(expected) >= 2 else 2


def verify():
    profile = json.loads(PROFILE.read_text())
    (exit_node,) = [item for item in profile["outbounds"]
                    if item.get("tag") == "upstream-proxy"]
    if exit_node.get("type") != "socks" or exit_node.get("detour") != "local-transport":
        raise ValueError("Not a static ISP profile")
    expected = ipaddress.IPv4Address(exit_node["server"])
    with ThreadPoolExecutor(max_workers=len(CHECKS)) as pool:
        values = list(pool.map(probe, CHECKS))
    for url, observed in zip(CHECKS, values):
        status = "无结果" if observed is None else "匹配" if observed == expected else "不匹配"
        print(url.split("/")[2], status)
    return verdict(expected, values)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("action", choices=("create", "verify"))
    action = parser.parse_args().action
    try:
        if action == "verify":
            return verify()
        if not sys.stdin.isatty():
            print("Create the profile from a local interactive terminal.", file=sys.stderr)
            return 2
        data = make_profile(json.loads(BASE.read_text()), input("Static IPv4 > ").strip(),
                            int(input("SOCKS5 port > ")), getpass.getpass("Username > "),
                            getpass.getpass("Password > "))
        write_profile(data)
        print("Created", PROFILE)
        return 0
    except FileExistsError:
        print("A private profile already exists. No changes made.", file=sys.stderr)
    except (OSError, ValueError, TypeError, KeyError, AttributeError, EOFError):
        print("Check the base config, private file permissions and proxy details.", file=sys.stderr)
    return 2


if __name__ == "__main__":
    sys.exit(main())
