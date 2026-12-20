# Scenario 8_workflow_from_scratch

model: gpt-5.6-luna  tokens in/out: 77254/1647  cost: $0.01743

## Turn 1
**USER:** Every Monday at 9am, read the new rows added last week to my Google Sheet of sales leads and email me a short summary.
**INTENT:** workflow_authoring
**REPLY:** 
**CARD:** {"kind": "plan_approval", "tool_call_id": "call_oAsKRmK3CqKqAqoBizwRpu7v", "operations": [{"op": "rename_workflow", "name": "Weekly sales leads summary"}, {"op": "add_trigger", "capability_ref": "logic.schedule.cron", "name": "Every Monday at 9:00 AM UTC", "input": {"cron_expression": "0 9 * * 1", "timezone": "UTC"}}, {"op": "add_step", "step_id": "get_many_rows", "capability_ref": "connector.google_sheets.get-many-rows", "name": "Read sales lead rows", "input": {"first_row_headers": true}}, {"op": "add_step", "step_id": "morning", "capability_ref": "agent.briefing.morning", "name": "Summarize

## Turn 2
**USER:** Looks good, go ahead.
**INTENT:** 
**REPLY:** Every Monday at 9:00 AM UTC, it will summarize last week’s new Google Sheets sales leads and email you the results.
**OPEN_PANEL:** {"panel": "workflow", "workflow_id": "wf_01M1J7TESSBMHSXRMXZKJWNTD7", "version_id": "wfv_01M1J7TET58NAVM44DJAX8H24R"}
**EXEC_OFFER:** {"kind": "execution", "action": "publish", "workflow_id": "wf_01M1J7TESSBMHSXRMXZKJWNTD7", "version_id": "wfv_01M1J7TET58NAVM44DJAX8H24R"}

## Turn 3
**USER:** Also post the same summary to Slack.
**INTENT:** workflow_authoring
**REPLY:** 
**CARD:** {"kind": "plan_approval", "tool_call_id": "call_NL6IamUWQLnqeCi9XsSXnvaw", "operations": [{"op": "add_step", "placement": "after", "anchor_step_id": "morning", "step_id": "post_slack_summary", "name": "Post summary to Slack", "capability_ref": "connector.slack.slack_post_message", "input": {"text": "{{$.steps.morning.output.brief}}"}}], "changes": [{"index": 0, "op": "add_step", "label": "add_step: Post summary to Slack"}], "missing": [{"key": "get_many_rows.spreadsheet_id", "question": "The ID of the spreadsheet to use.", "clarification_type": "general", "input_type": "text_input", "options":

## Turn 4
**USER:** Looks good, go ahead.
**INTENT:** 
**REPLY:** The workflow will post the same weekly sales leads summary to Slack in addition to emailing it to you.
**OPEN_PANEL:** {"panel": "workflow", "workflow_id": "wf_01M1J7TESSBMHSXRMXZKJWNTD7", "version_id": "wfv_01M1J7TET58NAVM44DJAX8H24R"}
**EXEC_OFFER:** {"kind": "execution", "action": "publish", "workflow_id": "wf_01M1J7TESSBMHSXRMXZKJWNTD7", "version_id": "wfv_01M1J7TET58NAVM44DJAX8H24R"}

### notes
```json
[
  "first card after 4 turn(s): True",
  "clarification first: False",
  "workflows in db: [('Weekly sales leads summary', 'workflow', 'draft')]",
  "execution offer after approve: True",
  "open_panel after approve: True"
]
```
### db_after
```json
{
  "apps": [],
  "sections": [],
  "workflows": [
    {
      "id": "wf_01M1J7TESSBMHSXRMXZKJWNTD7",
      "name": "Weekly sales leads summary",
      "kind": "workflow",
      "status": "draft"
    }
  ]
}
```