"""Architecture guardrail — every agent's input and output, as JSON Schema.

Whoever runs an agent (the chat, a script, another channel) builds against
these. A change is deliberate: bump that agent's VERSION if it breaks a caller,
then regenerate:

    uv run python -m tests.architecture.test_agent_contracts_snapshot --update
"""

from __future__ import annotations

import json
import sys
from pathlib import Path

_GOLDEN = Path(__file__).parent / "agent_contracts.golden.json"


def current_contracts() -> str:
    from repkate_backend.modules.conversation_service_v1.agents.app_author import contract as app
    from repkate_backend.modules.conversation_service_v1.agents.authoring import contract as doc
    from repkate_backend.modules.conversation_service_v1.agents.information import contract as info
    from repkate_backend.modules.conversation_service_v1.agents.intent import contract as intent

    agents = {
        "app_author": (app, app.AppAuthorInput, app.AppAuthorOutput),
        # The workflow author and the agent author share one contract.
        "document_author": (doc, doc.AuthorInput, doc.AuthorOutput),
        "information": (info, info.InformationInput, info.InformationOutput),
        "intent": (intent, intent.IntentInput, intent.IntentOutput),
    }
    return json.dumps({
        name: {
            "version": module.VERSION,
            "input": input.model_json_schema(),
            "output": output.model_json_schema(),
        }
        for name, (module, input, output) in agents.items()
    }, indent=2, sort_keys=True) + "\n"


def test_agent_contracts_match_golden() -> None:
    assert current_contracts() == _GOLDEN.read_text(), (
        "an agent's contract changed. If intended, bump its VERSION when callers "
        "break, then regenerate with --update."
    )


if __name__ == "__main__":
    if "--update" in sys.argv:
        _GOLDEN.write_text(current_contracts())
        print(f"updated golden: {', '.join(json.loads(current_contracts()))}")
    else:
        print(current_contracts())
