#!/usr/bin/env bash
# One-time setup of the NetLab lab host inside WSL2 Ubuntu (or any Debian/Ubuntu Linux).
#
#   sudo bash /mnt/d/Network_Automation_LABS/shared/lab/netlab/setup-wsl.sh
#
# Installs: Docker Engine (in this distro), containerlab, vrnetlab (image builders), make, git.
# Safe to re-run: each step checks before it changes anything.
set -euo pipefail

VRNETLAB_DIR="${NETLAB_VRNETLAB_DIR:-/opt/vrnetlab}"
VRNETLAB_REPO="https://github.com/srl-labs/vrnetlab.git"
TARGET_USER="${SUDO_USER:-${USER}}"

say() { printf '\n==> %s\n' "$*"; }

if [[ $EUID -ne 0 ]]; then
  echo "run with sudo: sudo bash $0" >&2
  exit 1
fi

# --- 1. systemd (Docker Engine runs as a service) --------------------------------------
if [[ "$(ps -p 1 -o comm=)" != "systemd" ]]; then
  say "Enabling systemd in /etc/wsl.conf"
  if ! grep -q '^systemd=true' /etc/wsl.conf 2>/dev/null; then
    printf '[boot]\nsystemd=true\n' >> /etc/wsl.conf
  fi
  echo "Now run 'wsl --shutdown' in Windows PowerShell, reopen Ubuntu and re-run this script."
  exit 0
fi

# --- 2. Docker Engine -------------------------------------------------------------------
if docker info --format '{{.OperatingSystem}}' 2>/dev/null | grep -q 'Docker Desktop'; then
  cat <<'EOF'
This distro is using Docker Desktop's engine. containerlab needs Docker Engine installed here.
In Docker Desktop: Settings > Resources > WSL integration > turn OFF "Ubuntu", Apply.
(Docker Desktop keeps working for everything else, e.g. the repo's mock APIs.)
Then re-run this script.
EOF
  exit 1
fi

say "Base packages"
apt-get update -q -o DPkg::Lock::Timeout=600 -o Acquire::AllowReleaseInfoChange::Label=true
apt-get install -y -q -o DPkg::Lock::Timeout=600 ca-certificates curl git make gnupg python3 python3-yaml

if ! command -v dockerd >/dev/null 2>&1; then
  say "Installing Docker Engine (download.docker.com)"
  install -m 0755 -d /etc/apt/keyrings
  curl -fsSL https://download.docker.com/linux/ubuntu/gpg -o /etc/apt/keyrings/docker.asc
  chmod a+r /etc/apt/keyrings/docker.asc
  . /etc/os-release
  echo "deb [arch=$(dpkg --print-architecture) signed-by=/etc/apt/keyrings/docker.asc] \
https://download.docker.com/linux/ubuntu ${VERSION_CODENAME} stable" \
    > /etc/apt/sources.list.d/docker.list
  apt-get update -q -o DPkg::Lock::Timeout=600 -o Acquire::AllowReleaseInfoChange::Label=true
  apt-get install -y -q -o DPkg::Lock::Timeout=600 docker-ce docker-ce-cli containerd.io docker-buildx-plugin docker-compose-plugin
fi
systemctl enable --now docker

# --- 3. containerlab --------------------------------------------------------------------
if ! command -v containerlab >/dev/null 2>&1; then
  say "Installing containerlab (netdevops apt repo)"
  echo "deb [trusted=yes] https://netdevops.fury.site/apt/ /" \
    > /etc/apt/sources.list.d/netdevops.list
  apt-get update -q -o DPkg::Lock::Timeout=600 -o Acquire::AllowReleaseInfoChange::Label=true
  apt-get install -y -q -o DPkg::Lock::Timeout=600 containerlab
fi
containerlab version | head -3

# --- 4. vrnetlab (builds PA-VM, N9Kv, C8000v, IOL images from your vendor files) ------------
if [[ ! -d "${VRNETLAB_DIR}/.git" ]]; then
  say "Cloning vrnetlab to ${VRNETLAB_DIR}"
  git clone --depth 1 "${VRNETLAB_REPO}" "${VRNETLAB_DIR}"
fi
git -C "${VRNETLAB_DIR}" log -1 --format='vrnetlab at %h (%cs)'

# --- 5. groups --------------------------------------------------------------------------
say "Adding ${TARGET_USER} to docker and kvm groups"
usermod -aG docker,kvm "${TARGET_USER}"
getent group clab_admins >/dev/null && usermod -aG clab_admins "${TARGET_USER}"

say "Done. Close and reopen Ubuntu (group changes), then from Windows run: netlab doctor"
