// SPDX-License-Identifier: MIT
pragma solidity ^0.8.26;

import {TaskBase} from "../TaskBase.sol";

interface ITokenManager2 {
    /// @dev The getter returns these thirteen words; read as one struct so the task compiles without via-IR.
    struct TokenInfo {
        address base;
        address quote;
        uint256 template;
        uint256 totalSupply;
        uint256 maxOffers;
        uint256 maxRaising;
        uint256 launchTime;
        uint256 offers;
        uint256 funds;
        uint256 lastPrice;
        uint256 K;
        uint256 T;
        uint256 status;
    }

    function _tokenInfos(address token) external view returns (TokenInfo memory);

    function buyTokenAMAP(address token, address to, uint256 funds, uint256 minAmount) external payable;
}

/// @title FourMemeBuyAtLaunchTask — "buy TOKEN on four.meme with FUNDS as soon as its launch time is reached"
/// @notice An example of "when a contract's state says so, send it one specific call". Nothing is left to the
///   executor but the moment, and the moment is checked on-chain:
///   - the condition reads the token's launch time from TokenManager2 and holds once that time has come;
///   - the call is written out below: token, recipient (the wallet), amount and minimum output are fixed at
///     deployment. The tokens go straight to the wallet, never through this contract.
///   Works for tokens priced in BNB. Unspent coin goes back to the wallet when the run ends (TaskBase).
contract FourMemeBuyAtLaunchTask is TaskBase {
    ITokenManager2 public immutable MANAGER;
    address public immutable TOKEN;
    uint256 public immutable FUNDS;
    uint256 public immutable MIN_AMOUNT;

    constructor(address executor_, uint64 expiry_, address manager, address token, uint256 funds, uint256 minAmount)
        payable
        TaskBase(executor_, expiry_)
    {
        MANAGER = ITokenManager2(manager);
        TOKEN = token;
        FUNDS = funds;
        MIN_AMOUNT = minAmount;
    }

    function _condition(bytes calldata) internal view override returns (bool) {
        uint256 launchTime = MANAGER._tokenInfos(TOKEN).launchTime;
        return launchTime != 0 && block.timestamp >= launchTime;
    }

    function _run(bytes calldata) internal override {
        MANAGER.buyTokenAMAP{value: FUNDS}(TOKEN, owner(), FUNDS, MIN_AMOUNT);
    }
}
