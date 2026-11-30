// SPDX-License-Identifier: MIT
pragma solidity ^0.8.26;

/// @title TaskLifecycle — the life cycle of a one-shot automated task
/// @notice One task is one contract. The task's own logic lives in two hooks, `_condition` and `_run`. Everything else
///   (who may trigger, how often, until when, how the wallet gets its assets back) is this contract and is the same
///   for every task.
///
///   Roles
///   - owner: the wallet the task belongs to. It funds it, can cancel it at any time, and is the only address this
///     contract ever sends assets to.
///   - executor: the one address that may trigger. It needs gas and nothing else.
///
///   What is at risk if the executor key is misused: the balance of this one contract and the allowances granted to
///   it, spent the way `_run` allows. Nothing else in the wallet is on any call path.
///
///   What the life cycle guarantees, whatever the hooks do
///   1. `execute` runs only for the executor, only while the task is Pending and not past its expiry, and only once:
///      a successful run closes the task, a reverted run changes nothing.
///   2. `cancel` (owner, any time) and `expire` (anyone, after the expiry) close the task first and then return the
///      native coin and every tracked ERC-20 to the owner. A transfer that fails never keeps a task open.
///   3. `_pull` (spend from an allowance the owner granted to the task) works only while `_run` is executing. Once the
///      task is closed, an approval the owner forgot to revoke is inert.
///   4. Allowances the task gave out through `_approve` during the run are reset when the run ends.
///   5. No admin and no upgrade. Owner, executor and expiry are set once, when the task starts, and the life-cycle
///      state is private: the task's own code cannot write it.
///
///   What the life cycle cannot guarantee is what `_run` does with the budget: that is the task's own code and has to
///   be read.
///
///   A task starts in one of two ways. A task written for one job inherits `TaskBase` below: it starts at deployment
///   and belongs to the wallet that deployed it. The one prebuilt task (RouterBuyTask) is started by its factory.
abstract contract TaskLifecycle {
    enum Status { None, Pending, Executed, Cancelled, Expired }

    /// @notice Longest time a task may stay open (checked against `expiry` at deployment).
    uint256 public constant MAX_LIFETIME = 30 days;
    /// @notice Most ERC-20 tokens one task may track.
    uint256 public constant MAX_TRACKED = 16;

    /// @dev Gas given to the owner when native coin is returned automatically. An EOA or an EIP-7702 account needs far
    ///      less; the cap keeps the owner's receiving code from sinking a transaction someone else pays for. Coin that
    ///      could not be delivered stays in the task for `sweep(address(0))`, which has no cap.
    uint256 private constant RETURN_GAS = 50_000;
    /// @dev Gas given to each token call when tracked tokens are returned automatically, for the same reason.
    uint256 private constant RETURN_TOKEN_GAS = 300_000;

    address private _owner;
    uint64 private _expiry;
    Status private _status;
    uint8 private _phase; // 0 idle, 1 inside a life-cycle function, 2 inside _run
    address private _executor;
    address[] private _tokens;
    mapping(address => bool) private _tracked;
    address[] private _grantTokens;
    address[] private _grantSpenders;

    event TaskCreated(address indexed owner, address indexed executor, uint64 expiry);
    event Executed();
    event Cancelled();
    event Expired();
    /// @notice An asset left the task for the owner when the task closed (`token` is the zero address for native coin).
    ///   `delivered` false: the transfer failed and the asset is still in the task, for `sweep`.
    event Returned(address indexed token, uint256 amount, bool delivered);
    event Swept(address indexed token, uint256 amount);
    event OwnerCall(address indexed target, uint256 value, bytes4 selector);

    error NotOwner();
    error NotExecutor();
    error NotStarted();
    error AlreadyStarted();
    error NotPending();
    error NotReady();
    error NotRunning();
    error TaskExpired();
    error NotExpiredYet();
    error Reentrancy();
    error BadOwner();
    error BadExecutor();
    error BadExpiry();
    error BadToken();
    error BadTarget();
    error NoCode();
    error CallFailed();
    error TransferFailed();

    /// @notice Native coin: a top-up of the budget, or a refund from a call the task made.
    receive() external payable {
        if (_status == Status.None) revert NotStarted();
    }

    /// @dev Start the task: set its roles and deadline, once. `expiry_` is a Unix time, later than now and at most
    ///      MAX_LIFETIME away.
    function _start(address owner_, address executor_, uint64 expiry_) internal {
        if (_status != Status.None) revert AlreadyStarted();
        if (owner_ == address(0)) revert BadOwner();
        if (executor_ == address(0)) revert BadExecutor();
        if (expiry_ <= block.timestamp || expiry_ - block.timestamp > MAX_LIFETIME) revert BadExpiry();
        _owner = owner_;
        _executor = executor_;
        _expiry = expiry_;
        _status = Status.Pending;
        emit TaskCreated(owner_, executor_, expiry_);
    }

    // ------------------------------------------------------------------ the task's own logic

    /// @dev The on-chain condition for running, checked before `_run`. `args` are the bytes the executor passed to
    ///      `execute`. The default is "no condition": the timing is the executor's.
    function _condition(bytes calldata args) internal view virtual returns (bool) {
        args;
        return true;
    }

    /// @dev What the task does, once. Revert to refuse: a reverted run leaves the task Pending. Everything `args`
    ///      contain was chosen by the executor: check whatever must not be left to it.
    function _run(bytes calldata args) internal virtual;

    // ------------------------------------------------------------------ life cycle

    /// @notice Run the task. Executor only, once, while Pending and not past the expiry.
    /// @param args input for the task's hooks (empty when the task takes none)
    function execute(bytes calldata args) external {
        if (msg.sender != _executor) revert NotExecutor();
        _enter();
        if (_status != Status.Pending) revert NotPending();
        if (block.timestamp > _expiry) revert TaskExpired();
        if (!_condition(args)) revert NotReady();
        _status = Status.Executed;
        _phase = 2;
        _run(args);
        _phase = 1;
        emit Executed();
        _settle();
        _phase = 0;
    }

    /// @notice Close the task and take everything back. Owner only, while Pending.
    function cancel() external {
        if (msg.sender != _owner) revert NotOwner();
        _enter();
        if (_status != Status.Pending) revert NotPending();
        _status = Status.Cancelled;
        emit Cancelled();
        _settle();
        _phase = 0;
    }

    /// @notice Close a task whose expiry has passed. Anyone may call; the assets go to the owner.
    function expire() external {
        _enter();
        if (_status != Status.Pending) revert NotPending();
        if (block.timestamp <= _expiry) revert NotExpiredYet();
        _status = Status.Expired;
        emit Expired();
        _settle();
        _phase = 0;
    }

    /// @notice Send the task's whole balance of one ERC-20 (the zero address means native coin) to the owner.
    ///   The owner may call at any time; anyone may call once the task is closed.
    function sweep(address token) external returns (uint256 amount) {
        _enter();
        if (_status == Status.None) revert NotStarted();
        if (_status == Status.Pending && msg.sender != _owner) revert NotOwner();
        if (token == address(0)) {
            amount = address(this).balance;
            if (amount != 0) {
                (bool ok,) = _owner.call{value: amount}("");
                if (!ok) revert TransferFailed();
            }
        } else {
            amount = _balanceOf(token);
            if (amount != 0) _tokenCall(token, abi.encodeWithSelector(0xa9059cbb, _owner, amount));
        }
        emit Swept(token, amount);
        _phase = 0;
    }

    /// @notice Any call, made as the task contract. Owner only: for whatever a run left bound to the task's address
    ///   (a later claim, an NFT, an unusual asset). The executor cannot use it.
    function ownerCall(address target, uint256 value, bytes calldata data) external payable returns (bytes memory ret) {
        if (msg.sender != _owner) revert NotOwner();
        _enter();
        if (target == address(this)) revert BadTarget();
        bool ok;
        (ok, ret) = target.call{value: value}(data);
        if (!ok) _bubble(ret);
        emit OwnerCall(target, value, data.length >= 4 ? bytes4(data) : bytes4(0));
        _phase = 0;
    }

    // ------------------------------------------------------------------ views

    /// @notice The wallet the task belongs to. The only address assets are ever returned to.
    function owner() public view returns (address) {
        return _owner;
    }

    /// @notice The only address that may call `execute`.
    function executor() public view returns (address) {
        return _executor;
    }

    /// @notice Unix time after which the task can no longer run.
    function expiry() public view returns (uint64) {
        return _expiry;
    }

    function status() public view returns (Status) {
        return _status;
    }

    /// @notice Whether `execute(args)` would pass the base checks and the task's condition right now.
    function ready(bytes calldata args) external view returns (bool) {
        return _status == Status.Pending && block.timestamp <= _expiry && _condition(args);
    }

    /// @notice Roles, deadline, state and native balance in one call.
    function info() external view returns (address owner_, address executor_, uint64 expiry_, Status status_, uint256 nativeBalance) {
        return (_owner, _executor, _expiry, _status, address(this).balance);
    }

    /// @notice The ERC-20 tokens returned to the owner when the task closes.
    function tokens() external view returns (address[] memory) {
        return _tokens;
    }

    // ------------------------------------------------------------------ tools for the hooks

    /// @dev Track an ERC-20: whatever the task holds of it goes back to the owner when the task closes. Call it in the
    ///      constructor for tokens known in advance, or in `_run` for a token named at run time.
    function _track(address token) internal {
        if (_tracked[token]) return;
        if (token == address(0) || _tokens.length == MAX_TRACKED) revert BadToken();
        _tracked[token] = true;
        _tokens.push(token);
    }

    /// @dev Take `amount` of `token` from the owner's allowance to this contract. Only inside `_run`.
    function _pull(address token, uint256 amount) internal {
        if (_phase != 2) revert NotRunning();
        _track(token);
        _tokenCall(token, abi.encodeWithSelector(0x23b872dd, _owner, address(this), amount));
    }

    /// @dev Approve `spender` for exactly `amount` of `token`. Only inside `_run`; reset to zero when the run ends.
    function _approve(address token, address spender, uint256 amount) internal {
        if (_phase != 2) revert NotRunning();
        _track(token);
        _grantTokens.push(token);
        _grantSpenders.push(spender);
        _tokenCall(token, abi.encodeWithSelector(0x095ea7b3, spender, amount));
    }

    /// @dev A call to a contract whose interface is not declared: reverts with the target's own error, and refuses an
    ///      address without code (such a call would "succeed" and keep the value). Only inside `_run`.
    function _call(address target, uint256 value, bytes memory data) internal returns (bytes memory ret) {
        if (_phase != 2) revert NotRunning();
        if (target.code.length == 0) revert NoCode();
        bool ok;
        (ok, ret) = target.call{value: value}(data);
        if (!ok) _bubble(ret);
    }

    // ------------------------------------------------------------------ receiving NFTs (a call may mint one to the task)

    function onERC721Received(address, address, uint256, bytes calldata) external pure returns (bytes4) {
        return 0x150b7a02;
    }

    function onERC1155Received(address, address, uint256, uint256, bytes calldata) external pure returns (bytes4) {
        return 0xf23a6e61;
    }

    function onERC1155BatchReceived(address, address, uint256[] calldata, uint256[] calldata, bytes calldata) external pure returns (bytes4) {
        return 0xbc197c81;
    }

    function supportsInterface(bytes4 id) external pure returns (bool) {
        return id == 0x01ffc9a7 || id == 0x150b7a02 || id == 0x4e2312e0;
    }

    // ------------------------------------------------------------------ internals

    function _enter() private {
        if (_phase != 0) revert Reentrancy();
        _phase = 1;
    }

    /// @dev Closing a task: reset what the run approved, then return tracked tokens and native coin to the owner.
    ///      Nothing in here can revert: a transfer that fails is reported and left for `sweep`.
    function _settle() private {
        for (uint256 i = _grantTokens.length; i != 0; --i) {
            (bool reset,) = _grantTokens[i - 1].call{gas: RETURN_TOKEN_GAS}(abi.encodeWithSelector(0x095ea7b3, _grantSpenders[i - 1], 0));
            reset; // best effort: a token that refuses leaves an allowance on a contract that holds nothing
        }
        delete _grantTokens;
        delete _grantSpenders;

        uint256 count = _tokens.length;
        for (uint256 i; i < count; ++i) {
            address token = _tokens[i];
            (bool read, bytes memory data) = token.staticcall{gas: RETURN_TOKEN_GAS}(abi.encodeWithSelector(0x70a08231, address(this)));
            if (!read || data.length < 32) {
                emit Returned(token, 0, false);
                continue;
            }
            uint256 amount = abi.decode(data, (uint256));
            if (amount == 0) continue;
            (bool ok, bytes memory ret) = token.call{gas: RETURN_TOKEN_GAS}(abi.encodeWithSelector(0xa9059cbb, _owner, amount));
            emit Returned(token, amount, _succeeded(ok, ret));
        }

        uint256 coin = address(this).balance;
        if (coin != 0) {
            (bool ok,) = _owner.call{value: coin, gas: RETURN_GAS}("");
            emit Returned(address(0), coin, ok);
        }
    }

    function _balanceOf(address token) private view returns (uint256) {
        (bool ok, bytes memory data) = token.staticcall(abi.encodeWithSelector(0x70a08231, address(this)));
        if (!ok || data.length < 32) revert TransferFailed();
        return abi.decode(data, (uint256));
    }

    /// @dev transfer / transferFrom / approve that must succeed (tokens that return nothing count as success).
    function _tokenCall(address token, bytes memory data) private {
        if (token.code.length == 0) revert NoCode();
        (bool ok, bytes memory ret) = token.call(data);
        if (!_succeeded(ok, ret)) revert TransferFailed();
    }

    function _succeeded(bool ok, bytes memory ret) private pure returns (bool) {
        return ok && (ret.length == 0 || (ret.length >= 32 && abi.decode(ret, (uint256)) != 0));
    }

    function _bubble(bytes memory ret) private pure {
        if (ret.length == 0) revert CallFailed();
        assembly ("memory-safe") {
            revert(add(ret, 32), mload(ret))
        }
    }
}

/// @title TaskBase — the base of a task written for one job
/// @notice Inherit this, add a constructor and the two hooks, and deploy the result from the wallet the task is for.
///   The task starts at deployment and the deployer is its owner; value sent with the deployment is its native
///   budget (the task's own constructor must be `payable` to accept it).
///   Keep a task to a constructor and the two hooks: no external or public functions of its own, no fallback, no
///   assembly, no delegatecall. Then the entry points of the deployed contract are exactly the ones TaskLifecycle
///   declares.
abstract contract TaskBase is TaskLifecycle {
    /// @param executor_ the trigger address
    /// @param expiry_ Unix time, later than now and at most MAX_LIFETIME away
    constructor(address executor_, uint64 expiry_) payable {
        _start(msg.sender, executor_, expiry_);
    }
}
