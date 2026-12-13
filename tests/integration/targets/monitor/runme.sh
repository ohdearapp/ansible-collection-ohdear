#!/usr/bin/env bash
# Copyright (c) Oh Dear
# GNU General Public License v3.0+ (see LICENSES/GPL-3.0-or-later.txt or https://www.gnu.org/licenses/gpl-3.0.txt)
# SPDX-License-Identifier: GPL-3.0-or-later

# Runs real playbooks against the fake Oh Dear API in tests/integration/targets/setup_fake_ohdear, never against ohdear.app.

set -euo pipefail

python="${ANSIBLE_TEST_PYTHON_INTERPRETER:-python3}"
workdir="$(mktemp -d)"
token="integration-token-$RANDOM$RANDOM"

"$python" ../setup_fake_ohdear/fake_ohdear.py --port 0 --port-file "$workdir/port" --token "$token" --team-id 1 --team-id 2 \
  > "$workdir/fake.log" 2>&1 &
fake_pid=$!
trap 'kill "$fake_pid" 2>/dev/null || true; rm -rf "${workdir:?}"' EXIT

for _ in $(seq 1 50); do
  [ -s "$workdir/port" ] && break
  sleep 0.1
done
if [ ! -s "$workdir/port" ]; then
  echo "The fake Oh Dear API did not start:" >&2
  cat "$workdir/fake.log" >&2
  exit 1
fi
port="$(cat "$workdir/port")"

export OHDEAR_TOKEN="$token"
export OHDEAR_API_URL="http://127.0.0.1:$port"
unset OHDEAR_TEAM_ID
export ANSIBLE_LOCALHOST_WARNING=false

ansible-playbook monitor.yml "$@"
ansible-playbook monitor_info.yml "$@"

# The token must never show up in the output, not even at the highest verbosity.
ansible-playbook leak.yml -vvvv > "$workdir/leak.log" 2>&1 || true
if grep -q "$token" "$workdir/leak.log"; then
  echo "The API token appears in the output of leak.yml:" >&2
  grep -n "$token" "$workdir/leak.log" >&2
  exit 1
fi
grep -q "Monitor 999 does not exist" "$workdir/leak.log"

