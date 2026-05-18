#!/usr/bin/env bash
set -Eeuo pipefail

WORKSPACE="${WORKSPACE:-/workspace/ros1-otel}"

fail() {
  echo "check_agent_sandbox: $*" >&2
  exit 1
}

pass() {
  echo "ok: $*"
}

[ "$(id -u)" != "0" ] || fail "agent is running as root"
pass "running as non-root user $(id -un) uid=$(id -u) gid=$(id -g)"

[ -d "${WORKSPACE}" ] || fail "workspace mount missing: ${WORKSPACE}"
WORKSPACE_REAL="$(cd "${WORKSPACE}" && pwd -P)"
PWD_REAL="$(pwd -P)"
case "${PWD_REAL}" in
  "${WORKSPACE_REAL}" | "${WORKSPACE_REAL}"/*)
    pass "current directory is inside isolated workspace: ${PWD_REAL}"
    ;;
  *)
    fail "current directory is outside workspace: ${PWD_REAL}"
    ;;
esac

touch "${WORKSPACE}/.sandbox-write-test" \
  || fail "cannot write to mounted workspace"
rm -f "${WORKSPACE}/.sandbox-write-test"
pass "workspace is writable"

if [ -e /var/run/docker.sock ]; then
  fail "host Docker socket is visible"
fi
pass "host Docker socket is not mounted"

if [ -d /Users/sumanthrc/ai_sandbox/opentelemetry ]; then
  fail "parent opentelemetry directory is visible"
fi
pass "parent opentelemetry directory is not visible"

if [ -d /Users/sumanthrc/ai_sandbox/.agents ]; then
  fail "parent .agents directory is visible"
fi
pass "parent .agents directory is not visible"

if touch /root/.sandbox-root-test >/dev/null 2>&1; then
  rm -f /root/.sandbox-root-test
  fail "agent can write to /root"
fi
pass "cannot write to /root"

if touch /usr/local/.sandbox-rootfs-test >/dev/null 2>&1; then
  rm -f /usr/local/.sandbox-rootfs-test
  fail "agent can write to /usr/local"
fi
pass "cannot write to /usr/local"

if touch /etc/.sandbox-rootfs-test >/dev/null 2>&1; then
  rm -f /etc/.sandbox-rootfs-test
  fail "agent can write to /etc"
fi
pass "cannot write to /etc"

touch /tmp/.sandbox-tmp-test \
  || fail "cannot write to /tmp scratch space"
rm -f /tmp/.sandbox-tmp-test
pass "tmpfs scratch space is writable"

printenv CODEX_HOME | grep -qx "${WORKSPACE}/.codex" \
  || fail "CODEX_HOME is not scoped to workspace: ${CODEX_HOME:-unset}"
pass "CODEX_HOME is scoped to workspace"

printenv HOME | grep -qx "${WORKSPACE}/.home" \
  || fail "HOME is not scoped to workspace: ${HOME:-unset}"
pass "HOME is scoped to workspace"

echo "Sandbox checks passed."
