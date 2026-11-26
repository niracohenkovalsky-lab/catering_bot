from __future__ import annotations

import itertools
from datetime import date, datetime, timezone

import pytest

from app.catalog import load_catalog
from app.config import EXAMPLE_CATALOG, Settings
from app.domain import Channel, InboundMessage, MessageKind
from app.pipeline.extract import RuleBasedExtractor
from app.service import Assistant
from app.store.memory import MemoryStore

NOW = datetime(2026, 11, 26, 10, 0, tzinfo=timezone.utc)
TODAY = date(2026, 11, 26)


@pytest.fixture(scope="session")
def catalog():
    return load_catalog(EXAMPLE_CATALOG)


@pytest.fixture
def extractor(catalog):
    return RuleBasedExtractor(catalog)


@pytest.fixture
def store():
    return MemoryStore()


class FakeClassifier:
    """Records calls so tests can assert the AI was (not) used."""

    def __init__(self, result: tuple[bool, float] = (False, 0.95)):
        self.result = result
        self.calls: list[str] = []

    def classify(self, text: str) -> tuple[bool, float]:
        self.calls.append(text)
        return self.result


@pytest.fixture
def classifier():
    return FakeClassifier()


class Clock:
    def __init__(self, now: datetime = NOW):
        self.now = now

    def __call__(self) -> datetime:
        return self.now


@pytest.fixture
def clock():
    return Clock()


@pytest.fixture
def bot(catalog, store, classifier, clock):
    return Assistant(catalog, store, Settings(), classifier=classifier, clock=clock)


_ids = itertools.count(1)


def make_msg(text: str = "", **kwargs) -> InboundMessage:
    defaults = dict(
        channel=Channel.WHATSAPP,
        channel_msg_id=f"wamid-{next(_ids)}",
        sender="+972501112233",
        kind=MessageKind.TEXT,
        text=text,
        received_at=NOW,
    )
    defaults.update(kwargs)
    return InboundMessage(**defaults)
