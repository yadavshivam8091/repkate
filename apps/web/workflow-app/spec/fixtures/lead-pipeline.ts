/**
 * The backend `pipeline` recipe for the Leads section (tests/unit/test_interface_recipes.py).
 * Dev-only: `?layout=pipeline` on a section page renders it in place of the section's own layout.
 */
export const LEAD_PIPELINE = {
  "sources": {
    "open": {
      "where": [
        {
          "field": "stage",
          "kind": "in",
          "values": [
            "New",
            "Contacted"
          ]
        }
      ],
      "kind": "aggregate"
    },
    "won": {
      "where": [
        {
          "field": "stage",
          "kind": "eq",
          "value": "Won"
        },
        {
          "field": "last_follow_up",
          "kind": "within",
          "period": "this_month"
        }
      ],
      "kind": "aggregate"
    },
    "stale": {
      "where": [
        {
          "field": "last_follow_up",
          "kind": "older_than",
          "than": "3d"
        }
      ],
      "kind": "aggregate"
    },
    "rows": {
      "kind": "records"
    },
    "per_week": {
      "kind": "series",
      "by": "last_follow_up"
    },
    "by_group": {
      "kind": "groups",
      "by": "owner"
    }
  },
  "layout": {
    "root": "page",
    "elements": {
      "open": {
        "type": "Stat",
        "props": {
          "label": "Open",
          "source": "open"
        }
      },
      "won": {
        "type": "Stat",
        "props": {
          "label": "Won this month",
          "source": "won",
          "tone": "good"
        }
      },
      "stale": {
        "type": "Stat",
        "props": {
          "label": "No follow-up 3+ days",
          "source": "stale",
          "tone": "warn"
        }
      },
      "top": {
        "children": [
          "open",
          "won",
          "stale"
        ],
        "type": "Row"
      },
      "stages": {
        "type": "Stages",
        "props": {
          "source": "rows"
        }
      },
      "board": {
        "on": {
          "open": {
            "action": "open",
            "params": {
              "record": {
                "$item": "key"
              }
            }
          },
          "move": {
            "action": "move_stage"
          }
        },
        "type": "Board",
        "props": {
          "source": "rows",
          "card": [
            "subject",
            "contact",
            "owner"
          ],
          "actions": [
            {
              "label": "Follow-up reminder",
              "press": {
                "action": "run_part",
                "params": {
                  "part": "Follow-up reminder",
                  "inputs": {
                    "contact": {
                      "$item": "contact"
                    }
                  }
                }
              }
            },
            {
              "label": "Ask about this lead",
              "press": {
                "action": "ask",
                "params": {
                  "prompt": "Tell me about ${subject}"
                }
              }
            }
          ]
        }
      },
      "trend": {
        "type": "Trend",
        "props": {
          "label": "New per week",
          "source": "per_week"
        }
      },
      "breakdown": {
        "type": "Breakdown",
        "props": {
          "label": "By owner",
          "source": "by_group"
        }
      },
      "charts": {
        "children": [
          "trend",
          "breakdown"
        ],
        "type": "Row"
      },
      "form": {
        "on": {
          "submit": {
            "action": "add"
          }
        },
        "type": "Form",
        "props": {
          "label": "Add lead",
          "fields": [
            "contact",
            "owner",
            "source"
          ]
        }
      },
      "tools_0": {
        "on": {
          "press": {
            "action": "run_part",
            "params": {
              "part": "Monday summary"
            }
          }
        },
        "type": "Button",
        "props": {
          "label": "Monday summary"
        }
      },
      "page": {
        "children": [
          "top",
          "stages",
          "board",
          "charts",
          "form",
          "tools_0"
        ],
        "type": "Page"
      }
    }
  },
  "detail": {
    "fields": [
      "subject",
      "contact",
      "owner",
      "source",
      "last_follow_up"
    ],
    "history": true,
    "actions": [
      {
        "label": "Follow-up reminder",
        "press": {
          "action": "run_part",
          "params": {
            "part": "Follow-up reminder",
            "inputs": {
              "contact": {
                "$item": "contact"
              }
            }
          }
        }
      },
      {
        "label": "Ask about this lead",
        "press": {
          "action": "ask",
          "params": {
            "prompt": "Tell me about ${subject}"
          }
        }
      }
    ]
  }
} as const
