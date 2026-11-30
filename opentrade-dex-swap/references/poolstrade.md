# pools.trade: Uniswap LiquidityLauncher (Robinhood Chain)

Checked against the chain on 2026-12-01. pools.trade has no bonding curve. An instant launch puts the whole supply as
one-sided liquidity into a hook-less Uniswap V4 pool against native ETH, locked for good. A crowd launch runs an
auction first; during the auction people bid, they do not swap, and the pool appears when it ends.

| | |
| --- | --- |
| Router platform id | 8 (`extra = abi.encode(uint24 fee, int24 tickSpacing)`) |
| Quote asset | native ETH (currency zero address) |
| Buy recipient | the Router forwards to its recipient |
| Contract callers | allowed |
| Transfers | allowed |

## Contracts

| Chain | Contract | Address | Role |
| --- | --- | --- | --- |
| robinhood | LiquidityLauncher | `0x0000FffFBE8efE702c8703aE3477FF5dE3d319C0` | Creates tokens and hands them to a distribution strategy. |
| robinhood | UERC20Factory | `0x000000e200088D55C39a11F609E5F667729ad49b` | Token factory. |
| robinhood | Uniswap V4 PoolManager | `0x8366a39CC670B4001A1121B8F6A443A643e40951` | Pool creation (Initialize) and swaps. |

## Trading

- The pool key is `(currency0 = zero address, currency1 = token, fee, tickSpacing, hooks = zero address)`. Read `fee`
  and `tickSpacing` from the `Initialize` event of the token's pool rather than assuming them; the instant-launch pools
  we measured use fee 2500 with tick spacing 25.
- Quote with the V4 Quoter (static call) and trade through the PoolManager. No hook code runs.
- A fresh pool holds only tokens: the first buyers move the price a long way. Quote before every trade.

## Functions

| Contract | Function | Selector | Notes |
| --- | --- | --- | --- |
| Uniswap V4 Quoter | `quoteExactInputSingle(((address,address,uint24,int24,address),bool,uint128,bytes) params) → uint256 amountOut, uint256 gasEstimate` | `0xaa9d21cb` | Pool key = (ETH as address(0), token, fee, tickSpacing, hooks = 0). |

## Events

| Emitted by | Event | topic0 | Use |
| --- | --- | --- | --- |
| LiquidityLauncher | `TokenCreated(address indexed tokenAddress)` | `0x2e2b3f61b70d2d131b2a807371103cc98d51adcaa5e9a8f9c32658ad8426e74e` | new token |
| LiquidityLauncher | `TokenDistributed(address indexed tokenAddress, address indexed strategy, uint256 amount)` | `0x67226bacccef969dab310a9e55dc1cf821363658e433fd330344f5cc00c79ac8` | distribution. strategy tells instant launch from auction. |
| Uniswap V4 PoolManager | `Initialize(bytes32 indexed id, address indexed currency0, address indexed currency1, uint24 fee, int24 tickSpacing, address hooks, uint160 sqrtPriceX96, int24 tick)` | `0xdd466e674ea557f56295e2d0218a125ea4b4f0f6f3307b95f85e6110838d6438` | pool created. Pool created; hooks = 0 for these pools. |
| Uniswap V4 PoolManager | `Swap(bytes32 indexed id, address indexed sender, int128 amount0, int128 amount1, uint160 sqrtPriceX96, uint128 liquidity, int24 tick, uint24 fee)` | `0x40e9cecb9f5f1f1c5b9c97dec2917b7ee92e57ba5563708daca94dd84ad7112f` | trade |

## Automation

- The prebuilt `RouterBuyTask` works with platform 8 once the pool exists. A wrong fee or tick spacing only makes the call revert.
- Trigger on `Initialize` for the token, not on `TokenCreated`: between creation and pool there is nothing to buy,
  and for a crowd launch that gap is the whole auction.
- The trade service may price some of these tokens through an aggregator and return that route instead of Router
  parameters. The prebuilt task refuses it; build the Router parameters from the pool key in that case.

## How we know

- 2026-12-01 a task contract on a Robinhood fork against the live Router

## Sources

- [Uniswap liquidity-launcher](https://github.com/Uniswap/liquidity-launcher)
- [pools.trade](https://pools.trade)
