#!/usr/bin/env bash
# Install the newest commit on main, restart the app, and check its health.
# Goes back to the previous version if the new one does not come up.
#
# setup.sh installs this as /usr/local/bin/bookloader-deploy, and watch.sh runs
# it when main changes. A version that failed is not tried again, unless you pass
# --retry, because each try interrupts the running app.
# Exit codes: 0 running, 1 failed (previous version kept), 2 app is down,
# 75 another deployment is running, anything else is an error such as no network.
set -euo pipefail

# The variables exist for the tests. The Pi uses the defaults.
ROOT=${BOOKLOADER_ROOT:-/srv/bookloader}
HEALTH_URL=${BOOKLOADER_HEALTH_URL:-http://127.0.0.1:8081/health}
HEALTH_TRIES=${BOOKLOADER_HEALTH_TRIES:-20}
RESTART=${BOOKLOADER_RESTART:-sudo -n /usr/bin/systemctl restart bookloader.service}

export GIT_DIR=$ROOT/repo.git
RELEASES=$ROOT/releases
CURRENT=$ROOT/current
FAILED=$ROOT/failed

healthy() { # healthy VERSION: is this version answering?
    local try status
    for ((try = 0; try < HEALTH_TRIES; try++)); do
        status=$(curl -fsS --noproxy 127.0.0.1 --max-time 3 "$HEALTH_URL" 2>/dev/null) || true
        if [[ $status == *"\"version\": \"$1\""* ]]; then
            return 0
        fi
        sleep 1
    done
    return 1
}

activate() { # activate VERSION: point "current" at it and restart the app
    ln -sfn "releases/$1" "$CURRENT.new" &&
        mv -T "$CURRENT.new" "$CURRENT" &&
        bash -c "$RESTART" 9>&-
}

mkdir -p "$RELEASES"
exec 9>"$ROOT/deploy.lock"
if ! flock -n 9; then
    echo "Another deployment is running." >&2
    exit 75
fi

# Close the lock for ssh, which can stay open in the background after this.
git fetch --quiet origin +refs/heads/main:refs/heads/main 9>&-
version=$(git rev-parse --short=12 refs/heads/main)
previous=
if [[ -L $CURRENT ]]; then
    previous=$(basename "$(readlink "$CURRENT")")
fi

if [[ $previous == "$version" ]]; then
    if HEALTH_TRIES=1 healthy "$version"; then
        echo "Already running $version."
        exit 0
    fi
fi

if [[ ${1:-} != --retry && -f $FAILED && $(<"$FAILED") == "$version" ]]; then
    echo "Skipping $version, which failed before. Merge a fix, or use --retry." >&2
    exit 1
fi

if [[ $previous == "$version" ]]; then
    previous=
else
    rm -rf "${RELEASES:?}/$version" "$RELEASES"/.new.*
    new=$(mktemp -d "$RELEASES/.new.XXXXXX")
    git archive refs/heads/main | tar -x -C "$new"
    echo "$version" >"$new/VERSION"
    chmod -R a+rX "$new"
    mv "$new" "$RELEASES/$version"
fi

echo "Deploying $version (was: ${previous:-nothing})."
if activate "$version" && healthy "$version"; then
    find "$RELEASES" -mindepth 1 -maxdepth 1 \
        ! -name "$version" ! -name "${previous:-$version}" -exec rm -rf {} +
    rm -f "$FAILED"
    echo "Running $version."
    exit 0
fi

echo "$version did not become healthy." >&2
echo "$version" >"$FAILED"
if [[ -n $previous ]] && activate "$previous" && healthy "$previous"; then
    rm -rf "${RELEASES:?}/$version"
    echo "Rolled back to $previous." >&2
    exit 1
fi
echo "The app is down. See: journalctl -u bookloader" >&2
exit 2
