from sqlalchemy import create_engine, inspect

from app.store.models import Base


def test_schema_creates_all_tables():
    engine = create_engine("sqlite:///:memory:")
    Base.metadata.create_all(engine)
    tables = set(inspect(engine).get_table_names())
    assert {
        "contacts",
        "conversations",
        "messages",
        "inquiries",
        "menus",
        "prices",
        "faq",
        "media_assets",
        "tags",
        "tag_synonyms",
        "media_tags",
        "sent_media",
        "business_info",
        "audit_log",
    } <= tables


def test_message_id_is_unique_for_dedupe():
    engine = create_engine("sqlite:///:memory:")
    Base.metadata.create_all(engine)
    uniques = inspect(engine).get_unique_constraints("messages")
    indexes = inspect(engine).get_indexes("messages")
    cols = [c["column_names"] for c in uniques] + [i["column_names"] for i in indexes if i.get("unique")]
    assert ["channel_msg_id"] in cols
