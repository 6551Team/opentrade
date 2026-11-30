# OpenFour (BNB Chain)

Checked against the chain on 2026-12-01. OpenFour is four.meme's modular launch engine. One Core contract serves every
token; a token is created from a preset that picks its token, vault, curve, trade and migrate modules. All presets in
use share the bonding-curve module; they differ in taxes, rewards and where the liquidity goes at graduation.

| | |
| --- | --- |
| Router platform id | 4 (`extra` empty) |
| Quote asset | WBNB (pay BNB directly) or another BEP-20 such as BNC4 or USD1 |
| Buy recipient | `msg.sender` only on the Core; the Router forwards to its recipient |
| Contract callers | allowed |
| Transfers before graduation | allowed |
| Graduation | `MigrateExecuted`; most tokens go to a PancakeSwap V2 pair, some presets to V4-style pools |

## Contracts

| Chain | Contract | Address | Role |
| --- | --- | --- | --- |
| bsc | Registry | `0x912CEf0C3aE9Ab6eB3Ec87cab69371cFb317Ab94` | Points to the Core and Tools; preset and tag lookups. |
| bsc | Core | `0xebe7b6C1089D9F72aD07f34E36d898e44E5e27f3` | Create, buy, sell, migrate; emits every event. Upgradeable proxy. |
| bsc | Tools | `0x97DA82f56FEF1A0B974587a48135fa9dA2A4E905` | Estimates and the curve snapshot (estimates are not view: call them statically). |
| bsc | FeeRouter | `0x7383B244B416Db16Aa9dd0AB7C296Aa60255B9A2` | Fee configuration: protocol 50 bps + developer pool 50 bps. |
| bsc | ZapRouter | `0x5d38bC071EB460E0C8513D481A4c57c00Efec697` | Pay-asset conversion helper of the protocol. |

## State

- `Core.tokens(token)`: preset, quote asset, vault, modules, `createBlock`, `paused`, `antiSniperEnabled`.
- `token.tokenPhase()` or `vault.phase()`: 0 = Created, 1 = Trading, 2 = MigratePending, 3 = Migrated, 4 = Terminal, 5 = SoldOut. Only phase 1 trades.
- `Tools.getCurveLiquiditySnapshot(token)`: initial and current virtual reserves, remaining sale amount, raised amount.

The curve is a constant product on virtual reserves: `k = initialQuote * initialToken`,
`q = initialQuote + totalRaised`, `t = initialToken - sold`. A buy of `x` quote on the curve yields `t - k / (q + x)`;
a sell of `y` tokens yields `q - k / (t + y)` before fees.

## Buying and selling

- `buyByBudget(token, maxPayAmount, minAmountOut, options, proof)` with `options = 0` and an empty `proof`. For a
  WBNB-quoted token send BNB as `msg.value`; for another quote asset approve the Core. Tokens and the unspent part of
  the budget return to `msg.sender`.
- `sell(token, amount, minReceiveAmount, 0, "")` pulls from `msg.sender`; a WBNB-quoted token pays BNB.
- Estimates come from `Tools.estimateBuyByBudget` and `Tools.estimateSell`. They are not `view`; call them statically.

## Fees

- Protocol and developer pool together 100 bps, plus the preset's tax tiers (for example 100 to 300 bps).
- Anti-sniper tokens (`antiSniperEnabled`): a third-party buy in the creation block reverts; in the next five blocks
  the total surcharge is 50%, 25%, 15%, 10%, 5%, then the normal fee. Only buys pay it.

## Functions

