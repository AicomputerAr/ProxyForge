"""Share-link / subscription parser -> sing-box outbound dicts."""
import base64, json, re, hashlib
from dataclasses import dataclass, field
from urllib.parse import urlsplit, parse_qs, unquote

UDP_PROTOS = {"hysteria2", "tuic"}


@dataclass
class Node:
    id: str
    name: str
    proto: str
    server: str
    port: int
    link: str
    ob: dict = field(repr=False)
    sub_id: str = ""

    @property
    def udp(self) -> bool:
        return self.proto in UDP_PROTOS


def _b64d(s: str) -> str:
    s = s.strip().replace("-", "+").replace("_", "/")
    s += "=" * (-len(s) % 4)
    return base64.b64decode(s).decode("utf-8", "ignore")


def _hostport(netloc: str):
    hp = netloc.rpartition("@")[2]
    if hp.startswith("["):
        host, _, rest = hp[1:].partition("]")
        port = rest.lstrip(":")
    else:
        host, _, port = hp.rpartition(":")
    m = re.match(r"\d+", port or "")
    return host, int(m.group()) if m else 443


def _q(u):
    return {k: v[0] for k, v in parse_qs(u.query, keep_blank_values=True).items()}


def _truthy(v):
    return str(v).lower() in ("1", "true", "yes")


def _tls(q, server, force=False, udp=False):
    sec = q.get("security", "tls" if force else "none")
    if sec not in ("tls", "reality"):
        return None
    tls = {"enabled": True, "server_name": q.get("sni") or q.get("peer") or q.get("host") or server}
    if _truthy(q.get("allowInsecure", q.get("insecure", "0"))):
        tls["insecure"] = True
    if q.get("alpn"):
        tls["alpn"] = [a for a in q["alpn"].split(",") if a]
    fp = q.get("fp")
    if (fp or sec == "reality") and not udp:
        tls["utls"] = {"enabled": True, "fingerprint": fp or "chrome"}
    if sec == "reality":
        tls["reality"] = {"enabled": True, "public_key": q.get("pbk", ""), "short_id": q.get("sid", "")}
    return tls


def _transport(q, server):
    t = q.get("type", "tcp")
    host = q.get("host") or ""
    path = unquote(q.get("path", "/") or "/")
    if t == "ws":
        tr = {"type": "ws", "path": path}
        if host:
            tr["headers"] = {"Host": host}
        return tr
    if t == "grpc":
        return {"type": "grpc", "service_name": q.get("serviceName", "")}
    if t in ("http", "h2"):
        return {"type": "http", "host": [h for h in host.split(",") if h] or [server], "path": path}
    if t == "httpupgrade":
        return {"type": "httpupgrade", "host": host or server, "path": path}
    return None


def _finish(ob, tls, tr):
    if tls:
        ob["tls"] = tls
    if tr:
        ob["transport"] = tr
    return ob


def _vless(link, u):
    host, port = _hostport(u.netloc)
    q = _q(u)
    ob = {"type": "vless", "server": host, "server_port": port,
          "uuid": unquote(u.netloc.rpartition("@")[0])}
    if q.get("flow"):
        ob["flow"] = q["flow"]
    if q.get("packetEncoding"):
        ob["packet_encoding"] = q["packetEncoding"]
    return _finish(ob, _tls(q, host), _transport(q, host)), host, port


def _vmess(link, u):
    d = json.loads(_b64d(link[8:].split("#")[0]))
    host, port = d["add"], int(d["port"])
    q = {"type": d.get("net", "tcp"), "host": d.get("host", ""), "path": d.get("path", "/"),
         "security": "tls" if d.get("tls") == "tls" else "none", "sni": d.get("sni", ""),
         "alpn": d.get("alpn", ""), "fp": d.get("fp", ""), "serviceName": d.get("path", "")}
    ob = {"type": "vmess", "server": host, "server_port": port, "uuid": d["id"],
          "security": d.get("scy") or "auto", "alter_id": int(d.get("aid") or 0)}
    return _finish(ob, _tls(q, host), _transport(q, host)), host, port, d.get("ps", "")


def _trojan(link, u):
    host, port = _hostport(u.netloc)
    q = _q(u)
    ob = {"type": "trojan", "server": host, "server_port": port,
          "password": unquote(u.netloc.rpartition("@")[0])}
    return _finish(ob, _tls(q, host, force=True), _transport(q, host)), host, port


def _ss(link):
    body, _, frag = link[5:].partition("#")
    body, _, query = body.partition("?")
    if "@" not in body:
        body = _b64d(body)
    userinfo, _, hp = body.rpartition("@")
    if ":" not in userinfo:
        userinfo = _b64d(userinfo)
    method, _, pw = userinfo.partition(":")
    host, port = _hostport(hp)
    ob = {"type": "shadowsocks", "server": host, "server_port": port,
          "method": unquote(method), "password": unquote(pw)}
    return ob, host, port, unquote(frag)


