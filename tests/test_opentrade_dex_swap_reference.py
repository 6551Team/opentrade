"""Tests for the platform reference of opentrade-dex-swap (data/launchpads.json, references/*.md, contracts/, scripts/launchpads.py):
run with `python -m unittest discover -s tests -v` from the repository root.

The reference is offline. These tests keep its data honest: every selector and topic is recomputed from its signature,
every address must be checksummed, and the pages may only name addresses the data file knows. They also hold the
skill together: one skill for everything on-chain, whose SKILL.md lists every page and platform.
"""
from __future__ import annotations

import contextlib
import hashlib
import importlib.util
import io
import json
import re
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SKILL = ROOT / "opentrade-dex-swap"
SCRIPT = SKILL / "scripts" / "launchpads.py"
SPEC = importlib.util.spec_from_file_location("launchpads", SCRIPT)
lp = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(lp)

DATA = lp.load_data()
ADDRESS = re.compile(r"0x[0-9a-fA-F]{40}(?![0-9a-fA-F])")
ZERO = "0x" + "0" * 40  # the native coin in the service's answers, not a contract


def run(*argv):
    """Run the CLI in-process: (exit code, stdout text)."""
    out = io.StringIO()
    with contextlib.redirect_stdout(out):
        code = lp.main(list(argv))
    return code, out.getvalue()


def run_json(*argv):
    code, text = run(*argv)
    return code, json.loads(text)


class HashingTest(unittest.TestCase):
    def test_keccak_vectors(self):
        self.assertEqual(lp.keccak256(b"").hex(), "c5d2460186f7233c927e7db2dcc703c0e500b653ca82273b7bfad8045d85a470")
        self.assertEqual(lp.selector_of("transfer(address,uint256)"), "0xa9059cbb")
        self.assertEqual(lp.topic_of("Transfer(address,address,uint256)"), "0xddf252ad1be2c89b69c2b068fc378daa952ba7f163c4a11628f55a4df523b3ef")

    def test_checksum_vector(self):
        self.assertEqual(lp.checksum_address("0x5aaeb6053f3e94c9b9a09f33669435e7ef1beaed"), "0x5aAeb6053F3E94C9b9A09f33669435E7Ef1BeAed")
        with self.assertRaises(ValueError):
            lp.checksum_address("0x1234")

    def test_canonical_signature(self):
        cases = {
            "transfer(address to, uint256 amount)": "transfer(address,uint256)",
            "function buy(uint quoteIn, uint256 minOut, address recipient) payable": "buy(uint256,uint256,address)",
            "event Buy(address indexed token, address indexed buyer, uint256 quoteIn)": "Buy(address,address,uint256)",
            "swapExactInput((address inputToken, address outputToken, uint256 inputAmount, uint256 minOutputAmount, bytes permitData) params)": "swapExactInput((address,address,uint256,uint256,bytes))",
            "f((uint8,address)[] hops, bytes32[] memory ids, int x)": "f((uint8,address)[],bytes32[],int256)",
            "execute()": "execute()",
        }
        for given, expected in cases.items():
            self.assertEqual(lp.canonical_signature(given), expected, given)
        for bad in ("transfer", "(address)", "f(address"):
            with self.assertRaises(ValueError):
                lp.canonical_signature(bad)


