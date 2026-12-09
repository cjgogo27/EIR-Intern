# NOTICE

This repository is an internal work archive of an internship (2026-09-17 → 2026-12-09). It is private and is not an open-source release.

## Third-party components

| Component | Source | License |
|---|---|---|
| Guava | https://github.com/hdacnw/guava-release | see upstream |
| ENPIRE | https://github.com/NVlabs/ENPIRE | Apache-2.0 |
| DexFingerGuessing | https://github.com/cjgogo27/DexFingerGuessing | MIT |
| PICOFinger | https://github.com/cjgogo27/PICOFinger | MIT |

Snapshots in `projects/01-piper-gpt/src/guava_src`, `projects/06-enpire-ehr21` and `projects/04-dexh13` remain under their upstream licenses. The MIT `LICENSE` of DexFingerGuessing is kept at `projects/04-dexh13/LICENSE`.

## Confidentiality

The repository contains:

- internal server addresses and paths (kept for hand-off reproducibility);
- unpublished paper material under review (projects/02, 03);
- internal design and audit documents.

Do not redistribute, publish, or cite without permission. Credentials have been redacted; if you find any remaining secret, remove it and rotate the credential.

## No warranty

Code is provided as-is. Real-robot motion requires independent safety review: the Piper calibration in project 01 is known to be invalid, and the EHR21 adapter in project 06 was only validated for bounded low-amplitude probes.