def _hy2(link, u):
    host, port = _hostport(u.netloc)
    q = _q(u)
    ob = {"type": "hysteria2", "server": host, "server_port": port,
          "password": unquote(u.netloc.rpartition("@")[0])}
    q.setdefault("security", "tls")
    tls = _tls(q, host, udp=True)
    tls.setdefault("alpn", ["h3"])
    ob["tls"] = tls
    if q.get("obfs"):
        ob["obfs"] = {"type": q["obfs"], "password": q.get("obfs-password", "")}
    return ob, host, port


def _tuic(link, u):
    host, port = _hostport(u.netloc)
    q = _q(u)
    uid, _, pw = unquote(u.netloc.rpartition("@")[0]).partition(":")
    ob = {"type": "tuic", "server": host, "server_port": port, "uuid": uid, "password": pw,
          "congestion_control": q.get("congestion_control", "bbr"),
          "udp_relay_mode": q.get("udp_relay_mode", "native")}
    q.setdefault("security", "tls")
    q["insecure"] = q.get("allow_insecure", q.get("insecure", "0"))
    tls = _tls(q, host, udp=True)
    tls.setdefault("alpn", ["h3"])
    ob["tls"] = tls
    return ob, host, port


def parse_link(link: str, sub_id: str = "") -> Node | None:
    link = link.strip()
    try:
        scheme = link.split("://", 1)[0].lower()
        u = urlsplit(link)
        name = unquote(u.fragment)
        if scheme == "vless":
            ob, host, port = _vless(link, u); proto = "vless"
        elif scheme == "vmess":
            ob, host, port, ps = _vmess(link, u); proto = "vmess"; name = ps
        elif scheme == "trojan":
            ob, host, port = _trojan(link, u); proto = "trojan"
        elif scheme == "ss":
            ob, host, port, name = _ss(link); proto = "shadowsocks"
        elif scheme in ("hysteria2", "hy2"):
            ob, host, port = _hy2(link, u); proto = "hysteria2"
        elif scheme == "tuic":
            ob, host, port = _tuic(link, u); proto = "tuic"
        elif scheme == "sbjson":                       # outbound converted from a JSON config / .npv file
            d = json.loads(_b64d(link[9:]))
            ob, name = d["ob"], d.get("name", "")
            host, port, proto = ob["server"], int(ob["server_port"]), ob["type"]
        else:
            return None
    except Exception:
        return None
    if not _sane(ob, port):
        return None
    base = link.split("#", 1)[0]
    nid = hashlib.sha1((sub_id + base).encode()).hexdigest()[:10]
    ob["tag"] = nid
    return Node(nid, name or f"{host}:{port}", proto, host, port, link, ob, sub_id)


SS_METHODS = {"2022-blake3-aes-128-gcm", "2022-blake3-aes-256-gcm", "2022-blake3-chacha20-poly1305", "none", "aes-128-gcm",
              "aes-192-gcm", "aes-256-gcm", "chacha20-ietf-poly1305", "xchacha20-ietf-poly1305", "aes-128-ctr", "aes-192-ctr",
              "aes-256-ctr", "aes-128-cfb", "aes-192-cfb", "aes-256-cfb", "rc4-md5", "chacha20-ietf", "xchacha20"}
SS_ALIAS = {"chacha20-poly1305": "chacha20-ietf-poly1305", "xchacha20-poly1305": "xchacha20-ietf-poly1305"}
_HEX = re.compile(r"^[0-9a-fA-F]*$")


def _sane(ob: dict, port) -> bool:
    """Public lists contain junk (method 't', bad Reality keys...). One bad outbound would stop the whole core."""
    try:
        if not (1 <= int(port) <= 65535) or not ob.get("server"):
            return False
        if ob["type"] == "shadowsocks":
            m = SS_ALIAS.get(ob.get("method", "").lower(), ob.get("method", "").lower())
            if m not in SS_METHODS or not ob.get("password") and m != "none":
                return False
            ob["method"] = m
        rl = (ob.get("tls") or {}).get("reality")
        if rl:
            pk = rl.get("public_key", "")
            sid = rl.get("short_id", "")
            if not 42 <= len(pk) <= 44 or not _HEX.match(sid) or len(sid) > 16 or len(sid) % 2:
                return False
        return True
    except Exception:
        return False


LINK_RE = re.compile(r"(?:vless|vmess|trojan|ss|hysteria2|hy2|tuic)://[^\s\"'<>\\,]+", re.I)


