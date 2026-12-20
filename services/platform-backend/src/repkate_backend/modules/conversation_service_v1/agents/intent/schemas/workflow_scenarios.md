"""Internal examples — how the Intent Agent fills WorkflowAuthoringIntent.

These are the design-time scenarios that drive the Intent Agent's prompt and
the Workflow Agent's implementation. Each scenario shows:
  1. User message(s)
  2. What the Intent Agent extracts (partial or full)
  3. What clarifications it asks (if !ready)
  4. The final intent handed to the Workflow Agent

The Workflow Agent receives a COMPLETE intent (ready=True). It never sees
partial intents, missing fields, or user conversation history.
"""

# =============================================================================
# Scenario 1 — Create a simple one-step workflow
# =============================================================================
#
# User: "Add a Slack notification step"
#
# --- Intent Agent extracts ---
# {
#   "intent": "workflow_authoring",
#   "operation": "create",
#   "goal": "Slack notification workflow",
#   "changes": [
#     {
#       "action": "add",
#       "capability": "connector_ref:slack:send_message",
#       "position": {"type": "start"},
#       "parameters": []
#     }
#   ],
#   "ready": false
# }
#
# --- Clarification ---
# "Which Slack channel? And what should the message say?"
#
# --- User responds ---
# "#alerts, Send: Deal confirmed"
#
# --- Intent Agent fills (accumulated) ---
# {
#   "intent": "workflow_authoring",
#   "operation": "create",
#   "goal": "Slack notification workflow",
#   "changes": [
#     {
#       "action": "add",
#       "capability": "connector_ref:slack:send_message",
#       "position": {"type": "start"},
#       "parameters": [
#         {"name": "channel", "value": "#alerts"},
#         {"name": "message", "value": "Deal confirmed"}
#       ]
#     }
#   ],
#   "ready": true
# }
#
# --- Workflow Agent builds ---
# {
#   "steps": [
#     {
#       "id": "st_slack_notify",
#       "capabilityRef": "connector.slack.send_message",
#       "input": {"channel": "#alerts", "message": "Deal confirmed"}
#     }
#   ]
# }


# =============================================================================
# Scenario 2 — Create a conditional workflow (the K3 fix)
# =============================================================================
#
# User: "Send Slack when a Gmail email is high priority"
#
# --- Intent Agent extracts ---
# {
#   "intent": "workflow_authoring",
#   "operation": "create",
#   "goal": "Send Slack notification for high-priority Gmail emails",
#   "changes": [
#     {
#       "id": "email_trigger",
#       "action": "add",
#       "capability": "connector_ref:gmail:read",
#       "position": {"type": "start"},
#       "parameters": [{"name": "query", "value": "is:important"}]
#     },
#     {
#       "id": "condition",
#       "action": "add",
#       "capability": "logic.condition",
#       "position": {"type": "after", "target_ref": "email_trigger"},
#       "parameters": [
#         {"name": "field", "value": "email.priority"},
#         {"name": "operator", "value": "equals"},
#         {"name": "value", "value": "high"}
#       ]
#     },
#     {
#       "id": "slack_notify",
#       "action": "add",
#       "capability": "connector_ref:slack:send_message",
#       "position": {"type": "after", "target_ref": "condition"},
#       "parameters": []
#     }
#   ],
#   "ready": false
# }
#
# --- Clarification ---
# "Which Slack channel should the notification go to?"
#
# --- User responds ---
# "#urgent-alerts"
#
# --- Intent Agent fills ---
#   changes[2].parameters = [{"name": "channel", "value": "#urgent-alerts"}]
#   ready: true
#
# --- Workflow Agent builds ---
# {
#   "steps": [
#     {
#       "id": "st_email_trigger",
#       "capabilityRef": "connector.gmail.read",
#       "input": {"query": "is:important"}
#     },
#     {
#       "id": "st_condition",
#       "capabilityRef": "logic.condition.evaluate",
#       "input": {
#         "left": "{{$.steps.st_email_trigger.output.priority}}",
#         "operator": "equals",
#         "right": "high"
#       },
#       "then": "st_slack_notify",
#       "else": "st_done"
#     },
#     {
#       "id": "st_slack_notify",
#       "capabilityRef": "connector.slack.send_message",
#       "input": {"channel": "#urgent-alerts", "message": "High priority email"}
#     }
#   ]
# }
#
# KEY: The condition is a WorkflowChange, not a prose string. The Workflow Agent
# sees capability="logic.condition" and knows to build a logic.condition.evaluate
# step. The next step (slack) has an implicit `when` based on position (after condition).