| Contract | Function | Selector | Notes |
| --- | --- | --- | --- |
| Core | `buyByBudget(address token, uint256 maxPayAmount, uint256 minAmountOut, uint256 options, bytes proof)` | `0x995ee6da` | *payable*. Spend at most maxPayAmount; options 0, proof empty. WBNB-quoted tokens take BNB as msg.value; other quotes need an approval to the Core. Tokens and any unspent budget go to msg.sender. |
| Core | `buy(address token, uint256 amount, uint256 maxPayAmount, uint256 options, bytes proof)` | `0x247d525e` | *payable*. Buy an exact token amount for at most maxPayAmount. |
| Core | `sell(address token, uint256 amount, uint256 minReceiveAmount, uint256 options, bytes proof)` | `0x8bfc7764` | Sell from msg.sender (approve the Core). options 0 pays BNB for WBNB-quoted tokens. |
| Core | `tokens(address token_) → uint32 version, address creator, uint256 presetId, address token, string name, string symbol, uint256 maxSupply, uint256 saleAmount, uint256 raiseAmount, address quoteAsset, address vault, address curveModule, address tradeModule, address migrateModule, address tokenModule, address customData, uint256 createBlock, bool exists, bool paused, bool antiSniperEnabled` | `0xe4860339` | *view*. Token record: preset, quote asset, vault, modules, createBlock, paused, antiSniperEnabled. |
| token | `tokenPhase() → uint8` | `0x51d1b100` | *view*. Phase without needing the vault address. |
| vault | `phase() → uint8` | `0xb1c9fe6e` | *view*. Same phase enum. |
| Tools | `getCurveLiquiditySnapshot(address token) → (bool,uint256,uint256,uint256,uint256,uint256,uint256,uint256) snapshot` | `0x41c33eff` | *view*. Virtual reserves, remaining sale amount, raised amount, last price. |
| Tools | `estimateBuyByBudget(address token, address trader, uint256 maxPayAmount, uint256 options, bytes proof) → (uint256,uint256,uint256,uint256,uint256,uint256) estimate` | `0x1f8fcbf6` | Static call. What a budget buys for a given trader, with all fees. |
| Tools | `estimateSell(address token, address trader, uint256 amount, uint256 options, bytes proof) → (uint256,uint256,uint256,uint256,uint256,uint256)` | `0x92c0e994` | Static call. |

## Events

| Emitted by | Event | topic0 | Use |
| --- | --- | --- | --- |
| Core | `TokenCreated(uint256 requestId, uint256 indexed presetId, address indexed creator, address indexed token, string name, string symbol, uint256 maxSupply, uint256 saleAmount, uint256 raiseAmount, uint256 initialPrice, address quoteAsset, address vault, address curveModule, address tradeModule, address migrateModule, address customData, address tokenModule, string tokenMetaUri, uint256 flags, bytes encodedTags)` | `0x7dae4dcd1b20eb0445e7cc1d02b3e2e7f32fa63081a0e764732c269f2b8f228f` | new token. presetId, creator and token are indexed; flags bit 0 = anti-sniper. |
| Core | `TradeExecuted(address indexed token, address indexed trader, uint256 indexed presetId, bool isBuy, address quoteAsset, address vault, uint256 requestedTokenAmount, uint256 tokenAmount, uint256 curveQuoteAmount, uint256 traderQuoteAmount, uint256 lastPrice, uint256 slippageLimit, uint256 protocolFee, uint256 taxFee, uint256 devFee, uint256 antiSniperFee, uint256 totalRaised, uint256 remainingForSale)` | `0x8728ba77a8dc0cbf185f23fe65b61fc658a37975e027062c3114394222a10f3f` | trade. totalRaised and remainingForSale are the absolute state after the trade. |
| Core | `MigrateExecuted(uint256 indexed presetId, address indexed caller, address indexed token, address vault, address migrateModule, bytes8 migrateTagId, uint256 totalRaised, uint256 remainingForSale, bytes32 hookDataHash, uint8 migratedDataVersion, bytes encodedMigratedData)` | `0x147a4684ffc452d571b9faa729585d977e7c7caf3f0eb09bcc430ca605e0f8ff` | graduation. encodedMigratedData is abi.encode(pair) for the PancakeSwap V2 migrator, a pool id for V4-style migrators. |
| Core | `PhaseTransition(address indexed token, uint8 from, uint8 to, address operator)` | `0xba80aa59bb279da81e47a24a4afc9d5f15204d3b1fed9b7e1d2680c5b54b22f5` | phase change |
| Core | `TokenPaused(address indexed token, bool paused)` | `0x33ba130506d0d79ad83e3ae599d738ef7c59c15c438612290cbc6ba1660f3e1e` | pause |

## Automation

- A contract that buys on the Core receives the tokens itself and must forward them; through the Router the recipient
  receives them. Both work because the tokens transfer freely in the Trading phase.
- Check the phase and `paused` before triggering.
- Graduated tokens of the PancakeSwap V2 migrator trade through Router platform 5. Two older tax tokens revert on any
  transfer after migration; simulate before trusting a graduated tax token.

## How we know

- 2026-12-01 a task contract on a BSC fork against the live Router
- 2026-11-29 relayed origin: buy and custody sell work
- 2026-09-22 transfers during the curve phase
- Curve, fees and the anti-sniper ladder were replayed against chain history in 2026-09 (all presets, zero deviation).

## Sources

- [OpenFour integration docs](https://github.com/four-meme-community/openfour-docs)
