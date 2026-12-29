"""AionsHome 062c713 memory.py, local two-member routing. MIT, see LICENSE."""
import re

_FRONT_ROUTE_NEGATIONS = (
    "不是", "不要", "别让", "不让", "别叫", "别问", "不用", "不必",
)
_FRONT_ROUTE_SPEAK_ACTION = r"(?:先|优先)(?:来)?(?:说|回答|回复|讲|答)"


def _front_route_is_negated(text: str, start: int) -> bool:
    prefix = text[max(0, start - 8):start]
    return any(marker in prefix for marker in _FRONT_ROUTE_NEGATIONS)


def _front_route_mentions(text: str, name: str) -> list[int]:
    if not name:
        return []
    return [
        match.start()
        for match in re.finditer(re.escape(name), text, flags=re.IGNORECASE)
        if not _front_route_is_negated(text, match.start())
    ]


def _front_route_explicit_orders(text: str, name: str) -> list[int]:
    if not name:
        return []
    escaped = re.escape(name)
    patterns = (
        rf"{escaped}(?:老公)?\s*{_FRONT_ROUTE_SPEAK_ACTION}",
        rf"(?:先|优先)\s*(?:让|请|叫)?\s*{escaped}(?:老公)?(?:来)?(?:说|回答|回复|讲|答)?",
    )
    starts = []
    for pattern in patterns:
        for match in re.finditer(pattern, text, flags=re.IGNORECASE):
            name_match = re.search(escaped, match.group(0), flags=re.IGNORECASE)
            name_start = match.start() + (name_match.start() if name_match else 0)
            if not _front_route_is_negated(text, name_start):
                starts.append(match.start())
    return starts


def _resolve_local_first_responder(
    latest_user: str,
    participant_names: dict[str, str] | None,
) -> str:
    """Resolve explicit group-chat addressing without waiting for an LLM."""
    if not participant_names:
        return "random"

    names = {
        "aion": str(participant_names.get("aion") or "").strip(),
        "connor": str(participant_names.get("connor") or "").strip(),
    }
    ordered = []
    for actor, name in names.items():
        ordered.extend(
            (start, actor)
            for start in _front_route_explicit_orders(latest_user, name)
        )
    if ordered:
        actors = {actor for _, actor in ordered}
        if len(actors) == 1:
            return next(iter(actors))
        return min(ordered)[1]

    mentioned = [
        actor
        for actor, name in names.items()
        if _front_route_mentions(latest_user, name)
    ]
    return mentioned[0] if len(mentioned) == 1 else "random"
