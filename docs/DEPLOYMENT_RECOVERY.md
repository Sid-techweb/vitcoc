# Crash recovery: what the deployment must provide

## What survives what
| Event | Survives? | Why |
|---|---|---|
| Browser refresh, second tab, double click on Generate | Yes | The server owns the job; every call returns the same job id (`POST /run` is idempotent). |
| Backend process crash or restart (same disk) | Yes | `project.json` holds the screenshot reference, input versions, job id, finished stages and the current callout. On start `recover()` resumes at the last finished stage; `GET /job` also resumes an orphaned job. Proven by `backend/tests/test_crash_recovery.py` (real server process, killed mid-job). |
| Container **replacement** (new container, new filesystem) | **Only if `ORION_DATA_DIR` is on a persistent volume** | All state is files under `ORION_DATA_DIR`. |
| Several uvicorn workers or replicas on one data directory | Yes, if they share that directory | A per-project job lease file (`job.lease`, refreshed every 5 s, expires after `ORION_LEASE_TTL_S`, default 20 s) means one process runs a job; a cross-process store lock serialises read-modify-write. Tested in `backend/projects/tests/test_multiprocess.py`. |
| Replicas that do **not** share a disk | No | Each has its own projects; a request landing on another replica sees no project. Use one replica, or a shared volume. |

## Findings about the shipped image (Dockerfile, not changed here)
* `ORION_DATA_DIR` is not set, so data goes to `/app/data` **inside the container filesystem**. There is no `VOLUME` and no mount.
  On a host with an ephemeral disk (Render free web services, Fly without a volume, Railway without a volume) a redeploy or restart
  of the container loses every project, upload, job and saved army.
* The container runs `uvicorn backend.main:app` with **one worker**, and the image runs as uid 10001, so a mounted volume must be
  writable by that uid.
* GROQ_API_KEY, LLM_MODEL, LLM_REASONING_EFFORT and BATTLE_FIXTURE_MODE must be set in the host's environment. The backend does not read
  `backend/battle/.env.local` (that file is only for local scripts), so a backend started without them reports "GROQ_API_KEY is not
  configured" and plans fail recoverably.

## Supported setup
1. One replica, one uvicorn worker (the shipped CMD), **a persistent volume mounted at `/app/data`** (or any path, with
   `ORION_DATA_DIR` pointing to it), writable by uid 10001.
2. More workers or replicas are safe only when every one of them mounts the same volume (a network filesystem that honours
   `flock`/`fcntl` locks, or a single host with several workers). The lease protects against duplicate execution; it assumes clocks are
   within a few seconds of each other.
3. Replacing the container mid-job: the new container starts, `recover()` finds the active job, and because the old container's lease
   was not released it takes over once the lease expires (at most `ORION_LEASE_TTL_S`, default 20 s). The same job id continues from its last
   finished stage.

## Not verified
The container replacement itself was not run: Docker Desktop's engine would not start on the development machine. What was run: a real
server process killed and restarted against a separate data directory (the same effect as a volume), plus the two-process lease and lock tests.
Do this once on the real host: start a plan, `docker rm -f` the container, start a new one on the same volume, and check the job id.
