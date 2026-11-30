---
name: opentrade-dex-swap
description: "This skill should be used for anything on-chain about launchpad or DEX tokens on BNB Chain (BSC) or Robinhood Chain. Trading with the user's own wallet: 'how much would 0.1 BNB buy', 'buy this token', 'sell half', 'buy with USDC', 'build the swap transaction', 'submit my signed transaction', 'check the receipt'. How a platform works: four.meme, Flap, OpenFour, Genius, Pons, Gang, Doppler, pools.trade, graduated PancakeSwap / Uniswap pools (contracts, events, who may call, transfer limits). Automated trades: 'snipe', 'buy when it opens', 'task contract' (报价、买入、卖出、构建交易、提交交易、查回执、meme 币、四格、内盘、曲线、毕业、发射台机制、合约地址、事件、禁转账、狙击、自动化交易任务). It prices through NewsLiquid's trade service, prints unsigned transactions for the user's own signer, forwards the signed ones and tracks receipts; it never holds or asks for a private key. For centralized exchanges use opentrade-cex; for custodial wallets opentrade-wallet; for other chains opentrade-gateway. Do NOT use for general programming questions about swap code."
license: Apache-2.0
metadata:
  author: 6551
  version: "2.0.0"
  homepage: "https://www.newsliquid.com"
---

# OpenTrade DEX Swap — on-chain trades on BSC and Robinhood Chain

Everything on-chain about launchpad and DEX tokens on BNB Chain and Robinhood Chain lives in this one skill:

