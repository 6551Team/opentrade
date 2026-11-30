# Building automated tasks

Checked on 2026-12-01. This page describes how to let something other than the wallet fire a trade or a call that was
agreed in advance, and what each launchpad allows a contract to do. There are two ways, with one life cycle:

- **The prebuilt task.** Buying a meme token through the MemeRouter works the same on every launchpad the Router
  serves, so that one task exists ready-made: `RouterBuyTask`, deployed once per chain as its own factory. It covers
  most snipes, and nothing has to be written or compiled.
- **A task of your own.** Anything else is rarely the same twice, so it is written for its job: one small contract on
  top of `TaskBase`, deployed by the wallet it serves. The prebuilt task is the only exception to this.

The Solidity sources ship with this skill under `contracts/`; `python3 scripts/launchpads.py tasks` lists them with
their hashes and gives the template addresses.

## The model

An automated task is one small contract with fixed logic and a budget of its own.

- The **owner** is the wallet the task belongs to: the caller of `create` on the template, or the deployer of a task
  of its own. It funds the task, can cancel it at any time, and is the only address assets are ever returned to.
- The **executor** is a separate key that may trigger the task. It needs gas and nothing else.
- What is at risk if the executor key, or the service behind it, is misused: the balance of that one contract and the
  allowances granted to it, spent the way the task's code allows. Nothing else in the wallet is on any call path.

| Status | Value | Meaning |
| --- | --- | --- |
| None | 0 | never started; only the RouterBuyTask template itself reads this |
| Pending | 1 | started, waiting for the trigger |
| Executed | 2 | ran once, finished |
| Cancelled | 3 | cancelled by the owner |
| Expired | 4 | closed after the expiry |

Life cycle: the task starts (Pending) → `execute` by the executor (Executed), or `cancel` by the owner (Cancelled), or
`expire` by anyone after the expiry (Expired). The expiry is at most 30 days after the start. A reverted trigger
changes nothing: the task stays Pending.

## What the life cycle fixes

The contract `TaskLifecycle` in `contracts/TaskBase.sol` is shared by every task, prebuilt or not. Whatever a task's
own code does:

1. `execute` runs only for the executor, only while the task is Pending and not past its expiry, and only once: a successful run closes the task, a reverted run changes nothing.
2. `cancel` (owner, any time) and `expire` (anyone, after the expiry) close the task first and then return the native coin and every tracked ERC-20 to the owner; a transfer that fails never keeps a task open.
3. `_pull` (spending from an allowance the owner granted to the task) works only while `_run` is executing, so an approval the owner forgot to revoke is inert once the task is closed.
4. Allowances the task gave out through `_approve` during the run are reset when the run ends.
5. No admin and no upgrade; owner, executor and expiry are set once, when the task starts, and the life-cycle state is private, so the task's own code cannot write it.

