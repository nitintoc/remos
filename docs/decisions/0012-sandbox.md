# 0012 Sandbox for script tools (M2 step 4)

**Decided** (product owner accepted the defaults, 2026-12-26)
- `sandbox-runner` is a separate service with the Python standard library and Docker's command
  line client. It is the only part with the Docker socket; a test checks the package's services.
- Until M3 the API calls it, because the worker does not exist yet; from M3 the worker does.
  The API still never gets Docker access. Calls carry a shared secret over an internal Docker
  network (`internal: true`). The secret is generated at first start and lives only in the
  protected settings file. It is passed to containers by name, so it is not shown in process lists.
- Each run is a fresh box: gVisor (`--runtime=runsc`, always named, so there is no fallback), no
  network, read-only files, a 16 MB `/tmp`, user 65534, no capabilities, no new privileges,
  256 MB memory and no swap, 1 processor, 10 s, 64 KB of output, no Docker logs, removed afterwards.
  The bundled image is never downloaded (`--pull=never`).
- Process limit **128, not the planned 64**. Under gVisor, Docker's process limit counts gVisor's
  own threads too. With 64 the box crashed with 20 sleeping children; legitimate scripts need none.
  A fork bomb ends with `limit_reached` or `memory_limit`, and the next run is unaffected.
- Start-up proof: the runtime is registered, the image is present, and a box reports gVisor's
  kernel (`…-gvisor`). Normal Docker (runc) fails the proof (tested). Unproven means
  "unavailable": runs are refused, and the proof is retried at most once a minute.
- Box image: plain Python 3.12, standard library only, pip removed. A wrapper calls `run(**inputs)`
  and returns JSON. Numbers go in as floats; files never go to scripts. Errors are passed on by
  exception type only, never with their message.
- gVisor release-20261225.0, the release tested in step 1, pinned and checked with SHA-512.

**Not tested**: the package build with gVisor and the sandbox service (step 10); a computer where
gVisor cannot start (simulated with a runtime name that does not exist).
