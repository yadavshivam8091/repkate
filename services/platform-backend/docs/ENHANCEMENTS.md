# Repkate Enhancements

Deferred/parked items from the operations-based chat refactor (2026-08-08).
Each was DISCUSSED and consciously not built yet — the Status column records why.

| # | Enhancement | Area | What & why | Effort | Status / decision |
|---|---|---|---|---|---|
| 1 | Trigger output referenceable | BE validator + runtime | Validator indexes steps[] only, so trigger payloads are unreferenceable. Make triggers addressable producers + bind output at runtime. Read-step pattern is correct v1 (prompt teaches it). | M-L | Deferred by design (2026-08-08 live pass) |
| 2 | Live data dropdowns (dynamic options) | BE runtime + FE | Options executor per capability field (Slack channels, workbooks, worksheets) using the account's connection. FE seam shipped: useFieldOptions in plan-card.tsx — one hook swap. | M / XS | Planned later; FE seam shipped |
| 3 | Catalog UI render hints + AI backfill | Catalog + sync | Nullable `ui` JSONB per action {archetype, content_field, destination_field, crumb_fields}; batch AI classifies ~7.6k actions offline in sync_capabilities.py; humans spot-check featured tier. Render precedence: catalog.ui -> heuristic -> generic. Never AI at render time. | M | Agreed 2026-08-08; heuristics shipped as v1 |
| 4 | Per-field fill strategy (x-fill) | Catalog | x-fill: user | agent | agent_with_confirmation per input property — catalog-enforced who-fills replaces the prompt-only destinations rule. | S | Rejected for v1 (user call); revisit if model invents destinations |
| 5 | set_step_condition operation | BE ops | A step's `when` has no operation in the 8-op vocabulary; conditions only authorable as logic.condition steps. | S | Open |
| 6 | Destructive remove gate (H4) | BE tool body + FE | Wire scan.broken_refs_after_removal pre-apply: remove-with-dependents pauses on a destructive card (Remove both / keep & drop field / Cancel). Scanner exists; not yet called in apply_workflow_operations. | S-M | Designed + scanner built; wiring pending |
| 7 | Relax approval for trivial edits | BE agent | requires_approval=callable so renames/literal edits skip the card if approval-on-every-change proves to be friction. | S | Hold until friction is real |
| 8 | Multi-select + richer clarification widgets | FE | Chips widget for input_type=multi_select (BE supports); provenance pill ('you' vs AI) via a source field. | S | Clarification scope deliberately minimal v1 |
| 9 | 'Continue' control turn | BE chat | Bare 'continue' against a pending plan (resume-with-input vs resume-with-None). | S | Open |
| 10 | Honest capability-unavailable ending + request log | BE chat | On retry exhaustion: named 'we don't support X — closest: ...' instead of the generic error; log capability_request for analytics. | S | Open |
| 11 | Concurrent-edit conflict token | BE ops | base_version_id compares the MUTABLE draft id — detection is a no-op. Switch to content_sha256 (helper exists in shared/streaming/state_sync). | S | Known-broken; deprioritized |
| 12 | Authoring agent relocation (Phase 1.75) | BE structure | Move to workflow_service/authoring/agent.py with conversation-free author_operations(...); chat keeps a thin adapter. Do when the 2nd caller exists. | S-M | Parked until video/assistant |
| 13 | Video -> workflow surface | New surface | Extractor (frames -> Operation[]) into the same plane; zero agent changes is the acceptance test. | L | Future (V2) |
| 14 | Personal assistant agent | New surface | Control-plane tool loop (Slack/Teams/WhatsApp); reuses workflow_tools + run_tools + capability tools; never authors — deep-links into chat. | L | Future (V2) |
| 15 | Post-interrupt card presentation | FE | Collapse-to-pill (A) vs stay inline (B, built) vs panel dock (C) — all three in docs/mockups/plan-card.html §4. | S | B shipped; pick A/C if inline is noisy |
| 16 | Router H1 over-asking guard | BE prompt | Live session showed the router asking schedule/criteria DETAILS — details belong to the authoring card. Tighten intent_prompt boundary. | XS | Observed 2026-08-08; fix on next occurrence |
| 17 | No outstanding-values narration | BE prompt | Suppress the model restating remaining values in prose after a save — the card/panel already shows them. | XS | Optional polish |
| 18 | RECORD archetype wave 2 | FE | Provider-themed sheet bar, per-cell editing instead of the raw JSON toggle. | S | Generic sheet widget shipped v1 |
| 19 | Wizard E2E browser pass | QA | Click-through v3 wizard + template dialog against the live backend. | S | Pending |
| 20 | Turn progress steps match the approval flow | FE (+small BE) | Progress card still narrates the OLD pipeline ('Saving your draft' on every turn). New turn-1 ends at review, save happens on approve. | S | IN PROGRESS 2026-08-08 |
| 21 | Repair the 35 broken curated templates | Templates + catalog | Sweep (2026-08-08): 35 of 52 seeded templates fail hard validation — 17 missing capabilities (whatsapp receive_message/receive_media, amazon_sp_api x4, instagram/facebook create_post, google_workspace.create_user, digilocker), 67 unknown_output_path refs against agent.* output schemas, 21 type_mismatch, 6 approval_required. All flipped to status=needs_fix (hidden from gallery; reversible UPDATE). Fix = add missing catalog capabilities + align agent output schemas or template refs, then re-flip to active. | L | Hidden 2026-08-08; content repair pending |