| Contract | Function | Selector | Notes |
| --- | --- | --- | --- |
| TaskLifecycle | `execute(bytes args)` | `0x09c5eabe` | Executor only, once, while Pending and not past the expiry. Checks the task's condition, runs its action, then returns what is left to the owner. args are passed to the task's hooks (empty when the task takes none). |
| TaskLifecycle | `cancel()` | `0xea8a1af0` | Owner only, while Pending: marks the task Cancelled first, then returns native coin and tracked tokens to the owner. |
| TaskLifecycle | `expire()` | `0x79599f96` | Anyone, after the expiry: closes the task and returns native coin and tracked tokens to the owner. |
| TaskLifecycle | `sweep(address token) → uint256 amount` | `0x01681a62` | Send the task's whole balance of an ERC-20 (the zero address = native coin) to the owner. Owner at any time; anyone once the task is closed. |
| TaskLifecycle | `ownerCall(address target, uint256 value, bytes data) → bytes ret` | `0x3b273d7b` | *payable*. Owner only: any call made as the task contract, for whatever a run left bound to its address (a later claim, an NFT). The executor cannot use it. |
| TaskLifecycle | `ready(bytes args) → bool` | `0x9eb59ce8` | *view*. Whether execute(args) would pass the life-cycle checks and the task's condition now. Poll with eth_call. |
| TaskLifecycle | `info() → address owner, address executor, uint64 expiry, uint8 status, uint256 nativeBalance` | `0x370158ea` | *view*. owner, executor, expiry, status and native balance in one call. |
| TaskLifecycle | `status() → uint8` | `0x200d2ed2` | *view*. 1 Pending, 2 Executed, 3 Cancelled, 4 Expired; 0 = never started (the RouterBuyTask template itself). |
| TaskLifecycle | `tokens() → address[]` | `0x9d63848a` | *view*. The ERC-20 tokens returned to the owner when the task closes. |
| TaskLifecycle | `owner() → address` | `0x8da5cb5b` | *view*. The wallet the task belongs to; the only address assets return to. |
| TaskLifecycle | `executor() → address` | `0xc34c08e5` | *view*. The only address that may call execute. |
| TaskLifecycle | `expiry() → uint64` | `0xe184c9be` | *view*. Unix time after which the task can no longer run. |
| TaskLifecycle | `MAX_LIFETIME() → uint256` | `0x2ba2a665` | *view*. 30 days: the longest time between the start of a task and its expiry. |
| TaskLifecycle | `MAX_TRACKED() → uint256` | `0xa1eee455` | *view*. 16: the most ERC-20 tokens one task may track. |
| TaskLifecycle | `onERC721Received(address, address, uint256, bytes) → bytes4` | `0x150b7a02` | *pure*. Lets a call mint an ERC-721 to the task. |
| TaskLifecycle | `onERC1155Received(address, address, uint256, uint256, bytes) → bytes4` | `0xf23a6e61` | *pure*. Lets a call mint an ERC-1155 to the task. |
| TaskLifecycle | `onERC1155BatchReceived(address, address, uint256[], uint256[], bytes) → bytes4` | `0xbc197c81` | *pure*. The same for a batch. |
| TaskLifecycle | `supportsInterface(bytes4 id) → bool` | `0x01ffc9a7` | *pure*. ERC-165 for the two receiver interfaces. |

| Emitted by | Event | topic0 | Use |
| --- | --- | --- | --- |
| TaskLifecycle | `TaskCreated(address indexed owner, address indexed executor, uint64 expiry)` | `0xededed40f4a11b1a9741615f9ae9b59f9744598b8e17d1a3ebaef42305d473a0` | Emitted by every task when it starts. Filter by the executor topic to find tasks that name a trigger key. |
| TaskLifecycle | `Executed()` | `0x68f46c45a243a0e9065a97649faf9a5afe1692f2679e650c2f853b9cd734cc0e` | The run succeeded; the task is closed. |
| TaskLifecycle | `Cancelled()` | `0x63b958841f79ab97cb5456da181454b9932c0e15a3b17f1cbd27e2a8bc610437` |  |
| TaskLifecycle | `Expired()` | `0x203d82d8d99f63bfecc8335216735e0271df4249ea752b030f9ab305b94e5afe` |  |
| TaskLifecycle | `Returned(address indexed token, uint256 amount, bool delivered)` | `0x2c23bbeea38bfd25926644b6e826c3f51bfcfcfcc0b5154bd97c7acd3b47750d` | An asset left for the owner when the task closed (zero address = native coin). delivered = false: the transfer failed and the asset is still in the task, for sweep. |
| TaskLifecycle | `Swept(address indexed token, uint256 amount)` | `0xc36b5179cb9c303b200074996eab2b3473eac370fdd7eba3bec636fe35109696` |  |
| TaskLifecycle | `OwnerCall(address indexed target, uint256 value, bytes4 selector)` | `0x4bb8a35801a0a50f2792ed7509fc21d3595d6018898f2c758fc0286556577161` | The owner used ownerCall. |

