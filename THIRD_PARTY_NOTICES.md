# Third-party notices

RepKate uses open-source software. The projects below are the most significant; each remains under its own
license, which applies to that project's code and is not replaced by this repository's terms.

- **Activepieces** (https://github.com/activepieces/activepieces), MIT license for the community `@activepieces/piece-*`
  packages and `@activepieces/pieces-framework`. `services/connectors` installs and executes these pieces;
  `packages/custom-connectors` is written against `pieces-framework`; `packages/core/tools/piece-importer`
  generates capability definitions from them. License texts ship with each npm package in `node_modules`.
- **Temporal** (MIT), **Spring Boot** (Apache-2.0), **FastAPI** (MIT), **Pydantic AI** (MIT), **Next.js** (MIT),
  **React Flow** (MIT), **assistant-ui** (MIT), **Tiptap** (MIT), **shadcn/ui** (MIT), **Playwright** (Apache-2.0).
- **MinIO** (AGPL-3.0) and **Valkey** (BSD-3-Clause) are used only as separately-run services in the local and
  deployment configurations and are not linked into RepKate's code.

Brand names and logos of third-party services supported by the connector catalog belong to their respective owners.
