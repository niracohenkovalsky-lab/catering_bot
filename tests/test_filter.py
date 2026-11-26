from datetime import timedelta

from app.domain import (
    Channel,
    Contact,
    ContactKind,
    Conversation,
    ConversationStatus,
    DialogState,
    MessageKind,
)
from app.pipeline.filter import Action, decide
from tests.conftest import NOW, FakeClassifier, make_msg


def run(catalog, msg, contact=None, conv=None, classifier=None, reply_to_known=False):
    contact = contact or Contact(id=1, address=msg.sender)
    conv = conv or Conversation(id=1, contact_id=contact.id, channel=msg.channel)
    return decide(
        msg,
        contact,
        conv,
        catalog,
        now=NOW,
        owner_active_hours=24,
        reply_to_known=reply_to_known,
        classifier=classifier,
    )


def test_family_is_ignored_without_ai(catalog):
    clf = FakeClassifier()
    contact = Contact(id=1, address="+972500000001", kind=ContactKind.FAMILY)
    d = run(catalog, make_msg("מה שלומך? בא לארוחת שישי?"), contact, classifier=clf)
    assert d.action == Action.IGNORE
    assert clf.calls == []


def test_family_is_ignored_even_with_catering_words(catalog):
    contact = Contact(id=1, address="+972500000001", kind=ContactKind.STAFF)
    assert run(catalog, make_msg("תביא את התפריט של החתונה מחר"), contact).action == Action.IGNORE


def test_bank_email_ignored(catalog):
    msg = make_msg("עדכון חשבון", channel=Channel.EMAIL, sender="alerts@bank.example")
    assert run(catalog, msg).action == Action.IGNORE


def test_newsletter_email_ignored(catalog):
    msg = make_msg(
        "מבצע על תפריטים",
        channel=Channel.EMAIL,
        sender="shop@store.example",
        headers={"List-Unsubscribe": "<mailto:x@store.example>"},
    )
    assert run(catalog, msg).action == Action.IGNORE


def test_gmail_promotions_category_ignored(catalog):
    msg = make_msg("hello", channel=Channel.EMAIL, sender="a@b.example", email_category="promotions")
    assert run(catalog, msg).action == Action.IGNORE


def test_groups_and_stickers_ignored(catalog):
    assert run(catalog, make_msg("חתונה!", is_group=True)).action == Action.IGNORE
    assert run(catalog, make_msg("", kind=MessageKind.STICKER)).action == Action.IGNORE


def test_owner_recently_active_means_silent(catalog):
    conv = Conversation(id=1, contact_id=1, channel=Channel.WHATSAPP, last_owner_msg_at=NOW - timedelta(hours=2))
    assert run(catalog, make_msg("תפריט לחתונה?"), conv=conv).action == Action.SILENT


def test_owner_activity_expires(catalog):
    conv = Conversation(id=1, contact_id=1, channel=Channel.WHATSAPP, last_owner_msg_at=NOW - timedelta(days=3))
    assert run(catalog, make_msg("תפריט לחתונה?"), conv=conv).action == Action.DIALOG


def test_human_owned_conversation_is_silent(catalog):
    conv = Conversation(id=1, contact_id=1, channel=Channel.WHATSAPP, status=ConversationStatus.HUMAN)
    assert run(catalog, make_msg("תפריט?"), conv=conv).action == Action.SILENT


def test_catering_keyword_goes_to_dialog_without_ai(catalog):
    clf = FakeClassifier()
    d = run(catalog, make_msg("אני מחפשת קייטרינג לבר מצווה"), classifier=clf)
    assert d.action == Action.DIALOG and not d.ai_used
    assert clf.calls == []


def test_contact_name_with_event_word_goes_to_dialog(catalog):
    contact = Contact(id=1, address="+972500000002", name="דנה כהן בר מצווה חיפה")
    assert run(catalog, make_msg("היי, מה נשמע?"), contact).action == Action.DIALOG


def test_continuation_from_unknown_thread_hands_off(catalog):
    d = run(catalog, make_msg("כמו שסיכמנו, מחכה לפרטים"))
    assert d.action == Action.HANDOFF
    d = run(catalog, make_msg("ומה לגבי זה?", reply_to_id="wamid-old"), reply_to_known=False)
    assert d.action == Action.HANDOFF


def test_open_conversation_continues(catalog):
    conv = Conversation(id=1, contact_id=1, channel=Channel.WHATSAPP, dialog_state=DialogState.COLLECTING)
    assert run(catalog, make_msg("150"), conv=conv).action == Action.DIALOG


def test_unclear_without_classifier_is_flagged(catalog):
    assert run(catalog, make_msg("היי, מה נשמע?")).action == Action.FLAG


def test_unclear_uses_ai_and_respects_threshold(catalog):
    yes = FakeClassifier((True, 0.9))
    assert run(catalog, make_msg("אפשר פרטים לשבת הבאה?"), classifier=yes).action == Action.DIALOG
    unsure = FakeClassifier((True, 0.5))
    assert run(catalog, make_msg("אפשר פרטים?"), classifier=unsure).action == Action.FLAG
    personal = FakeClassifier((False, 0.95))
    d = run(catalog, make_msg("מה נשמע אחי?"), classifier=personal)
    assert d.action == Action.FLAG and d.ai_said_personal


def test_voice_note_from_known_inquiry_hands_off(catalog):
    conv = Conversation(id=1, contact_id=1, channel=Channel.WHATSAPP, dialog_state=DialogState.MENU_SENT)
    assert run(catalog, make_msg(kind=MessageKind.VOICE), conv=conv).action == Action.HANDOFF
    assert run(catalog, make_msg(kind=MessageKind.VOICE)).action == Action.FLAG