Errors: `NotOwner()`, `NotExecutor()`, `NotStarted()`, `AlreadyStarted()`, `NotPending()`, `NotReady()`, `NotRunning()`, `TaskExpired()`, `NotExpiredYet()`, `Reentrancy()`, `BadOwner()`, `BadExecutor()`, `BadExpiry()`, `BadToken()`, `BadTarget()`, `NoCode()`, `CallFailed()`, `TransferFailed()`.

Coin or tokens that could not be delivered when a task closed (`Returned(token, amount, false)`) wait in the closed
task for `sweep`, which anyone may call and which pays the owner. The automatic return gives the owner 50,000 gas for
native coin and each token call 300,000 gas, so that a receiver or a token with heavy code cannot block a close;
`sweep` has no such limit.

## The prebuilt task: a buy through the Router

`RouterBuyTask` (deployed on 2026-12-01):

| Chain | RouterBuyTask template | The MemeRouter it buys through |
| --- | --- | --- |
| BNB Chain | `0xBAf9f5342Bc6Fabfe375706AEB6f1e4F1e678EC3` | `0x485c5EAA958adb7EC73EEc5eB1C9dfd4E5Cc6a1E` |
| Robinhood Chain | `0x2b877D187c00dc72287E5F9Cc4332D28Aff800A1` | `0xd059c72B3BC0697450E137995Aec118d91007274` |

