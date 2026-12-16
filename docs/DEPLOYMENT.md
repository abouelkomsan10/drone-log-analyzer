# Deployment

## Local (Windows 11)

`Start_DroneLog_Analyzer.bat` (repository root):

1. If port 8502 is listening: requests `/app/static/dronelog_id.txt`. If it is DroneLog Analyzer, it opens the browser and exits. Otherwise it prints an error and exits **without touching the other program**.
2. Creates `.venv` (Python 3.12 via `py -3.12`, else `python`) if missing.
3. Runs `pip install -r requirements.txt` only when `requirements.txt` differs from `.venv/requirements.installed`.
4. Starts `streamlit run app.py --server.port 8502 --server.address 127.0.0.1 --server.headless true` in its **own minimised window**, so the server keeps running after the launcher and any IDE/agent session close. Close that window to stop it.
5. Waits up to 90 s for the identity file, then opens **http://localhost:8502**.

Port 8501 is never used. Manual start: see the README.

## Streamlit Community Cloud (**deployed**: https://dronelog-analytics.streamlit.app/)

The app is deployed by the owner from repository `abouelkomsan10/drone-log-analyzer`, branch `main`, file `app.py`. The repository meets the Community Cloud requirements:

| Requirement | How it is met |
|---|---|
| Linux, Python 3.12 | verified: `pip download --platform manylinux… --python-version 3.12 --only-binary=:all: -r requirements.txt` resolves binary wheels for all 7 packages (no compilation needed); choose **Python 3.12** under *Advanced settings* when creating the app |
| Entry point | `app.py` |
| Dependencies | `requirements.txt` (pinned) |
| Upload limit | `.streamlit/config.toml` → `server.maxUploadSize = 50` (MB) |
| Port/address | not set in `config.toml` (passed by the launcher locally), so the cloud defaults apply |
| No paid APIs / database | none used |
| Public demo data | `data/sample/` (synthetic, labelled) |
| No persistent storage of uploads | uploads live only in `st.session_state` in memory |
| No cross-session caching of private data | `st.cache_resource` is used only for the public synthetic demo flights |
| Privacy notice | sidebar and upload page warn against uploading sensitive logs |
| Memory | ≤ 4 flights per session; one analysis per flight; one raw CSV kept during mapping. Measured locally: ≈ 1 s analysis and ≤ 60 MB peak allocation per flight; server working set ≈ 320 MB after the full browser QA suite (many sessions) |
| Session isolation | verified in a real browser: an upload in one session is not visible in another |

### Steps used to deploy and verify

1. Create the GitHub repository `abouelkomsan10/drone-log-analyzer` and push `main` (see below).
2. On https://share.streamlit.io: *Create app* → repository `abouelkomsan10/drone-log-analyzer`, branch `main`, file `app.py`, custom subdomain `dronelog-analytics` (`drone-log-analyzer` belongs to an unrelated app), *Advanced settings* → Python 3.12.
3. After it starts, verify it from a **signed-out** browser. The automated suite uses a fresh browser profile (= signed out) and can target the public URL:
   `python scripts/e2e_browser_qa.py --base https://<your-subdomain>.streamlit.app/~/+ --out docs/qa_cloud` (the `/~/+` path serves the app itself without Streamlit's outer frame)
   (it exercises every page, control, language, theme, viewport, uploads and downloads).
4. Add the *Live demo* link to both README files (done).

## GitHub (**published**)

* Local repository with a repo-only identity: `Ahmed AboAlkomsan <239212026+abouelkomsan10@users.noreply.github.com>`.
* `.gitignore` excludes `.venv/`, `data/external/` and `*.ulg` (real logs), secrets, `.claude/`, caches.
* CI: `.github/workflows/ci.yml` (Ubuntu, Python 3.12, regenerates synthetic labels, runs pytest).
* GitHub CLI on this machine is signed in as `abouelkomsan10` (repo, workflow scopes); the repository name `drone-log-analyzer` was free on 2026-12-15.
* Release text: [RELEASE_NOTES.md](RELEASE_NOTES.md).

Publishing commands (already run):

```powershell
gh repo create abouelkomsan10/drone-log-analyzer --public --source . --remote origin --push --description "Post-flight analysis of PX4 ULog/CSV drone telemetry: metrics, battery energy, vibration spectra, explainable anomaly detection, HTML reports (EN/RU)"
```

```powershell
gh release create v1.0.0 --title "DroneLog Analyzer v1.0.0" --notes-file docs/RELEASE_NOTES.md
```

**Status 2026-12-16:** GitHub is published (repository, release v1.0.0, CI green on Ubuntu: 117 passed, 4 skipped because the real logs are not in the repository). The app is public at **https://dronelog-analytics.streamlit.app/**. Note: `drone-log-analyzer.streamlit.app` (with hyphens) is an *unrelated* app and must not be cited.

**Online check (16 Dec 2026):** the public app at https://dronelog-analytics.streamlit.app/ was opened from a fresh, signed-out browser profile; it loads without sign-in, and its identity file matches this project. The full real-browser suite against the public URL was **not completed**: it was stopped early, after 190 checks passed and 1 failed (the session-isolation check did not see an uploaded file appear in its own session; cause not investigated). All other test results in [TEST_REPORT.md](TEST_REPORT.md) come from the local application. To run the full online suite later:

```powershell
python scripts/e2e_browser_qa.py --base https://dronelog-analytics.streamlit.app/~/+ --out docs/qa_cloud
```
