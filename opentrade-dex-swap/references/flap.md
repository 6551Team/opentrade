# Flap (BNB Chain and Robinhood Chain)

Checked against the chain on 2026-12-01 (BNB Chain Portal implementation v5.27.2). Flap runs every bonding-curve token
inside one Portal contract per chain. A token is priced in the native coin or in a quote token, which can be an
allow-listed asset or, with Flap's authorisation for the launch, any other token, including another Flap token. When
the curve fills, the liquidity moves to a DEX pool.

| | |
| --- | --- |
| Router platform id | 2 on both chains (`extra` empty) |
| Quote asset | native coin (`quoteTokenAddress` = zero address) or any ERC-20 |
| Buy recipient | `swapExactInput` credits `msg.sender`; `buy(token, recipient, minAmount)` takes a recipient |
| Contract callers | allowed |
| Limits bound to `tx.origin` | NFT gate (buys and sells), holding cap (buys) |
| Transfers before graduation | allowed |
| Graduation | `LaunchedToDEX(token, pool, amount, eth)` |

## Contracts

| Chain | Contract | Address | Role |
| --- | --- | --- | --- |
| bsc | Portal | `0xe2cE6ab80874Fa9Fa2aAE65D277Dd6B8e65C9De0` | Create, trade, state, events for every bonding-curve token. Upgradeable proxy. Implementation `0xA2c2a8a883Cc8A96D15837678908C46927797Af9` (v5.27.2 on 2026-12-01). |
| bsc | VaultPortal | `0x90497450f2a706f1951b5bdda52B4E5d16f34C06` | Launch entry for tokens with a vault. |
| bsc | Pool Launch Portal | `0x000042108465206185A077Edc3F3fd2b49060000` | Separate protocol: tokens launched straight into a DEX pool. Not a curve; not covered by the trade service. |
| bsc | Binance Agent ID collection | `0x60B9262456dE011F7d15a54CdD8c48bAaa8B022F` | ERC-721 used as the NFT gate of Agent-ID-gated tokens. |
| bsc | ID Agent curve Factory | `0xC55820f24015bE7c4f18949D9e1363A3609B300e` | Separate Flap app (agent bonding curve): market registry. Buys need an Agent ID; not covered by the trade service or the Router. |
| bsc | ID Agent curve Portal | `0x49387D2E6cbF8FefE856e3FBc3E98a01aC3af062` | Trade entry of the ID Agent curve app. |
| robinhood | Portal | `0x26605f322f7fF986f381bB9A6e3f5DAb0bEaEb09` | Same Portal code line on Robinhood Chain. Upgradeable proxy. Implementation `0x413612ffFCDb22dA15b1d6c542d119B7b75F18C6`. |
| robinhood | VaultPortal | `0xe9F7AB7DE8FB8756acbB6a1cd13316a43308197B` | Launch entry for tokens with a vault. |

The Pool Launch Portal and the ID Agent curve are separate products: the first launches tokens straight into a DEX
pool, the second sells shares of an agent market and needs an Agent ID to buy. Neither is a Portal curve token.

## State

`Portal.getTokenV9Safe(token)` returns everything needed in one call: `status` (0 = Invalid, 1 = Tradable (curve), 2 = InDuel (obsolete), 3 = Killed (obsolete), 4 = DEX (graduated), 5 = Staged (address fixed, not created)), `reserve`,
`circulatingSupply`, `price`, `tokenVersion`, the curve parameters `r`, `h`, `k`, `dexSupplyThresh`,
`quoteTokenAddress`, `nativeToQuoteSwapEnabled`, `buyTaxRate` and `sellTaxRate` (bps), `pool`, `progress`, `dexId`,
`bondingCurveFeeRate`. A token that the Portal does not know returns version 0 with empty reserves.

The curve, in 18-decimal fixed point with `s` the circulating supply and quote amounts scaled to 18 decimals:
`(1e27 + h - s) * (reserve + r) = k`. A buy adds
the quote amount after fee and tax to `reserve` and mints the difference in `s`; a sell does the reverse. The fee is 1%
on the versions we replayed; newer tokens carry their rate in `bondingCurveFeeRate` (bps). Taxes are charged on the
quote amount, not on the tokens received.

## Quote tokens (the "base pool" asset)