class DataTest(unittest.TestCase):
    def test_selectors_and_topics_follow_from_the_signatures(self):
        seen = 0
        for scope, item in lp.all_items(DATA):
            self.assertEqual(lp.canonical_signature(item["signature"]), item["signature"], f"{scope}: {item['signature']} is not canonical")
            self.assertTrue(item["signature"].startswith(item["name"] + "("), item["signature"])
            if item["kind"] == "function":
                self.assertEqual(item["selector"], lp.selector_of(item["signature"]), f"{scope}: {item['signature']}")
                self.assertIn(item["mutability"], ("view", "pure", "payable", "nonpayable"))
            else:
                self.assertEqual(item["topic0"], lp.topic_of(item["signature"]), f"{scope}: {item['signature']}")
            self.assertIn(item["basis"], ("service", "source", "docs", "fork", "own"))
            seen += 1
        self.assertGreater(seen, 150)

    def test_inputs_agree_with_the_signature(self):
        for scope, item in lp.all_items(DATA):
            rebuilt = lp.canonical_signature(f"{item['name']}({item['inputs']})")
            self.assertEqual(rebuilt, item["signature"], f"{scope}: inputs of {item['signature']}")

    def test_error_selectors(self):
        for table in (DATA["router"]["errorSelectors"], DATA["tasks"]["errorSelectors"]):
            for error, selector in table.items():
                self.assertEqual(selector, lp.selector_of(lp.canonical_signature(error)), error)

    def test_addresses_are_checksummed(self):
        seen = 0
        for address, chain, label, scope in lp.all_addresses(DATA):
            self.assertEqual(address, lp.checksum_address(address), f"{scope}/{label}")
            self.assertIn(chain, DATA["chains"])
            seen += 1
        self.assertGreater(seen, 60)

    def test_platform_shape(self):
        for pid, platform in DATA["platforms"].items():
            for key in ("name", "chains", "summary", "reference", "automation", "contracts", "functions", "events", "sources"):
                self.assertIn(key, platform, f"{pid}.{key}")
            self.assertTrue((SKILL / platform["reference"]).is_file(), platform["reference"])
            for key in ("routerPlatformId", "taskBuy", "contractCaller", "buyRecipient", "curveTransfers", "txOrigin", "verified"):
                self.assertIn(key, platform["automation"], f"{pid}.automation.{key}")
            for chain in platform["chains"]:
                self.assertIn(chain, DATA["chains"])
            for contract in platform["contracts"]:
                self.assertIn(contract["chain"], platform["chains"], f"{pid}: {contract['name']}")
            for source in platform["sources"]:
                self.assertTrue(source["url"].startswith("https://"), source["url"])

    def test_router_ids_match_the_platform_rules(self):
        router = DATA["router"]
        for chain, ids in router["platformIds"].items():
            self.assertIn(chain, router["addresses"])
            for number, name in ids.items():
                self.assertIn(name, router["extra"], f"no extra rule for {name}")
        for pid, platform in DATA["platforms"].items():
            for chain, number in platform["automation"]["routerPlatformId"].items():
                if chain in router["platformIds"]:
                    self.assertIn(str(number), router["platformIds"][chain], f"{pid} on {chain}")

    def test_task_contracts(self):
        tasks = DATA["tasks"]
        base = {f["name"]: f for f in tasks["base"]["functions"]}
        self.assertEqual(base["execute"]["signature"], "execute(bytes)")
        self.assertEqual(base["execute"]["selector"], "0x09c5eabe")
        self.assertEqual(tasks["maxLifetimeSeconds"], 30 * 86400)
        self.assertEqual(tasks["statusEnum"], {"0": "None", "1": "Pending", "2": "Executed", "3": "Cancelled", "4": "Expired"})
        self.assertEqual(len(tasks["guarantees"]), 5)
        files = {s["file"] for s in tasks["sources"]}
        self.assertIn("contracts/TaskBase.sol", files)
        for group in ("prebuilt", "examples"):
            for entry in tasks[group].values():
                self.assertIn(entry["file"], files)
                for key in ("task", "args", "checks", "leftToExecutor", "errors", "verified"):
                    self.assertIn(key, entry)

    def test_the_router_buy_task_is_the_only_prebuilt_one(self):
        prebuilt = DATA["tasks"]["prebuilt"]
        self.assertEqual(list(prebuilt), ["RouterBuyTask"], "every other task is written for its job")
        task = prebuilt["RouterBuyTask"]
        self.assertEqual(set(task["addresses"]), set(DATA["chains"]))
        deployed = all(task["addresses"].values())
        self.assertEqual(task["deployment"]["status"] == "deployed", deployed, "the deployment status must agree with the addresses")
        self.assertIn(task["deployment"]["status"], ("deployed", "not deployed"))
        functions = {f["name"]: f for f in task["functions"]}
        self.assertEqual(functions["create"]["signature"], "create(address,uint64,(address,uint16,uint256,uint256),bytes32)")
        self.assertEqual(functions["create"]["mutability"], "payable")
        self.assertEqual(functions["predict"]["signature"], "predict(address,address,uint64,(address,uint16,uint256,uint256),bytes32)")
        self.assertEqual([f["name"] for f in task["termFields"]], ["token", "platform", "maxSpend", "minOutPerNative"])
        self.assertEqual(task["terms"], "(address token, uint16 platform, uint256 maxSpend, uint256 minOutPerNative)")
        self.assertRegex(task["proxyRuntimeCode"], r"^0x363d3d373d3d3d363d73<template address>5af43d82803e903d91602b57fd5bf3$")
        self.assertEqual(lp.selector_of("buy((uint8,address,(uint8,address,address,address,uint24,uint16,uint16)[],uint256,address,uint256,bytes))"), "0xf1076357")

    def test_shipped_sources_are_the_documented_ones(self):
        tasks = DATA["tasks"]
        shipped = {p.relative_to(SKILL).as_posix() for p in (SKILL / "contracts").rglob("*.sol")}
        self.assertEqual(shipped, {s["file"] for s in tasks["sources"]})
        for source in tasks["sources"]:
            raw = (SKILL / source["file"]).read_bytes()
            self.assertEqual(hashlib.sha256(raw).hexdigest(), source["sha256"], f"{source['file']} was edited by hand: regenerate it")
        base = (SKILL / "contracts" / "TaskBase.sol").read_text(encoding="utf-8")
        self.assertNotRegex(base, r"(?m)^\s*import\b", "TaskBase.sol must stay self-contained")
        self.assertRegex(base, r"(?m)^pragma solidity " + re.escape(tasks["compiler"]["pragma"]) + ";")
        self.assertIn("abstract contract TaskLifecycle {", base)
        self.assertIn("abstract contract TaskBase is TaskLifecycle {", base)
        for item in tasks["base"]["functions"]:
            if item["name"].isupper():  # constants
                self.assertRegex(base, rf"\bpublic constant {item['name']}\b", item["name"])
            else:
                self.assertIn(f"function {item['name']}(", base, item["name"])
        for item in tasks["base"]["events"]:
            self.assertIn(f"event {item['name']}(", base, item["name"])
        for error in tasks["base"]["errors"]:
            self.assertIn(f"error {error};", base, error)
        for hook in tasks["base"]["hooks"]:
            self.assertIn(hook["declaration"], base, "a hook is documented with its exact declaration")
        for tool in tasks["base"]["tools"]:
            name = tool["declaration"].split("(")[0]
            self.assertRegex(base, rf"function {name}\([^)]*\) internal\b", name)
        # a task written for one job starts at deployment and belongs to its deployer
        self.assertRegex(base, r"constructor\(address executor_, uint64 expiry_\) payable \{\s*_start\(msg\.sender, executor_, expiry_\);")

        router_buy = (SKILL / "contracts" / "RouterBuy.sol").read_text(encoding="utf-8")
        for name, prebuilt in tasks["prebuilt"].items():
            text = (SKILL / prebuilt["file"]).read_text(encoding="utf-8")
            self.assertRegex(text, rf"contract {name} is TaskLifecycle \{{")
            for item in prebuilt["functions"]:
                declared = f"function {item['name']}(" in text or re.search(rf"\bpublic (constant|immutable) {item['name']}\b", text)
                self.assertTrue(declared, f"{name}.{item['name']}")
            for item in prebuilt["events"]:
                self.assertIn(f"event {item['name']}(", text, item["name"])
            for error in prebuilt["errors"]:
                self.assertIn(f"error {error};", text + router_buy, f"{name}: {error}")
        for name, example in tasks["examples"].items():
            text = (SKILL / example["file"]).read_text(encoding="utf-8")
            self.assertIn('import {TaskBase} from "../TaskBase.sol";', text)
            self.assertRegex(text, rf"contract {name} is TaskBase \{{")
            for error in example["errors"]:
                self.assertIn(f"error {error};", text, f"{name}: {error}")
            # a task written for one job adds a constructor and the hooks, never an entry point of its own
            self.assertNotRegex(text.split(f"contract {name} is TaskBase")[1], r"\bfunction \w+\([^)]*\)[^{;]*\b(external|public)\b", name)
            for banned in ("assembly", "delegatecall", "selfdestruct", "fallback("):
                self.assertNotIn(banned, text, f"{name}: {banned}")


