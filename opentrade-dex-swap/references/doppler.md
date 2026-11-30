# Doppler: long.xyz, Bankr, feelcash (Robinhood Chain)

Checked against the chain on 2026-12-01. Doppler has no separate curve contract. Each token gets a Uniswap V4 pool
whose hook is the DopplerHookInitializer; the hook holds the liquidity as a set of positions that shape the price
path. Several front ends launch through it and are told apart by the integrator recorded at creation.

| | |
| --- | --- |
| Router platform id | 6 (`extra` empty; the pool key is read from the initializer) |
| Quote asset (numeraire) | mostly stock tokens and USDG, sometimes WETH |
| Buy recipient | whoever takes the output from the PoolManager; the Router forwards to its recipient |
| Contract callers | allowed |
| Transfers | allowed |
| Graduation | long.xyz pools are locked for good and never migrate: the pool is the market |

## Contracts

| Chain | Contract | Address | Role |
| --- | --- | --- | --- |
| robinhood | Airlock | `0xeb7C034704eF8Dcd2D32324c1545f62fB4aD0862` | Creates assets; records numeraire, initializer, integrator. |
| robinhood | DopplerHookInitializer | `0x4e3468951D49f2EEa976eD0D6e75fFCb44a9a544` | The V4 hook of every Doppler pool; holds pool key, status and the liquidity positions. |
| robinhood | Uniswap V4 PoolManager | `0x8366a39CC670B4001A1121B8F6A443A643e40951` | All swaps and the Swap events. |
| robinhood | Uniswap V4 Quoter | `0x8Dc178eFB8111BB0973Dd9d722ebeFF267c98F94` | Static-call quotes; includes the hook fees. |
| robinhood | Uniswap V4 StateView | `0xF3334192D15450CdD385c8B70e03f9A6bD9E673b` | slot0 and liquidity by pool id. |
| robinhood | long.xyz integrator | `0x92d435C96E63c43E12d6D0AB28f6b0B04072F765` | Plain account, not a contract: getAssetData(asset).integrator of long.xyz tokens. |
| robinhood | Bankr integrator | `0xF60633D02690e2A15A54AB919925F3d038Df163e` | Same for Bankr. |
| robinhood | feelcash integrator | `0x3879B1Ee8389FfeFb7afd51b1bafb9fAF23d6699` | Same for feelcash. |

## State

- `Airlock.getAssetData(asset)`: numeraire, initializer, `integrator`.
- `DopplerHookInitializer.getState(asset)`: numeraire, the per-token fee hook, `status` (0 = Uninitialized, 1 = Initialized, 2 = Locked, 3 = Graduated, 4 = Exited),
  the pool key and the far tick. Tradable while the status is 1 or 2.
- Pool id = `keccak256(abi.encode(poolKey))`; `StateView.getSlot0(poolId)` and `getLiquidity(poolId)` give price and depth.
- There is no closed-form price. Quote with `Quoter.quoteExactInputSingle((poolKey, zeroForOne, exactAmount, hookData = ""))`
  as a static call; the result already includes what the hooks take.

## Trading

- A buy with ETH is two legs: WETH to the numeraire (a Uniswap V3 or V2 pool), then the V4 pool. The Router does both
  when the `route` carries the first leg. A pool whose numeraire is WETH itself was not exercised through the Router.
- The pool charges a dynamic LP fee, and each token's own fee hook takes a further share of the output after the swap.
  That hook then swaps and re-adds liquidity in the same block, so "several swaps per block" is normal; ignore swaps
  whose sender is the fee hook when reading the tape.
- Stock tokens can be paused (`paused()`); a paused numeraire stops all trading in its pools.

## Functions

| Contract | Function | Selector | Notes |
| --- | --- | --- | --- |
| Airlock | `getAssetData(address asset) → address numeraire, address timelock, address governance, address liquidityMigrator, address poolInitializer, address pool, address migrationPool, uint256 numTokensToSell, uint256 totalSupply, address integrator` | `0x1652e7b7` | *view*. numeraire, initializer, integrator (which front end launched it). |
| DopplerHookInitializer | `getState(address asset) → address numeraire, uint256 totalTokensOnBondingCurve, address dopplerHook, bytes graduationDopplerHookCalldata, uint8 status, (address,address,uint24,int24,address) poolKey, int24 farTick` | `0x1bab58f5` | *view*. numeraire, status, pool key and far tick of an asset. |
| Uniswap V4 Quoter | `quoteExactInputSingle(((address,address,uint24,int24,address),bool,uint128,bytes) params) → uint256 amountOut, uint256 gasEstimate` | `0xaa9d21cb` | Static call. zeroForOne follows the currency order of the pool key; hookData empty. |
| Uniswap V4 StateView | `getSlot0(bytes32 poolId) → uint160 sqrtPriceX96, int24 tick, uint24 protocolFee, uint24 lpFee` | `0xc815641c` | *view*. |
| Uniswap V4 StateView | `getLiquidity(bytes32 poolId) → uint128 liquidity` | `0xfa6793d5` | *view*. |
| stock token | `paused() → bool` | `0x5c975abb` | *view*. Stock tokens used as numeraire: true stops every transfer. |

## Events

| Emitted by | Event | topic0 | Use |
| --- | --- | --- | --- |
| Airlock | `Create(address asset, address indexed numeraire, address initializer, address poolOrHook)` | `0x68ff1cfcdcf76864161555fc0de1878d8f83ec6949bf351df74d8a4a1a2679ab` | new token. numeraire is indexed; filter the integrator with getAssetData. |
| Airlock | `Migrate(address indexed asset, address indexed pool)` | `0x2a05bb717043f3a794e94382bf63f2e275ecafc41be9b63c34f16d58da9822ca` | migration |
| DopplerHookInitializer | `Graduate(address indexed asset)` | `0xbd2bd570c963e5fe6bdc6422e5741c710099e75c6d44b6c73e6acc397429bdf7` | graduation |
| Uniswap V4 PoolManager | `Swap(bytes32 indexed id, address indexed sender, int128 amount0, int128 amount1, uint160 sqrtPriceX96, uint128 liquidity, int24 tick, uint24 fee)` | `0x40e9cecb9f5f1f1c5b9c97dec2917b7ee92e57ba5563708daca94dd84ad7112f` | trade. Filter by pool id (topic 1). Exclude swaps whose sender is the token's own fee hook. |

## Automation

- The prebuilt `RouterBuyTask` works with platform 6 and a route to the numeraire. Read `getState` first: status 1 or 2, and the
  numeraire decides the route.
- Check `paused()` on the numeraire before triggering.
- New tokens: `Create` on the Airlock, then filter by `getAssetData(asset).integrator`.

## How we know

- 2026-12-01 a task contract on a Robinhood fork against the live Router
- 2026-11-29 relayed origin: buy and custody sell work
- 2026-09-27 V4Quoter matches received amounts

## Sources

- [Doppler docs](https://docs.doppler.lol)
- [Doppler contracts](https://github.com/whetstoneresearch/doppler)