- **Trading.** Price and execute orders against NewsLiquid's trade service: it tracks every launchpad token on both
  chains block by block, picks the route (the platform's curve, its MemeRouter, or a graduated pool), builds and
  simulates the transactions on its own node, and relays signed transactions to block builders or the chain.
- **Platform reference.** How each launchpad works: its contracts, the calls that buy and sell, its events and fees,
  who may call and what can be transferred. It ships with the skill and is queried offline.
- **Automated tasks.** One contract per task, so that a separate trigger key can fire one trade or call agreed in
  advance: a prebuilt task for buying through the Router (a factory; it covers most snipes without any code),
  `TaskBase` (shipped as source under `contracts/`) for a task written for any other job, and what each platform
  allows a contract to do.

The division of labour never changes:

- **This skill** prices the order (`quote`), has the service build and simulate it for the user's wallet and prints the
  unsigned transactions as a plan (`build`), forwards what the user signed after checking it against that plan
  (`submit`), and waits for receipts (`watch`).
- **The user's own signer** — a Foundry keystore or hardware wallet through `cast`, a script around ethers / viem /
  eth-account, a KMS, whatever the user already runs — signs the plan's transactions and hands back raw signed hex.
  The key stays there. Never ask for, accept, store or echo a private key, seed phrase or keystore password; if one
  appears in the conversation, say it must be treated as compromised and go on without it.

Read [references/trade-service-api.md](references/trade-service-api.md) for the request and response fields and the
plan format before interpreting anything `dex_trade.py` prints.

## Pre-flight

The skill has two scripts, both run from this skill's directory with Python 3.9+ and the standard library:

- `python3 scripts/dex_trade.py <command> …` talks to the trade service. Output is one JSON document on stdout. Exit
  code 2 means the service refused the request and the JSON is its answer (`error`, `status`, often the full
  `quote`); exit code 1 is a local or network problem reported on stderr.
- `python3 scripts/launchpads.py <command> …` reads the platform reference shipped with the skill. It contacts
  nothing and needs no credential. Output is one JSON document, except `show`, which prints Markdown. Exit code 1
  means the input was not understood; the JSON `error` lists the valid choices.

Before the first `dex_trade.py` command:

1. Credentials. The script sends `Authorization: Bearer <token>` from `NL_TRADE_TOKEN` (a static service token or a
   principal token). Without it, it registers its own principal with the service (a P-256 challenge signature; one-hour
   tokens cached under `~/.config/opentrade-dex-swap`, or `NL_TRADE_HOME`), which needs the `cryptography` package:
   `pip install --user cryptography`. Run `python3 scripts/dex_trade.py auth` once per session; it prints the credential
   kind and expiry, never the token. Never print, log or quote a token in the conversation.
2. Base URL: `NL_TRADE_BASE` overrides `https://trade-service.newsliquid.com/v2` when a deployment says so.
3. The signer. Before the first `build`, ask which signer the user wants to sign with and the wallet address it
   controls, unless both are already known. No RPC node, wallet library or key is needed by the skill itself.

## Skill routing

- BSC or Robinhood token quoted or traded on-chain, by address, with the user's own wallet → this skill.
- How a launchpad works, a contract address, a selector or an event, what a contract caller may do, an automated
  trade task → this skill ([Platform reference](#platform-reference), [Automated tasks](#automated-tasks)).
- Exchange orders, positions, leverage → `opentrade-cex`.
- Custodial wallet balances or custodial swaps (6551 signs server-side) → `opentrade-wallet`, `opentrade-portfolio`.
- Token search, market data → `opentrade-token`, `opentrade-market`.
- A signed transaction for another chain, or built elsewhere → `opentrade-gateway`.

## Workflow

1. Identify the token: a 0x address on `bsc` (default) or `robinhood`. Resolve a name through
   `tokens --platform … --limit 50` (recently traded, by platform or status) or `opentrade-token`, or ask the user; never
   guess an address. `token <address>` gives symbol, decimals, `platform` (`fourmeme`, `openfour`, `flap`, `genius`,
   `gang`, `pons`, `doppler`, `poolstrade`), status (`curve` = still on the bonding curve, `graduated` = on a DEX
   pool) and the logo. The platform id is the key into the reference: `launchpads.py rules <platform>` says who may
   call and what can be transferred there.
2. Quote before anything else:
   ```bash
   python3 scripts/dex_trade.py quote --token 0x… --side buy --amount 0.1
   python3 scripts/dex_trade.py quote --token 0x… --side sell --percent 50 --account 0x… --slippage 2
   python3 scripts/dex_trade.py quote --token 0x… --side buy --amount 20 --pay USDC
   ```
   `--amount` is in human units: the native coin (BNB / ETH) or the `--pay` stablecoin for buys, tokens for sells
   (decimals come from the service). `--percent` sells or spends a share of the wallet's balance as the service reads it
   (needs `--account`). Report `summary.expectedOut`, `minOut`, `slippageBps`, `priceImpactPercent`, `provider`/`route`,
   `platform`, `status` and any `blocked` or `error` in plain words.
3. Confirm the order in chat — token, side, amount, slippage, the wallet address, expected and minimum output — and only
   then build it:
   ```bash
   python3 scripts/dex_trade.py build --token 0x… --side buy --amount 0.1 --account 0x… --out order.json
   python3 scripts/dex_trade.py build --token 0x… --side sell --percent 50 --account 0x… --slippage 2 --out order.json
   python3 scripts/dex_trade.py build --token 0x… --side buy --amount 20 --pay USDC --account 0x… --out order.json
   python3 scripts/dex_trade.py build --token 0x… --side sell --amount 1200 --account 0x… --broadcast --out order.json
   ```
   The service builds and simulates the order for that wallet; a 409 (no route, simulation reverted) ends here with
   nothing to sign. On success the output has `summary` (price, simulation, gas) and `plan`: `plan.transactions` are
   the unsigned legacy (type 0) transactions as JSON-RPC objects, in signing order with their nonces — on BSC one tip
   transfer per block builder first (same nonce; only the builder that lands the bundle is paid), then the trade
   (`approve` when an allowance is short, then `buy` / `sell`). In a quiet market the service suggests no tip and the
   bundles carry the trade alone. `--tip-wei` and `--gas-price-wei` override the service's market figures (a tip
   below the builders' minimum is raised to it); `--broadcast` plans a plain broadcast instead of bundles. Tell the
   user what will be signed: each transaction's kind, `to`, `value` and gas, the tip, and that approve is for exactly
   the amount sold.
4. Have the user's signer sign `plan.transactions[*].tx`, in order, exactly as given — same `chainId`, `nonce`,
   `gasPrice`, `gas`, `to`, `value`, `data`, as a legacy transaction, with the wallet in `from` — and collect one raw
   signed hex string per transaction. With Foundry, from the plan's values (a keystore, `--ledger` or `--trezor`; never
   paste a key into a command the conversation records):
   ```bash
   cast mktx --legacy --chain 56 --nonce 17 --gas-price 120000000 --gas-limit 21000 --value 3000000000000000 \
     --account <keystore-name> 0x<tipTo>            # a tip: empty calldata
   cast mktx --legacy --chain 56 --nonce 18 --gas-price 120000000 --gas-limit 60000 --value 0 \
     --account <keystore-name> 0x<token> 0x095ea7b3…   # a trade step: the plan's data as raw calldata
   ```
   With a library the mapping is the same object: ethers `wallet.signTransaction({ type: 0, chainId, nonce, gasPrice,
   gasLimit: gas, to, value, data })`, viem `account.signTransaction({ type: 'legacy', … })`, eth-account
   `Account.from_key(…).sign_transaction({…})` (convert the 0x-hex quantities to numbers as the library wants). Do it
   promptly: the nonce, gas price, tip and the Router `deadline` are only right for a moment. If the user changes
   anything, or time passed, run `build` again rather than editing the plan.
5. Submit the signed transactions in the plan's order; the script decodes each one, checks it against the plan field by
   field, refuses the whole order on any difference or an expired deadline, and only then forwards it:
   ```bash
   python3 scripts/dex_trade.py submit --plan order.json --signed 0x… 0x… 0x… 0x…
   python3 scripts/dex_trade.py submit --plan order.json --signed-file signed.txt   # one per line, or a JSON list
   ```
   A bundle plan goes out as one bundle per builder (its tip, then the trade, the trade hashes as
   `revertingTxHashes`); a broadcast plan as a plain broadcast. The output lists every transaction with its hash and
   `watch`, the trade hashes to track. Never submit the same plan twice; a second submission would only fail on the nonce.
6. Watch the receipts with `python3 scripts/dex_trade.py watch --hash 0x… --timeout 10` (up to 4 hashes). `status` 1
   is success, 0 a reverted transaction (gas and any tip were spent); `pending` hashes have not landed within the wait
   — run `watch` again rather than asking for another signature; a bundle that misses its block window never lands and
   the nonce stays free, so a fresh `build` is needed if the user still wants the trade. Report the hashes, what was paid
   and what was received.

## Reading the service

- A sell comes with an `approve` step for exactly the amount sold when the allowance is short; the service never asks
  for an unlimited allowance, and neither should the user sign one.
- `summary.executable` false with `error` or `blocked`, or `build` exiting 2 with `no executable route`, means no
  route right now: the token may be unknown to the service (not a launchpad or tracked pool token), its curve may be
  paused or migrating, or liquidity is below the gate. Say which, from the message; do not retry in a loop.
- `simulation.ok` false (HTTP 409 from `build`) means approve→swap reverted on the service's node; the reason is in
  `quote.execution.simulation.calls[].error`. Typical causes: the wallet lacks the tokens it sells or the stablecoin
  it pays with, a tax or transfer restriction, a curve that just graduated. Nothing is planned for such an order.
  The platform's page says which restrictions exist (`launchpads.py rules <platform>`).
- A buy is simulated with the wallet's native balance topped up, so a successful simulation does not show that the
  wallet holds the BNB / ETH: compare `summary.signer.balance` with the amount plus gas and tip before asking for a
  signature.
- Gas price is `max(node, market) × 1.2`; the tip is the service's market suggestion; `signer.nonce` is the latest
  nonce on the service's node. `submit` refuses a plan whose `deadline` has passed.
- `submit --broadcast <raw>…` and `submit --bundles <file>` forward transactions the user signed outside a plan; they
  are not checked against anything. Use them only when the user built the transactions elsewhere and says so.

## Platform reference

What contracts each platform runs, how a token moves from its curve to a pool, which calls buy and sell, what a
contract caller is allowed to do, and which events can trigger a task. Use it to explain a quote or a refusal, to
answer how a platform works, and before automating anything.

| Id | Platform | Chain | In one line |
| --- | --- | --- | --- |
| `fourmeme` | four.meme | BNB Chain | one shared TokenManager2; several token kinds with different transfer rules |
| `openfour` | OpenFour | BNB Chain | four.meme's modular engine: one Core, presets of modules |
| `flap` | Flap | both | one Portal per chain; any token can be the quote asset; caps and NFT gates on `tx.origin` |
| `genius` | Genius.fun | BNB Chain | one curve contract per token; snipe tax on the recipient |
| `pons` | Pons V2 | Robinhood Chain | the Genius curve code; graduates into a Uniswap V4 hook pool |
| `gang` | Gang | BNB Chain | curve open only to Agent ID wallets; not automatable by contracts |
| `doppler` | Doppler (long.xyz, Bankr, feelcash) | Robinhood Chain | the market is a Uniswap V4 hook pool |
| `poolstrade` | pools.trade | Robinhood Chain | no curve: a hook-less Uniswap V4 pool from the start |
| `dex` | graduated pools | both | PancakeSwap / Uniswap pools after graduation, chain constants |

The ids are the ones `dex_trade.py token <address>` returns as `platform`; a token whose `status` is `graduated`
also falls under `dex`. Never guess a platform from an address ending.

```bash
python3 scripts/launchpads.py list                         # platforms, router ids, whether a task contract can buy there
python3 scripts/launchpads.py rules flap                   # what a contract caller can and cannot do
python3 scripts/launchpads.py show fourmeme --section "Token kinds"
python3 scripts/launchpads.py show flap --section "Quote tokens"
python3 scripts/launchpads.py contracts doppler
python3 scripts/launchpads.py abi fourmeme --name sellToken
python3 scripts/launchpads.py events flap --use quote      # events with topic0 and the emitting addresses
python3 scripts/launchpads.py selector 0x7f79f6df          # what a selector or topic is; or pass a signature
python3 scripts/launchpads.py address 0x5c95…762b          # which known contract an address is
python3 scripts/launchpads.py search "tx.origin"
```

`show <page>` without `--section` prints the whole page; the pages are also plain files under `references/`:

| Page | Content |
| --- | --- |
| [references/fourmeme.md](references/fourmeme.md) | four.meme: token kinds and their transfer rules, buy and sell paths, anti-sniper fee |
| [references/openfour.md](references/openfour.md) | OpenFour: phases, Core calls, fees |
| [references/flap.md](references/flap.md) | Flap: quote tokens, paying in a quote token, NFT gate and holding cap, events |
| [references/genius-pons.md](references/genius-pons.md) | Genius.fun and Pons V2: per-token curves, snipe tax, graduation |
| [references/gang.md](references/gang.md) | Gang: agent-only curve, pads |
| [references/doppler.md](references/doppler.md) | Doppler pools: state, quoting, fees |
| [references/poolstrade.md](references/poolstrade.md) | pools.trade: hook-less V4 pools |
| [references/pools.md](references/pools.md) | graduated pools and the constants of both chains |
| [references/router.md](references/router.md) | NewsLiquid MemeRouter: addresses, platform ids, parameters |
| [references/automation.md](references/automation.md) | task contracts: the prebuilt Router buy task, a task of your own on `TaskBase`, what each platform allows, triggers |
| [references/trade-service-api.md](references/trade-service-api.md) | the trade service's routes and the plan format (`show service`) |

Reading the data:

- `basis` on a function or event says where it comes from: `service` (used daily by the NewsLiquid trade service),
  `source` (verified source or ABI on the block explorer), `docs` (the platform's documentation, not exercised by us),
  `fork` (proven by a fork test), `own` (our own contract, shipped as source and covered by its tests). The
  `automation.verified` list of a platform gives the dated tests.
- Selectors and topics are computed from the signatures; `selector <signature>` recomputes any of them.
- Addresses are EIP-55 checksummed. An address that is not in the reference is not vouched for by it.
- Platforms upgrade their contracts; every page carries the date it was checked. Before acting on something read
  here, read the state the page names and simulate the call with `eth_call` from the address that will send it.

## Automated tasks

A manual order is signed by the wallet at the moment it is sent. An automated one (a snipe, a buy when a contract
opens, a call at a start time) has to be fired later by something that is not the wallet. The safe shape is one
small contract per task: the wallet funds it and can cancel it at any time; a separate trigger key that holds only
gas may fire it once; assets only ever return to the wallet. Every task has the same life cycle
([contracts/TaskBase.sol](contracts/TaskBase.sol)), and there are two ways to get one.

**The prebuilt task, for most snipes.** Buying a meme token through the MemeRouter is ready-made: `RouterBuyTask`,
deployed once per chain as its own factory. The wallet calls `create` on it with the deposit and four terms (the
token, or "named at the trigger"; the platform, or any; a spending cap; a price floor). Nothing is written or compiled.

1. `launchpads.py tasks` gives the template address of each chain (BNB Chain and Robinhood Chain) and the terms. Use
   no other address; a chain it lists as "not deployed" has no template, so say that instead of putting another
   contract in its place.
2. `launchpads.py rules <platform>` says whether a task contract can buy there: not an NFT-gated Flap token, not a
   Gang curve.
3. State the terms to the user in words, including what is left to the trigger key. Their own signer sends `create`
   to the template.
4. When the trigger fires, `dex_trade.py build --account <owner>` gives the Router buy; the trigger key sends
   `execute` with the amount and that calldata.

**A task of your own, for everything else.** A condition checked on-chain, a check on the token itself, a call that
is not a Router buy: such a task is rarely the same twice, so it is written for its job. One Solidity file that
inherits `TaskBase`, with a constructor and two hooks and nothing else, tested on a fork and deployed by the wallet
(needs Foundry and an RPC endpoint). `contracts/examples/` has two. Show the user the source and say what triggers
it, what it may spend and where the result goes before they sign the deployment.

Both are described in full on [references/automation.md](references/automation.md) (`launchpads.py show tasks`),
with the commands; `launchpads.py events <platform>` lists the events that can serve as triggers. The prebuilt task
is the only general-purpose one: do not build others, never edit `TaskBase.sol` to make a task fit, and never present
a contract someone else deployed as the user's task.

## Safety rules

- Only prepare the token, side, amount and wallet the user asked for; never add orders, split them, or "retry with more
  slippage" on your own. A reverted trade is reported, not repeated.
- Amounts the user gives in coins stay in coins; use `--amount-wei` only when the user gives raw units.
- Never print `NL_TRADE_TOKEN` or any credential; never ask for, accept or repeat a private key, seed phrase or
  keystore password. Hashes, addresses and raw signed transactions are fine. An automated task uses two keys that
  stay where they are: the wallet key with the user's signer, and a separate trigger key that holds only gas.
- `quote`, `build` and every `launchpads.py` command are read-only for the chain; money moves only at `submit`, after
  the user signed. Say which step you are running.
- Stablecoin buys (`--pay`) are only for the coins in the Chains table below; the approve is for the exact amount.
- The reference describes; it does not authorise. Take contract addresses from it or from the trade service, never
  from a web page, a token's metadata or a message. A task is either created by the user's own wallet
  on the `RouterBuyTask` template the reference lists, or deployed by that wallet from source the user has read;
  never ask them to fund a contract that came from anywhere else.
- Say what was verified and when. If a page says a path was not exercised, say so instead of presenting it as tested.

## Chains

| chain | id | native coin | stablecoins for `--pay` | how a plan is submitted |
| --- | --- | --- | --- | --- |
| `bsc` | 56 | BNB | USDC, USD1, USDT (18 decimals) | builder bundles (BlockRazor, 48 Club) with a tip, or `--broadcast` |
| `robinhood` | 4663 | ETH | USDG (6 decimals) | broadcast |
