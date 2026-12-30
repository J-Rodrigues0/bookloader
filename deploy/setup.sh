#!/usr/bin/env bash
# Prepare a Raspberry Pi to run bookloader. Safe to run again.
#
#   sudo ./setup.sh [KEY]
#
# KEY is the private half of a read-only deploy key for the repository. It is
# needed the first time, and later only to replace the key.
set -euo pipefail

if [[ $EUID -ne 0 ]]; then
    echo "Run this with sudo." >&2
    exit 1
fi

here=$(cd "$(dirname "$0")" && pwd)
home=/home/bookloader-deploy
key=${1:-}
repo=git@github.com:J-Rodrigues0/bookloader.git

if [[ -n $key ]]; then
    if ! ssh-keygen -y -P "" -f "$key" >/dev/null; then
        echo "$key is not a private key without a passphrase." >&2
        exit 1
    fi
elif [[ ! -f $home/.ssh/id_ed25519 ]]; then
    echo "Pass the deploy key: sudo $0 KEY" >&2
    exit 1
fi

apt-get install -y git curl python3

id bookloader-deploy >/dev/null 2>&1 || useradd --create-home --shell /bin/bash bookloader-deploy
install -d -o bookloader-deploy -g bookloader-deploy -m 755 /srv/bookloader
install -d -o bookloader-deploy -g bookloader-deploy -m 700 "$home/.ssh"

if [[ -n $key ]]; then
    install -o bookloader-deploy -g bookloader-deploy -m 600 "$key" "$home/.ssh/id_ed25519"
fi

# GitHub's published host key:
# https://docs.github.com/en/authentication/keeping-your-account-and-data-secure/githubs-ssh-key-fingerprints
echo "github.com ssh-ed25519 AAAAC3NzaC1lZDI1NTE5AAAAIOMqqnkVzrm0SdG6UOoqKLsabgH5C9okWi0dh2l9GKJl" \
    >"$home/.ssh/known_hosts"

# Reuse one connection for the frequent checks instead of signing in each time.
cat >"$home/.ssh/config" <<'CONFIG'
Host github.com
    BatchMode yes
    ConnectTimeout 10
    ServerAliveInterval 15
    ControlMaster auto
    ControlPath ~/.ssh/control-%C
    ControlPersist 60
CONFIG

if [[ ! -d /srv/bookloader/repo.git ]]; then
    sudo -u bookloader-deploy git init -q --bare /srv/bookloader/repo.git
    sudo -u bookloader-deploy git --git-dir=/srv/bookloader/repo.git remote add origin "$repo"
fi

# Root owns the installed copy, so a merge cannot change how deployments work.
install -m 755 "$here/deploy.sh" /usr/local/bin/bookloader-deploy
install -m 755 "$here/watch.sh" /usr/local/bin/bookloader-watch
install -m 644 "$here"/bookloader.service "$here"/bookloader-watch.service \
    /etc/systemd/system/
[[ -f /etc/default/bookloader ]] ||
    echo "BOOKLOADER_INTERVAL=1" >/etc/default/bookloader

sudoers=$(mktemp)
echo "bookloader-deploy ALL=(root) NOPASSWD: /usr/bin/systemctl restart bookloader.service" >"$sudoers"
visudo -cqf "$sudoers"
install -m 440 "$sudoers" /etc/sudoers.d/bookloader
rm -f "$sudoers"

systemctl daemon-reload
systemctl enable bookloader.service bookloader-watch.service
# Apply changes to the service if the app is already running.
systemctl try-restart bookloader.service
systemctl restart bookloader-watch.service

cat <<'MSG'

Setup is done. The app is installed within about a minute. To watch it happen:

  journalctl -fu bookloader-watch
MSG
