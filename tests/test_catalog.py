import pytest

from app.catalog.models import Catalog
from app.domain import EventType, Kashrut, Language, MealTime


def test_example_catalog_loads(catalog):
    assert catalog.menus and catalog.tags and catalog.media


def test_menus_for_narrows_by_variant(catalog):
    both = catalog.menus_for(EventType.BAR_MITZVAH, Language.HE)
    assert {m.id for m in both} == {"barmitzvah-meat-evening-he", "barmitzvah-dairy-morning-he"}
    assert Catalog.distinguishing_attribute(both) == "kashrut"
    dairy = catalog.menus_for(EventType.BAR_MITZVAH, Language.HE, kashrut=Kashrut.DAIRY)
    assert [m.id for m in dairy] == ["barmitzvah-dairy-morning-he"]
    evening = catalog.menus_for(EventType.BAR_MITZVAH, Language.HE, meal_time=MealTime.EVENING)
    assert [m.id for m in evening] == ["barmitzvah-meat-evening-he"]


def test_menus_for_falls_back_to_other_language(catalog):
    menus = catalog.menus_for(EventType.KIDDUSH, Language.EN)
    assert [m.language for m in menus] == [Language.HE]


def test_search_media_only_approved_and_sendable(catalog):
    found = catalog.search_media(["salmon"], limit=10)
    ids = [m.id for m in found]
    assert "img-pending-01" not in ids  # not approved
    assert ids[0] == "img-salmon-01"  # higher quality first


def test_search_media_never_returns_people_photos(catalog):
    ids = [m.id for m in catalog.search_media(["wedding", "decorations"], limit=10)]
    assert "img-guests-01" not in ids


def test_search_media_prefers_more_matching_tags_and_excludes_sent(catalog):
    found = catalog.search_media(["salmon", "wedding"], limit=1)
    assert found[0].id == "img-salmon-01"
    found = catalog.search_media(["salmon", "wedding"], exclude={"img-salmon-01"}, limit=1)
    assert found[0].id != "img-salmon-01"


def test_catalog_rejects_price_for_unknown_menu(catalog):
    raw = catalog.model_dump()
    raw["prices"].append({"menu_id": "nope", "price_per_person": 1})
    with pytest.raises(ValueError):
        Catalog.model_validate(raw)


def test_catalog_rejects_media_with_unknown_tag(catalog):
    raw = catalog.model_dump()
    raw["media"][0]["tags"] = ["not_a_tag"]
    with pytest.raises(ValueError):
        Catalog.model_validate(raw)
