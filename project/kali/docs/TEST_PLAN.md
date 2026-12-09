# KALI Test Plan

## Unit tests
- Pairing challenge expiry, one-time use, rate limiting.
- Credential rotation and revocation.
- Tool schema validation and permission checks.
- Path traversal and symlink escape rejection.
- File organization collision and rollback behavior.
- AI tool registry rejects unknown tools and invalid arguments.

## Integration tests
- Phone/test client pairs with Windows agent.
- Agent heartbeat and presence state.
- Command request/result lifecycle.
- Multiple agents enrolled and independently disconnected.
- File search restricted to selected roots.

## Android tests
- Push-to-talk permission flow.
- Launch supported app intent.
- Scoped file/media access.
- Visible microphone state and service notification behavior.
- Unsupported app search explains limitation.

## Release checks
- Python formatting, lint, type checks, pytest.
- Flutter analyze, unit/widget tests, Android build.
- Dependency audit and secret scan.
- Manual security review of remote networking and agent permissions.
