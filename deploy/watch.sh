#!/usr/bin/env bash
# Ask GitHub for the newest commit on main, and deploy when it changes.
#
# setup.sh installs this as /usr/local/bin/bookloader-watch, and
# bookloader-watch.service keeps it running. Each check only asks for a commit
# ID, over an SSH connection that stays open. Checks and deployments take turns
# in this one loop, so they cannot overlap.
set -euo pipefail

INTERVAL=${BOOKLOADER_INTERVAL:-1} # whole seconds between checks
DEPLOY=${BOOKLOADER_DEPLOY:-/usr/local/bin/bookloader-deploy}
MAX_WAIT=60 # longest wait between checks while GitHub is not answering

export GIT_DIR=${BOOKLOADER_ROOT:-/srv/bookloader}/repo.git

if [[ ! $INTERVAL =~ ^[1-9][0-9]{0,4}$ ]]; then
    echo "BOOKLOADER_INTERVAL must be a whole number of seconds, 1 or more." >&2
    exit 1
fi

echo "Checking for changes every $INTERVAL s."
handled=
wait=$INTERVAL
while true; do
    ok=yes
    if newest=$(timeout 20 git ls-remote --exit-code origin refs/heads/main 2>&1); then
        if [[ $newest != "$handled" ]]; then
            code=0
            "$DEPLOY" || code=$?
            # 0 to 2 are final answers for this commit. Others, such as a lost
            # connection or a deployment started by hand, are worth a retry.
            if ((code <= 2)); then
                handled=$newest
            else
                ok=no
            fi
        fi
    else
        ok=no
        if ((wait == INTERVAL)); then
            echo "Can't check for changes, will keep trying: $newest" >&2
        fi
    fi

    if [[ $ok == yes ]]; then
        wait=$INTERVAL
    else
        wait=$((wait * 2 > MAX_WAIT ? MAX_WAIT : wait * 2))
        wait=$((wait < INTERVAL ? INTERVAL : wait))
    fi
    sleep "$wait"
done