# =============================================================================
# Scenario 3 — Edit: add steps to existing workflow
# =============================================================================
#
# User: "Add an AI summary step after the email reader, then send the summary to Slack"
#
# --- Intent Agent extracts ---
# {
#   "intent": "workflow_authoring",
#   "operation": "edit",
#   "workflow_id": "wf_123",
#   "goal": "Add AI summary and Slack notification",
#   "changes": [
#     {
#       "id": "summary_step",
#       "action": "add",
#       "capability": "ai.summarize",
#       "position": {"type": "after", "target_ref": "email_reader"},
#       "parameters": [{"name": "length", "value": "short"}]
#     },
#     {
#       "id": "slack_step",
#       "action": "add",
#       "capability": "connector_ref:slack:send_message",
#       "position": {"type": "after", "target_ref": "summary_step"},
#       "parameters": [{"name": "channel", "value": "#alerts"}]
#     }
#   ],
#   "ready": false
# }
#
# --- Clarification ---
# "What should the Slack message say?"
#
# --- User responds ---
# "Send the summary output"
#
# --- Intent Agent fills ---
#   changes[1].parameters += [{"name": "message", "value": "TODO: summary output"}]
#   OR the intent agent marks it as a ref: {"name": "message", "ref": "steps.summary_step.output.summary"}
#   ready: true
#
# --- Workflow Agent builds ---
#   Inserts summary_step after email_reader.
#   Inserts slack_step after summary_step.
#   Rewires slack_step.input.message = "{{$.steps.summary_step.output.summary}}"
#   (Reference rewiring — the existing slack_step's message input now reads from the
#    new summary step, not the old email_reader)


# =============================================================================
# Scenario 4 — Replace a step (swap capability)
# =============================================================================
#
# User: "Replace the Slack step with a Teams notification"
#
# --- Intent Agent extracts ---
# {
#   "intent": "workflow_authoring",
#   "operation": "edit",
#   "workflow_id": "wf_123",
#   "goal": "Replace Slack with Teams",
#   "changes": [
#     {
#       "action": "replace",
#       "target": {"step_ref": "slack_step"},
#       "capability": "connector_ref:teams:send_message",
#       "parameters": []
#     }
#   ],
#   "ready": false
# }
#
# --- Clarification ---
# "Which Teams channel?"
#
# --- User responds ---
# "General"
#
# --- Intent Agent fills ---
#   changes[0].parameters = [{"name": "channel", "value": "General"}]
#   ready: true
#
# --- Workflow Agent builds ---
#   Preserves step ID and position.
#   Changes capabilityRef to connector.teams.send_message.
#   Validates downstream consumers still resolve.


# =============================================================================
# Scenario 5 — Multi-turn: user changes mind mid-clarification
# =============================================================================
#
# Turn 1 — User: "Add a Slack step"
#   Intent: partial, waiting for channel
#   State: WAITING_FOR_USER, pending_operation="workflow_authoring"
#
# Turn 2 — User: "actually, add an email step instead"
#   State.dispatch(): WAITING_FOR_USER → resume (treat as answer first)
#   Intent Agent: tries to fill "channel" for Slack → doesn't fit
#   → Falls through to re-classification: "email step" is a new command
#   → State transitions to: process new intent (cancel Slack, start Email)
#   → No hardcoded verb lists — the Intent Agent naturally handles this


# =============================================================================
# Scenario 6 — Compound edit (insert + rewire in one plan)
# =============================================================================
#
# User: "Add analysis before Slack and wire analysis output to Slack message"
#
# --- Intent Agent extracts ---
# {
#   "intent": "workflow_authoring",
#   "operation": "edit",
#   "workflow_id": "wf_123",
#   "goal": "Add analysis before Slack and wire it",
#   "changes": [
#     {
#       "id": "analysis_step",
#       "action": "add",
#       "capability": "ai.summarize",
#       "position": {"type": "before", "target_ref": "slack_step"},
#       "parameters": []
#     },
#     {
#       "action": "modify",
#       "target": {"step_ref": "slack_step"},
#       "parameters": [
#         {"name": "message", "ref": "steps.analysis_step.output.summary"}
#       ]
#     }
#   ],
#   "ready": true
# }
#
# --- Workflow Agent builds ---
#   Insert analysis_step before slack_step.
#   Modify slack_step.input.message → "{{$.steps.analysis_step.output.summary}}"
#   One atomic plan, one version.


# =============================================================================
# How the Intent Agent fills across turns
# =============================================================================
#
# Turn 1:
#   user_message: "Send a Slack message"
#   state: IDLE → dispatch:"process"
#   Intent Agent: classify → schema → fill what it can
#   result: intent ready=False, missing=["channel", "message"]
#   state: WAITING_FOR_USER, accumulated_intent = {...partial...}
#
# Turn 2:
#   user_message: "#alerts"
#   state: WAITING_FOR_USER → dispatch:"resume"
#   Intent Agent: reads state.accumulated_intent → finds partial intent
#   → fills "channel" from user message → still missing "message"
#   result: intent ready=False, missing=["message"]
#   state: WAITING_FOR_USER, accumulated_intent updated
#
# Turn 3:
#   user_message: "High priority deal alert"
#   state: WAITING_FOR_USER → dispatch:"resume"
#   Intent Agent: reads accumulated → fills "message"
#   result: intent ready=True
#   state: IDLE
#   → Orchestrator routes to WorkflowAgent
#   → WorkflowAgent builds workflow JSON
