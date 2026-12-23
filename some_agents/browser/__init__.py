"""Browser for the agent: a real page translated into text and numbered actions, so that a decision model can use it."""

from .journey import Journey, Note
from .session import ActionError, Browser
from .translate import Action, Snapshot, View

__all__ = ["Action", "ActionError", "Browser", "Journey", "Note", "Snapshot", "View"]
