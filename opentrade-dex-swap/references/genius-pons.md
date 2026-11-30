# Genius.fun (BNB Chain) and Pons V2 (Robinhood Chain)

Checked against the chain on 2026-12-01. Both run the same curve code: a factory deploys one bonding-curve contract per
token, and trades go to that contract. Genius.fun graduates into a PancakeSwap Infinity pool with its own hook; Pons V2
graduates into a Uniswap V4 pool with the HoodFi hook.

| | Genius.fun | Pons V2 |
| --- | --- | --- |
| Chain | BNB Chain | Robinhood Chain |
| Router platform id | 3 (`extra = abi.encode(address curve)`) | 3 on the curve, 7 for the graduated pool (`extra` empty) |
| Quote asset | BNB or a BEP-20 (stock tokens, USDT) | ETH or a stock token / USDG |
| Buy recipient | a parameter | a parameter |
| Contract callers | allowed | allowed |
| Transfers before graduation | allowed | allowed |
| Graduation | `PoolGraduated`; PancakeSwap Infinity pool | `PoolGraduated`; Uniswap V4 pool with the HoodFi hook |

## Contracts

| Chain | Contract | Address | Role |
| --- | --- | --- | --- |
| bsc | GeniusLaunchFactory | `0x78EAE9537C0ef90DFe9B7ae964682Fe8138afe31` | Factory and registry (first deployment). |
| bsc | GeniusLaunchFactory (second deployment) | `0x37eE8AeE29C5efd3C1A7edA6dF3F510779928a37` | Same code, separate registry; both are live. |
| bsc | GeniusLaunchAndBuy | `0x2EF00378984e84f2DAa08DfB5Fb03bBDE2038ae6` | User-facing create (and first buy) entry of the first deployment. |
| bsc | GeniusLaunchAndBuy (second deployment) | `0xd8b71b46498A36A4607EAb5C735BeE1DAb7F263d` | Same for the second deployment. |

| Chain | Contract | Address | Role |
| --- | --- | --- | --- |
| robinhood | PonsV2LaunchFactory | `0x7eD598BcEf8bd9Edd8C97A195C6d13f40801EC7e` | Factory and registry. |
| robinhood | PonsV2LaunchAndBuy | `0xe33E9E479dF8802cb0866d5d05258bEc4cF62948` | User-facing create and first-buy entry. |
| robinhood | HoodFiMemeHook | `0xE5e702641Ea86F4ae6cC3cDaeD2B886f976Be044` | Hook of every graduated pool; takes its fee and the creator tax from the swap output. |

Find a token's curve with `factory.getLaunchedToken(token)`: the second word of the returned data is the curve address
on both chains (the rest of the record differs between Genius and Pons). On BNB Chain ask both factories.

## State

Read from the token's curve: `getReserves()` (the quote reserve includes the virtual part `phantomQuote`),
`isNativeQuote()` / `pairToken()`, `feeBps()`, `creatorTaxBps()`, `launchedAt()`, `snipeTaxStartBps()`,
`snipeTaxSeconds()`, `readyToGraduate()`, `graduated()`.

Pricing is a constant product on `(quoteReserve, tokenReserve)`. A buy first deducts the fee, the creator tax and the
snipe tax from the quote amount; a sell deducts the fee and the creator tax from the gross proceeds.

- Fee: 2% measured on Genius curves, 1% on Pons curves (`feeBps()`).
- Creator tax: set by the creator within a maximum (`creatorTaxBps()`).
- Snipe tax: starts at `snipeTaxStartBps()` (99% on Pons) at `launchedAt()` and decays to zero within
  `snipeTaxSeconds()` (3 s on Pons). It is assessed on the recipient of the buy; `snipeTaxExempt(address)` lists exempt
  addresses.
- Once `readyToGraduate()` is true the curve has nothing left to sell and `sell` reverts until graduation.

## Buying and selling

- `buy(quoteIn, minTokensOut, recipient)`: native quote with `msg.value = quoteIn`; ERC-20 quote after approving the
  curve. Tokens go to `recipient`.
- `sell(tokensIn, minQuoteOut, recipient)`: pulls the tokens from `msg.sender` (approve the curve) and pays `recipient`.
- For a token priced in a stock token, a Router route converts the wrapped native coin first.
- After graduation: Pons tokens trade in their V4 pool (Router platform 7; the pool key comes from the factory
  record). Graduated Genius tokens sit in PancakeSwap Infinity, which the Router does not route.

## Functions

