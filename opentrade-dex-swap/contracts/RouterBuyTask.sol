// SPDX-License-Identifier: MIT
pragma solidity ^0.8.26;

import {TaskLifecycle} from "./TaskBase.sol";
import {IMemeRouter, IERC20Balance, RouterBuyArgs} from "./RouterBuy.sol";

/// @title RouterBuyTask — the prebuilt task: buy a meme token once through the NewsLiquid MemeRouter
/// @notice The one task that is not written per job. Buying through the Router is the same for every launchpad the
///   Router serves, so this contract is deployed once per chain and is its own factory: `create` on it gives the caller
///   a task of their own, a minimal proxy (EIP-1167) of this contract that holds its own terms and its own deposit.
///
///   The wallet (owner) calls `create` with the native coin the task may spend. When the executor triggers, it passes
///   the amount to spend and the Router's `buy` calldata. The task checks, in this order:
///   - the recipient in the Router parameters is the owner (the tokens never pass through the task, so tokens that
///     cannot be transferred before graduation arrive too);
///   - the token and the platform match the terms, where the terms name them;
///   - the amount is at most `maxSpend` and at most the task's balance;
///   - after the buy, the owner's own balance of the token has grown by at least the `minOut` in the parameters, and
///     by at least `minOutPerNative` for every 1e18 wei actually spent, where the terms set that floor.
///   One successful buy closes the task; unspent coin, and any dust of the route's quote token the Router hands back,
///   go to the owner in the same transaction (TaskLifecycle).
///
///   With the token left open in the terms (a snipe of a token that does not exist yet) the executor names the token
///   at the trigger. The worst case is then the whole deposit spent on a token it should not have bought; the coin
///   cannot go anywhere else, and the tokens cannot go to anyone but the owner.
contract RouterBuyTask is TaskLifecycle {
    struct Terms {
        address token; // the token to buy; the zero address = named by the executor at the trigger
        uint16 platform; // the Router platform id that must be used; ANY_PLATFORM = any
        uint256 maxSpend; // most native coin, in wei, the buy may spend
        uint256 minOutPerNative; // price floor: raw token units the owner must receive per 1e18 wei spent; 0 = none
    }

    uint16 public constant ANY_PLATFORM = type(uint16).max;

    /// @notice The MemeRouter every task of this template buys through.
    address public immutable ROUTER;
    /// @notice This contract's own address: the template and factory. A task is a proxy of it.
    address public immutable TEMPLATE = address(this);

    Terms private _terms;

    /// @notice Emitted by the template for every task it creates.
    event Created(address indexed task, address indexed owner, address indexed executor, uint64 expiry, uint256 deposit, bytes32 salt, Terms terms);
    /// @notice Emitted by the task when its buy went through.
    event Bought(address indexed token, uint8 platform, uint256 spent, uint256 received);

    error BadRouter();
    error BadTerms();
    error OnlyTemplate();
    error AlreadyExists();
    error CreateFailed();
    error WrongRecipient();
    error WrongToken();
    error WrongPlatform();
    error BadValue();
    error NothingReceived();
    error PriceFloor(uint256 received, uint256 required);

    constructor(address router) {
        if (router.code.length == 0) revert BadRouter();
        ROUTER = router;
    }

    // ------------------------------------------------------------------ creating a task (on the template)

    /// @notice Create a task for the caller. The caller is its owner; the value sent is its deposit (more can be
    ///   sent to the task later).
    /// @param executor_ the trigger address
    /// @param expiry_ Unix time, later than now and at most MAX_LIFETIME away
    /// @param salt any value; the same owner, executor, expiry, terms and salt can be used only once
    function create(address executor_, uint64 expiry_, Terms calldata t, bytes32 salt) external payable returns (address task) {
        if (address(this) != TEMPLATE) revert OnlyTemplate();
        if (t.maxSpend == 0 || (t.platform != ANY_PLATFORM && t.platform > type(uint8).max)) revert BadTerms();
        bytes32 salt_ = _salt(msg.sender, executor_, expiry_, t, salt);
        // Asked for explicitly: a CREATE2 onto an existing address would burn all the gas of the transaction.
        if (_predict(salt_).code.length != 0) revert AlreadyExists();
        bytes memory code = _proxyCode();
        uint256 deposit = msg.value;
        assembly ("memory-safe") {
            task := create2(deposit, add(code, 32), mload(code), salt_)
        }
        if (task == address(0)) revert CreateFailed();
        RouterBuyTask(payable(task)).initialize(msg.sender, executor_, expiry_, t);
        emit Created(task, msg.sender, executor_, expiry_, deposit, salt, t);
    }

    /// @notice The address `create` will give for these arguments.
    function predict(address owner_, address executor_, uint64 expiry_, Terms calldata t, bytes32 salt) external view returns (address) {
        return _predict(_salt(owner_, executor_, expiry_, t, salt));
    }

    /// @dev Start a freshly created task. Only the template calls this, inside `create`.
    function initialize(address owner_, address executor_, uint64 expiry_, Terms calldata t) external {
        if (msg.sender != TEMPLATE || address(this) == TEMPLATE) revert OnlyTemplate();
        _start(owner_, executor_, expiry_);
        _terms = t;
    }

    function terms() external view returns (Terms memory) {
        return _terms;
    }

    // ------------------------------------------------------------------ the buy

    /// @param args the native value to send as one 32-byte word, followed by the Router's buy calldata (RouterBuyArgs)
    function _run(bytes calldata args) internal override {
        (uint256 value, IMemeRouter.BuyParams memory p) = RouterBuyArgs.decode(args);
        Terms memory t = _terms;
        address owner_ = owner();
        if (p.recipient != owner_) revert WrongRecipient();
        if (t.token != address(0) && p.token != t.token) revert WrongToken();
        if (t.platform != ANY_PLATFORM && p.platform != t.platform) revert WrongPlatform();
        uint256 coinBefore = address(this).balance;
        if (value == 0 || value > t.maxSpend || value > coinBefore) revert BadValue();

        // What the Router does not spend comes back in native coin. Only dust it cannot convert back comes in the
        // last token of the route: track that token, so it too returns to the owner when the run ends.
        if (p.route.length != 0) _track(p.route[p.route.length - 1].tokenOut);

        uint256 tokensBefore = IERC20Balance(p.token).balanceOf(owner_);
        IMemeRouter(ROUTER).buy{value: value}(p);
        uint256 coinAfter = address(this).balance; // the Router refunds what it did not spend
        uint256 spent = coinBefore > coinAfter ? coinBefore - coinAfter : 0;
        uint256 received = IERC20Balance(p.token).balanceOf(owner_) - tokensBefore;

        if (received == 0 || received < p.minOut) revert NothingReceived();
        if (t.minOutPerNative != 0) {
            uint256 required = (spent * t.minOutPerNative) / 1e18;
            if (received < required) revert PriceFloor(received, required);
        }
        emit Bought(p.token, p.platform, spent, received);
    }

    // ------------------------------------------------------------------ the proxy every task is

    /// @dev Creation code of an EIP-1167 minimal proxy of the template: ten bytes that return the 45 bytes of runtime
    ///      code `363d3d373d3d3d363d73 ‖ TEMPLATE ‖ 5af43d82803e903d91602b57fd5bf3`.
    function _proxyCode() private view returns (bytes memory) {
        return abi.encodePacked(hex"3d602d80600a3d3981f3363d3d373d3d3d363d73", TEMPLATE, hex"5af43d82803e903d91602b57fd5bf3");
    }

    function _predict(bytes32 salt_) private view returns (address) {
        return address(uint160(uint256(keccak256(abi.encodePacked(bytes1(0xff), TEMPLATE, salt_, keccak256(_proxyCode()))))));
    }

    /// @dev The owner is part of the salt: nobody else can create a task at an address that would be yours.
    function _salt(address owner_, address executor_, uint64 expiry_, Terms calldata t, bytes32 salt) private pure returns (bytes32) {
        return keccak256(abi.encode(owner_, executor_, expiry_, keccak256(abi.encode(t)), salt));
    }
}
