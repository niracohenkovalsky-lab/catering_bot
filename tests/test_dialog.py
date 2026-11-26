from app.domain import Channel, Conversation, DialogState, EventType, HandoffReason, Language
from app.pipeline.dialog import (
    Acknowledge,
    AnswerFaq,
    Ask,
    Greet,
    Handoff,
    SendMedia,
    SendMenu,
    SendPrice,
    next_step,
)
from tests.conftest import TODAY


def new_conv():
    return Conversation(id=1, contact_id=1, channel=Channel.WHATSAPP)


def step(conv, text, extractor, catalog, language=Language.HE, returning=False):
    return next_step(conv, extractor.extract(text, TODAY), catalog, language, returning)


def kinds(actions):
    return [type(a).__name__ for a in actions]


def test_is_deterministic(extractor, catalog):
    a = step(new_conv(), "חתונה ל-200 איש", extractor, catalog)
    b = step(new_conv(), "חתונה ל-200 איש", extractor, catalog)
    assert a == b


def test_unknown_event_asks_event_type(extractor, catalog):
    conv, actions = step(new_conv(), "היי, רציתי תפריט", extractor, catalog)
    assert actions == [Greet(False), Ask("event_type")]
    assert conv.awaiting == "event_type"


def test_ambiguous_variant_asks_kashrut_with_options(extractor, catalog):
    conv, actions = step(new_conv(), "בר מצווה", extractor, catalog)
    assert actions[-1] == Ask("kashrut", ("meat", "dairy"))
    conv, actions = step(conv, "חלבי", extractor, catalog)
    assert SendMenu("barmitzvah-dairy-morning-he") in actions
    assert conv.dialog_state == DialogState.MENU_SENT


def test_menu_with_photos_then_asks_missing_details_one_at_a_time(extractor, catalog):
    conv, actions = step(new_conv(), "חתונה", extractor, catalog)
    assert kinds(actions) == ["Greet", "SendMenu", "SendMedia", "Ask"]
    assert actions[2] == SendMedia(("wedding",))
    assert actions[3] == Ask("guests")
    conv, actions = step(conv, "בערך 250", extractor, catalog)  # bare number answers the question
    assert conv.collected.guests == 250
    assert actions == [Ask("date")]
    conv, actions = step(conv, "ב-12/5", extractor, catalog)
    assert actions == [Acknowledge()]


def test_menu_is_not_resent(extractor, catalog):
    conv, _ = step(new_conv(), "חתונה", extractor, catalog)
    conv, actions = step(conv, "אפשר שוב את התפריט לחתונה?", extractor, catalog)
    assert not any(isinstance(a, SendMenu) for a in actions)


def test_price_only_from_catalog(extractor, catalog):
    conv, actions = step(new_conv(), "כמה עולה תפריט שבת שלוש סעודות?", extractor, catalog)
    assert SendPrice("shabbat-3-meals-he") in actions


def test_missing_price_hands_off_instead_of_guessing(extractor, catalog):
    conv, _ = step(new_conv(), "בר מצווה בערב", extractor, catalog)
    conv, actions = step(conv, "כמה זה עולה?", extractor, catalog)
    assert actions[-1] == Handoff(HandoffReason.NO_PRICE)
    assert conv.dialog_state == DialogState.HANDED_OFF


def test_specific_photos_request(extractor, catalog):
    conv, _ = step(new_conv(), "חתונה", extractor, catalog)
    conv, actions = step(conv, "יש תמונות של סלמון?", extractor, catalog)
    assert SendMedia(("salmon",)) in actions


def test_photos_without_event_sends_tagged_media_then_asks_event(extractor, catalog):
    _, actions = step(new_conv(), "אפשר לראות תמונות של עריכת שולחן?", extractor, catalog)
    assert SendMedia(("table_setting",)) in actions
    assert actions[-1] == Ask("event_type")


def test_customer_changes_event(extractor, catalog):
    conv, _ = step(new_conv(), "חתונה", extractor, catalog)
    conv, actions = step(conv, "בעצם זה בכלל קידוש", extractor, catalog)
    assert conv.collected.event_type == EventType.KIDDUSH
    assert SendMenu("kiddush-he") in actions


def test_faq_answered(extractor, catalog):
    conv, _ = step(new_conv(), "חתונה", extractor, catalog)
    _, actions = step(conv, "איזה הכשר יש לך?", extractor, catalog)
    assert AnswerFaq("kashrut") in actions


def test_handoff_phrases_stop_the_bot(extractor, catalog):
    conv, actions = step(new_conv(), "רגע, אני מדבר עם בוט?", extractor, catalog)
    assert actions[-1] == Handoff(HandoffReason.BOT_QUESTION)
    assert conv.dialog_state == DialogState.HANDED_OFF


def test_repeated_gibberish_hands_off(extractor, catalog):
    conv, actions = step(new_conv(), "אהלן", extractor, catalog)
    assert actions[-1] == Ask("event_type")
    conv, actions = step(conv, "חחחח", extractor, catalog)
    assert actions[-1] == Handoff(HandoffReason.UNCLEAR)


def test_unknown_message_after_everything_collected_hands_off(extractor, catalog):
    conv, _ = step(new_conv(), "חתונה ל-200 איש ב-12/5", extractor, catalog)
    _, actions = step(conv, "אוקיי וואו", extractor, catalog)
    assert actions[-1] == Handoff(HandoffReason.UNCLEAR)


def test_returning_customer_greeting(extractor, catalog):
    _, actions = step(new_conv(), "קידוש", extractor, catalog, returning=True)
    assert actions[0] == Greet(True)


def test_english_menu_selected_for_english_customer(extractor, catalog):
    _, actions = step(new_conv(), "wedding menu please", extractor, catalog, language=Language.EN)
    assert SendMenu("wedding-meat-evening-en") in actions