class PagesTest(unittest.TestCase):
    def pages(self):
        return sorted((SKILL / "references").glob("*.md")) + [SKILL / "SKILL.md"]

    def test_pages_only_name_known_addresses(self):
        known = {a.lower() for a, *_ in lp.all_addresses(DATA)}
        for path in self.pages():
            for address in ADDRESS.findall(path.read_text(encoding="utf-8")):
                if address == ZERO:
                    continue
                self.assertIn(address.lower(), known, f"{path.name} names {address}, which the data file does not know")
                self.assertEqual(address, lp.checksum_address(address), f"{path.name}: {address} is not checksummed")

    def test_every_contract_is_on_its_platform_page(self):
        for pid, platform in DATA["platforms"].items():
            text = (SKILL / platform["reference"]).read_text(encoding="utf-8")
            for contract in platform["contracts"]:
                self.assertIn(contract["address"], text, f"{platform['reference']} lacks {contract['name']}")

    def test_skill_lists_every_page_and_platform(self):
        skill = (SKILL / "SKILL.md").read_text(encoding="utf-8")
        for path in (SKILL / "references").glob("*.md"):
            self.assertIn(f"references/{path.name}", skill)
        for linked in re.findall(r"\(references/([a-z-]+\.md)\)", skill):
            self.assertTrue((SKILL / "references" / linked).is_file(), linked)
        for pid in DATA["platforms"]:
            self.assertIn(f"`{pid}`", skill)

    def test_one_skill_for_everything_on_chain(self):
        skill = (SKILL / "SKILL.md").read_text(encoding="utf-8")
        for script in ("scripts/dex_trade.py", "scripts/launchpads.py"):
            self.assertIn(script, skill)
            self.assertTrue((SKILL / script).is_file(), script)
        self.assertIn(f'version: "{lp.__version__}"', skill, "launchpads.py carries the skill's version")
        self.assertFalse((ROOT / "opentrade-launchpads").exists(), "the platform reference belongs to opentrade-dex-swap")
        documents = [ROOT / "README.md", SKILL / "SKILL.md", *sorted((SKILL / "references").glob("*.md"))]
        for path in documents:
            self.assertNotIn("opentrade-launchpads", path.read_text(encoding="utf-8"), f"{path.name} points to a skill that does not exist")

    def test_no_unrendered_placeholders(self):
        for path in self.pages():
            self.assertNotIn("{{", path.read_text(encoding="utf-8"), path.name)

    def test_trigger_recipe_on_the_automation_page(self):
        text = (SKILL / "references" / "automation.md").read_text(encoding="utf-8")
        self.assertIn('cast calldata "execute(bytes)"', text)
        self.assertIn("cast concat-hex $(cast to-uint256", text, "args = the value as one word, then the buy calldata")
        self.assertIn('cast calldata "create(address,uint64,(address,uint16,uint256,uint256),bytes32)"', text)
        prebuilt = DATA["tasks"]["prebuilt"]["RouterBuyTask"]
        self.assertIn(prebuilt["deployment"]["status"], text)
        for chain, address in prebuilt["addresses"].items():
            self.assertIn(address or "not deployed", text)
        self.assertIn(lp.selector_of("execute(bytes)"), text)
        self.assertIn("0xf1076357", text, "the Router buy selector the example tasks require")
        for source in DATA["tasks"]["sources"]:
            self.assertTrue(f"`{source['file']}`" in text, f"the automation page does not list {source['file']}")
        for name in DATA["tasks"]["examples"]:
            self.assertIn(f"`{name}`", text)
        for hook in DATA["tasks"]["base"]["hooks"]:
            self.assertIn(hook["declaration"], text)

    def test_script_is_offline(self):
        source = SCRIPT.read_text(encoding="utf-8")
        for module in ("urllib", "socket", "http.client", "requests", "subprocess"):
            self.assertNotRegex(source, rf"^\s*(import|from)\s+{re.escape(module)}\b", module)


