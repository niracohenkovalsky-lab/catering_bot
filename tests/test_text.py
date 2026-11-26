from app.domain import Language
from app.text import (
    KeywordIndex,
    detect_language,
    mask_address,
    normalize,
    normalize_address,
    strip_greetings,
)


def test_normalize_strips_niqqud_punctuation_and_maqaf():
    assert normalize("בַּר־מִצְוָה!!") == "בר מצוה"
    assert normalize("  Hello,   WORLD ") == "hello world"


def test_strip_greetings_removes_evening_greeting():
    assert strip_greetings(normalize("ערב טוב! רציתי תפריט")) == "רציתי תפריט"


def test_keyword_index_handles_hebrew_prefixes_and_order():
    index = KeywordIndex([("wedding", "חתונה"), ("bar", "בר מצווה")])
    assert index.find(normalize("לבר מצווה ואז בחתונה")) == ["bar", "wedding"]
    assert index.find(normalize("חתונות")) == []  # whole words only


def test_keyword_index_does_not_match_inside_words():
    index = KeywordIndex([("meat", "בשר")])
    assert not index.matches(normalize("אירוע בשרי"))


def test_detect_language():
    assert detect_language("שלום, רציתי לקבל menu") == Language.HE
    assert detect_language("Hi, I need a wedding menu") == Language.EN
    assert detect_language("123", default=Language.EN) == Language.EN


def test_normalize_address():
    assert normalize_address("050-123-4567") == "+972501234567"
    assert normalize_address("+972 50 123 4567") == "+972501234567"
    assert normalize_address("Dana@Example.COM") == "dana@example.com"


def test_mask_address_hides_pii():
    assert mask_address("+972501234567") == "+97250***4567"
    assert mask_address("dana@example.com") == "d***@example.com"
