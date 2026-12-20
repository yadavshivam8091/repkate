# Template Catalog Patterns

What the curated starter templates (52 Indian SMB/CA
workflows) teach the composer/registry, what we already folded into the logic,
and what remains to wire in.

**Source of truth:** the template JSON directory → seeded into `workflow_template` via
`scripts/seed_templates.py` (idempotent upsert by slug; validates every
`workflow_json` against the real `WorkflowJson` model before writing).

---

## Good patterns worth propagating (the composer should emit these)

1. **Approval-gate ordering.** A `human.approval` substep sits in its own step
   *immediately before* the irreversible action it gates (GSTR-1, GSTR-3B, MCA
   all: `… → approve → submit → archive`). The approval **produces** the
   `approval_ref:<x>` that the submit substep lists in `required_refs`.
2. **Failure policy per step kind.** `human_takeover + notify` on every
   authenticated browser step; `retry + notify` on connector API fetches;
   `notify` (non-blocking) on optional steps (e.g. Form 16 Part A).
3. **Requirements manifest discipline.** Every ref is declared with
   `kind` + `resolve_at` + `label`. OTP / approval / per-run input ⇒ `runtime`;
   profile / credential / integration ⇒ `provision`; non-essential refs carry
   `required: false`.
4. **Ref vocabulary.** `input:`, `profile_ref:`, `credential_ref:`,
   `connector_ref:`, `otp_ref:`, `approval_ref:`, `artifact:`, `value:`,
   `dataset:`.
5. **`portals_json` / `metadata_json` envelope.** `primary_portals`,
   `portals{base_url, login_required, otp_expected, common_actions}`,
   `connectors[]`; metadata `risk_level` / `human_review_required` /
   `expected_runtime_minutes` / `tags` / `category` / `is_featured`.

## Already incorporated (this change)

- **Capability catalog expanded** in
  `workflow_api_service/capabilities/defaults.py` (`catalog.v1`):
  - **Portals:** `gst` (actions expanded), `traces`, `nsdl_tin`, `epfo`, `esic`,
    `mca21`, `sbi`, `hdfc`, `icici`, `irp`, `nic_ewb` — each with base URL +
    `common_actions`.
  - **Connectors:** `notification`, `email_smtp`, `whatsapp`, `google_drive`,
    `google_sheets`, `amazon_sp_api`, `flipkart_seller_api`, `razorpay`,
    `cashfree`.
  - **New connector capabilities:** `connector.fetch_report`,
    `connector.write_sheet` — so data-pull / sheet-write stop overloading
    `connector.send_message`.
- **Template fixes:** MCA approval moved before SRN submit; Form 16 now sources
  Part A from TRACES; ICICI netbanking URL; TDS Q4 cron (May, not April).

## To wire into the logic (follow-ups)

1. **Ref-prefix normalization.** `composer_service/workflow_assembler.py`
   `_REF_KIND` only maps `otp:` / `approval:` / `integration_ref:`, but templates
   (and the natural convention) use `otp_ref:` / `approval_ref:` / `connector_ref:`.
   Pick one (recommend accepting the `*_ref:` suffix everywhere) and update
   `_kind_from_ref` + composer emission so the requirements roll-up classifies
   them correctly. Latent today because templates declare `requirements`
   explicitly — but the composer path will mis-bucket as `credential`.
2. **Approval-gate validator.** Add a `WorkflowJson` rule (or assemble-time
   check): a submit/payment substep must have an upstream `human.approval`
   producing the `approval_ref` it requires. Catches the MCA-class ordering bug
   at compose time instead of runtime.
3. **Portal/action enforcement.** Optionally validate `substep.portal ∈
   registry.portals` and `substep.action ∈ portal.actions` at assemble time (the
   recipe resolver already keys on `(portal, action)`).
4. **`dataset:` ref kind.** Teach the runtime ref-resolver about `dataset:`
   (inter-step typed data) alongside `artifact:` / `value:`.
5. **Recipe coverage.** Each `browser.portal_action(portal, action)` resolves to
   a `Recipe` at execution. Generate Recipe stubs for the ~30 `(portal, action)`
   pairs these templates use before they can run end-to-end.
6. **Template API surface.** `GET /api/v1/templates` must lift `category` +
   `is_featured` out of `metadata_json` (no dedicated columns). Keep the stable
   `tpl_*` id the seeder sets — do not auto-UUID, the FE links by it.
7. **Seeding in deploy.** `scripts/seed_templates.py` is idempotent; wire it into
   deploy/startup (or a thin data migration) for prod reproducibility.