A token's quote asset is fixed at creation. Every creation transaction carries `TokenQuoteSet(token, quoteToken)` and
`FlapTokenQuoteRiskLevelSet(token, quoteToken, level)`; `quoteToken` is the zero address for a native-priced token.

- Allow-listed quote tokens: `getQuoteTokenConfiguration(quoteToken)` returns `(enabled, defaultCurve,
  alternativeCurve, nativeToQuoteSwapType, dexId)` with `enabled = 1`. The list changes with
  `QuoteTokenConfigurationSet(quoteToken, config)`.
- Any other token: a launch against it carries a signed authorisation from Flap that fixes the curve from a price
  snapshot. Such quote tokens read all zeros in the configuration and carry a risk label,
  `getQuoteTokenRiskLevel(quoteToken)`: 0 = unverified, 1 = low risk. A reviewer changes it with
  `QuoteTokenRiskLevelSet`. On 2026-12-01 the getter reverted for the allow-listed quote tokens we tried and for the
  native coin; use the configuration getter for those.
- `quoteTokenCreationDisabled(quoteToken)` tells whether new launches against a quote token are switched off.

To notice that a new quote token became usable, watch `QuoteTokenConfigurationSet` for the allow list. For arbitrary
tokens there is no separate announcement: watch `FlapTokenQuoteRiskLevelSet` (the quote token is indexed, so it can be
filtered by topic) for a quote token you have not seen. That log is in the creation transaction of the first token
priced in it, so the first token and the new quote token become known in the same transaction.

## Buying

- Native-priced token, or a quote token with `nativeToQuoteSwapEnabled`: pay the native coin. The Portal converts it to
  the quote token itself. `swapExactInput({inputToken: 0, outputToken: token, inputAmount, minOutputAmount, permitData: ""})`
  with `msg.value = inputAmount`, or `buy(token, recipient, minAmount)`.
- Quote token without the Portal's native swap: pay in the quote token. Approve the Portal and call `swapExactInput`
  with `inputToken = quoteToken`. Through the Router, add a `route` from the wrapped native coin to the quote token
  (one V2 or V3 hop in a pool of the allow-listed factory); the Router then pays the Portal in the quote token. Without
  such a pool there is no single-transaction path from the native coin.
- `quoteExactInput({inputToken, outputToken, inputAmount})` prices any of these; it is not `view`, call it statically.

## Selling

`swapExactInput` with `inputToken = token` and `outputToken = 0` pays the native coin (the Portal converts a quote
token back when its native swap is enabled); `sell(token, amount, minEth)` does the same. Both pull from `msg.sender`.

## Limits enforced on tx.origin

- NFT gate. When `nftGate(token)` is not the zero address, curve buys and sells require
  `nft.balanceOf(tx.origin) >= 1`. On BNB Chain the gate collection of Agent-ID-gated tokens is the Binance Agent ID
  collection. Transfers and trades after graduation are not gated. A trigger key that does not hold the NFT cannot
  trade such a token, whatever contract it calls through.
- Holding cap. `maxBuyPerOrigin(token)` returns the cap in bps of the maximum supply and as an amount (0 = none).
  A curve buy may add at most `cap - balanceOf(tx.origin)`; what exceeds it is refunded, the transaction does not
  revert. `buyQuotaOf(token, origin)` gives the held amount and the remaining allowance. The cap follows the balance of
  `tx.origin`, not of the contract or recipient that ends up with the tokens. On an NFT-gated token it also counts what
  the origin bought net of its sells.

## Functions

