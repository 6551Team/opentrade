# four.meme (BNB Chain)

Checked against the chain on 2026-12-01. four.meme runs the bonding curve of every token inside one shared contract,
TokenManager2. A token is priced in BNB or in a BEP-20 (USD1, USDT, stock tokens). When the curve sells out, the raised
funds and the unsold tokens become a PancakeSwap V2 pair and the token trades there.

| | |
| --- | --- |
| Router platform id | 1 (`extra`: empty; `abi.encode(uint256(1))` for an X Mode buy; `abi.encode(uint256(2))` for a TokenManager V1 token) |
| Quote asset | BNB (`quote` = zero address) or a BEP-20 |
| Buy recipient | a parameter (`to`): TokenManager sends the tokens straight to it |
| Contract callers | allowed for buys and for plain sells |
| Transfers before graduation | depend on the token contract, see "Token kinds" |
| Graduation | `LiquidityAdded`, then the PancakeSwap V2 pair of the token and its quote asset (WBNB for BNB) |

## Contracts

| Chain | Contract | Address | Role |
| --- | --- | --- | --- |
| bsc | TokenManager2 | `0x5c952063c7fc8610FFDB798152D69F0B9550762b` | Curve core for every token created since 2024-09: create, buy, sell, state. Upgradeable proxy. |
| bsc | TokenManager | `0xEC4549caDcE5DA21Df6E6422d448034B5233bFbC` | Legacy core for tokens created before 2024-09-05: trade only, BNB only. |
| bsc | TokenManagerHelper3 | `0xF251F83e40a78868FcfA3FA4599Dad6494E46034` | Read helper: which manager and version a token uses, estimates, BNB entry for BEP-20-quoted tokens. Upgradeable proxy. |
| bsc | FourToken implementation | `0x46862924E2A229170ebd065e24A0Da72aF58a986` | Clone target of new classic tokens (verified source: FourToken.sol, Token3.sol). |

## Token kinds

`_mode()` returns 1 on every kind while the token is on the curve, so it does not tell you whether a token can be
transferred. Look at the token contract instead, or simulate a `transfer` from the holder with `eth_call`.

| Kind | How to recognise it | Tax on the curve | Transfers before graduation |
| --- | --- | --- | --- |
| Classic token, FourToken clone (new tokens) | the code is a 45-byte EIP-1167 proxy to the FourToken implementation; it answers `migratedPools(address)` | none | allowed between wallets and contracts; only transfers from or to a flagged pool address revert ("Token: pool transfer blocked before migration"). Amounts are rounded down to a multiple of 1e9 |
| Classic token, legacy contract | a full contract (2.9 KB or 3.8 KB of code in the ones we met); template creator type 0 | none | every transfer reverts with "Token: Transfer is restricted" |
| TaxToken9 (creator type 9) | `feeRateBuy()` / `feeRateSell()` exist; template version 0x24xx | buy and sell tax in percent, taken by TokenManager2 in the quote asset | allowed |
| TaxToken8 (type 8), TaxToken (type 5) | older tax templates (0x20xx, 0x14xx) | type 8: as type 9; type 5: none on the curve | blocked like the legacy classic token |
| X Mode | template bit 16; needs its own buy entry | dynamic fee in the first blocks | the sample we tested is blocked; check the contract |
| TokenManager V1 token | `getTokenInfo(token).version == 1` | none | blocked |

Sample on 2026-12-01: of 14 recently traded curve tokens that the trade service labels `sellVia: hook`, 10 were
FourToken clones and transferred freely; 4 were legacy contracts and refused every transfer. Legacy tokens are the ones
created before the clone implementation and still on the curve. The share moves with what is being traded: a second
sample the same day had two such tokens, both legacy.

## State

- `TokenManagerHelper3.getTokenInfo(token)`: `version` (0 = not a four.meme token, 1 = V1, 2 = TokenManager2), the
  manager, the quote asset, `tradingFeeRate` (100 = 1%), `launchTime`, `offers` / `maxOffers` (tokens left / for sale),
  `funds` / `maxFunds` (raised / target), `liquidityAdded` (graduated).