def _pack(ob: dict, name: str) -> str:
    raw = json.dumps({"ob": ob, "name": name}, ensure_ascii=False, separators=(",", ":")).encode()
    return "sbjson://" + base64.urlsafe_b64encode(raw).decode().rstrip("=")


def _xray_outbound(o: dict, remark: str = ""):
    """Xray/V2Ray outbound dict -> sing-box outbound (or None)."""
    proto = (o.get("protocol") or "").lower()
    st = o.get("settings") or {}
    ss = o.get("streamSettings") or {}
    try:
        if proto in ("vless", "vmess"):
            v = st["vnext"][0]; u = v["users"][0]
            host, port = v["address"], int(v["port"])
            ob = {"type": proto, "server": host, "server_port": port, "uuid": u["id"]}
            if proto == "vless" and u.get("flow"):
                ob["flow"] = u["flow"]
            if proto == "vmess":
                ob["security"] = u.get("security") or "auto"; ob["alter_id"] = int(u.get("alterId") or 0)
        elif proto == "trojan":
            v = st["servers"][0]; host, port = v["address"], int(v["port"])
            ob = {"type": "trojan", "server": host, "server_port": port, "password": v["password"]}
        elif proto == "shadowsocks":
            v = st["servers"][0]; host, port = v["address"], int(v["port"])
            ob = {"type": "shadowsocks", "server": host, "server_port": port, "method": v["method"], "password": v["password"]}
        else:
            return None
        net = ss.get("network", "tcp"); sec = ss.get("security", "none")
        q = {"type": {"h2": "http", "xhttp": "tcp"}.get(net, net), "security": sec}
        t = ss.get("tlsSettings") or {}; r = ss.get("realitySettings") or {}
        src = r if sec == "reality" else t
        q["sni"] = src.get("serverName", ""); q["fp"] = src.get("fingerprint", "")
        if t.get("allowInsecure"): q["allowInsecure"] = "1"
        if t.get("alpn"): q["alpn"] = ",".join(t["alpn"])
        if sec == "reality":
            q["pbk"] = r.get("publicKey", ""); q["sid"] = r.get("shortId", "")
        ws = ss.get("wsSettings") or {}; gr = ss.get("grpcSettings") or {}; hu = ss.get("httpupgradeSettings") or {}
        if net == "ws":
            q["path"] = ws.get("path", "/"); q["host"] = (ws.get("headers") or {}).get("Host", ws.get("host", ""))
        elif net == "grpc":
            q["serviceName"] = gr.get("serviceName", "")
        elif net == "httpupgrade":
            q["path"] = hu.get("path", "/"); q["host"] = hu.get("host", "")
        tls = _tls(q, host, force=False, udp=False) if proto != "shadowsocks" else None
        if proto == "trojan" and not tls:
            tls = _tls({**q, "security": "tls"}, host)
        return _finish(ob, tls, _transport(q, host)), (remark or o.get("tag") or f"{host}:{port}")
    except Exception:
        return None


def _from_json(obj, remark="") -> list[str]:
    out = []
    if isinstance(obj, list):
        for x in obj:
            out += _from_json(x, remark)
    elif isinstance(obj, dict):
        remark = obj.get("remarks") or obj.get("remark") or obj.get("ps") or remark
        for o in obj.get("outbounds", []) if isinstance(obj.get("outbounds"), list) else []:
            if not isinstance(o, dict): continue
            if "protocol" in o:
                r = _xray_outbound(o, remark)
                if r: out.append(_pack(*r))
            elif o.get("server") and o.get("server_port") and o.get("type") not in ("direct", "block", "dns"):
                out.append(_pack(o, remark or o.get("tag") or o["server"]))   # sing-box outbound as-is
        for k in ("configs", "servers", "profiles", "data"):
            if isinstance(obj.get(k), (list, dict)):
                out += _from_json(obj[k], remark)
    return out


def extract_links(text: str) -> list[str]:
    """Accepts raw text, base64 blob, share-links, Xray/sing-box JSON or .npv-style files; returns share-links."""
    text = (text or "").lstrip("\ufeff").strip()
    if not text:
        return []
    if text[0] in "{[":
        try:
            links = _from_json(json.loads(text))
            if links:
                return links
        except Exception:
            pass
    if "://" not in text.splitlines()[0]:
        try:
            dec = _b64d("".join(text.split()))
            if "://" in dec or dec.lstrip()[:1] in "{[":
                return extract_links(dec) if dec.lstrip()[:1] in "{[" else [l.strip() for l in dec.replace("\r", "").split("\n")
                                                                          if re.match(r"^[a-zA-Z0-9]+://", l.strip())]
        except Exception:
            pass
    lines = [l.strip() for l in text.replace("\r", "").split("\n") if re.match(r"^[a-zA-Z0-9]+://", l.strip())]
    return lines or LINK_RE.findall(text)
