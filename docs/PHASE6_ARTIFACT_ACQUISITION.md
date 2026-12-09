# Phase 6 model artifact acquisition

This increment adds an approval-gated acquisition primitive for the pinned
Qwen4 GGUF repository. It is an internal implementation workstream, not a
separate Phase 6 acceptance gate.

## Manifest construction

`build_acquisition_manifest` consumes the existing read-only discovery report.
It requires one unambiguous quantization set, a full 40-character repository
revision, an explicit list of shard paths, a positive size and SHA-256 LFS
object identifier for every shard, and a matching aggregate size. Numbered
GGUF shard names must form a complete sequence. The manifest pins each file
to a revision-specific HTTPS Hugging Face URL and has a stable SHA-256 digest.

The manifest digest is the approval subject. A change to the repository,
revision, file list, size, checksum, or URL changes the digest.

## Acquisition contract

`acquire_artifact_manifest` refuses to write unless the caller supplies
explicit approval, the exact manifest digest, and the exact destination.
Downloads are resumable through `.part` files, redirected HTTPS hosts are
allowlisted, and each completed artifact is checked against its pinned size
and SHA-256 before being accepted.

Files are staged below `.evo-staging/<manifest-digest>`. Only after every
artifact passes verification is the staged directory atomically renamed into
a revision-pinned installation directory. Existing revision directories are
never overwritten. Failed transfers remain staged for a later approved retry;
checksum failures are rejected. No backend/model is launched, no profile or
database is changed, and no existing service is touched.

## Deliberate limits

- This first adapter supports only the curated Qwen4 GGUF repository and its
  Hub LFS SHA-256 metadata.
- It does not install or activate a backend, register a model, create a runtime
  profile, or launch inference.
- It does not infer RAM/VRAM fit from artifact size.
- The caller must present the exact manifest and destination to the user and
  obtain approval before calling the acquisition function.
- A verified download proves artifact integrity, not model compatibility or
  successful inference.

## Durable API workflow

The API integration adds five endpoints while keeping the existing discovery
and planning GET routes strictly read-only:

- `POST /api/v1/hardware/model-acquisitions/preview` performs fresh discovery,
  builds and validates the exact manifest, and stores a durable preview in
  Evo's primary SQLite database. It does not create the destination or start
  a transfer.
- `GET /api/v1/hardware/model-acquisitions` returns a bounded list of
  completed jobs.
- `GET /api/v1/hardware/model-acquisitions/{job_id}` returns the stored
  manifest, digest, destination, and durable state.
- `POST /api/v1/hardware/model-acquisitions/{job_id}/approve` queues the
  transfer only when the request explicitly sets `approved=true` and repeats
  the exact stored manifest digest and normalized destination.
- `POST /api/v1/hardware/model-acquisitions/{job_id}/cancel` requests
  cooperative cancellation; the worker stops at a safe transfer boundary.

The SQLite record is authoritative. States are `previewed`, `acquiring`,
`completed`, `failed`, `interrupted`, and `cancelled`. Startup recovery checks any
orphaned `acquiring` record against the revision-pinned final directory. If
the complete expected artifact set is present, every file matches its pinned
size and SHA-256, and no unexpected files or symlinks are present, recovery
records the verified installation as `completed`. This covers a process crash
after atomic filesystem promotion but before the SQLite completion commit.
If the final directory is absent or cannot be verified, the job remains
`interrupted`; recovery never replays a download, deletes files, or overwrites
an existing revision. A failed, interrupted, or cancelled acquisition can be
retried only with a fresh explicit approval for the same immutable manifest
and destination. Completed records cannot be approved again.

The current API queues acquisition on a background worker
(`app.state.acquisition_executor`) from the approval route and returns the
durable job state immediately. Per-artifact byte progress is persisted
durably, and `POST /api/v1/hardware/model-acquisitions/{job_id}/cancel`
requests cooperative cancellation that the worker observes at safe transfer
boundaries, retaining resumable partial files. The desktop exposes approval
and cancellation surfaces. No GET route triggers a download.
