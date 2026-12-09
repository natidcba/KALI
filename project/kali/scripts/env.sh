# source scripts/env.sh   -> makes the three Python packages importable without installing them
ROOT="$(cd "$(dirname "${BASH_SOURCE[0]:-$0}")/.." && pwd)"
export PYTHONPATH="$ROOT/packages/protocol:$ROOT/services/control_plane:$ROOT/services/windows_agent${PYTHONPATH:+:$PYTHONPATH}"