| Contract | Function | Selector | Notes |
| --- | --- | --- | --- |
| Portal | `swapExactInput((address,address,uint256,uint256,bytes) params)` | `0xef7ec2e7` | *payable*. Buy: inputToken = 0 (native, msg.value = inputAmount) or the quote token (approve the Portal), outputToken = the token. Sell: inputToken = the token, outputToken = 0. Output goes to msg.sender. permitData empty. |
| Portal | `buy(address token, address recipient, uint256 minAmount) → uint256` | `0x153e66e6` | *payable*. Buy with native coin for `recipient`. |
| Portal | `sell(address token, uint256 amount, uint256 minEth) → uint256` | `0x6a272462` | Sell from msg.sender for native coin. |
| Portal | `quoteExactInput((address,address,uint256) params) → uint256` | `0xfc847c2b` | Not view: call statically. Includes the Portal's native-to-quote conversion. |
| Portal | `getTokenV9Safe(address token) → (uint8,uint256,uint256,uint256,uint8,uint256,uint256,uint256,uint256,address,bool,bytes32,uint256,uint256,address,uint256,uint8,uint8,uint16)` | `0x0b66cff1` | *view*. status, reserve, circulatingSupply, price, tokenVersion, curve r/h/k, dexSupplyThresh, quoteTokenAddress (0 = native), nativeToQuoteSwapEnabled, tax rates, pool, progress, dexId, bondingCurveFeeRate. |
| Portal | `getQuoteTokenConfiguration(address quoteToken) → (uint8,uint8,uint8,uint8,uint8)` | `0x26ef20d5` | *view*. Allow-list entry of a quote token: (enabled, defaultCurve, alternativeCurve, nativeToQuoteSwapType, dexId). All zero for a quote token that is not on the list. |
| Portal | `getQuoteTokenRiskLevel(address quoteToken) → uint8` | `0x7ea80b65` | *view*. Label of a quote token that is not on the allow list: 1 low risk (reviewed), 0 unverified. Reverts for allow-listed quote tokens and for native coin. |
| Portal | `quoteTokenCreationDisabled(address quoteToken) → bool` | `0x80718181` | *view*. True when new launches against this quote token are switched off. |
| Portal | `maxBuyPerOrigin(address token) → uint16, uint256` | `0x4b02c8e9` | *view*. Holding cap of a token: bps of max supply and the absolute amount; 0 = no cap. |
| Portal | `buyQuotaOf(address token, address origin) → uint256, uint256` | `0x929b098c` | *view*. What `origin` holds against the cap and what it may still buy; the second value is 2^256-1 when there is no cap. |
| Portal | `nftGate(address token) → address` | `0x9b95f8dc` | *view*. NFT collection required to trade the token on the curve; zero address = no gate. |
| Portal | `getFeeRate() → uint256 buyFeeRate, uint256 sellFeeRate` | `0x84e5eed0` | *view*. Portal-wide buy and sell fee rates. |

## Events

`TokenCreated`, `TokenBought` and `TokenSold` have no indexed fields: filter by the Portal address and topic0 and
decode the data. The newer events index the token.

