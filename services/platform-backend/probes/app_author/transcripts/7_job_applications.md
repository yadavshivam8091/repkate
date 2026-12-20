# Scenario 7_job_applications

model: gpt-5.6-luna  tokens in/out: 22453/1056  cost: $0.00576

## Turn 1
**USER:** Track job applications from applied to offer
**INTENT:** workflow_authoring
**REPLY:** Job applications, moving Applied → Screened → Interviewing → Offer.
**CLARIFICATION:** {"kind": "clarification", "items": [{"key": "intake", "question": "Where do applications come from?", "clarification_type": "general", "input_type": "combobox", "options": ["a form", "my email", "WhatsApp", "a job portal", "I have a spreadsheet already", "I'll add them myself"], "value_type": "string", "default": null, "required": true, "severity": "normal", "resolve_at": "authoring", "section": null}]}

## Turn 2
**USER:** a form
**INTENT:** general_message
**REPLY:** Form intake can’t be set up yet. You can still create the tracker and add applications manually, then add the form later.

## Turn 3
**USER:** I'll add them myself
**INTENT:** workflow_authoring
**REPLY:** Please review the plan on screen and approve it to create your tracker.
**CARD:** {"kind": "plan_approval", "tool_call_id": "app_015e7f875163", "operations": [{"op": "rename_workflow", "name": "Job Applications"}, {"op": "set_instructions", "instructions": "Job applications, moving Applied \u2192 Screened \u2192 Interviewing \u2192 Offer. You add them yourself."}], "changes": [{"index": 0, "op": "create_app", "label": "Create 'Job Applications'"}, {"index": 1, "op": "stages", "label": "Stages: Applied \u2192 Screened \u2192 Interviewing \u2192 Offer"}], "missing": [], "target": {"kind": "app", "id": null}}

## Turn 4
**USER:** Looks good, go ahead.
**INTENT:** 
**APP AT CLAIM:** {"id": "papp_01M1FQG798WMVDBEZMWACNQ0K1", "name": "Job Applications", "description": "Job applications, moving Applied \u2192 Screened \u2192 Interviewing \u2192 Offer. You add them yourself.", "status": "draft"}
**REPLY:** 'Job Applications' is set up. Each one moves Applied → Screened → Interviewing → Offer. You add them yourself.

## Turn 5
**USER:** but why?
**INTENT:** workflow_authoring
**APP AT CLAIM:** {"id": "papp_01M1FQG798WMVDBEZMWACNQ0K1", "name": "Job Applications", "description": "Job applications, moving Applied \u2192 Screened \u2192 Interviewing \u2192 Offer. You add them yourself.", "status": "draft", "spec": {"entity": "Job application", "intake": "manual", "stages": ["Applied", "Screen
**REPLY:** Because a form intake isn’t available yet. I preserved the tracker you approved, but set it to manual entry instead—so you can add each job application yourself and move it through Applied → Screened → Interviewing → Offer.

### notes
```json
[
  "turn-1 clarification card: True",
  "turn-1 options: ['a form', 'my email', 'WhatsApp', 'a job portal', 'I have a spreadsheet already', \"I'll add them myself\"]",
  "plan card seen: True",
  "apps in db: 1, sections: 0",
  "'but why?' intent: workflow_authoring"
]
```
### db_after
```json
{
  "apps": [
    {
      "id": "papp_01M1FQG798WMVDBEZMWACNQ0K1",
      "name": "Job Applications",
      "status": "draft"
    }
  ],
  "sections": [],
  "workflows": []
}
```