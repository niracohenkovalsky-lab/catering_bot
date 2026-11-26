"""End-to-end through Assistant.handle(): dedupe, takeover, learning, rendering."""

from datetime import timedelta

from app.config import Settings
from app.domain import ContactKind, ConversationStatus, MessageKind
from app.service import Assistant
from tests.conftest import FakeClassifier, make_msg

PHONE = "+972501112233"


def texts(replies):
    return "\n".join(r.text for r in replies if r.kind == MessageKind.TEXT)


def test_bar_mitzvah_inquiry_gets_menu_and_photos(bot):
    replies = bot.handle(make_msg("מתכננת בר מצווה ל-120 איש בערב"))
    kinds = [r.kind for r in replies]
    assert kinds[0] == MessageKind.TEXT
    assert MessageKind.DOCUMENT in kinds
    assert kinds.count(MessageKind.IMAGE) >= 1
    assert "מה התאריך" in texts(replies)


def test_duplicate_webhook_gets_one_reply(bot):
    msg = make_msg("חתונה")
    assert bot.handle(msg)
    assert bot.handle(msg) == []


def test_family_member_gets_nothing_and_no_ai_call(bot, store, classifier):
    store.set_contact_kind(PHONE, ContactKind.FAMILY)
    assert bot.handle(make_msg("מה שלומך? מגיעים בשבת?")) == []
    assert classifier.calls == []


def test_owner_reply_pauses_bot_and_bot_on_resumes(bot, clock):
    bot.handle(make_msg("חתונה"))
    bot.handle(make_msg("אני אחזור אליך עם מחיר", from_owner=True))
    assert bot.handle(make_msg("תודה! ומה לגבי קינוחים?")) == []
    bot.handle(make_msg("/bot on", from_owner=True))
    assert bot.handle(make_msg("יש תמונות של קינוחים?"))


def test_owner_pause_expires(bot, clock):
    bot.handle(make_msg("חתונה"))
    bot.handle(make_msg("אהלן, דני כאן", from_owner=True))
    clock.now = clock.now + timedelta(hours=30)
    assert bot.handle(make_msg("יש תמונות של סלמון?"))


def test_availability_question_from_stranger_is_flagged_not_answered(bot, store):
    assert bot.handle(make_msg("פרשת תצווה אתה פנוי?")) == []
    assert store.flags[-1].reason == "ai_not_catering"


def test_handoff_marks_conversation_human_and_flags(bot, store):
    bot.handle(make_msg("שבע ברכות ל-100 איש"))
    replies = bot.handle(make_msg("פרשת תצווה אתה פנוי?"))
    assert "יבדוק ביומן" in texts(replies)
    conv = next(iter(store.conversations.values()))
    assert conv.status == ConversationStatus.HUMAN
    assert store.flags and store.flags[-1].reason.startswith("handoff")
    assert bot.handle(make_msg("?")) == []  # bot stays out afterwards


def test_photos_are_not_repeated(bot):
    first = bot.handle(make_msg("חתונה, אפשר תמונות של סלמון?"))
    second = bot.handle(make_msg("עוד תמונות של סלמון?"))
    first_ids = {r.ref_id for r in first if r.kind == MessageKind.IMAGE}
    second_ids = {r.ref_id for r in second if r.kind == MessageKind.IMAGE}
    assert first_ids and not (first_ids & second_ids)


def test_contact_learned_as_personal_after_two_ai_rejections(catalog, store, clock):
    clf = FakeClassifier((False, 0.95))
    bot = Assistant(catalog, store, Settings(), classifier=clf, clock=clock)
    bot.handle(make_msg("מה נשמע?"))
    bot.handle(make_msg("ראית את המשחק?"))
    assert store.contacts[PHONE].kind == ContactKind.PERSONAL
    bot.handle(make_msg("עוד משהו"))
    assert len(clf.calls) == 2  # third message never reaches the AI


def test_unknown_contact_becomes_client_after_dialog(bot, store):
    bot.handle(make_msg("קידוש ל-150 איש"))
    assert store.contacts[PHONE].kind == ContactKind.CLIENT


def test_bot_disabled_sends_nothing(catalog, store, clock):
    bot = Assistant(catalog, store, Settings(bot_enabled=False), clock=clock)
    assert bot.handle(make_msg("חתונה")) == []
    assert store.flags[-1].reason == "bot_disabled"


def test_bot_question_is_answered_honestly(bot):
    replies = bot.handle(make_msg("חתונה"))
    replies = bot.handle(make_msg("רגע, זה בוט?"))
    assert "העוזר הדיגיטלי" in texts(replies)


def test_english_conversation(bot):
    replies = bot.handle(make_msg("Hi! Wedding for 180 guests, could you send the menu?", sender="dana@example.com"))
    assert replies[0].text.startswith("Hi")
    assert any(r.ref_id == "wedding-meat-evening-en" for r in replies)
