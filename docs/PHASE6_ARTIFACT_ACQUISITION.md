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

## API integration

This increment exposes a backend service primitive and unit tests. The
existing read-only discovery/planning APIs remain read-only. A subsequent
integration step will expose manifest preview and an approval workflow through
Evo's task/approval boundary; it must not turn a GET request into a download.
