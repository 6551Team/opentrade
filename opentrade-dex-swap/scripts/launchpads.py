#!/usr/bin/env python3
"""Offline lookup of launchpad mechanics on BNB Chain and Robinhood Chain: the reference half of opentrade-dex-swap.

Reads data/launchpads.json, references/*.md and contracts/ of the skill; contacts nothing and needs no credential
(prices, orders and receipts are dex_trade.py's job). Every command prints one JSON document on stdout, except `show`, which prints
Markdown. Exit code 1 = bad input, with a JSON `error` on stdout.
"""
from __future__ import annotations

import argparse
import json
import re
import sys
from pathlib import Path

__version__ = "2.0.0"  # the skill's version (SKILL.md)

SKILL = Path(__file__).resolve().parents[1]
DATA_FILE = SKILL / "data" / "launchpads.json"
REFERENCES = SKILL / "references"
CONTRACTS = SKILL / "contracts"
PAGES = {"router": "router.md", "tasks": "automation.md", "automation": "automation.md", "pools": "pools.md", "service": "trade-service-api.md", "api": "trade-service-api.md"}

# ----------------------------------------------------------------------------- keccak-256 (selectors, topics, checksums)
KECCAK_RC = (
    0x0000000000000001, 0x0000000000008082, 0x800000000000808A, 0x8000000080008000, 0x000000000000808B, 0x0000000080000001,
    0x8000000080008081, 0x8000000000008009, 0x000000000000008A, 0x0000000000000088, 0x0000000080008009, 0x000000008000000A,
    0x000000008000808B, 0x800000000000008B, 0x8000000000008089, 0x8000000000008003, 0x8000000000008002, 0x8000000000000080,
    0x000000000000800A, 0x800000008000000A, 0x8000000080008081, 0x8000000000008080, 0x0000000080000001, 0x8000000080008008,
)
KECCAK_ROT = ((0, 36, 3, 41, 18), (1, 44, 10, 45, 2), (62, 6, 43, 15, 61), (28, 55, 25, 21, 56), (27, 20, 39, 8, 14))
MASK64 = (1 << 64) - 1


def _rol(x: int, n: int) -> int:
    return ((x << n) | (x >> (64 - n))) & MASK64 if n else x


def _keccak_f1600(a: list) -> list:
    for rc in KECCAK_RC:
        c = [a[x][0] ^ a[x][1] ^ a[x][2] ^ a[x][3] ^ a[x][4] for x in range(5)]
        d = [c[(x - 1) % 5] ^ _rol(c[(x + 1) % 5], 1) for x in range(5)]
        a = [[a[x][y] ^ d[x] for y in range(5)] for x in range(5)]
        b = [[0] * 5 for _ in range(5)]
        for x in range(5):
            for y in range(5):
                b[y][(2 * x + 3 * y) % 5] = _rol(a[x][y], KECCAK_ROT[x][y])
        a = [[b[x][y] ^ ((~b[(x + 1) % 5][y]) & b[(x + 2) % 5][y]) for y in range(5)] for x in range(5)]
        a[0][0] ^= rc
    return a


