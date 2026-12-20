# Scenario 1_happy_path

model: gpt-5.6-luna  tokens in/out: 7255/501  cost: $0.00205

## Turn 1
**USER:** I want to track candidates through hiring
**INTENT:** workflow_authoring
**REPLY:** Where do your candidates come from — job boards, referrals, email, or somewhere else?

## Turn 2
**USER:** They come in through our website form.
**INTENT:** workflow_authoring
**REPLY:** I can’t set up the website-form candidate hiring tracker right now, but you can add it later.

## Turn 3
**USER:** Yes please set that up.
**INTENT:** workflow_authoring
**REPLY:** I can’t set up the website-form candidate hiring tracker right now, but you can add it later.

### notes
```json
[
  "plan card seen: False",
  "apps in db: 0, sections: 0"
]
```
### db_after
```json
{
  "apps": [],
  "sections": [],
  "workflows": []
}
```