- `TokenManager2._tokenInfos(token)`: 13 words. Word 2 `template` (bit 16 = X Mode, bits 10-15 = creator type), word 6
  `launchTime` (0 on tokens without a scheduled start), words 10 and 11 `K` and `T`, word 12 the status.
- `TokenManager2._tokenInfoEx1s(token)`: `feeSetting > 0` marks the anti-sniper fee mode, `blockNumber` is the creation block.

The curve is a constant product with virtual reserves: `K = vB * vT / 1e18` is fixed per token, `T` is the current
virtual token reserve, `vB = K * 1e18 / T`. A buy turns `cost = funds / (1 + 1% + tax + extra)` into
`T - K * 1e18 / (vB + cost)` tokens; a sell of `x` tokens yields `gross = vB - K * 1e18 / (T + x)` and pays
`gross * (1 - 1% - sellTax)`. Token amounts are multiples of 1e9.

## Buying

- BNB-quoted token: `buyTokenAMAP(token, to, funds, minAmount)` with `msg.value == funds`.
- BEP-20-quoted token: approve TokenManager2 for the quote asset, same call with `msg.value == 0`; or pay BNB through
  the Router (a route converts WBNB to the quote asset) or through `Helper3.buyWithEth`.
- X Mode token: only `buyToken(bytes args, uint256 flag, bytes signature)` works, with
  `args = abi.encode(origin 0, token, to, 0, 0, funds, minAmount)`; the ordinary entries revert.
- Anti-sniper fee mode and X Mode: in the creation block a third-party buy reverts; in the next five blocks the total
  fee is 0 = third-party buys revert, 1 = 50%, 2 = 25%, 3 = 15%, 4 = 10%, 5 = 5%, 6+ = 1% (base fee).
- The recipient cannot be the zero address or the future pair.

## Selling

Three paths, chosen by what the token allows:

1. Custody (tokens that can move): the holder approves a router, the router takes the tokens and calls
   `sellToken(token, amount)`. The trade service uses this path for TaxToken9.
2. Router hook (works whether or not the token can move): the holder approves TokenManager2 and the router calls
   `sellToken(origin, token, from, amount, minFunds, feeRate, feeRecipient)`. TokenManager2 pulls from `from` and pays
   `from`. It requires `tx.origin == from`, so it fails for contract wallets and for relayed transactions. The trade
   service uses this path for classic tokens, legacy and clone alike.
3. Direct: the holder calls `sellToken(token, amount, minFunds)` itself. It goes by `msg.sender`, so a contract that
   holds the tokens can sell them. `minFunds` is compared with the gross curve amount, before the fee and the tax.

TokenManager V1 has only `saleToken(token, amount)`, without a slippage argument.

## Functions

