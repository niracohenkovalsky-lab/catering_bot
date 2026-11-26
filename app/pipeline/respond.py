"""Render dialog actions into outgoing messages using approved templates and catalog data.

No AI here: every word comes from a template file or the catalog, so the bot
cannot invent prices, dishes or promises.
"""

from __future__ import annotations

from functools import lru_cache
from pathlib import Path

import yaml

from app.catalog.models import Catalog
from app.domain import EventDetails, Language, MessageKind, OutgoingMessage
from app.pipeline.dialog import (
    Acknowledge,
    AnswerFaq,
    Ask,
    DialogAction,
    Greet,
    Handoff,
    SendMedia,
    SendMenu,
    SendPrice,
)

TEMPLATES_DIR = Path(__file__).resolve().parent.parent / "templates"


@lru_cache(maxsize=4)
def load_templates(language: Language) -> dict:
    with open(TEMPLATES_DIR / f"{language.value}.yaml", encoding="utf-8") as fh:
        return yaml.safe_load(fh)


def _fmt_price(value: float) -> str:
    return str(int(value)) if float(value).is_integer() else f"{value:.2f}"


def render(
    actions: list[DialogAction],
    catalog: Catalog,
    language: Language,
    *,
    collected: EventDetails,
    contact_name: str | None,
    exclude_media: set[str],
    max_media: int = 3,
) -> list[OutgoingMessage]:
    """Returns messages in send order. Consecutive text lines are merged into one bubble."""
    t = load_templates(language)
    business = catalog.business.name_he if language == Language.HE else catalog.business.name_en
    owner = catalog.business.owner_name_he if language == Language.HE else catalog.business.owner_name_en
    first_name = (contact_name or "").split()[0] if contact_name else ""
    out: list[OutgoingMessage] = []
    text_lines: list[str] = []

    def flush() -> None:
        if text_lines:
            out.append(OutgoingMessage(kind=MessageKind.TEXT, text="\n".join(text_lines)))
            text_lines.clear()

    for action in actions:
        match action:
            case Greet(returning=returning):
                key = "greet_returning" if returning else "greet_new"
                name_part = f" {first_name}" if first_name else ""
                text_lines.append(t[key].format(name_part=name_part, business=business))
            case Ask(field=field, options=options):
                opts = t["or"].join(t["options"].get(o, o) for o in options)
                text_lines.append(t["ask"][field].format(options=opts))
            case AnswerFaq(faq_id=faq_id):
                entry = catalog.faq_entry(faq_id)
                if entry:
                    text_lines.append(entry.answer(language))
            case SendMenu(menu_id=menu_id):
                menu = catalog.menu(menu_id)
                if menu is None:
                    continue
                label = catalog.event_label(menu.event_type, language)
                text_lines.append(t["menu_intro"].format(event_label=label))
                flush()
                out.append(
                    OutgoingMessage(
                        kind=MessageKind.DOCUMENT, text=menu.title, file_url=menu.file_url, ref_id=menu.id
                    )
                )
            case SendPrice(menu_id=menu_id):
                menu, price = catalog.menu(menu_id), catalog.price_for(menu_id)
                if menu is None or price is None:
                    continue
                min_part = (
                    t["price_min"].format(min_guests=price.min_guests) if price.min_guests else ""
                )
                text_lines.append(
                    t["price"].format(
                        title=menu.title, price=_fmt_price(price.price_per_person), min_part=min_part
                    )
                )
            case SendMedia(tags=tags):
                assets = catalog.search_media(list(tags), exclude=exclude_media, limit=max_media)
                if not assets:
                    continue
                text_lines.append(t["media_intro"])
                flush()
                for asset in assets:
                    kind = MessageKind.VIDEO if asset.kind == "video" else MessageKind.IMAGE
                    out.append(OutgoingMessage(kind=kind, file_url=asset.file_url, ref_id=asset.id))
            case Acknowledge():
                text_lines.append(t["acknowledge"])
            case Handoff(reason=reason):
                template = t["handoff"].get(reason.value, t["handoff"]["default"])
                text_lines.append(template.format(owner=owner, business=business))
    flush()
    return out