class CliTest(unittest.TestCase):
    def test_list(self):
        code, out = run_json("list")
        self.assertEqual(code, 0)
        self.assertEqual([p["id"] for p in out["platforms"]], list(DATA["platforms"]))
        code, out = run_json("list", "--chain", "robinhood")
        self.assertEqual({p["id"] for p in out["platforms"]}, {"flap", "pons", "doppler", "poolstrade", "dex"})

    def test_show_page_and_section(self):
        code, text = run("show", "fourmeme")
        self.assertEqual(code, 0)
        self.assertTrue(text.startswith("# four.meme"))
        code, text = run("show", "four.meme", "--section", "token kinds")
        self.assertEqual(code, 0)
        self.assertTrue(text.startswith("## Token kinds"))
        self.assertNotIn("## Selling", text)
        code, text = run("show", "tasks", "--section", "A task of your own")
        self.assertIn("contract ContributeWhenOpen is TaskBase", text)
        code, text = run("show", "tasks", "--section", "prebuilt")
        self.assertIn("RouterBuyTask", text)
        self.assertIn("minOutPerNative", text)
        for alias, heading in (("router", "# NewsLiquid MemeRouter"), ("pools", "# Graduated pools"), ("long.xyz", "# Doppler"), ("service", "# NewsLiquid trade service")):
            self.assertTrue(run("show", alias)[1].startswith(heading), alias)

    def test_show_errors_list_the_choices(self):
        code, out = run_json("show", "nope")
        self.assertEqual(code, 1)
        for choice in ("fourmeme", "router", "tasks", "service"):
            self.assertIn(choice, out["error"])
        code, out = run_json("show", "flap", "--section", "zzz")
        self.assertEqual(code, 1)
        self.assertIn("Quote tokens", out["error"])

    def test_contracts(self):
        code, out = run_json("contracts", "flap", "--chain", "robinhood")
        self.assertEqual(code, 0)
        self.assertEqual({c["name"] for c in out["contracts"]}, {"Portal", "VaultPortal"})
        code, out = run_json("contracts")
        self.assertIn("MemeRouter", {c["name"] for c in out["contracts"]})

    def test_abi_filters(self):
        code, out = run_json("abi", "fourmeme", "--name", "sellToken", "--kind", "function")
        self.assertEqual(code, 0)
        self.assertGreaterEqual(len(out["items"]), 3)
        self.assertTrue(all(i["name"] == "sellToken" for i in out["items"]))
        code, out = run_json("abi", "router", "--kind", "event")
        self.assertEqual({i["name"] for i in out["items"]}, {"Bought", "BoughtWithToken", "Sold"})
        code, out = run_json("abi", "tasks", "--name", "execute", "--kind", "function")
        self.assertEqual([(i["contract"], i["signature"]) for i in out["items"]], [("TaskLifecycle", "execute(bytes)")])
        code, out = run_json("abi", "tasks", "--name", "create", "--kind", "function")
        self.assertEqual([(i["contract"], i["name"]) for i in out["items"]], [("RouterBuyTask", "create")])

    def test_events(self):
        code, out = run_json("events", "flap", "--use", "quote")
        self.assertEqual(code, 0)
        names = {e["event"] for e in out["events"]}
        self.assertIn("QuoteTokenConfigurationSet", names)
        self.assertIn("TokenQuoteSet", names)
        for event in out["events"]:
            self.assertEqual({a["chain"] for a in event["addresses"]}, {"bsc", "robinhood"})
        code, out = run_json("events", "--use", "graduation")
        self.assertGreaterEqual({e["platform"] for e in out["events"]}, {"fourmeme", "flap", "openfour", "gang"})

    def test_rules(self):
        code, out = run_json("rules", "gang")
        self.assertEqual(code, 0)
        self.assertTrue(out["automation"]["taskBuy"].startswith("no"))
        code, out = run_json("rules")
        self.assertEqual(set(out["platforms"]), set(DATA["platforms"]))

    def test_selector_lookup_and_computation(self):
        code, out = run_json("selector", "buyTokenAMAP(address token, address to, uint256 funds, uint256 minAmount)")
        self.assertEqual(out["selector"], "0x7f79f6df")
        code, out = run_json("selector", "0x7F79F6DF")
        self.assertEqual(out["functions"][0]["signature"], "buyTokenAMAP(address,address,uint256,uint256)")
        code, out = run_json("selector", DATA["tasks"]["errorSelectors"]["NotExecutor()"])
        self.assertEqual(out["errors"], ["NotExecutor()"])
        code, out = run_json("selector", "0x9ec499ce")
        self.assertEqual(out["functions"][0]["contract"], "RouterBuyTask")
        topic = lp.topic_of("LaunchedToDEX(address,address,uint256,uint256)")
        code, out = run_json("selector", topic)
        self.assertEqual(out["events"][0]["scope"], "flap")
        code, out = run_json("selector", "not a signature")
        self.assertEqual(code, 1)

    def test_address_lookup(self):
        code, out = run_json("address", "0x5c952063c7fc8610ffdb798152d69f0b9550762b")
        self.assertEqual(out["known"][0]["name"], "TokenManager2")
        code, out = run_json("address", "0x" + "12" * 20)
        self.assertEqual(out["known"], [])
        code, out = run_json("address", "0x12")
        self.assertEqual(code, 1)

    def test_search(self):
        code, out = run_json("search", "Transfer is restricted")
        self.assertEqual(code, 0)
        self.assertTrue(any(h.get("file") == "references/fourmeme.md" for h in out["hits"]))
        code, out = run_json("search", "_pull")
        self.assertTrue(any(h.get("file") == "contracts/TaskBase.sol" for h in out["hits"]), "the contract sources are searched too")
        code, out = run_json("search", "nftGate", "--limit", "3")
        self.assertLessEqual(len(out["hits"]), 3)
        self.assertGreater(out["total"], 3)

    def test_tasks_router_chains(self):
        code, out = run_json("tasks")
        self.assertEqual(set(out["tasks"]["prebuilt"]), {"RouterBuyTask"})
        self.assertEqual(set(out["tasks"]["examples"]), {"FlapNewQuoteSnipeTask", "FourMemeBuyAtLaunchTask"})
        self.assertEqual(out["tasks"]["sources"][0]["file"], "contracts/TaskBase.sol")
        self.assertEqual(out["router"]["platformIds"]["bsc"]["1"], "fourmeme")
        code, out = run_json("router")
        self.assertEqual(out["router"]["version"], 3)
        code, out = run_json("chains")
        self.assertEqual(out["chains"]["robinhood"]["chainId"], 4663)


if __name__ == "__main__":
    unittest.main()