| Contract | Function | Selector | Notes |
| --- | --- | --- | --- |
| TokenManager2 | `buyTokenAMAP(address token, address to, uint256 funds, uint256 minAmount)` | `0x7f79f6df` | *payable*. Spend `funds` of the quote asset; tokens go to `to`. BNB quote: msg.value = funds. BEP-20 quote: approve TokenManager2, msg.value = 0. |
| TokenManager2 | `buyTokenAMAP(address token, uint256 funds, uint256 minAmount)` | `0x87f27655` | *payable*. Same, tokens to msg.sender. |
| TokenManager2 | `buyTokenAMAP(uint256 origin, address token, uint256 funds, uint256 minAmount)` | `0xedf9e251` | *payable*. Same with an origin tag (0); tokens to msg.sender. |
| TokenManager2 | `buyToken(address token, address to, uint256 amount, uint256 maxFunds)` | `0x7d17ff3d` | *payable*. Buy an exact token amount (multiple of 1e9) for at most maxFunds. |
| TokenManager2 | `buyToken(bytes args, uint256 flag, bytes signature)` | `0x02ff2dcc` | *payable*. X Mode tokens only accept this entry: args = abi.encode(uint256 origin, address token, address to, uint256 amount, uint256 maxFunds, uint256 funds, uint256 minAmount) with origin 0 and amount/maxFunds 0 for a spend-funds buy; flag 0; signature empty. |
| TokenManager2 | `sellToken(address token, uint256 amount)` | `0xf464e7db` | Sell from msg.sender (approve TokenManager2); proceeds in the quote asset to msg.sender. No slippage argument. |
| TokenManager2 | `sellToken(address token, uint256 amount, uint256 minFunds)` | `0x3e11741f` | Same with minFunds, compared with the gross curve amount before fee and tax. |
| TokenManager2 | `sellToken(uint256 origin, address token, address from, uint256 amount, uint256 minFunds, uint256 feeRate, address feeRecipient)` | `0xe63aaf36` | Router hook: pulls from `from` (who approved TokenManager2) and pays `from`; requires tx.origin == from; feeRate (100 = 1%, max 500) of the proceeds goes to feeRecipient. |
| TokenManager2 | `sellToken(uint256 origin, address token, uint256 amount, uint256 minFunds, uint256 feeRate, address feeRecipient)` | `0x06e7b98f` | Sell from msg.sender with a router fee. |
| TokenManager2 | `_tokenInfos(address token) → address base, address quote, uint256 template, uint256 totalSupply, uint256 maxOffers, uint256 maxRaising, uint256 launchTime, uint256 offers, uint256 funds, uint256 lastPrice, uint256 K, uint256 T, uint256 statu` | `0xe684626b` | *view*. Curve state. word 2 template (bit 16 = X Mode, bits 10-15 = creator type), word 6 launchTime (0 when none), words 10-11 K and T (virtual reserves), word 12 status. |
| TokenManager2 | `_tokenInfoEx1s(address token) → uint256 launchFee, uint256 pcFee, uint256 feeSetting, uint256 blockNumber, uint256 extraFee` | `0x9f266331` | *view*. feeSetting > 0 marks anti-sniper fee mode; blockNumber is the creation block. |
| TokenManager | `purchaseTokenAMAP(uint256 origin, address token, address to, uint256 funds, uint256 minAmount)` | `0x230bf0ac` | *payable*. V1 buy with recipient: funds excludes the 1% fee, msg.value = funds x 1.01. |
| TokenManager | `saleToken(address token, uint256 amount)` | `0x9b911b5e` | V1 sell from msg.sender (approve the V1 manager); no slippage argument. |
| TokenManagerHelper3 | `getTokenInfo(address token) → uint256 version, address tokenManager, address quote, uint256 lastPrice, uint256 tradingFeeRate, uint256 minTradingFee, uint256 launchTime, uint256 offers, uint256 maxOffers, uint256 funds, uint256 maxFunds, bool liquidityAdded` | `0x1f69565f` | *view*. version 1 or 2 (0 = not a four.meme token), manager, quote (0 = BNB), fee rate, launchTime, offers/funds progress, liquidityAdded (graduated). |
| TokenManagerHelper3 | `tryBuy(address token, uint256 amount, uint256 funds) → address tokenManager, address quote, uint256 estimatedAmount, uint256 estimatedCost, uint256 estimatedFee, uint256 amountMsgValue, uint256 amountApproval, uint256 amountFunds` | `0xe21b103a` | *view*. Estimate; follows the curve but not the token's own tax, so tax tokens come out too high. |
| TokenManagerHelper3 | `trySell(address token, uint256 amount) → address tokenManager, address quote, uint256 funds, uint256 fee` | `0xc6f43e8c` | *view*. Estimate of the proceeds and fee. |
| TokenManagerHelper3 | `buyWithEth(uint256 origin, address token, address to, uint256 funds, uint256 minAmount)` | `0xc932b37b` | *payable*. BEP-20-quoted tokens: pay BNB, the helper swaps to the quote asset and buys for `to`. |
| token | `_mode() → uint256` | `0xc5c03af3` | *view*. 0 normal, 1 restricted, 2 controlled. 1 before graduation on every kind; what it blocks differs by token contract. |
| token | `migratedPools(address pool) → bool` | `0xabac0589` | *view*. FourToken clones only: pool addresses whose transfers are blocked before migration. A token that answers this call is a clone. |
| token | `feeRateBuy() → uint256` | `0x509e0ec1` | *view*. TaxToken8/9: buy tax in percent (taken by TokenManager2 on the curve, by the token on transfers after graduation). |
| token | `feeRateSell() → uint256` | `0x34fb976a` | *view*. TaxToken8/9: sell tax in percent. |

