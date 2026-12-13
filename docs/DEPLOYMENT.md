# Deployment

## Local (Windows 11)

`Start_DroneLog_Analyzer.bat` (repository root):

1. If port 8502 is listening: requests `/app/static/dronelog_id.txt`. If it is DroneLog Analyzer, it opens the browser and exits. Otherwise it prints an error and exits **without touching the other program**.
2. Creates `.venv` (Python 3.12 via `py -3.12`, else `python`) if missing.
3. Runs `pip install -r requirements.txt` only when `requirements.txt` differs from `.venv/requirements.installed`.
4. Starts `streamlit run app.py --server.port 8502 --server.address 127.0.0.1 --server.headless true` in its **own minimised window**, so the server keeps running after the launcher and any IDE/agent session close. Close that window to stop it.
5. Waits up to 90 s for the identity file, then opens **http://localhost:8502**.

Port 8501 is never used. Manual start: see the README.

## Streamlit Community Cloud (prepared, **not deployed**: awaiting owner approval)

The repository is ready for Community Cloud:

| Requirement | How it is met |
|---|---|
| Linux, Python 3.12 | pure-Python dependencies with Linux wheels; choose **Python 3.12** under *Advanced settings* when creating the app |
| Entry point | `app.py` |
| Dependencies | `requirements.txt` (pinned) |
| Upload limit | `.streamlit/config.toml` → `server.maxUploadSize = 50` (MB) |
| Port/address | not set in `config.toml` (passed by the launcher locally), so the cloud defaults apply |
| No paid APIs / database | none used |
| Public demo data | `data/sample/` (synthetic, labelled) |
| No persistent storage of uploads | uploads live only in `st.session_state` in memory |
| No cross-session caching of private data | `st.cache_resource` is used only for the public synthetic demo flights |
| Privacy notice | sidebar and upload page warn against uploading sensitive logs |
| Memory | ≤ 4 flights per session; one analysis per flight; one raw CSV kept during mapping |

### Steps (after approval)

1. Create the GitHub repository `abouelkomsan10/drone-log-analyzer` and push `main` (see below).
2. On https://share.streamlit.io: *Create app* → repository `abouelkomsan10/drone-log-analyzer`, branch `main`, file `app.py`, custom subdomain `drone-log-analyzer` (if available), *Advanced settings* → Python 3.12.
3. After it starts: from a **signed-out** browser, open every page, load the demo flights, upload a CSV and a ULog, generate and download the report and the CSVs, and check the language and theme switches.
4. Only after that verification, add the *Live demo* link to both README files.

## GitHub (prepared, **not pushed**)

* Local repository with a repo-only identity: `Ahmed AboAlkomsan <239212026+abouelkomsan10@users.noreply.github.com>`.
* `.gitignore` excludes `.venv/`, `data/external/` and `*.ulg` (real logs), secrets, `.claude/`, caches.
* CI: `.github/workflows/ci.yml` (Ubuntu, Python 3.12, regenerates synthetic labels, runs pytest).

Publishing commands (run only after approval):

```powershell
gh repo create abouelkomsan10/drone-log-analyzer --public --source . --remote origin --push
```
