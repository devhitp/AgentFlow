"""Prompt-injection hardening: XML delimiter wrapping and breakout escaping.

Untrusted reference data (RAG chunks, agent memories) is wrapped in explicit
XML-like delimiters and any closing-tag breakout attempts are defused so the
content can never terminate its own delimiter or inject sibling instructions.
"""

from __future__ import annotations

import re

_TAG_RE = re.compile(r"</?\s*[\w:-]+\s*>")


def escape_xml_breakouts(value: str) -> str:
    """Defuse XML tag breakout attempts (e.g. ``</SOURCE>``, ``<SYSTEM>``) in untrusted text."""
    return _TAG_RE.sub(lambda m: f"[{m.group(0)[1:-1].strip()}]", value)


def wrap_untrusted(tag: str, content: str, **attrs: str) -> str:
    """Wrap untrusted content in XML-like delimiters with escaped breakouts.

    Attributes are also escape-cleaned so an attacker cannot break out through
    an attribute value.
    """
    attr_pairs = []
    for key, val in attrs.items():
        safe_val = escape_xml_breakouts(str(val))
        attr_pairs.append(f'{key}="{safe_val}"')
    attr_str = " ".join(attr_pairs)
    open_tag = f"<{tag}{' ' + attr_str if attr_str else ''}>"
    close_tag = f"</{tag}>"
    safe_content = escape_xml_breakouts(content)
    return f"{open_tag}\n{safe_content}\n{close_tag}"
