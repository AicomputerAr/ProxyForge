"""Builds sing-box (>=1.12) configs."""
import copy
from urllib.parse import urlsplit
from .models import Settings
from .parser import Node, UDP_PROTOS
from .utils import own_process_name


def dns_server(tag: str, addr: str, detour: str | None = None) -> dict:
    addr = addr.strip()
    if addr in ("", "local"):
        d = {"type": "local", "tag": tag}
    elif addr.startswith(("https://", "h3://")):
        u = urlsplit(addr)
        d = {"type": "https" if addr.startswith("https") else "h3", "tag": tag,
             "server": u.hostname, "path": u.path or "/dns-query"}
        if u.port:
            d["server_port"] = u.port
    elif addr.startswith("tls://"):
        d = {"type": "tls", "tag": tag, "server": addr[6:]}
    elif addr.startswith("udp://"):
        d = {"type": "udp", "tag": tag, "server": addr[6:]}
    else:
        d = {"type": "udp", "tag": tag, "server": addr}
    if detour and d["type"] != "local":
        d["detour"] = detour
    return d


def outbound_for(n: Node, st: Settings) -> dict:
    ob = copy.deepcopy(n.ob)
    tls = ob.get("tls")
    if (st.fragment and tls and tls.get("enabled") and ob["type"] not in UDP_PROTOS
            and not tls.get("reality")):
        tls["fragment"] = True
        tls["fragment_fallback_delay"] = st.fragment_delay
        if st.record_fragment:
            tls["record_fragment"] = True
    if (st.mux and ob["type"] in ("vmess", "vless", "trojan", "shadowsocks") and not ob.get("flow")
            and ob.get("transport", {}).get("type") != "grpc"):
        ob["multiplex"] = {"enabled": True, "protocol": st.mux_protocol, "max_connections": st.mux_max_conn}
    return ob


def _rule(match: dict, action: str) -> dict:
    r = dict(match)
    if action == "block":
        r["action"] = "reject"
    else:
        r["action"] = "route"
        r["outbound"] = "direct" if action == "direct" else "proxy"
    return r


def build_config(st: Settings, nodes: list[Node], pings: dict[str, int | None]) -> dict:
    if not nodes:
        raise ValueError("No usable servers (all hidden or empty).")
    ordered = sorted(nodes, key=lambda n: (pings.get(n.id) is None, pings.get(n.id) or 0))
    cap = max(5, st.max_config_nodes)                      # huge public lists: only the fastest go into the core
    keep = ordered[:cap]
    if st.selected != "auto" and not any(n.id == st.selected for n in keep):
        keep += [n for n in ordered if n.id == st.selected]
    nodes = ordered = keep
    by_id = {n.id: n for n in nodes}
    outbounds = [outbound_for(n, st) for n in nodes]
    members = [n.id for n in ordered]

    group = []
    default = members[0]
    if st.auto_best:
        group.append({"type": "urltest", "tag": "auto", "outbounds": members[: max(1, st.auto_top_n)],
                      "url": st.test_url, "interval": st.auto_interval, "tolerance": st.auto_tolerance})
        default = "auto"
    sel = st.selected if (st.selected in by_id or (st.selected == "auto" and st.auto_best)) else default
    group.append({"type": "selector", "tag": "proxy", "outbounds": (["auto"] if st.auto_best else []) + members,
                  "default": sel})

    server_hosts = sorted({n.server for n in nodes if not n.server.replace(".", "").isdigit() and ":" not in n.server})

    rules = ([{"action": "sniff"}] if st.sniff else []) + [
             {"protocol": "dns", "action": "hijack-dns"},
             _rule({"process_name": [own_process_name()]}, "direct")]  # our own pings/updates never loop
    if st.bypass_lan:
        rules.append(_rule({"ip_is_private": True}, "direct"))
    per_action: dict[str, list] = {}
    for a in st.apps:
        per_action.setdefault(a["action"], []).append(a["name"])
    for action in ("block", "direct", "proxy"):
        if per_action.get(action):
            rules.append(_rule({"process_name": per_action[action]}, action))
    direct_domains = []
    for r in st.custom_rules:
        rules.append(_rule({r["type"]: [r["value"]] if r["type"] != "ip_is_private" else True}, r["action"]))
        if r["action"] == "direct" and r["type"].startswith("domain"):
            direct_domains.append(r)

    dns_rules = []
    if server_hosts:
        dns_rules.append({"domain": server_hosts, "server": "dns-direct"})
    for r in direct_domains:
        dns_rules.append({r["type"]: [r["value"]], "server": "dns-direct"})

    inbounds = [{"type": "mixed", "tag": "mixed-in", "listen": "0.0.0.0" if st.allow_lan else "127.0.0.1",
                 "listen_port": st.mixed_port}]
    if st.mode == "tun":
        addr = ["172.19.0.1/30"] + (["fdfe:dcba:9876::1/126"] if st.ipv6 else [])
        inbounds.insert(0, {"type": "tun", "tag": "tun-in", "address": addr, "mtu": st.tun_mtu,
                            "auto_route": True, "strict_route": st.strict_route, "stack": st.tun_stack})
    return {
        "log": {"level": st.log_level, "timestamp": True},
        "dns": {"servers": [dns_server("dns-remote", st.dns_remote, "proxy"),
                            dns_server("dns-direct", st.dns_direct)],
                "rules": dns_rules, "final": "dns-remote", "strategy": st.dns_strategy},
        "inbounds": inbounds,
        "outbounds": outbounds + group + [{"type": "direct", "tag": "direct"}],
        "route": {"rules": rules, "final": "direct" if st.default_action == "direct" else "proxy",
                  "auto_detect_interface": True, "default_domain_resolver": "dns-direct"},
        "experimental": {"clash_api": {"external_controller": f"127.0.0.1:{st.clash_port}",
                                       "secret": st.clash_secret}},
    }


def build_test_config(st: Settings, nodes: list[Node], api_port: int, mixed_port: int) -> dict:
    return {
        "log": {"level": "error"},
        "dns": {"servers": [dns_server("d", st.dns_direct)], "strategy": st.dns_strategy},
        "inbounds": [{"type": "mixed", "tag": "m", "listen": "127.0.0.1", "listen_port": mixed_port}],
        "outbounds": [outbound_for(n, st) for n in nodes] + [
            {"type": "selector", "tag": "all", "outbounds": [n.id for n in nodes]},
            {"type": "direct", "tag": "direct"}],
        "route": {"final": "direct", "auto_detect_interface": True, "default_domain_resolver": "d"},
        "experimental": {"clash_api": {"external_controller": f"127.0.0.1:{api_port}", "secret": st.clash_secret}},
    }
