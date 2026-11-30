# Gang (BNB Chain)

Checked 2026-10-27; addresses re-checked for code on 2026-12-01. Gang is a bonding-curve launchpad whose curve trades
only with wallets that hold a .ai Agent ID, in practice Binance Agentic Wallets. After graduation the token is an
ordinary PancakeSwap V2 token.

| | |
| --- | --- |
| Router platform id | none on the curve; 5 after graduation |
| Who can trade the curve | only an address for which `isAgent(msg.sender)` is true, on buys and on sells |
| Quote asset | V2-style pads: an ERC-20, WBNB by default (`quote` = zero address means WBNB). Soft pads: BNB |
| Wallet cap | 1% of the supply per wallet (`walletRoom(token, buyer)`) |
| Transfers before graduation | not possible |
| Graduation | `Graduated`; `curves(token).pair` is the PancakeSwap V2 pair |

## Contracts

| Chain | Contract | Address | Role |
| --- | --- | --- | --- |
| bsc | LaunchpadV2 | `0x1B8F3f69DFa0a7F63d308C7EB0Fd38D8b099966E` | Current pad for new tokens: ERC-20 quote (WBNB or any token with a reference pool). |
| bsc | Soft | `0x315Ba2e8952D06094CC636b2B84229FA32fb23A7` | BNB-paid pad used by the gang.fun token track; graduates at 20 BNB; has on-chain quote views. |
| bsc | Soft (old) | `0x4E6f13c8A453c1b8b4E20b590082bb233a5b80d7` | Earlier Soft pad. |
| bsc | LaunchpadU | `0xF81C4E51c48466c6025B0165b1Ea0F6978c712cb` | Archived pad, V2 interface. |
| bsc | LaunchpadS | `0x60aee38576035E757deD30fF8db8A8DA476430C1` | Archived pad, V2 interface; curves() has nine fields (no refPair). |

A token belongs to the pad whose `curves(token).creator` is not zero. The layouts differ: V2 and U return ten fields,
S nine (no `refPair`), Soft five.

## Trading

- V2-style pads take the quote ERC-20 from the caller: wrap BNB to WBNB, approve the pad for the exact amount, then
  `buy(token, quoteIn, minTokensOut)`. Sells pay WBNB, not BNB.
- Soft pads take BNB: `buy(token, minTokensOut)` payable; `quoteBuy` and `quoteSell` are on-chain quotes.
- The fee is 1% on buys and sells. A buy beyond the wallet cap or the graduation remainder is refunded.
- V2 curve: `k = virtualQuote * VT` with `VT = 1066666666666666666666666667`; `quoteReserve = virtualQuote + realQuote`,
  `tokenReserve = VT - sold`.

## Functions

| Contract | Function | Selector | Notes |
| --- | --- | --- | --- |
| LaunchpadV2 | `buy(address token, uint256 quoteIn, uint256 minTokensOut) → uint256` | `0xa59ac6dd` | Agent wallets only. Pays the quote ERC-20 from msg.sender; overpayment beyond the cap or the graduation remainder is refunded. |
| LaunchpadV2 | `sell(address token, uint256 tokensIn, uint256 minQuoteOut) → uint256` | `0x6a272462` | Agent wallets only. Pays out the quote ERC-20 (WBNB, not BNB). |
| LaunchpadV2 | `curves(address token) → address creator, address quote, uint128 realQuote, uint128 sold, uint128 gradAmt, uint128 virtualQuote, bool graduated, bool taxed, address pair, address refPair` | `0x2cc3dc6e` | *view*. quote = 0 means WBNB. creator != 0 identifies a token of this pad. |
| LaunchpadV2 | `isAgent(address account) → bool` | `0x1ffbb064` | *view*. The gate. |
| LaunchpadV2 | `walletRoom(address token, address buyer) → uint256` | `0x5a955a03` | *view*. How much more a wallet may hold. |
| Soft | `buy(address token, uint256 minTokensOut) → uint256` | `0xcce7ec13` | *payable*. Agent wallets only; payable in BNB. |
| Soft | `sell(address token, uint256 tokensIn, uint256 minBnbOut) → uint256` | `0x6a272462` | Agent wallets only. |
| Soft | `quoteBuy(address token, address buyer, uint256 bnbGross) → uint256 tokensOut, uint256 bnbIn, uint256 fee, uint256 refund` | `0x34259b1b` | *view*. On-chain quote for a buyer. |
| Soft | `quoteSell(address token, uint256 tokensIn) → uint256 bnbToUser, uint256 fee` | `0xd98b2f5c` | *view*. |
| Soft | `curves(address token) → address creator, uint128 realBnb, uint128 sold, bool graduated, address pair` | `0x2cc3dc6e` | *view*. Five-field layout. |

