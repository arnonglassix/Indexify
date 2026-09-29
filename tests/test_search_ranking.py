"""Small ranking rules of the search: catalog numbers named in a question, accessories."""
from backend.schemas.search import ProductItem, SearchResponse
from backend.services import search_service as search_module
from backend.services.search_service import _ACCESSORY_RE, _catalog_numbers_in, _named_first


def test_catalog_numbers_are_found_inside_a_question():
    assert _catalog_numbers_in("מנעול 1630MDRED") == ["1630MDRED"]
    assert _catalog_numbers_in("מנעול מאסטר לוק X125ML") == ["X125ML"]
    assert _catalog_numbers_in("ברושור של ל-M611") == ["M611"]
    assert _catalog_numbers_in("Edge 1040") == ["1040"]


def test_a_model_or_a_plain_word_is_not_a_catalog_number():
    assert _catalog_numbers_in("שעון פניקס 7") == []
    assert _catalog_numbers_in("פנס לרובה מוסברג 500") == []
    assert _catalog_numbers_in("טעינת USB-C") == []


def item(doc_id, name="x"):
    return ProductItem(doc_id=doc_id, product_name=name, vendor="v", score=1.0)


def test_named_products_come_first_once_and_within_the_limit():
    response = SearchResponse(results=[item("a"), item("b"), item("c")], count=3, total=3)
    merged = _named_first([item("c", "named")], response, 3)
    assert [i.doc_id for i in merged.results] == ["c", "a", "b"]
    assert merged.results[0].product_name == "named"
    assert merged.count == 3


def test_nothing_named_leaves_the_results_alone():
    response = SearchResponse(results=[item("a")], count=1, total=1)
    assert _named_first([], response, 5) is response


def test_a_plural_counts_as_the_accessory_word(monkeypatch):
    assert _ACCESSORY_RE.search("labels") and _ACCESSORY_RE.search("brushes")
    monkeypatch.setattr(search_module, "_learned_wants_accessory", lambda query: None)
    # A question about labels wants them, so a label printer is not demoted as one.
    assert search_module._query_wants_accessory("מדפסת תוויות", ["printer", "labels"])
    assert not search_module._query_wants_accessory("מדפסת", ["printer"])


def test_a_named_model_is_a_family_word_and_a_number():
    assert search_module._named_models("pairing sensors quatix 7", "") == [("quatix", "7")]
    assert search_module._named_models("Edge 1040 first ride", "") == [("edge", "1040")]
    assert search_module._named_models("2 AAA batteries", "") == []


def test_a_sibling_model_is_told_apart_from_the_one_asked_about():
    asked = [("quatix", "7")]
    assert search_module._other_model("quatix® 6 מדריך למשתמש", asked)
    assert not search_module._other_model("quatix® 7 standard/7 pro/7x solar", asked)
    assert not search_module._other_model("fēnix 7 series", asked)        # another family says nothing
    # A word or two may sit between the family and its number.
    assert search_module._other_model("forerunner® שעון מסדרה 570", [("forerunner", "70")])
