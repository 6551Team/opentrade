# NewsLiquid MemeRouter

Checked against the chain on 2026-12-01. The Router is the single contract the trade service builds orders against.
It takes the pay asset, converts it to the platform's quote asset when needed, calls the platform through an executor
and delivers the output to the recipient named in the call.

| Chain | Address | Fee on 2026-12-01 |
| --- | --- | --- |
| BNB Chain | `0x485c5EAA958adb7EC73EEc5eB1C9dfd4E5Cc6a1E` | 0 bps |
| Robinhood Chain | `0xd059c72B3BC0697450E137995Aec118d91007274` | 0 bps |

The fee can change (at most 300 bps): read `feeBps()`. The Router is an upgradeable proxy owned by the operator. A
caller is exposed to it only for the value and allowances of the call it sends: approve the exact amount, never more.

## Platform ids

| Chain | Id | Platform | `extra` |
| --- | --- | --- | --- |
| BNB Chain | 1 | four.meme | empty = TokenManager2 token; abi.encode(uint256(1)) = X Mode buy; abi.encode(uint256(2)) = TokenManager V1 token; for sells add 0x100 to use the TokenManager2 direct-pay hook (tx.origin must be the holder) |
| BNB Chain | 2 | Flap | empty |
| BNB Chain | 3 | Genius.fun | abi.encode(address curve): the token's own curve contract, checked against the factory |
| BNB Chain | 4 | OpenFour | empty |
| BNB Chain | 5 | graduated pool | empty (the route does the swap; SellParams.quote = the token itself, wantBNB = true) |
| Robinhood Chain | 2 | Flap | empty |
| Robinhood Chain | 3 | Pons V2 | abi.encode(address curve) |
| Robinhood Chain | 5 | graduated pool | empty (the route does the swap; SellParams.quote = the token itself, wantBNB = true) |
| Robinhood Chain | 6 | Doppler | empty (pool key read from the initializer) |
| Robinhood Chain | 7 | Pons V2 graduated pool | empty (pool key derived from the factory record) |
| Robinhood Chain | 8 | hook-less V4 pool (pools.trade) | abi.encode(uint24 fee, int24 tickSpacing) of the hook-less pool |

`executors(id)` returns the zero address for a platform that is not available on a chain; `paused(id)` tells whether
the operator paused it.

## Structures

```
struct Hop { uint8 kind; address pool; address tokenIn; address tokenOut; uint24 fee; uint16 inTax; uint16 outTax; }
struct BuyParams { uint8 platform; address token; Hop[] route; uint256 minOut; address recipient; uint256 deadline; bytes extra; }
struct SellParams { uint8 platform; address token; address quote; uint256 amountIn; Hop[] route; uint256 minOut;
                    address recipient; uint256 deadline; bool wantBNB; bytes extra; }
```

- `kind` 0 is a V2 pair, 1 a V3 pool (`fee` is its fee tier). The pool must be the one the allow-listed factory
  returns for the two tokens.
- `route` on a buy starts at the wrapped native coin (or at `tokenIn` for `buyWithToken`) and ends at the platform's
  quote asset; leave it empty when the token is priced in the native coin. A route that ends at the wrapped native
  coin is unwrapped for platforms priced in the native coin.
- `recipient` receives the tokens on every platform. Unspent input is refunded to `msg.sender`.
- `deadline` is a Unix time; the call reverts with `Expired()` after it.

## Functions

| Contract | Function | Selector | Notes |
| --- | --- | --- | --- |
| MemeRouter | `buy((uint8,address,(uint8,address,address,address,uint24,uint16,uint16)[],uint256,address,uint256,bytes) p) → uint256 out` | `0xf1076357` | *payable*. Pay native coin (msg.value). route converts wrapped native to the platform's quote asset when the token is not priced in native coin; output is delivered to p.recipient; unspent input is refunded to msg.sender. |
| MemeRouter | `buyWithToken((uint8,address,(uint8,address,address,address,uint24,uint16,uint16)[],uint256,address,uint256,bytes) p, address tokenIn, uint256 amountIn) → uint256 out` | `0x7ed28015` | Pay an ERC-20 (stablecoin). Approve the Router for exactly amountIn first. |
| MemeRouter | `sell((uint8,address,address,uint256,(uint8,address,address,address,uint24,uint16,uint16)[],uint256,address,uint256,bool,bytes) p) → uint256 out` | `0xd0cd6317` | Custody sells pull the token from msg.sender (approve the Router for exactly amountIn); proceeds go to p.recipient. |
| MemeRouter | `quoteBuy((uint8,address,(uint8,address,address,address,uint24,uint16,uint16)[],uint256,address,uint256,bytes) p)` | `0xdc20b58a` | *payable*. eth_call only: runs the same path as buy and always reverts with QuoteResult(out, quoteSpent). |
| MemeRouter | `quoteSell((uint8,address,address,uint256,(uint8,address,address,address,uint24,uint16,uint16)[],uint256,address,uint256,bool,bytes) p)` | `0x60828d56` | eth_call only: reverts with QuoteResult(out, amountIn). Needs the caller to hold and have approved the tokens. |
| MemeRouter | `executors(uint8 platform) → address` | `0x24974801` | *view*. Executor contract for a platform id; zero = platform not available on this chain. |
| MemeRouter | `feeBps() → uint16` | `0x24a9d853` | *view*. Router fee in basis points, taken from the input on buys and from the proceeds on sells. |
| MemeRouter | `paused(uint8 platform) → bool` | `0x5ac86ab7` | *view*. True when the operator paused a platform. |

## Events and errors

| Emitted by | Event | topic0 | Use |
| --- | --- | --- | --- |
| MemeRouter | `Bought(uint8 indexed platform, address indexed token, address quote, address indexed buyer, address recipient, uint256 bnbIn, uint256 quoteSpent, uint256 out)` | `0x29363b69126c8236a2ddb33c238d947cfa2bd0b55d928a996ccba123d2c9f28f` | buyer = msg.sender of the Router call (the task contract when one is used). |
| MemeRouter | `BoughtWithToken(uint8 indexed platform, address indexed token, address tokenIn, address quote, address indexed buyer, address recipient, uint256 amountIn, uint256 quoteSpent, uint256 out)` | `0x3b848954b26818c3d70694feb713d7bfb51d95d253643362b6e890ad6ee0a2e5` | ERC-20 input buy. |
| MemeRouter | `Sold(uint8 indexed platform, address indexed token, address quote, address indexed seller, address recipient, uint256 tokensIn, uint256 out, bool asBNB)` | `0xf20cad7970060845635c96cdde7863040d57765d88127da49fa4d2b401e51d0c` | out is what the recipient received. |

Errors: `Expired()`, `PlatformPaused()`, `NoExecutor()`, `BadRoute()`, `Slippage(uint256 out, uint256 minOut)`, `ExecFailed(bytes reason)`, `QuoteResult(uint256 out, uint256 spent)`, `NoProceeds()`, `FeeAssetNotAllowed(address token)`. `ExecFailed(bytes)` wraps the platform's own revert data.

## Building parameters

The trade service builds and simulates Router calls: `python3 scripts/dex_trade.py build` returns the transaction with
`to` = the Router and `data` = `buy(BuyParams)` for the wallet given as `--account`, with that wallet as recipient
unless `--recipient` names another address. To build one yourself, take the platform id and `extra` from the table,
read the platform's state as its reference page says, find the route with the factory getters, and set `minOut` from a
`quoteBuy` static call (it reverts with `QuoteResult(out, spent)`).