| Emitted by | Event | topic0 | Use |
| --- | --- | --- | --- |
| Portal | `TokenCreated(uint256 ts, address creator, uint256 nonce, address token, string name, string symbol, string meta)` | `0x504e7f360b2e5fe33cbaaae4c593bc55305328341bf79009e43e0e3b7f699603` | new token. meta is the IPFS CID of the token profile. |
| Portal | `TokenQuoteSet(address token, address quoteToken)` | `0x3ceb902d3c555c21c3415b6aa839104b18e4825b2f8324011ff979089a507a8c` | new token: its quote token. Emitted in every creation transaction; quoteToken is the zero address for a native-priced token. |
| Portal | `FlapTokenQuoteRiskLevelSet(address indexed token, address indexed quoteToken, uint8 quoteRiskLevel)` | `0x445abee5118663000252294590bf99c9bfff216ed1e0cbf2192f552a5ba94860` | new token: quote token and risk label. Emitted in every creation transaction: the quote token (indexed, zero for native) and its risk label at that moment. |
| Portal | `QuoteTokenConfigurationSet(address quoteToken, (uint8,uint8,uint8,uint8,uint8) config)` | `0x9a1f38e55c729ebf0c45d240a00b09f0a79a715df7cfd6e8942bd3f8da839199` | new allow-listed quote token. A quote token was added to, changed on or removed from the allow list (config.enabled). |
| Portal | `QuoteTokenRiskLevelSet(address indexed quoteToken, uint8 riskLevel)` | `0x4f704528f898e7e3decfa8036fd2305554b508dff7051f3844357f498522d456` | quote token reviewed. A reviewer changed the label of a quote token. |
| Portal | `QuoteTokenCreationDisabledSet(address indexed quoteToken, bool disabled)` | `0xe5b8809453111201d2eac9f84326f432b0227317d947894494170516ed3e68b7` | quote token switched off or on |
| Portal | `FlapQuoteSwapRouteSet(address quoteToken, (uint8,uint8,uint24,int24,address,address)[] hops)` | `0xc4c3a09d1a80d62ff2d83ac3ebcca6f71162204305f6989cacedc298e4779807` | native swap route change. The Portal's native-to-quote route for a quote token was set or cleared (empty hops). |
| Portal | `TokenBought(uint256 ts, address token, address buyer, uint256 amount, uint256 eth, uint256 fee, uint256 postPrice)` | `0xa800a2038683844fac66747f771bfdfae862eb28b16bcfa387afa9fbacce8ff7` | buy. eth is the quote amount paid (not necessarily native coin). |
| Portal | `TokenSold(uint256 ts, address token, address seller, uint256 amount, uint256 eth, uint256 fee, uint256 postPrice)` | `0x03a4693e592f5e75dc7c136acb39b146d2b4966c0e509c34f362dee02b3b861a` | sell |
| Portal | `FlapTokenCirculatingSupplyChanged(address token, uint256 newSupply)` | `0x115c78ad17c4763fb97bca94f3e59dc8cb2e59c9d3862f24a694ec401200f562` | state. Absolute supply after the trade. |
| Portal | `FlapTokenProgressChanged(address token, uint256 newProgress)` | `0x4c35e20d1e9bce377c7d9ec1572d934e46d62961f4da8af5beb8002d5906742d` | progress |
| Portal | `LaunchedToDEX(address token, address pool, uint256 amount, uint256 eth)` | `0x6e4f47630b8745b8cacbd44f42a8a33e7eea7cc08ef22fc7630f4f385784ff7d` | graduation. pool is the DEX pool the liquidity went to. |
| Portal | `FlapTokenMaxBuyPerOriginSet(address indexed token, uint16 bps, uint256 maxBuyAmount)` | `0xafcebb99a3d0047f96f0d1cc8872781aaeef86f4f5e7e1c6a33e5907d6a3ed82` | holding cap set |
| Portal | `FlapBuyQuotaUpdated(address indexed token, address indexed origin, uint256 bought, uint256 remaining)` | `0x6d7a33547efbe801870d2426853a4aa2ae198acb815783fb3fc3d853a944202b` | holding cap usage |
| Portal | `FlapNFTGated(address token, address nft)` | `0x2179156b3d2ade0f0de96eff28a7c29d924002784e113e69108d91a02cbf9098` | token is NFT-gated |
| Portal | `FlapNFTGateUpdated(address token, address oldNft, address newNft)` | `0xef4dac2f9b1190c744c50eaead877aa2f222bafb1ef8bb2c60baed13f4b63cd8` | gate removed. Gates can only be removed. |
| Portal | `FlapTokenStaged(uint256 ts, address creator, address token)` | `0x2bf0a17cc6127084d945eb95a40df6c839234845722b025fdeef767b9464c02d` | token staged. Address fixed before creation. |

## Automation

- The prebuilt `RouterBuyTask` covers all three payment cases above; for the third the trigger supplies the
  route. Read `getTokenV9Safe` first: the status must be 1, and `quoteTokenAddress` and `nativeToQuoteSwapEnabled`
  decide the route.
- Check `nftGate(token)` before arming a task. A gated token cannot be bought by a trigger key without the NFT.
- With a holding cap, size the buy to the cap: the excess comes back as a refund, and the task returns it to the owner.
- For "first token on a new quote token": the trigger is the creation transaction itself, so the token address is known
  only then. The prebuilt task with the token left open and the platform pinned to 2 buys whatever the trigger names.
  `contracts/examples/FlapNewQuoteSnipeTask.sol` is a task written for this job that also checks on-chain: the
  contract asks the Portal whether the token is tradable and priced in a quote token that is not on its list of
  known ones.

## How we know

- 2026-12-01 task contracts on forks against the live Routers: native quote (both chains), quote with Portal swap, and a snipe task: token named at trigger time, its quote token checked against the Portal on-chain and paid through a Router route
- 2026-11-29 relayed origin: buy and custody sell work on both chains
- 2026-09-22 transfers on the curve
- Quote-token classes, the holding cap and the NFT gate were read from the verified Portal source (v5.27.2) and from
  the live getters on both chains on 2026-12-01. The NFT-gate and cap paths were not exercised with a trade.

## Sources

- [Flap developer docs (v2)](https://docs.flap.sh/en/flap/v2/developers)
- [Deployed contract addresses](https://docs.flap.sh/en/flap/v2/developers/deployed-contract-addresses)
- [Agent ID Gate](https://docs.flap.sh/en/flap/v2/developers/bonding-curve/basic-and-mechanism/agent-id-gate)
