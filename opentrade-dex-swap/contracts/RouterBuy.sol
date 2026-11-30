// SPDX-License-Identifier: MIT
pragma solidity ^0.8.26;

/// @notice The part of the NewsLiquid MemeRouter a buying task needs. The structs are the Router's own.
interface IMemeRouter {
    struct Hop {
        uint8 kind;
        address pool;
        address tokenIn;
        address tokenOut;
        uint24 fee;
        uint16 inTax;
        uint16 outTax;
    }

    struct BuyParams {
        uint8 platform;
        address token;
        Hop[] route;
        uint256 minOut;
        address recipient;
        uint256 deadline;
        bytes extra;
    }

    function buy(BuyParams calldata p) external payable returns (uint256 out);
}

interface IERC20Balance {
    function balanceOf(address account) external view returns (uint256);
}

/// @title RouterBuyArgs — how an executor hands a Router buy to a task
/// @notice `args` of `execute` are the native value to send, as one 32-byte word, followed by the Router's `buy`
///   calldata exactly as the trade service builds it:
///
///       args = uint256(value) ‖ 0xf1076357 ‖ abi.encode(BuyParams)
///
///   Decoding gives the task the parameters themselves, so it can check them before it calls the Router.
library RouterBuyArgs {
    error NotARouterBuy();

    function decode(bytes calldata args) internal pure returns (uint256 value, IMemeRouter.BuyParams memory p) {
        if (args.length < 36 || bytes4(args[32:36]) != IMemeRouter.buy.selector) revert NotARouterBuy();
        value = uint256(bytes32(args[:32]));
        p = abi.decode(args[36:], (IMemeRouter.BuyParams));
    }
}
