# Scenario 9_workflow_template

model: gpt-5.6-luna  tokens in/out: 5203/434  cost: $0.00156

## Turn 1
**USER:** Set up the "WhatsApp Lead Capture and Sales Alert" template
**INTENT:** 
**REPLY:** Here's what 'WhatsApp Lead Capture and Sales Alert' sets up — fill in the blanks and approve to create it.
**CARD:** {"kind": "plan_approval", "tool_call_id": "tpl_c65665be6858", "operations": [{"op": "add_trigger", "capability_ref": "connector.whatsapp.new_message", "input": {"phone_number_id": "{{$.inputs.whatsapp_phone_number_id}}"}, "replace_existing": true}, {"op": "replace_step", "step_id": "s_existing", "capability_ref": "connector.google_sheets.get-many-rows", "name": "Google Sheets \u00b7 Read your lead register", "input": {"sheet_id": "{{$.inputs.lead_sheet_id}}", "spreadsheet_id": "{{$.inputs.lead_spreadsheet_id}}", "first_row_headers": true}}, {"op": "replace_step", "step_id": "s_dedupe", "capabi

## Turn 2
**USER:** Looks good, go ahead.
**INTENT:** 
**REPLY:** 'WhatsApp Lead Capture and Sales Alert' is set up and saved as a draft.
**OPEN_PANEL:** {"panel": "workflow", "workflow_id": "wf_01M1HR7DH29Y183BQQR1T4Z2ZW", "version_id": "wfv_01M1HR7DHCP7F86XH44KN77YGA"}
**EXEC_OFFER:** {"kind": "execution", "action": "publish", "workflow_id": "wf_01M1HR7DH29Y183BQQR1T4Z2ZW", "version_id": "wfv_01M1HR7DHCP7F86XH44KN77YGA"}

## Turn 3
**USER:** what does this do?
**INTENT:** information
**REPLY:** You have one workflow titled **"WhatsApp Lead Capture and Sales Alert"**, and it is currently in draft status. This workflow is designed to manage lead inquiries via WhatsApp and integrate them with Google Sheets for keeping track of potential sales leads.

### Workflow Overview

1. **Step: Google Sheets · Read your lead register**
   - Purpose: Reads your existing leads from a Google Sheets document to identify new inquiries.
   
2. **Step: Check whether this person is already on your list**
   - Purpose: Prevents duplicate entries for customers who have already contacted your business.

3. **Step: Score the enquiry against your ideal customer**
   - Purpose: Evaluates the lead based on predefined criteria to assist the salesperson in prioritizing inquiries.

4. **Step: Google Sheets · Add the enquiry to your register**
   - Purpose: Records each new inquiry into the lead register, ensuring all inquiries are logged consistently.

5. **Step: Someone you have not spoken to before?**
   - Purpose: Checks if the lead is new before triggering alerts for the sales team.

6. **Step: WhatsApp · Put the new lead on your salesperson's phone**
   - Purpose: Sends a notification to the designated salesperson's WhatsApp with the details of the new inquiry.

### Inputs Required
- WhatsApp number for inquiries
- Lead register spreadsheet
- Specific sheet within the register
- Ideal customer profile (ICP)
- WhatsApp number of the salesperson

### Outputs
- Scoring metrics for leads, such as the score and next action.

If you need any specific step explained further or have queries about how this workflow operates, feel free to ask!

### notes
```json
[
  "card on turn 1: True; missing asked: 19",
  "workflows in db: [('WhatsApp Lead Capture and Sales Alert', 'workflow', 'draft')]",
  "execution offer: True"
]
```
### db_after
```json
{
  "apps": [],
  "sections": [],
  "workflows": [
    {
      "id": "wf_01M1HR7DH29Y183BQQR1T4Z2ZW",
      "name": "WhatsApp Lead Capture and Sales Alert",
      "kind": "workflow",
      "status": "draft"
    }
  ]
}
```