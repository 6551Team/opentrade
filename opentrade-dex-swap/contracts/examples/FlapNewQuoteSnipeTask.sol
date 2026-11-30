// SPDX-License-Identifier: MIT
pragma solidity ^0.8.26;

import {TaskBase} from "../TaskBase.sol";
import {IMemeRouter, IERC20Balance, RouterBuyArgs} from "../RouterBuy.sol";

interface IFlapPortal {
    struct TokenStateV9Safe {
        uint8 status; // 1 = tradable on the curve
        uint256 reserve;
        uint256 circulatingSupply;
        uint256 price;
        uint8 tokenVersion;
        uint256 r;
        uint256 h;
        uint256 k;
        uint256 dexSupplyThresh;
        address quoteTokenAddress; // the zero address for a token priced in native coin
        bool nativeToQuoteSwapEnabled;
        bytes32 extensionID;
        uint256 buyTaxRate;
        uint256 sellTaxRate;
        address pool;
        uint256 progress;
        uint8 lpFeeProfile;
        uint8 dexId;
        uint16 bondingCurveFeeRate;
    }

    function getTokenV9Safe(address token) external view returns (TokenStateV9Safe memory);
}

/// @title FlapNewQuoteSnipeTask — "when Flap starts launching tokens against a quote token that is not known today,
///   buy one such token, once, for at most MAX_SPEND"
/// @notice An example of a task written for one job, with a check the prebuilt RouterBuyTask cannot make. The target
///   does not exist when the task is created. The wallet lists the quote tokens it already knows; the executor watches
///   Flap's creation events and, when a token priced in a new quote token appears, passes the amount and the Router's
///   buy calldata for it. The contract checks on-chain:
///   - the recipient in the Router parameters is the wallet, and at most MAX_SPEND is sent;
///   - the Portal itself reports the token as tradable on its curve;
///   - the token's quote asset is an ERC-20 that is not on the list of known quote tokens;
///   - the wallet's own balance of that token must have grown.
///   What is left to the executor: which of the tokens that satisfy these checks (being the first one cannot be
///   verified on-chain), the moment and the price. The worst case is the deposit spent on a token of the right kind
///   at a bad price, so keep MAX_SPEND small. Unspent coin goes back to the wallet when the run ends (TaskBase).
contract FlapNewQuoteSnipeTask is TaskBase {
    uint8 private constant TRADABLE = 1;

    IMemeRouter public immutable ROUTER;
    IFlapPortal public immutable PORTAL;
    uint256 public immutable MAX_SPEND;
    /// @notice Quote tokens that were already in use when the task was written. Fixed at deployment.
    mapping(address => bool) public knownQuote;

    error WrongRecipient();
    error BadValue();
    error NotTradable(uint8 status);
    error QuoteNotNew(address quote);
    error NothingReceived();

    constructor(address executor_, uint64 expiry_, address router, address portal, address[] memory knownQuotes, uint256 maxSpend)
        payable
        TaskBase(executor_, expiry_)
    {
        ROUTER = IMemeRouter(router);
        PORTAL = IFlapPortal(portal);
        MAX_SPEND = maxSpend;
        for (uint256 i; i < knownQuotes.length; ++i) knownQuote[knownQuotes[i]] = true;
    }

    /// @param args the native value to send as one 32-byte word, followed by the Router's buy calldata (RouterBuyArgs)
    function _run(bytes calldata args) internal override {
        (uint256 value, IMemeRouter.BuyParams memory p) = RouterBuyArgs.decode(args);
        if (p.recipient != owner()) revert WrongRecipient();
        if (value == 0 || value > MAX_SPEND) revert BadValue();

        IFlapPortal.TokenStateV9Safe memory state = PORTAL.getTokenV9Safe(p.token);
        if (state.status != TRADABLE) revert NotTradable(state.status);
        address quote = state.quoteTokenAddress;
        if (quote == address(0) || knownQuote[quote]) revert QuoteNotNew(quote);

        // Dust the Router cannot convert back to native coin comes in the last token of the route: return it too.
        if (p.route.length != 0) _track(p.route[p.route.length - 1].tokenOut);

        uint256 before = IERC20Balance(p.token).balanceOf(owner());
        ROUTER.buy{value: value}(p);
        if (IERC20Balance(p.token).balanceOf(owner()) <= before) revert NothingReceived();
    }
}