def keccak256(data: bytes) -> bytes:
    """Keccak-256 (the Ethereum hash, not SHA3-256), pure Python."""
    rate = 136
    padded = bytearray(data) + b"\x01"
    while len(padded) % rate:
        padded.append(0)
    padded[-1] |= 0x80
    a = [[0] * 5 for _ in range(5)]
    for offset in range(0, len(padded), rate):
        for i in range(rate // 8):
            a[i % 5][i // 5] ^= int.from_bytes(padded[offset + 8 * i : offset + 8 * i + 8], "little")
        a = _keccak_f1600(a)
    return b"".join(a[i % 5][i // 5].to_bytes(8, "little") for i in range(4))


def checksum_address(address: str) -> str:
    """EIP-55 form of a 20-byte address."""
    body = address.lower().replace("0x", "")
    if not re.fullmatch(r"[0-9a-f]{40}", body):
        raise ValueError(f"not an address: {address}")
    digest = keccak256(body.encode()).hex()
    return "0x" + "".join(ch.upper() if int(digest[i], 16) >= 8 else ch for i, ch in enumerate(body))


# ----------------------------------------------------------------------------- signatures
def _split_top(text: str) -> list:
    parts, depth, current = [], 0, ""
    for ch in text:
        if ch in "([":
            depth += 1
        elif ch in ")]":
            depth -= 1
        if ch == "," and depth == 0:
            parts.append(current)
            current = ""
        else:
            current += ch
    if current.strip():
        parts.append(current)
    return parts


def _canonical_type(text: str) -> str:
    text = text.strip()
    if text.startswith("("):
        depth = 0
        for i, ch in enumerate(text):
            depth += ch == "("
            depth -= ch == ")"
            if depth == 0:
                inner, rest = text[1:i], text[i + 1 :]
                break
        else:
            raise ValueError(f"unbalanced parentheses in {text!r}")
        suffix = re.match(r"\s*((\[\d*\])*)", rest).group(1)
        return "(" + ",".join(_canonical_type(p) for p in _split_top(inner)) + ")" + suffix
    words = [w for w in text.split() if w not in ("indexed", "memory", "calldata", "storage", "payable")]
    if not words:
        raise ValueError("empty parameter")
    base = words[0]
    base = re.sub(r"^uint(?=$|\[)", "uint256", base)
    base = re.sub(r"^int(?=$|\[)", "int256", base)
    return base


def canonical_signature(text: str) -> str:
    """`name(type name, …)` or `name(type,…)` → `name(type,…)` with parameter names and data locations removed."""
    text = text.strip()
    text = re.sub(r"^(function|event|error)\s+", "", text)
    match = re.match(r"^([A-Za-z_][A-Za-z0-9_]*)\s*\(", text)
    if not match:
        raise ValueError("expected a signature such as transfer(address,uint256)")
    start = text.index("(")
    depth = 0
    for i in range(start, len(text)):
        depth += text[i] == "("
        depth -= text[i] == ")"
        if depth == 0:
            inner = text[start + 1 : i]
            break
    else:
        raise ValueError("unbalanced parentheses")
    return match.group(1) + "(" + ",".join(_canonical_type(p) for p in _split_top(inner)) + ")"


def selector_of(signature: str) -> str:
    return "0x" + keccak256(signature.encode()).hex()[:8]


def topic_of(signature: str) -> str:
    return "0x" + keccak256(signature.encode()).hex()


# ----------------------------------------------------------------------------- data access
class LookupError_(Exception):
    """Bad input: reported as JSON, exit code 1."""


def load_data() -> dict:
    with open(DATA_FILE, encoding="utf-8") as handle:
        return json.load(handle)


def platform_of(data: dict, name: str) -> tuple:
    key = name.lower().replace(".", "").replace("-", "").replace("_", "").replace(" ", "")
    aliases = {"four": "fourmeme", "fourmeme": "fourmeme", "geniusfun": "genius", "ponsv2": "pons", "poolstrade": "poolstrade", "pools": "dex", "graduated": "dex", "longxyz": "doppler", "long": "doppler", "bankr": "doppler", "feelcash": "doppler"}
    key = aliases.get(key, key)
    if key not in data["platforms"]:
        raise LookupError_(f"unknown platform {name!r}; one of: {', '.join(data['platforms'])}")
    return key, data["platforms"][key]


def all_items(data: dict):
    """Every function / event the data file knows, with where it belongs: (scope, item)."""
    for pid, platform in data["platforms"].items():
        for item in platform["functions"] + platform["events"]:
            yield pid, item
    for item in data["router"]["functions"] + data["router"]["events"]:
        yield "router", item
    for item in task_items(data):
        yield "tasks", item


def task_items(data: dict) -> list:
    """The life cycle every task shares, then the prebuilt task's own interface."""
    tasks = data["tasks"]
    items = tasks["base"]["functions"] + tasks["base"]["events"]
    for prebuilt in tasks["prebuilt"].values():
        items = items + prebuilt["functions"] + prebuilt["events"]
    return items


def all_addresses(data: dict):
    """Every address the data file knows: (address, chain, label, scope)."""
    for pid, platform in data["platforms"].items():
        for contract in platform["contracts"]:
            yield contract["address"], contract["chain"], contract["name"], pid
            if contract.get("implementation"):
                yield contract["implementation"], contract["chain"], contract["name"] + " implementation", pid
    for chain, address in data["router"]["addresses"].items():
        yield address, chain, "MemeRouter", "router"
    for chain, cfg in data["chains"].items():
        yield cfg["wrappedNative"], chain, "wrapped native coin", "chain"
        for key, value in cfg["dex"].items():
            if isinstance(value, str) and value.startswith("0x"):
                yield value, chain, key, "chain"
        for coin in cfg["stables"]:
            yield coin["address"], chain, coin["symbol"], "chain"
    for name, prebuilt in data["tasks"]["prebuilt"].items():
        for chain, address in prebuilt["addresses"].items():
            if address:
                yield address, chain, name + " template", "tasks"


# ----------------------------------------------------------------------------- commands
def cmd_list(data: dict, args) -> dict:
    rows = []
    for pid, platform in data["platforms"].items():
        if args.chain and args.chain not in platform["chains"]:
            continue
        auto = platform["automation"]
        rows.append({"id": pid, "name": platform["name"], "chains": platform["chains"], "summary": platform["summary"], "routerPlatformId": auto["routerPlatformId"],
                     "taskBuy": auto["taskBuy"], "reference": platform["reference"]})
    return {"updated": data["updated"], "platforms": rows,
            "more": {"router": data["router"]["reference"], "tasks": data["tasks"]["reference"], "pools": "references/pools.md", "service": "references/trade-service-api.md"}}


def page_path(data: dict, name: str) -> Path:
    key = name.lower()
    if key in PAGES:
        return REFERENCES / PAGES[key]
    try:
        _, platform = platform_of(data, name)
    except LookupError_:
        raise LookupError_(f"unknown page {name!r}; one of: {', '.join(data['platforms'])}, router, tasks, pools, service") from None
    return SKILL / platform["reference"]


def sections_of(text: str) -> list:
    """[(heading, body)] for the level-2 sections of a page; the part before the first one is headed by the title."""
    parts, heading, lines = [], None, []
    for line in text.splitlines():
        if line.startswith("## "):
            parts.append((heading, "\n".join(lines).strip()))
            heading, lines = line[3:].strip(), []
        else:
            if heading is None and line.startswith("# "):
                heading = line[2:].strip()
                continue
            lines.append(line)
    parts.append((heading, "\n".join(lines).strip()))
    return [(h, b) for h, b in parts if h]


def cmd_show(data: dict, args) -> str:
    path = page_path(data, args.page)
    text = path.read_text(encoding="utf-8")
    if not args.section:
        return text
    sections = sections_of(text)
    wanted = args.section.lower()
    hits = [(h, b) for h, b in sections if wanted in h.lower()]
    if not hits:
        raise LookupError_(f"no section matching {args.section!r} in {path.name}; sections: {', '.join(h for h, _ in sections)}")
    return "\n\n".join(f"## {h}\n\n{b}" for h, b in hits) + "\n"


def cmd_contracts(data: dict, args) -> dict:
    if args.platform:
        pid, platform = platform_of(data, args.platform)
        rows = [dict(c, platform=pid) for c in platform["contracts"]]
    else:
        rows = [dict(c, platform=pid) for pid, p in data["platforms"].items() for c in p["contracts"]]
        rows += [{"platform": "router", "chain": chain, "name": "MemeRouter", "address": address, "role": data["router"]["summary"]} for chain, address in data["router"]["addresses"].items()]
    if args.chain:
        rows = [r for r in rows if r["chain"] == args.chain]
    return {"contracts": rows}


def scope_items(data: dict, name: str) -> tuple:
    key = name.lower()
    if key == "router":
        return "router", data["router"]["functions"] + data["router"]["events"]
    if key in ("tasks", "task"):
        return "tasks", task_items(data)
    pid, platform = platform_of(data, name)
    return pid, platform["functions"] + platform["events"]


def cmd_abi(data: dict, args) -> dict:
    scope, items = scope_items(data, args.scope)
    if args.kind:
        items = [i for i in items if i["kind"] == args.kind]
    if args.name:
        wanted = args.name.lower()
        items = [i for i in items if wanted in i["name"].lower()]
    return {"scope": scope, "items": items}


def cmd_events(data: dict, args) -> dict:
    rows = []
    for pid, platform in data["platforms"].items():
        if args.platform and platform_of(data, args.platform)[0] != pid:
            continue
        for event in platform["events"]:
            if args.use and args.use.lower() not in event.get("use", "").lower():
                continue
            contracts = [{"chain": c["chain"], "address": c["address"]} for c in platform["contracts"] if c["name"] == event["contract"]]
            rows.append({"platform": pid, "event": event["name"], "signature": event["signature"], "topic0": event["topic0"], "inputs": event["inputs"], "emittedBy": event["contract"],
                         "addresses": contracts, "use": event.get("use", ""), "note": event["note"]})
    return {"events": rows}


def cmd_rules(data: dict, args) -> dict:
    if args.platform:
        pid, platform = platform_of(data, args.platform)
        return {"platform": pid, "name": platform["name"], "automation": platform["automation"], "reference": platform["reference"]}
    return {"platforms": {pid: p["automation"] for pid, p in data["platforms"].items()}, "reference": data["tasks"]["reference"]}


def cmd_tasks(data: dict, _args) -> dict:
    return {"tasks": data["tasks"], "router": {"addresses": data["router"]["addresses"], "platformIds": data["router"]["platformIds"], "extra": data["router"]["extra"]}}


def cmd_router(data: dict, _args) -> dict:
    return {"router": data["router"]}


def cmd_chains(data: dict, _args) -> dict:
    return {"chains": data["chains"]}


def cmd_selector(data: dict, args) -> dict:
    value = args.value.strip()
    if re.fullmatch(r"0x[0-9a-fA-F]{8}", value):
        low = value.lower()
        hits = [{"scope": scope, "contract": item["contract"], "signature": item["signature"], "note": item["note"]} for scope, item in all_items(data) if item.get("selector") == low]
        errors = [name for table in (data["router"]["errorSelectors"], data["tasks"]["errorSelectors"]) for name, sel in table.items() if sel == low]
        return {"selector": low, "functions": hits, "errors": errors}
    if re.fullmatch(r"0x[0-9a-fA-F]{64}", value):
        low = value.lower()
        return {"topic0": low, "events": [{"scope": scope, "contract": item["contract"], "signature": item["signature"], "note": item["note"]} for scope, item in all_items(data) if item.get("topic0") == low]}
    try:
        signature = canonical_signature(value)
    except ValueError as error:
        raise LookupError_(str(error)) from None
    return {"signature": signature, "selector": selector_of(signature), "topic0": topic_of(signature)}


def cmd_address(data: dict, args) -> dict:
    try:
        wanted = checksum_address(args.address)
    except ValueError as error:
        raise LookupError_(str(error)) from None
    hits = [{"address": a, "chain": chain, "name": label, "scope": scope} for a, chain, label, scope in all_addresses(data) if a.lower() == wanted.lower()]
    return {"address": wanted, "known": hits}


def cmd_search(data: dict, args) -> dict:
    needle = args.text.lower()
    hits = []
    for path in sorted(REFERENCES.glob("*.md")):
        heading = path.stem
        for number, line in enumerate(path.read_text(encoding="utf-8").splitlines(), 1):
            if line.startswith("#"):
                heading = line.lstrip("# ").strip()
            if needle in line.lower():
                hits.append({"file": f"references/{path.name}", "section": heading, "line": number, "text": line.strip()[:300]})
    for path in sorted(CONTRACTS.rglob("*.sol")):
        for number, line in enumerate(path.read_text(encoding="utf-8").splitlines(), 1):
            if needle in line.lower():
                hits.append({"file": path.relative_to(SKILL).as_posix(), "line": number, "text": line.strip()[:300]})
    for scope, item in all_items(data):
        if needle in (item["name"] + " " + item["signature"] + " " + item["note"] + " " + item.get("use", "")).lower():
            hits.append({"scope": scope, "contract": item["contract"], "kind": item["kind"], "signature": item["signature"], "note": item["note"]})
    for address, chain, label, scope in all_addresses(data):
        if needle in label.lower() or needle == address.lower():
            hits.append({"scope": scope, "chain": chain, "contract": label, "address": address})
    return {"query": args.text, "total": len(hits), "hits": hits[: args.limit]}


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="launchpads.py", description="Offline lookup of launchpad mechanics on BNB Chain and Robinhood Chain (contracts, functions, events, automation rules).")
    parser.add_argument("--version", action="version", version=__version__)
    sub = parser.add_subparsers(dest="command", required=True)
    p = sub.add_parser("list", help="the platforms, one line each")
    p.add_argument("--chain", choices=["bsc", "robinhood"])
    p = sub.add_parser("show", help="print a reference page (Markdown), or one section of it")
    p.add_argument("page", help="a platform id, or router / tasks / pools / service (the trade service's routes and the plan format)")
    p.add_argument("--section", help="part of a section heading, e.g. Buying, Events, Automation")
    p = sub.add_parser("contracts", help="contract addresses")
    p.add_argument("platform", nargs="?")
    p.add_argument("--chain", choices=["bsc", "robinhood"])
    p = sub.add_parser("abi", help="functions and events with selectors and topics")
    p.add_argument("scope", help="a platform id, router, or tasks (the life cycle of every task and the prebuilt RouterBuyTask)")
    p.add_argument("--name", help="part of a function or event name")
    p.add_argument("--kind", choices=["function", "event"])
    p = sub.add_parser("events", help="events to watch, with topic0 and the emitting addresses")
    p.add_argument("platform", nargs="?")
    p.add_argument("--use", help="filter by purpose, e.g. 'new token', graduation, quote")
    p = sub.add_parser("rules", help="what a contract caller can and cannot do on a platform")
    p.add_argument("platform", nargs="?")
    sub.add_parser("tasks", help="task contracts: the prebuilt Router buy task (template addresses, terms), the life cycle, hooks and tools for a task of your own, source files and hashes")
    sub.add_parser("router", help="the MemeRouter: addresses, platform ids, structures, functions")
    sub.add_parser("chains", help="chain constants: wrapped coin, DEX factories, stablecoins")
    p = sub.add_parser("selector", help="selector and topic0 of a signature, or what a 4-byte selector / 32-byte topic is")
    p.add_argument("value")
    p = sub.add_parser("address", help="which known contract an address is")
    p.add_argument("address")
    p = sub.add_parser("search", help="find text in the reference pages, the contract sources and the data")
    p.add_argument("text")
    p.add_argument("--limit", type=int, default=40)
    return parser


COMMANDS = {"list": cmd_list, "show": cmd_show, "contracts": cmd_contracts, "abi": cmd_abi, "events": cmd_events, "rules": cmd_rules, "tasks": cmd_tasks, "router": cmd_router,
            "chains": cmd_chains, "selector": cmd_selector, "address": cmd_address, "search": cmd_search}


def main(argv=None) -> int:
    args = build_parser().parse_args(argv)
    try:
        result = COMMANDS[args.command](load_data(), args)
    except LookupError_ as error:
        print(json.dumps({"error": str(error)}, indent=2, ensure_ascii=False))
        return 1
    if isinstance(result, str):
        sys.stdout.write(result if result.endswith("\n") else result + "\n")
    else:
        print(json.dumps(result, indent=2, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    sys.exit(main())
