"""Messages modelled on real (anonymized) customer chats."""

from datetime import date

import pytest

from app.domain import EventType, HandoffReason, Kashrut, MealTime
from tests.conftest import TODAY


def ex(extractor, text):
    return extractor.extract(text, TODAY)


def test_bar_mitzvah_with_guests_and_evening(extractor):
    e = ex(extractor, "מתכננת בר מצווה ל-120 איש בערב")
    assert e.event_type == EventType.BAR_MITZVAH
    assert e.guests == 120
    assert e.meal_time == MealTime.EVENING


def test_good_evening_greeting_is_not_an_evening_event(extractor):
    e = ex(extractor, "ערב טוב! תוכל לשלוח לי תפריט ומחיר בבקשה")
    assert e.meal_time is None
    assert e.wants_menu and e.wants_price


def test_sheva_brachot_shabbat(extractor):
    e = ex(extractor, "רציתי להתעניין לגבי ארוחות בשבת שבע ברכות. זה יוצא ב-20/2. ל-100 אנשים בערך")
    assert e.event_type == EventType.SHEVA_BRACHOT
    assert e.meal_time == MealTime.SHABBAT
    assert e.guests == 100
    assert e.event_date == date(2027, 2, 20)


def test_menu_prices_photos_request(extractor):
    e = ex(extractor, "אני מחפשת קיטרינג לבר מצוה באדר. אשמח למידע: תפריט, מחירים, תמונות")
    assert e.event_type == EventType.BAR_MITZVAH
    assert e.wants_menu and e.wants_price and e.wants_photos


def test_full_date_with_year(extractor):
    assert ex(extractor, "האירוע ב30.3.27").event_date == date(2027, 3, 30)


def test_guest_range_uses_upper_bound(extractor):
    assert ex(extractor, "200/250 אורחים פלוס מינוס").guests == 250


def test_bare_numbers_kept_for_answers(extractor):
    assert ex(extractor, "200/250 פלוס מינוס").numbers == [200, 250]


def test_kashrut_and_dish_tags(extractor):
    e = ex(extractor, "אירוע חלבי, אפשר לראות תמונות של סלמון ועריכת שולחן?")
    assert e.kashrut == Kashrut.DAIRY
    assert e.wants_photos
    assert e.media_tags == ["salmon", "table_setting"]


def test_faq_detection(extractor):
    assert ex(extractor, "איזה הכשר יש לך?").faq_ids == ["kashrut"]
    assert ex(extractor, "זה כולל מפות וכלים?").faq_ids == ["tableware"]


@pytest.mark.parametrize(
    "text,reason",
    [
        ("פרשת תרומה אתה פנוי?", HandoffReason.AVAILABILITY),
        ("דיברנו כרגע בטלפון", HandoffReason.PHONE),
        ("אני רוצה לדבר עם בן אדם", HandoffReason.HUMAN_REQUEST),
        ("רגע, זה בוט?", HandoffReason.BOT_QUESTION),
        ("אחרי שיחה עם ההורים יש תקציב של 10,000", HandoffReason.BUDGET),
    ],
)
def test_handoff_triggers(extractor, text, reason):
    assert ex(extractor, text).handoff_reason == reason


def test_budget_value(extractor):
    assert ex(extractor, "יש תקציב של 10,000").budget == 10000


def test_english_message(extractor):
    e = ex(extractor, "Hi, we are planning a wedding for 180 guests, can you send the menu?")
    assert e.event_type == EventType.WEDDING
    assert e.guests == 180
    assert e.wants_menu


def test_small_talk_has_no_signal(extractor):
    assert not ex(extractor, "מה נשמע?").has_signal()
