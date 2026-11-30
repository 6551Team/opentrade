# Graduated pools and chain constants

Checked against the chain on 2026-12-01. After graduation a launchpad token is an ordinary pool token. This page lists
the pools the NewsLiquid Router can trade and the constants of both chains.

## BNB Chain (chain id 56)

| | |
| --- | --- |
| Native coin / wrapped | BNB / WBNB `0xbb4CdB9CBd36B01bD1cBaEBF2De08d9173bc095c` |
| PancakeSwap V2 | factory `0xcA143Ce32Fe78f1f7019d7d551a6402fC5350c73`, 0.25% fee |
| PancakeSwap V3 | factory `0x0BFbCF9fa4f9C56B0F40a671Ad40E0805A091865`, QuoterV2 `0xB048Bbc1Ee6b733FFfCFb9e9CeF7375518e25997`, fee tiers 100 / 500 / 2500 / 10000 |
| Stablecoins (18 decimals) | USDT `0x55d398326f99059fF775485246999027B3197955`, USDC `0x8AC76a51cc950d9822D68b83fE1Ad97B32Cd580d`, USD1 `0x8d0D000Ee44948FC98c9B98A4FA4921476f08B0d` |
| Block time | about 0.45 s |

Where tokens graduate to: four.meme, Gang and most OpenFour presets into a PancakeSwap V2 pair with the quote asset;
Flap mostly into a PancakeSwap V2 pair (the pool is named in `LaunchedToDEX`); Genius.fun into PancakeSwap Infinity,
which the Router does not route.

## Robinhood Chain (chain id 4663)

| | |
| --- | --- |
| Native coin / wrapped | ETH / WETH `0x0Bd7D308f8E1639FAb988df18A8011f41EAcAD73` |
| Uniswap V2 fork | factory `0x8bcEaA40B9AcdfAedF85AdF4FF01F5Ad6517937f`, 0.3% fee |
| Uniswap V3 | factory `0x1f7d7550B1b028f7571E69A784071F0205FD2EfA`, QuoterV2 `0x33e885eD0Ec9bF04EcfB19341582aADCb4c8A9E7`, fee tiers 100 / 500 / 3000 / 10000 |
| Uniswap V4 | PoolManager `0x8366a39CC670B4001A1121B8F6A443A643e40951`, Quoter `0x8Dc178eFB8111BB0973Dd9d722ebeFF267c98F94`, StateView `0xF3334192D15450CdD385c8B70e03f9A6bD9E673b` |
| Other | Permit2 `0x000000000022D473030F116dDEE9F6B43aC78BA3`, Multicall3 `0xcA11bde05977b3631167028862bE2a173976CA11` |
| Stablecoin | USDG `0x5fc5360D0400a0Fd4f2af552ADD042D716F1d168` (6 decimals) |
| Block time | about 0.1 s |

Where tokens graduate to: Flap into a pair of the Uniswap V2 fork; Pons V2 into a Uniswap V4 pool with the HoodFi
hook (Router platform 7); pools.trade tokens start in a hook-less V4 pool (platform 8); long.xyz tokens stay in their
Doppler pool.

Inside contracts on this chain `block.number` is the parent chain's block number. Use `block.timestamp` for
conditions. Stock tokens used as quote assets have a pause switch.

## Finding a pool

- V2: `factory.getPair(tokenA, tokenB)`; the zero address means none.
- V3: `factory.getPool(tokenA, tokenB, fee)` for each fee tier; pick the deepest (compare the wrapped-native balance).
- The Router accepts a hop only when its pool is the one the factory returns for the pair, so a made-up pool address is
  rejected.

## Trading a graduated token through the Router

Platform 5 with a `route`: for a buy the hops run from the wrapped native coin to the token (the last `tokenOut` is the
token), for a sell from the token to the wrapped native coin with `quote = token` and `wantBNB = true`.

Tax tokens: a token that deducts its tax from the transferred amount needs nothing (the Router measures balances). A
token that charges the tax on top of the amount needs `inTax` / `outTax` (bps) on the hop, otherwise the pool's
invariant check fails ("K").

| Contract | Function | Selector | Notes |
| --- | --- | --- | --- |
| V2 Factory | `getPair(address tokenA, address tokenB) → address pair` | `0xe6a43905` | *view*. Zero address when the pair does not exist. |
| V3 Factory | `getPool(address tokenA, address tokenB, uint24 fee) → address pool` | `0x1698ee82` | *view*. Zero address when the pool does not exist. |

| Emitted by | Event | topic0 | Use |
| --- | --- | --- | --- |
| V2 Factory | `PairCreated(address indexed token0, address indexed token1, address pair, uint256)` | `0x0d3648bd0f6ba80134a33ba9275ac585d9d315f0ad8355cddefde31afa28d0e9` | pool created |
| V3 Factory | `PoolCreated(address indexed token0, address indexed token1, uint24 indexed fee, int24 tickSpacing, address pool)` | `0x783cca1c0412dd0d695e784568c96da2e9c22ff989357a2e8b1d9b2b4e6b7118` | pool created |

## Sources

- [PancakeSwap docs](https://docs.pancakeswap.finance)
- [Uniswap V4 docs](https://docs.uniswap.org/contracts/v4/overview)