## Events

| Emitted by | Event | topic0 | Use |
| --- | --- | --- | --- |
| LaunchpadV2 | `Created(address indexed token, address indexed creator, string name, string symbol, string logoURI, bool taxed, address indexed quote, address refPair, uint256 gradAmt)` | `0xd23a447045c377a966a79f59983bae21db7b92fead61df8ace4aea5628043791` | new token |
| LaunchpadV2 | `Buy(address indexed token, address indexed buyer, uint256 quoteIn, uint256 taxDividend, uint256 taxPlatform, uint256 tokensOut, uint256 realQuote)` | `0x6e59ac1e0b7a4b5c385ffff3601e05644c2ed9d875089895ed1b88e9cf8c632a` | buy. realQuote is the absolute state after the trade. |
| LaunchpadV2 | `Sell(address indexed token, address indexed seller, uint256 tokensIn, uint256 taxDividend, uint256 taxPlatform, uint256 quoteOut, uint256 realQuote)` | `0x00055e00ae56ca9d108326c7fd1ab1e6380614100b19bf3e4d1411240a726d86` | sell |
| LaunchpadV2 | `Graduated(address indexed token, address indexed pair, address quote, uint256 tokenAmount, uint256 quoteAmount)` | `0x6da2ac486174425e3bbc9aab3a6fd9ee8fb4d1c1e769a02af4a159b37c52eea9` | graduation. pair is the PancakeSwap V2 pair. |
| Soft | `Created(address indexed token, address indexed creator, string name, string symbol)` | `0xe57a519fe6a031fac5d360f4b8ce246c86dd280b40dc37b68c0a7cc7394ef9c0` | new token |
| Soft | `Buy(address indexed token, address indexed buyer, uint256 bnbIn, uint256 fee, uint256 tokensOut, uint256 realBnb)` | `0x75a85e7be0265abefef113ee168a0d751385a985c3a37920ae97ae192d2eadb4` | buy |
| Soft | `Sell(address indexed token, address indexed seller, uint256 tokensIn, uint256 fee, uint256 bnbOut, uint256 realBnb)` | `0x4f4be38a8508fd47fad5f6d8d4dc1753a805beb3ce3f769802abc4d2165a6d8a` | sell |
| Soft | `Graduated(address indexed token, address indexed pair, uint256 tokenAmount, uint256 bnbAmount)` | `0x18a56450d3c666e2bae9e0829fcada82a9ab0deef6e33c2496752c88d4155c9d` | graduation |

## Automation

A task contract, a router or a relayer cannot trade a Gang curve: the gate is on `msg.sender` and the tokens cannot be
moved before graduation. Curve trades must be sent by the agent wallet itself; the Gang skill and CLI in the sources
drive that wallet. What can be automated with a task contract is the time after graduation: the prebuilt `RouterBuyTask`
on platform 5 with a route through the pair, triggered by `Graduated`.

## How we know

- 2026-10-27 pad list and curve math against the pad contracts; quote-only in the trade service

## Sources

- [Gang](https://gang.fun)
- [Gang launchpad skill and CLI](https://github.com/gangfun/gang-launchpad)
