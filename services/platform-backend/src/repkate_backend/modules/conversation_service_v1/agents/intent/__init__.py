"""The intent agent: reads a message and says what kind of request it is.
Run it with `Intent(IntentAgent(model)).run(IntentInput(...))`."""

from .agent import IntentAgent
from .contract import IntentInput, IntentOutput
from .run import Intent

__all__ = ["Intent", "IntentAgent", "IntentInput", "IntentOutput"]
