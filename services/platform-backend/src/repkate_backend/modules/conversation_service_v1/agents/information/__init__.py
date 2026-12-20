"""The information agent: answers read-only questions about workflows, runs and
what can be connected. Run it with `Information(InformationAgent(model)).run(...)`."""

from .agent import InformationAgent
from .contract import InformationInput, InformationOutput
from .deps import InformationPorts
from .run import Information

__all__ = [
    "Information", "InformationAgent", "InformationInput", "InformationOutput", "InformationPorts",
]
