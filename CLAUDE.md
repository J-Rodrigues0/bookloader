# bookloader

Web app that searches several sites for free books. Runs on a Raspberry Pi 4 (2 GB, ARM64), next to pi-status.

- Run: `python3 app.py`, then open http://127.0.0.1:8081
- Test: `python3 -m unittest`
- Use only the Python standard library unless the task asks for a dependency.
- Add only sites that offer books legally for free. Follow each site's rules for programs, and send the user agent in `sources.py`.
- The deployment writes the commit into `VERSION`. Never commit that file.
- Lint the scripts: `shellcheck deploy/*.sh`
- The OpenSpec skills (`/openspec-propose` and others) need its command. If `openspec --version` fails, run `npm install -g @fission-ai/openspec@latest`. João wants its usage statistics off, so before any other `openspec` command in a session, run `OPENSPEC_TELEMETRY=0 openspec config set telemetry.enabled false`.
- The Pi installs `main` by itself within seconds of a merge. Cloud sessions cannot reach it, so ask for the version shown on the page to confirm a deployment.

## Done means

- Tests cover the change, and all tests pass. Tests never contact the book sites.
- `README.md` matches how the app behaves.
- The change goes through a pull request, never straight to `main`. João asked for pull requests to be merged once the checks pass, without waiting for a review.
- If the change touches `deploy/`, tell João to run the update commands in `README.md` on the Pi.