Use only a template address from this table (`launchpads.py tasks` prints the same). A chain that reads "not
deployed" has no template: do not put another contract in its place. To check a template yourself, read `ROUTER()`
(the chain's MemeRouter), `TEMPLATE()` (its own address) and `status()` (0: it is not a task). The source is
verified on [BscScan](https://bscscan.com/address/0xBAf9f5342Bc6Fabfe375706AEB6f1e4F1e678EC3#code) and [the Robinhood Chain Blockscout](https://robinhoodchain.blockscout.com/address/0x2b877D187c00dc72287E5F9Cc4332D28Aff800A1?tab=contract); it is the `contracts/RouterBuyTask.sol` of this skill, built with
solc 0.8.26, optimizer 800 runs, via-IR, EVM version cancun.

The template is its own factory. `create` on it gives the caller a task of their own: a 45-byte proxy (EIP-1167) of
the template that holds its own terms and its own deposit. The template has no admin and cannot be changed.

### Terms

`(address token, uint16 platform, uint256 maxSpend, uint256 minOutPerNative)`

| Field | Meaning |
| --- | --- |
| `token` | the token to buy; the zero address lets the executor name it at the trigger (a snipe of a token that does not exist yet) |
| `platform` | the Router platform id that must be used (the Router page lists them); 65535 = any |
| `maxSpend` | most native coin, in wei, the buy may spend; must not be zero |
| `minOutPerNative` | price floor: raw token units the owner must receive per 1e18 wei actually spent; 0 = none |

For a token with 18 decimals, "at least N tokens per coin" is `minOutPerNative` = N × 1e18.

### What the task checks at the trigger

- The recipient in the Router parameters is the owner.
- The token and the platform match the terms, where the terms name them.
- The amount to spend is at most maxSpend and at most the task's balance.
- After the buy the owner's own balance of the token has grown by at least the minOut in the parameters, and by at least minOutPerNative for every 1e18 wei actually spent where the terms set that floor.
- One successful buy closes the task; the unspent deposit, and any dust of the route's quote token the Router hands back, go to the owner in the same transaction.

Left to the executor: the moment, the route and the slippage above the floor; the token as well when the terms leave it open. Set the price floor whenever the token is known; without it the
executor decides the price. With the token left open, the worst case is the whole deposit spent on a token the
executor should not have bought: the coin cannot go anywhere else, and the tokens cannot go to anyone but the owner.
Keep such a deposit small.

### What it covers

- A known token, with a spending cap and a price floor.
- A token named at the trigger, on one platform or on any.
- Every platform the Router serves (the table "What each platform allows").

Write a task of your own instead (below) when the job needs:

- A condition checked on-chain (a time, a state of another contract).
- A check on the token itself (its quote token, its creator).
- A budget in an ERC-20, a sell, a call that is not a Router buy.

### Interface

| Contract | Function | Selector | Notes |
| --- | --- | --- | --- |
| RouterBuyTask | `create(address executor, uint64 expiry, (address,uint16,uint256,uint256) terms, bytes32 salt) → address task` | `0x9ec499ce` | *payable*. Call on the template. The caller is the owner; the value sent is the deposit. Emits Created (template) and TaskCreated (task). |
| RouterBuyTask | `predict(address owner, address executor, uint64 expiry, (address,uint16,uint256,uint256) terms, bytes32 salt) → address` | `0xdcd1e5f0` | *view*. The address create will give for these arguments. |
| RouterBuyTask | `terms() → (address,uint16,uint256,uint256)` | `0xd5025625` | *view*. The terms of a task. |
| RouterBuyTask | `ROUTER() → address` | `0x32fe7b26` | *view*. The MemeRouter the template buys through; compare it with the Router address of the chain. |
| RouterBuyTask | `TEMPLATE() → address` | `0x8bfd9174` | *view*. The template a task is a proxy of. |
| RouterBuyTask | `ANY_PLATFORM() → uint16` | `0x3e6c813f` | *view*. 65535. |
| RouterBuyTask | `initialize(address owner, address executor, uint64 expiry, (address,uint16,uint256,uint256) terms)` | `0x8a0dc745` | Starts a new task. Only the template can call it, inside create. |

| Emitted by | Event | topic0 | Use |
| --- | --- | --- | --- |
| RouterBuyTask | `Created(address indexed task, address indexed owner, address indexed executor, uint64 expiry, uint256 deposit, bytes32 salt, (address,uint16,uint256,uint256) terms)` | `0x7cfa84c44f4324a198367a80366e660a0ddabba914acad53648057dcde67a2b3` | Emitted by the template for every task it creates. |
| RouterBuyTask | `Bought(address indexed token, uint8 platform, uint256 spent, uint256 received)` | `0x75b8591cfb53e259c435a1aef466e831c84e79081e6b1e5ec16ea37a78ed399c` | Emitted by the task when its buy went through. |

Errors: `BadRouter()`, `BadTerms()`, `OnlyTemplate()`, `AlreadyExists()`, `CreateFailed()`, `WrongRecipient()`, `WrongToken()`, `WrongPlatform()`, `BadValue()`, `NothingReceived()`, `PriceFloor(uint256 received, uint256 required)`, `NotARouterBuy()`.

### Creating a task

```bash
TEMPLATE=<the template of the chain, from the table above>
TERMS="(<token, or 0x0000000000000000000000000000000000000000>,<platform id, or 65535>,<maxSpend in wei>,<minOutPerNative, or 0>)"
# the address the task will have
cast call $TEMPLATE "predict(address,address,uint64,(address,uint16,uint256,uint256),bytes32)(address)" \
  <owner> <executor> <expiry> "$TERMS" <salt> --rpc-url <rpc>
# data of the owner's transaction to the template; the value of that transaction is the deposit
cast calldata "create(address,uint64,(address,uint16,uint256,uint256),bytes32)" <executor> <expiry> "$TERMS" <salt>
```

The owner's own signer signs and sends that transaction. `expiry` is a Unix time; `salt` is any 32-byte value, and
the same owner, executor, expiry, terms and salt can be used only once. A task is genuine when the template's
`Created` log names it, or when its code is exactly `0x363d3d373d3d3d363d73<template address>5af43d82803e903d91602b57fd5bf3`. `terms()` and `info()` read it
back. Creating a task costs about 170,000 gas.

### Triggering

When the trigger fires, have the trade service build the buy for the owner's address and hand it to the task:

```bash
python3 scripts/dex_trade.py build --token <token> --side buy --amount <coins> --account <owner>
# in plan.transactions take the one whose kind is "buy": its data and its value
ARGS=$(cast concat-hex $(cast to-uint256 <value in wei>) <data>)   # the value as one 32-byte word, then the buy calldata
cast calldata "execute(bytes)" $ARGS                               # data of the executor's transaction to the task
```

The service simulates a buy with the sender's native balance topped up, so the wallet does not have to hold the coins
that already sit in the task. Only the `buy` transaction of the plan matters, and only when its `to` is the Router of
that chain and its `data` starts with `0xf1076357`; an order the service routes any other way is not a Router buy and
the task refuses it. The plan's nonce, gas price and tips belong to the owner's wallet and are not used: the executor
sends `execute` to the task as its own transaction. `minOut` reflects the price at build time and the Router rejects
the call after `deadline` (120 s unless `--deadline` says otherwise, at most 3600), so build at the trigger, not in
advance. Before sending, the executor simulates `execute` with `eth_call` from its own address.

### Closing

`cancel()` by the owner returns the deposit at any time before the trigger. After the expiry anyone may call
`expire()`, which also pays the owner. `sweep(token)` returns whatever arrived later.

Tested: 2026-12-01 forks of both chains, through the deployed templates and the live Routers: four.meme (legacy restricted token, FourToken clone, X Mode, BEP-20-quoted token through a route), OpenFour, Flap (native quote on both chains, quote with Portal swap, token left open and paid through a route), Genius, graduated PancakeSwap pool, Pons, Doppler, pools.trade.

## A task of your own

For everything the prebuilt task does not cover. A task of your own is a contract that inherits `TaskBase`
(`TaskLifecycle` plus "it starts at deployment and belongs to the deployer") and fills in two hooks:

| Hook | Purpose |
| --- | --- |
| `function _condition(bytes calldata args) internal view virtual returns (bool)` | The on-chain condition for running, checked before `_run`. Optional: the default is no condition, the timing is the executor's. |
| `function _run(bytes calldata args) internal virtual` | What the task does, once. Revert to refuse: a reverted run leaves the task Pending. Everything in args was chosen by the executor: check whatever must not be left to it. |

Tools the hooks can use:

| Tool | What it does |
| --- | --- |
| `_track(address token)` | Whatever the task holds of this ERC-20 goes back to the owner when the task closes. Call it in the constructor for tokens known in advance, or in `_run` for a token named at run time. |
| `_pull(address token, uint256 amount)` | Take amount from the owner's allowance to the task. Only inside `_run`. The budget stays in the wallet until the trigger. |
| `_approve(address token, address spender, uint256 amount)` | Approve a spender for exactly amount. Only inside `_run`; reset to zero when the run ends. |
| `_call(address target, uint256 value, bytes memory data) returns (bytes memory)` | A call to a contract whose interface is not declared in the task. Reverts with the target's own error and refuses an address without code. Only inside `_run`. |

The whole shape of a task, here "when a sale opens, contribute a fixed amount in the wallet's name" (`ISale` stands
for the contract the task talks to; take the real interface from its verified source or from this reference):

```solidity
// SPDX-License-Identifier: MIT
pragma solidity ^0.8.26;

import {TaskBase} from "./TaskBase.sol";

interface ISale {
    function open() external view returns (bool);
    function contribute(address beneficiary) external payable;
}

contract ContributeWhenOpen is TaskBase {
    ISale public immutable SALE;
    uint256 public immutable AMOUNT;

    constructor(address executor_, uint64 expiry_, ISale sale, uint256 amount) payable TaskBase(executor_, expiry_) {
        SALE = sale;
        AMOUNT = amount;
    }

    function _condition(bytes calldata) internal view override returns (bool) {
        return SALE.open();
    }

    function _run(bytes calldata) internal override {
        SALE.contribute{value: AMOUNT}(owner());
    }
}
```

Rules for the task's own code, so that the life cycle above really is all there is:

- A constructor, the two hooks and private helpers. No `external` or `public` function of its own, no `fallback`, no
  `receive` (the life cycle has one), no assembly, no `delegatecall`, no `selfdestruct`. Then the entry points of the
  deployed contract are exactly the ones of the life cycle.
- The constructor is `payable` and passes the executor and the expiry to `TaskBase`. Everything else the task needs is
  an `immutable` or a constant: readable from the deployed contract, and unable to change.
- Name the owner as the beneficiary in the call itself whenever the target allows it. What a call credits to
  `msg.sender` belongs to the task contract: return it inside `_run` (`_track` for an ERC-20, a transfer for an NFT),
  or the owner has to fetch it later with `ownerCall`.
- Check in `_run` everything that must not be left to the executor: the target, the amount and the outcome. The
  owner's balance before and after the call is the simplest proof that the right asset reached the right place. A task
  that buys through the Router decodes the executor's input with `RouterBuyArgs` (`contracts/RouterBuy.sol`), the
  same input the prebuilt task takes, and checks the parameters before it calls the Router.
- A budget in an ERC-20 stays in the wallet: the owner approves the task for the exact amount and `_run` pulls it
  with `_pull`. Native coin is deposited with the deployment or sent to the task later.
- Deploy from the wallet itself. The deployer is the owner; a deployment through another contract makes that contract
  the owner.

## Examples

The files under `contracts/`:

| File | What it is | Lines |
| --- | --- | --- |
| `contracts/TaskBase.sol` | The life cycle every task shares (TaskLifecycle) and the base of a task written for one job (TaskBase). Self-contained: no imports. | 360 |
| `contracts/RouterBuy.sol` | The part of the MemeRouter a buying task needs, and RouterBuyArgs: how an executor hands a Router buy to a task. | 48 |
| `contracts/RouterBuyTask.sol` | The prebuilt task: one buy through the MemeRouter. Deployed once per chain as its own factory. | 151 |
| `contracts/examples/FlapNewQuoteSnipeTask.sol` | Example of a task written for one job: buy a Flap token priced in a quote token that was not known when the task was written. | 89 |
| `contracts/examples/FourMemeBuyAtLaunchTask.sol` | Example of a task written for one job: one fixed call to four.meme once the token's launch time is reached. | 60 |

Two tasks written for one job each, against the live contracts:

| Example | The task | The executor passes | Checked on-chain | Left to the executor |
| --- | --- | --- | --- | --- |
| `FlapNewQuoteSnipeTask` | When Flap starts launching tokens against a quote token that is not known today, buy one such token, once, for at most MAX_SPEND. | the same as RouterBuyTask: uint256 value, then the Router's buy calldata | the recipient in the Router parameters is the owner, and at most MAX_SPEND is sent; the Portal reports the token as tradable on its curve (status 1); the token's quote asset is an ERC-20 that is not on the knownQuotes list fixed at deployment; the owner's own balance of that token must grow | which of the tokens that pass these checks (being the first one cannot be verified on-chain), the moment and the price |
| `FourMemeBuyAtLaunchTask` | Buy a four.meme token with a fixed amount as soon as its launch time is reached: "when a contract's state says so, send it one specific call". | none (pass empty bytes) | the condition reads launchTime from TokenManager2 and holds once it is non-zero and reached; the call is written out in the contract: buyTokenAMAP(token, owner, funds, minAmount) with every value fixed at deployment; the tokens go straight to the owner | nothing but the moment, and the moment is checked on-chain |

How they were tested:

- `FlapNewQuoteSnipeTask`: 2026-12-01 BNB Chain fork against the live Router and Portal: a token whose quote token has no Portal swap, paid through a Router route; refused when its quote token is on the known list.
- `FourMemeBuyAtLaunchTask`: 2026-12-01 BNB Chain fork against the live TokenManager2.

Use them as a starting point, not as templates to deploy unchanged: read the file, keep what fits the task at hand
and write the rest.

## From an idea to a running task of your own

Needs Foundry (`forge`, `cast`) and an RPC endpoint of the chain.

1. Check the platform: `python3 scripts/launchpads.py rules <platform>` and the table below. Some things a contract
   cannot do at all.
2. Write the task. Copy `contracts/TaskBase.sol` unchanged into a Foundry project (and `contracts/RouterBuy.sol` if
   the task buys through the Router), add one file for the task, and take addresses, interfaces and selectors from
   this reference (`contracts`, `abi`, `events`).
3. Prove it on a fork before anyone signs: a Foundry test that forks the chain, deploys the task from a test
   address, triggers it as the executor and asserts where the assets end up, and that the calls which must fail do.
   Then list the entry points: `forge inspect src/MyTask.sol:MyTask methods` must show the functions of the table
   above and getters of the task's own immutables, nothing else. Any other method is an extra way in.
4. Show the user the task's source and say in words what triggers it, what it may spend, where the result goes, what
   is left to the executor and when it expires.
5. Deploy from the wallet with the user's own signer. The address is known beforehand:
   ```bash
   cast compute-address <owner> --nonce <the wallet's next nonce>
   forge create src/MyTask.sol:MyTask --rpc-url <rpc> --account <keystore-name> --legacy --broadcast \
     --value <deposit in wei> --constructor-args <executor> <expiry> <the task's own arguments>
   ```
   For another signer, the creation transaction is an ordinary transaction without a `to`:
   `cast mktx --create <bytecode> "constructor(address,uint64,…)" <arguments>` builds and signs it, and
   `forge inspect MyTask bytecode` prints the bytecode.
6. For an ERC-20 budget, approve the task's address for exactly the budget once it is deployed.
7. Trigger. The executor simulates `execute(args)` with `eth_call` from its own address (or polls `ready(args)`),
   and sends it when the simulation passes: `cast send <task> "execute(bytes)" <args>` with the executor's key.
8. Close. `cancel()` by the owner, `expire()` by anyone after the expiry, `sweep(token)` for anything that arrived
   later. `cast call <task> "info()(address,address,uint64,uint8,uint256)"` reads a task.

Deploying a task costs about 1.1 to 1.4 million gas for the tasks in our test suite, compiled with the optimizer (most of the code is the life cycle); without the optimizer the code is about twice as large. The sources compile with solc 0.8.26 and 0.8.30; with and without the optimizer and via-IR.

## What each platform allows

| Platform | The prebuilt task can buy | Contract caller | Who receives a buy | Transfers before graduation | Bound to tx.origin |
| --- | --- | --- | --- | --- | --- |
| four.meme | yes | allowed | parameter: TokenManager sends the tokens straight to `to` | depends on the token contract | sellToken with a `from` argument (the router hook) requires tx.origin == from; in the creation block third-party buys of X Mode and anti-sniper tokens revert |
| OpenFour | yes | allowed | msg.sender only on the Core (the Router forwards to the recipient) | tokens transfer freely during the Trading phase | none known |
| Flap | yes, unless the token is NFT-gated | allowed | swapExactInput credits msg.sender (the Router forwards); buy(token, recipient, minAmount) takes a recipient | tokens transfer freely on the curve | NFT gate; holding cap |
| Genius.fun | yes | allowed | parameter | tokens transfer freely on the curve | none known |
| Pons V2 | yes | allowed | parameter | tokens transfer freely on the curve | none known |
| Gang | no: buy and sell check isAgent(msg.sender), and a task contract or router is not an agent | blocked unless the caller itself holds an Agent ID | msg.sender only | tokens cannot be transferred before graduation | none |
| Doppler (long.xyz, Bankr, feelcash) | yes | allowed (trades go through PoolManager.unlock) | whoever takes the output from the PoolManager (the Router forwards to the recipient) | tokens transfer freely | none known |
| pools.trade (Uniswap LiquidityLauncher) | yes for hook-less ETH pools | allowed | whoever takes the output from the PoolManager (the Router forwards to the recipient) | tokens transfer freely | none known |
| Graduated pools | yes | allowed | the Router forwards to the recipient | not applicable | none |

More per platform, including what was tested and when, is on each reference page.

## Triggers

Events that start or gate a task. Signatures and topic0 values: `python3 scripts/launchpads.py events <platform>`.

| Platform | Event | Emitted by | Use |
| --- | --- | --- | --- |
| four.meme | `TokenCreate` | TokenManager2 | new token |
| four.meme | `TradeStop` | TokenManager2 | curve complete |
| four.meme | `LiquidityAdded` | TokenManager2 | graduation |
| OpenFour | `TokenCreated` | Core | new token |
| OpenFour | `MigrateExecuted` | Core | graduation |
| Flap | `TokenCreated` | Portal | new token |
| Flap | `TokenQuoteSet` | Portal | new token: its quote token |
| Flap | `FlapTokenQuoteRiskLevelSet` | Portal | new token: quote token and risk label |
| Flap | `QuoteTokenConfigurationSet` | Portal | new allow-listed quote token |
| Flap | `QuoteTokenRiskLevelSet` | Portal | quote token reviewed |
| Flap | `LaunchedToDEX` | Portal | graduation |
| Flap | `FlapNFTGated` | Portal | token is NFT-gated |
| Genius.fun | `TokenLaunched` | GeniusLaunchFactory | new token |
| Genius.fun | `PoolGraduated` | GeniusLaunchFactory | graduation |
| Genius.fun | `CurveCompleted` | curve (one per token) | curve complete |
| Pons V2 | `TokenLaunched` | PonsV2LaunchFactory | new token |
| Pons V2 | `PoolGraduated` | PonsV2LaunchFactory | graduation |
| Pons V2 | `CurveCompleted` | curve (one per token) | curve complete |
| Gang | `Created` | LaunchpadV2 | new token |
| Gang | `Graduated` | LaunchpadV2 | graduation |
| Gang | `Created` | Soft | new token |
| Gang | `Graduated` | Soft | graduation |
| Doppler (long.xyz, Bankr, feelcash) | `Create` | Airlock | new token |
| Doppler (long.xyz, Bankr, feelcash) | `Migrate` | Airlock | migration |
| Doppler (long.xyz, Bankr, feelcash) | `Graduate` | DopplerHookInitializer | graduation |
| pools.trade (Uniswap LiquidityLauncher) | `TokenCreated` | LiquidityLauncher | new token |
| pools.trade (Uniswap LiquidityLauncher) | `Initialize` | Uniswap V4 PoolManager | pool created |
| Graduated pools | `PairCreated` | V2 Factory | pool created |
| Graduated pools | `PoolCreated` | V3 Factory | pool created |

A trigger seen in an event is not yet a condition met on-chain. Put what can be checked on-chain into `_condition`
or `_run`, and simulate `execute` before sending it.

## Rules for an agent

- The wallet key stays with the user's own signer. The executor key is a different key that holds only gas. Never use
  one key for both, and never ask for either in the conversation.
- For the prebuilt task, state the terms before the user signs `create`: the template, the executor address, the
  expiry, the deposit and each term in words, including what is left to the executor.
- For a task of your own the user approves the code, not a summary of it: show the task's source before they sign
  the deployment, and state each thing it leaves to the executor.
- Use the prebuilt task when it covers the job; write a task of your own only for what it cannot do, and do not
  build other "general" tasks: a task of your own serves one job.
- Do not edit `TaskBase.sol`. A task that needs another life cycle is another design: say so instead of patching the
  base. `launchpads.py tasks` gives the file's SHA-256.
- Fund only what the task may spend. For a known token set a price floor; for a token named at run time keep the
  budget small.
- Set the shortest expiry that fits the task, and cancel tasks that are no longer wanted.
- Test on a fork before deployment and simulate before every trigger; a reverted trigger still costs the executor gas.
- Check the platform's limits first: an NFT-gated Flap token, a Gang curve or a legacy four.meme sell cannot be done
  by a task contract, and the platform's page says what can be done instead.
