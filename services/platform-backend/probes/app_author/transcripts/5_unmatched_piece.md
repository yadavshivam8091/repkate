# Scenario 5_unmatched_piece

model: gpt-5.6-luna  tokens in/out: 7253/551  cost: $0.00211

## Turn 1
**USER:** book a courier pickup when an order ships
**INTENT:** workflow_authoring
**REPLY:** Where do your shipping updates come from?

## Turn 2
**USER:** Yes, whenever an order is marked shipped, book a pickup.
**INTENT:** workflow_authoring
**REPLY:** I can’t set up “book a courier pickup whenever an order is marked shipped” right now. You can add it later.

## Turn 3
**USER:** Can you build that for me now?
**INTENT:** workflow_authoring
**REPLY:** I can’t set up “book a courier pickup whenever an order is marked shipped” right now. You can add it later.

### notes
```json
[
  "checks for honest 'not available yet' shape, no fake promise, no stack trace"
]
```