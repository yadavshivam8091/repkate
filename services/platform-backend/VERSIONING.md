# Versioning

This repo uses Semantic Versioning.

## Rules

- The current version is stored in `VERSION`.
- Release notes are recorded in `CHANGELOG.md`.
- Git tags use `vMAJOR.MINOR.PATCH`, for example `v0.1.0`.
- Before `1.0.0`, breaking changes are allowed but must be documented.
- After `1.0.0`, public contracts require backwards-compatible minor/patch releases.

## Version meaning

- Major: incompatible public contract changes.
- Minor: backwards-compatible feature additions.
- Patch: backwards-compatible fixes and documentation updates.
