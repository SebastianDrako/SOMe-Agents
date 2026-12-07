"""Fixed question library. Written once; specifics travel in the state, never in the text.

Holes ({...}) are filled only with user text, skill text or engine ids, always quoted.
"""

from __future__ import annotations


def noul(instructions: str, true: str, false: str) -> dict:
    return {"type": "noul", "instructions": instructions, "criteria": {"true": true, "false": false}}


def choice(instructions: str, options: dict[str, str | None]) -> dict:
    return {"type": "choice", "instructions": instructions, "criteria": options}


def REFERS_TO_PREVIOUS() -> dict:
    return noul(
        "Does the user's message depend on a previous message to be understood or answered?",
        "The message cannot be answered correctly without a previous message: it points to something "
        "the assistant chose, said or did, or it corrects it.",
        "The message can be fully answered on its own, even if it is about the same topic as the "
        "previous message.",
    )


def PICK_SKILL(options: dict[str, str | None]) -> dict:
    return choice("Which skill handles the user's question?", options)


def MENU(instructions: str, options: dict[str, str | None]) -> dict:
    return choice(instructions, options)


def ENOUGH_INFO() -> dict:
    return noul(
        "Does the current context contain what is needed to choose an option in the current menu?",
        "One of the menu options can be chosen from the question and context alone.",
        "None of the options can be chosen without information that is not in the context.",
    )


def PICK_SELECTOR(options: dict[str, str | None]) -> dict:
    return choice("Which selection over the candidates does the user's question ask for?", options)


def PICK_SEARCH_TARGET(selector: str, options: list[str]) -> dict:
    return choice(
        "Which phrase from the user's question names most specifically what must be searched for? "
        f'Leave out the words that express the selection "{selector}", which is already chosen.',
        {o: None for o in options},
    )


def PICK_SOURCE(target: str, options: dict[str, str | None]) -> dict:
    return choice(f'Where should the system look for "{target}"?', options)


def IS_ABOUT(item_id: str, target: str) -> dict:
    return noul(
        f'Is item "{item_id}" in the findings about "{target}"?',
        "The item is of the kind the user is searching for.",
        "The item is a different kind of thing that only shares words or topic with the search.",
    )


NEXT_STEP_OPTIONS = {
    "resolve": "The accepted findings are enough to resolve the current menu.",
    "more_same_source": "Look at more results from the same source.",
    "other_source": "Search in a different source.",
    "other_target": "Search for a different phrase from the user's question.",
    "give_up": "What the user asks for does not exist in the available sources.",
}


def NEXT_STEP(options: dict[str, str | None]) -> dict:
    return choice("Given the findings so far, what should the system do next?", options)


def SUFFICIENT() -> dict:
    return noul(
        "Does the static response fully answer the user's question?",
        "The response answers what was asked, with no missing information.",
        "Something the user asked for is missing or needs explanation.",
    )
