"""AionsHome message reaction and deliberate-read command parser."""

# Copyright (c) 2026 death34018-hue. Distributed under the adjacent MIT License.

from dataclasses import dataclass
import re
import unicodedata



REACTION_CMD_PATTERN = re.compile(
    r"[\[［【]\s*贴表情\s*[：:]\s*([^\]］】]+?)\s*[\]］】]"
)


NO_REPLY_CMD_PATTERN = re.compile(r"[\[［【]\s*不回复\s*[\]］】]")


_BMP_EMOJI_EXTRA = frozenset({
    0x00A9, 0x00AE, 0x203C, 0x2049, 0x2122, 0x2139,
    0x2194, 0x2195, 0x2196, 0x2197, 0x2198, 0x2199,
    0x21A9, 0x21AA, 0x231A, 0x231B, 0x2328, 0x23CF,
    0x23E9, 0x23EA, 0x23EB, 0x23EC, 0x23ED, 0x23EE, 0x23EF,
    0x23F0, 0x23F1, 0x23F2, 0x23F3, 0x23F8, 0x23F9, 0x23FA,
    0x24C2, 0x25AA, 0x25AB, 0x25B6, 0x25C0, 0x25FB, 0x25FC,
    0x25FD, 0x25FE, 0x2934, 0x2935, 0x2B05, 0x2B06, 0x2B07,
    0x2B1B, 0x2B1C, 0x2B50, 0x2B55, 0x3030, 0x303D, 0x3297, 0x3299,
})


def _is_emoji_base_char(ch: str) -> bool:
    cp = ord(ch)
    if 0x1F000 <= cp <= 0x1FAFF:
        return True
    if 0x2600 <= cp <= 0x27BF:
        return True
    if cp in _BMP_EMOJI_EXTRA:
        return True
    return False


def _is_regional_indicator(ch: str) -> bool:
    cp = ord(ch)
    return 0x1F1E6 <= cp <= 0x1F1FF


def _is_skin_tone(ch: str) -> bool:
    cp = ord(ch)
    return 0x1F3FB <= cp <= 0x1F3FF


def _is_tag_char(ch: str) -> bool:
    cp = ord(ch)
    return 0xE0020 <= cp <= 0xE007F


def extract_single_emoji(raw: str) -> str:
    """Extract the first valid standard emoji cluster from raw text, or '' if invalid."""
    text = (raw or "").strip()
    if not text:
        return ""
    # Reject plain words / descriptions without any emoji codepoints.
    n = len(text)
    i = 0
    while i < n:
        ch = text[i]
        # Keycap sequence: [0-9#*] + optional FE0F + 20E3
        if ch in "0123456789#*":
            j = i + 1
            if j < n and text[j] == "\ufe0f":
                j += 1
            if j < n and text[j] == "\u20e3":
                return text[i : j + 1]
            i += 1
            continue

        # Regional indicator flag pair (two consecutive RI chars)
        if _is_regional_indicator(ch) and i + 1 < n and _is_regional_indicator(text[i + 1]):
            return text[i : i + 2]

        if _is_emoji_base_char(ch):
            j = i + 1
            while j < n:
                nxt = text[j]
                if nxt in ("\ufe0f", "\ufe0e") or _is_skin_tone(nxt) or _is_tag_char(nxt):
                    j += 1
                    continue
                if nxt == "\u200d" and j + 1 < n:
                    after = text[j + 1]
                    if _is_emoji_base_char(after) or _is_regional_indicator(after):
                        j += 2
                        continue
                break
            candidate = text[i:j]
            if len(candidate) <= 16 and not any(
                unicodedata.category(c).startswith(("L", "N")) and c not in "0123456789"
                for c in candidate
            ):
                return candidate
        i += 1
    return ""


@dataclass(frozen=True)
class ReactionDirective:
    emoji: str = ""
    no_reply: bool = False
    cleaned_text: str = ""


def strip_reaction_commands(text: str) -> str:
    """Remove all [贴表情：...] and [不回复] tags from text."""
    if not text:
        return ""
    cleaned = REACTION_CMD_PATTERN.sub("", text)
    cleaned = NO_REPLY_CMD_PATTERN.sub("", cleaned)
    return cleaned.strip()


def _parse_leading_tags(text: str) -> tuple[list[tuple[str, str]], str]:
    """Scan leading whitespace + [贴表情：...]/[不回复] tags.

    Returns ([(kind, value), ...], remainder_text).
    """
    tags: list[tuple[str, str]] = []
    pos = 0
    n = len(text)
    while pos < n:
        while pos < n and text[pos].isspace():
            pos += 1
        if pos >= n:
            break
        m_react = REACTION_CMD_PATTERN.match(text, pos)
        if m_react:
            tags.append(("emoji", m_react.group(1)))
            pos = m_react.end()
            continue
        m_no_reply = NO_REPLY_CMD_PATTERN.match(text, pos)
        if m_no_reply:
            tags.append(("no_reply", ""))
            pos = m_no_reply.end()
            continue
        break
    return tags, text[pos:]


def parse_message_reaction_commands(
    text: str,
    *,
    allow_emoji: bool,
    allow_no_reply: bool,
) -> ReactionDirective:
    """Parse leading reaction / no-reply commands and strip all such tags."""
    raw = text or ""
    leading_tags, remainder = _parse_leading_tags(raw)

    emoji = ""
    leading_no_reply = False
    for kind, val in leading_tags:
        if kind == "emoji" and allow_emoji and not emoji:
            extracted = extract_single_emoji(val)
            if extracted:
                emoji = extracted
        elif kind == "no_reply":
            leading_no_reply = True

    # Fallback: if the model placed [贴表情：...] slightly later when enabled, capture first valid emoji.
    if allow_emoji and not emoji:
        for match in REACTION_CMD_PATTERN.finditer(raw):
            extracted = extract_single_emoji(match.group(1))
            if extracted:
                emoji = extracted
                break

    has_any_no_reply = leading_no_reply or bool(NO_REPLY_CMD_PATTERN.search(raw))
    cleaned = strip_reaction_commands(remainder if leading_tags else raw)

    # Hard enforcement of autonomous_no_reply:
    # 1. If [不回复] was emitted at the start (or anywhere with no remaining text), drop trailing text.
    # 2. If only [贴表情：emoji] was emitted with no body text at all, treat as emoji-only no-reply.
    no_reply = False
    if allow_no_reply:
        if leading_no_reply or (has_any_no_reply and not cleaned):
            no_reply = True
            cleaned = ""
        elif emoji and not cleaned:
            no_reply = True

    return ReactionDirective(emoji=emoji, no_reply=no_reply, cleaned_text=cleaned)