## Events

No event of TokenManager2 has indexed fields: filter by contract address and topic0 and decode the data.

| Emitted by | Event | topic0 | Use |
| --- | --- | --- | --- |
| TokenManager2 | `TokenCreate(address creator, address token, uint256 requestId, string name, string symbol, uint256 totalSupply, uint256 launchTime, uint256 launchFee)` | `0x396d5e902b675b032348d3d2e9517ee8f0c4a926603fbc075d3d282ff00cad20` | new token. No indexed fields: filter by address and topic0, decode the data. |
| TokenManager2 | `TokenPurchase(address token, address account, uint256 price, uint256 amount, uint256 cost, uint256 fee, uint256 offers, uint256 funds)` | `0x7db52723a3b2cdd6164364b3b766e65e540d7be48ffa89582956d8eaebe62942` | buy. offers and funds are the absolute curve state after the trade. |
| TokenManager2 | `TokenSale(address token, address account, uint256 price, uint256 amount, uint256 cost, uint256 fee, uint256 offers, uint256 funds)` | `0x0a5575b3648bae2210cee56bf33254cc1ddfbc7bf637c0af2ac18b14fb1bae19` | sell |
| TokenManager2 | `TradeStop(address token)` | `0x8f9ab4bd7eff0d085f91575d50cd83f97aa5258e24ded7630d4fd6739e857132` | curve complete. Curve sold out; trading stops until liquidity is added. |
| TokenManager2 | `LiquidityAdded(address base, uint256 offers, address quote, uint256 funds)` | `0xc18aa71171b358b706fe3dd345299685ba21a5316c66ffa9e319268b033c44b0` | graduation. base = the token; the pair is the PancakeSwap V2 pair of base and quote (WBNB when quote is 0). |
| token | `TokenTransferred(address indexed from, address indexed to, uint256 indexed requestId, uint256 amount)` | `0xb4b510017fa3548bf934bbeafb570ebc4f19982ace19ae88d2de59a13addebf1` | Emitted by FourToken clones on every transfer. |

## Automation

- Buy with the recipient set to the user's wallet. It works for every kind, including tokens that cannot be
  transferred. The prebuilt `RouterBuyTask` enforces it: the recipient must be the owner, and the owner's own balance
  must grow.
- Do not plan to move a legacy token after buying it: not to another wallet, not into a contract, not out of one. A
  contract that holds one can only sell it (path 3) or wait for graduation.
- An automated sell of a legacy token held in the wallet must be sent by the wallet itself (path 3). A TaxToken9 can
  be pulled by a contract with an allowance (fork-tested); so can a FourToken clone according to its source, which
  blocks only pool addresses.
- `launchTime` can gate a call: `contracts/examples/FourMemeBuyAtLaunchTask.sol` reads it from
  `TokenManager2._tokenInfos(token)` and buys once the time has come. It is 0 on tokens without a scheduled start
  (then the condition never holds).
- A snipe in the creation block is impossible for third parties on anti-sniper and X Mode tokens; one block later the
  fee is 50%.

## How we know

- 2026-12-01 task contracts on a BSC fork against the live Router: legacy restricted token, FourToken clone, TaxToken9, X Mode, BEP-20-quoted token through a route
- 2026-12-01 a task contract calling TokenManager2 directly: buyTokenAMAP(token, owner, …) gated on launchTime
- 2026-11-30 transfer matrix for restricted and transferable tokens
- 2026-11-29 relayed origin: Router buys fine, hook sells fail, direct sellToken works
- The legacy "restricted" behaviour, the tax templates and the fee ladder were established by replaying chain history
  and fork tests in 2026-09; the clone implementation was read from its verified source on 2026-12-01.

## Sources

- [four.meme protocol integration docs](https://github.com/four-meme-community/fourmeme-docs)
- [four.meme GitBook](https://four-meme.gitbook.io/four.meme)
