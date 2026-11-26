"""Local chat simulator: talk to the bot in the terminal. $0, no WhatsApp, no AI.

    python -m app.cli                      # you are an unknown customer
    python -m app.cli --name "דנה בר מצווה"  # saved contact with an event word
    python -m app.cli --kind family        # you are on the do-not-answer list

Commands inside the chat:
    /owner <text>   simulate the owner writing in this chat (bot steps back)
    /owner /bot on  owner hands the chat back to the bot
    /voice          simulate a voice note
    /state          show what the bot has collected
    /quit
"""

from __future__ import annotations

import argparse
import itertools
import sys
from datetime import datetime, timezone

from app.catalog import load_catalog
from app.config import Settings
from app.domain import Channel, ContactKind, InboundMessage, MessageKind
from app.service import Assistant
from app.store.memory import MemoryStore
from app.text import normalize_address

ICONS = {
    MessageKind.DOCUMENT: "[PDF]",
    MessageKind.IMAGE: "[image]",
    MessageKind.VIDEO: "[video]",
}


def main(argv: list[str] | None = None) -> None:
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")
        sys.stdin.reconfigure(encoding="utf-8")
    parser = argparse.ArgumentParser(description="Catering bot chat simulator")
    parser.add_argument("--phone", default="0501234567")
    parser.add_argument("--name", default=None, help="name as saved in the owner's contacts")
    parser.add_argument("--kind", choices=[k.value for k in ContactKind], default=None)
    args = parser.parse_args(argv)

    settings = Settings.from_env()
    store = MemoryStore()
    if args.kind:
        store.set_contact_kind(normalize_address(args.phone), ContactKind(args.kind), args.name)
    bot = Assistant(load_catalog(settings.catalog_path), store, settings)
    ids = itertools.count(1)
    print("Chat simulator - type a message (Hebrew or English). /quit to exit.\n")

    while True:
        try:
            line = input("you> ").lstrip("﻿").strip()
        except (EOFError, KeyboardInterrupt):
            break
        if not line:
            continue
        if line == "/quit":
            break
        if line == "/state":
            for conv in store.conversations.values():
                print(conv.model_dump_json(indent=2))
            continue
        from_owner = line.startswith("/owner ")
        kind = MessageKind.VOICE if line == "/voice" else MessageKind.TEXT
        text = line.removeprefix("/owner ") if from_owner else ("" if kind == MessageKind.VOICE else line)
        msg = InboundMessage(
            channel=Channel.CLI,
            channel_msg_id=f"cli-{next(ids)}",
            sender=args.phone,
            sender_name=args.name,
            kind=kind,
            text=text,
            received_at=datetime.now(timezone.utc),
            from_owner=from_owner,
        )
        replies = bot.handle(msg)
        if not replies:
            print("     (no reply)")
        for reply in replies:
            if reply.kind == MessageKind.TEXT:
                for text_line in reply.text.splitlines():
                    print(f"bot> {text_line}")
            else:
                parts = [ICONS.get(reply.kind, ""), reply.text, reply.file_url or ""]
                print("bot> " + " ".join(p for p in parts if p))
    flags = store.flags
    if flags:
        print("\nFlagged for owner:")
        for flag in flags:
            print(f"  - {flag.reason}: {flag.text_preview}")


if __name__ == "__main__":
    main()