| Contract | Function | Selector | Notes |
| --- | --- | --- | --- |
| curve (one per token) | `buy(uint256 quoteIn, uint256 minTokensOut, address recipient) → uint256` | `0x59a87bc1` | *payable*. Native quote: msg.value = quoteIn. ERC-20 quote: approve the curve. Tokens go to `recipient`; the snipe tax is assessed on the recipient. |
| curve (one per token) | `sell(uint256 tokensIn, uint256 minQuoteOut, address recipient) → uint256` | `0xd04c6983` | Pulls from msg.sender (approve the curve); proceeds to `recipient`. Reverts once readyToGraduate(). |
| curve (one per token) | `getReserves() → uint256 quoteReserve, uint256 tokenReserve` | `0x0902f1ac` | *view*. quoteReserve includes the virtual part (phantomQuote). |
| curve (one per token) | `isNativeQuote() → bool` | `0xdc08e094` | *view*. |
| curve (one per token) | `pairToken() → address` | `0x3de35b79` | *view*. Quote asset when not native. |
| curve (one per token) | `feeBps() → uint256` | `0x24a9d853` | *view*. |
| curve (one per token) | `creatorTaxBps() → uint256` | `0xc1bb8901` | *view*. |
| curve (one per token) | `snipeTaxStartBps() → uint256` | `0x50e25ac2` | *view*. Start of the decaying snipe tax. |
| curve (one per token) | `snipeTaxSeconds() → uint256` | `0x6783774b` | *view*. Window over which it decays to zero. |
| curve (one per token) | `launchedAt() → uint256` | `0xbf56b371` | *view*. Unix time the window starts. |
| curve (one per token) | `snipeTaxExempt(address) → bool` | `0xd44bdfe7` | *view*. Addresses that never pay the snipe tax. |
| curve (one per token) | `readyToGraduate() → bool` | `0xc68360a5` | *view*. True when nothing is left to sell on the curve: sells are blocked, graduation is next. |
| curve (one per token) | `graduated() → bool` | `0xe7c2b772` | *view*. |
| curve (one per token) | `token() → address` | `0xfc0c546a` | *view*. |
| curve (one per token) | `factory() → address` | `0xc45a0155` | *view*. Check it against the factory list: unrelated contracts emit the same events. |
| PonsV2LaunchFactory | `getLaunchedToken(address token) → (address,address,address,address,address,uint256,uint24,int24,uint16,bool,uint8,uint256,uint256,uint256,bool)` | `0x3cf28b5a` | *view*. Record of a token; word 1 of the return data is the curve address on both layouts. |

## Events

Curve events come from the token's own curve contract, so there is no single address to filter. Other protocols emit
events with the same signatures: accept a curve only when `curve.factory()` is one of the factories above.

| Emitted by | Event | topic0 | Use |
| --- | --- | --- | --- |
| PonsV2LaunchFactory | `TokenLaunched(address indexed token, address indexed curve, address indexed deployer, address pairToken, uint256 launchConfigId, uint256 graduationThreshold)` | `0x8d4aad4953d0ca700d468f3753aa14432d1b35b43ec6409f051fb6aa43a89607` | new token. token, curve and deployer are indexed. |
| PonsV2LaunchFactory | `PoolGraduated(address indexed token, uint256 positionId, uint256 tokenAmount, uint256 pairTokenAmount)` | `0x0a44ef75df69c534f43cd6c1aa3ef8983065fe5fe79ef9e79f6494e6f258c259` | graduation |
| curve (one per token) | `CurveBuy(address indexed buyer, address indexed recipient, uint256 quoteIn, uint256 tokensOut, uint256 fee, uint256 tax)` | `0xec36bf571f136799e8dc0b0b8bea4b04d8bd3d43de838aab0d5fc21d4cbfc455` | buy. Emitted by the token's own curve contract. |
| curve (one per token) | `CurveSell(address indexed seller, address indexed recipient, uint256 tokensIn, uint256 quoteOut, uint256 fee, uint256 tax)` | `0x8113d738abdcb6b38357e9d53a54a7157861a09031b453651f0fe7fe151f59df` | sell |
| curve (one per token) | `CurveCompleted(address recipient, uint256 quoteOut, uint256 tokenOut)` | `0xf8d37a90738ae063b8b8058b66f5880cf3cf7ab0c5d4fa78219696591dfbfb67` | curve complete |

The Genius.fun factories emit the same two factory events.

## Automation

- The snipe tax makes the first seconds expensive and it follows the recipient, so buying through another contract does
  not avoid it. Wait out `snipeTaxSeconds()` or accept the tax; the price floor in the terms of the prebuilt task catches a bad fill.
- There is no single flag for "the snipe tax is over", but both numbers are readable: the trigger waits
  `snipeTaxSeconds()` after `launchedAt()`, and a task can require the same in its condition
  (`block.timestamp >= launchedAt() + snipeTaxSeconds()`; not exercised by us).
- Check `readyToGraduate()` before a sell.

## How we know

- 2026-12-01 a task contract on a Robinhood fork against the live Router
- 2026-11-29 relayed origin: curve and graduated pool, buy and custody sell work
- 2026-12-01 a task contract on a BSC fork against the live Router
- 2026-11-29 relayed origin: buy and custody sell work
- Curve math was replayed against chain history on both chains in 2026-09 with zero deviation.

## Sources

- [Genius.fun](https://genius.fun)
- [Verified source of the factory on BscScan](https://bscscan.com/address/0x78EAE9537C0ef90DFe9B7ae964682Fe8138afe31#code)
- [Verified source of the factory on Robinscan](https://robinscan.io/address/0x7eD598BcEf8bd9Edd8C97A195C6d13f40801EC7e#code)
