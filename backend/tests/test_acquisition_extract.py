"""Extraction correctness, malformed input, missing prices and duplicate handling.

All inputs here are synthetic fixtures written for the tests; none are loaded
into any database.
"""

from datetime import datetime, timezone
from decimal import Decimal

from acquisition.extract.html_menu import discover_links, extract_html, extract_jsonld, soupify
from acquisition.extract.offers import consolidate, detect_offers, parse_days, parse_time_range
from acquisition.extract.pdf_menu import extract_pdf
from acquisition.extract.prices import classify_item, find_prices, price_only
from acquisition.extract.text_menu import parse_lines

D = Decimal


def names(items):
    return [i.name for i in items]


# --------------------------------------------------------------- prices

def test_find_prices_ignores_times_phone_and_percent():
    assert [p for p, _, _ in find_prices("Open 11.30am, call 510.555.1234, 20% off")] == []
    assert [p for p, _, _ in find_prices("Burrito $10.95")] == [D("10.95")]


def test_price_only_lines():
    assert price_only("$12") == [D("12.00")]
    assert price_only("9.50 / 12.50") == [D("9.50"), D("12.50")]
    assert price_only("Pad Thai 12") is None
    assert price_only("2026") is None  # years are not prices


def test_out_of_range_prices_dropped():
    assert find_prices("Catering $950.00") == []


# --------------------------------------------------------------- text parser

def test_inline_and_multiline_items_with_sections():
    lines = [
        "BURRITOS",
        "Chicken Burrito ......... $10.95",
        "Veggie Burrito",
        "rice, beans, cheese, salsa",
        "$9.25",
        "NOODLES",
        "Pho  Small $11 / Large $14",
    ]
    items = parse_lines(lines)
    assert names(items) == ["Chicken Burrito", "Veggie Burrito", "Pho"]
    assert items[1].description == "rice, beans, cheese, salsa"
    assert items[0].section == "Burritos"
    assert (items[2].price, items[2].price_max) == (D("11.00"), D("14.00"))
    assert [s["label"] for s in items[2].sizes] == ["Small", "Large"]


def test_items_without_prices_are_not_emitted():
    items = parse_lines(["SANDWICHES", "Turkey Club", "turkey, bacon, lettuce", "BLT", "bacon, lettuce, tomato"])
    assert items == []


def test_portion_calorie_and_label_lines_attach_to_item():
    lines = ["Salads", "Chicken Chipotle", "Serves 1", "Add to cart", "$16.90",
             "Mini Burger", "One 1/4 lb patty, lettuce", "(650 cal.)", "$8.50"]
    items = parse_lines(lines, headings={"Salads", "Chicken Chipotle"})
    assert names(items) == ["Chicken Chipotle", "Mini Burger"]
    assert items[0].portion == "Serves 1"
    assert items[1].calories == 650
    assert items[1].description == "One 1/4 lb patty, lettuce"


def test_size_only_lines_become_sizes_not_items():
    items = parse_lines(["French Berry", "Thick Toast, Strawberries", "REG $10.00", "LG $12.00"])
    assert names(items) == ["French Berry"]
    assert (items[0].price, items[0].price_max) == (D("10.00"), D("12.00"))


def test_junk_lines_are_rejected():
    lines = ["Gift cards $25", "Delivery fee $3.99", "Get $1.00 off your order", "Open daily 11am - 9pm",
             "Creative Commons Attribution 4.0"]
    assert parse_lines(lines) == []


def test_duplicate_items_collapsed():
    items = parse_lines(["Tacos", "Carnitas Taco $4.50", "Carnitas Taco $4.50"])
    assert names(items) == ["Carnitas Taco"]


def test_malformed_input_does_not_crash():
    assert parse_lines(["", "   ", "$", "$$$", "....", "​", "12.5.3", "(", ")"]) == []


# --------------------------------------------------------------- classification

def test_addons_drinks_sides_and_meals():
    assert classify_item("Extra cheese", "Add-ons", D("1.50")) == (True, False)
    assert classify_item("Horchata", "Drinks", D("3.75")) == (False, False)
    assert classify_item("French Fries", "Sides", D("4.50"))[1] is False
    assert classify_item("Chicken Fried Rice", "Rice", D("12.95")) == (False, True)
    assert classify_item("Timorasso", "white", D("70")) == (False, False)
    assert classify_item("Chai Lover Bundle", "Shop", D("64.80")) == (False, False)


# --------------------------------------------------------------- HTML

JSONLD_PAGE = """<html><head><script type="application/ld+json">
{"@context":"https://schema.org","@type":"Restaurant","name":"X","hasMenu":[{"@type":"Menu","hasMenuSection":[
 {"@type":"MenuSection","name":"Bowls","hasMenuItem":[
  {"@type":"MenuItem","name":"Tofu Bowl","offers":{"@type":"Offer","price":9.5,"priceCurrency":"USD"}},
  {"@type":"MenuItem","name":"Beef Bowl","offers":{"@type":"Offer","price":"12.00"}},
  {"@type":"MenuItem","name":"No Price Bowl"},
  {"@type":"MenuItem","name":"Chicken Bowl","offers":[{"price":10},{"price":13}]}]}]}]}
</script></head><body></body></html>"""


def test_jsonld_menu_items_with_sections_and_missing_prices():
    items = extract_jsonld(soupify(JSONLD_PAGE))
    by_name = {i.name: i for i in items}
    assert set(by_name) == {"Tofu Bowl", "Beef Bowl", "Chicken Bowl"}
    assert by_name["Tofu Bowl"].section == "Bowls"
    assert (by_name["Chicken Bowl"].price, by_name["Chicken Bowl"].price_max) == (D("10.00"), D("13.00"))


def test_broken_jsonld_is_ignored():
    assert extract_jsonld(soupify('<script type="application/ld+json">{not json</script>')) == []


SQUARESPACE_PAGE = """<html><body><div class="menu-block"><div class="menu-section">
<div class="menu-section-title">Noodles</div>
<div class="menu-items">
 <div class="menu-item"><div class="menu-item-title">Pad See Ew</div><div class="menu-item-description">wide noodles</div>
   <div class="menu-item-price-top">14</div></div>
 <div class="menu-item"><div class="menu-item-title">Pad Thai</div><div class="menu-item-price-top">13.5</div></div>
 <div class="menu-item"><div class="menu-item-title">Seasonal Special</div></div>
</div></div></div></body></html>"""


def test_squarespace_adapter():
    outcome = extract_html(SQUARESPACE_PAGE)
    assert outcome.method == "adapter:squarespace_menu_block"
    by_name = {i.name: i for i in outcome.items}
    assert set(by_name) == {"Pad See Ew", "Pad Thai"}
    assert by_name["Pad See Ew"].price == D("14.00") and by_name["Pad See Ew"].section == "Noodles"


def test_generic_html_menu():
    html = "<html><body><h2>Sandwiches</h2><p>Turkey Club $11.50</p><p>BLT $9.75</p><p>Grilled Cheese $8.00</p></body></html>"
    outcome = extract_html(html)
    assert set(names(outcome.items)) == {"Turkey Club", "BLT", "Grilled Cheese"}


def test_js_shell_detected():
    outcome = extract_html('<html><body><div id="root"></div><script>app()</script></body></html>')
    assert outcome.items == [] and outcome.js_required


def test_link_discovery_classifies_links():
    html = """<a href="/menu">Our Menu</a><a href="/files/lunch.pdf">Lunch menu (PDF)</a>
    <a href="https://www.toasttab.com/x">Order online</a><a href="https://instagram.com/x">IG</a>
    <a href="/happy-hour">Happy Hour</a><a href="mailto:a@b.c">mail</a>
    <img src="/img/menu-close.svg" alt="menu"><img src="/uploads/dinner-menu.jpg" alt="Dinner menu">"""
    kinds = {l.url: l.kind for l in discover_links(html, "https://example.com/")}
    assert kinds["https://example.com/menu"] == "menu"
    assert kinds["https://example.com/files/lunch.pdf"] == "pdf"
    assert kinds["https://www.toasttab.com/x"] == "ordering"
    assert kinds["https://instagram.com/x"] == "social"
    assert kinds["https://example.com/happy-hour"] == "promo"
    assert kinds["https://example.com/uploads/dinner-menu.jpg"] == "image"
    assert "https://example.com/img/menu-close.svg" not in kinds


# --------------------------------------------------------------- PDF

def test_malformed_pdf_reports_error_without_raising():
    outcome = extract_pdf(b"%PDF-1.4 garbage")
    assert outcome.items == [] and outcome.notes


# --------------------------------------------------------------- offers

NOW = datetime(2026, 12, 13, tzinfo=timezone.utc)


def offers(lines):
    return consolidate(detect_offers(lines, restaurant_id="r", source_url="u", source_id=None, observed_at=NOW))


def test_offer_details_do_not_bleed_between_lines():
    result = offers(["Happy Hour", "Mon-Fri 3-6pm", "Students get 10% off with valid student ID",
                     "Holiday promo Dec 1 - Dec 31, 2026: 20% off catering"])
    by_type = {o.offer_type.value: o for o in result}
    assert by_type["happy_hour"].days == ["Mon", "Tue", "Wed", "Thu", "Fri"]
    assert (by_type["happy_hour"].start_time, by_type["happy_hour"].end_time) == ("15:00", "18:00")
    assert by_type["student_discount"].days == [] and by_type["student_discount"].status.value == "unverified"
    assert by_type["percent_off"].status.value == "active"


def test_offer_validity_states():
    assert offers(["Lunch special $9.99 through Nov 30, 2026"])[0].status.value == "expired"
    assert offers(["Lunch special $9.99"])[0].status.value == "unverified"


def test_junk_and_non_student_offers_filtered():
    assert offers(["Enter Promo Code", "Customers age 55+ receive 10% off", "“Best happy hour!” - a review",
                   "Happy Hour Balancing Serum 5ml"]) == []


def test_regular_menu_items_are_not_offers():
    assert offers(["Chicken Burrito $10.95", "Combo plate $12.50"]) == []


def test_day_and_time_parsing():
    assert parse_days("Weekend brunch") == ["Sat", "Sun"]
    assert parse_days("Tues-Thurs") == ["Tue", "Wed", "Thu"]
    assert parse_time_range("3pm - close") == ("15:00", "close")
    assert parse_time_range("11:30am - 2:45pm") == ("11:30", "14:45")


# --------------------------------------------------------------- manual imports

def test_manual_promo_import_keeps_url_date_and_evidence():
    from acquisition.manual_import import import_promotion

    published = datetime(2026, 12, 10, tzinfo=timezone.utc)
    source, found, notes = import_promotion(
        "r", "https://www.instagram.com/p/abc/", text="Finals week special!\nStudents get 15% off with Cal ID",
        published=published, platform="instagram")
    assert [o.offer_type.value for o in found] == ["student_discount"]
    assert found[0].origin.value == "manual" and found[0].observed_at == published
    assert found[0].source_url == "https://www.instagram.com/p/abc/" and "15% off" in found[0].evidence
    assert source.automation.value == "manual_only"


def test_manual_menu_import_from_text_file(tmp_path):
    from acquisition.manual_import import import_menu

    menu = tmp_path / "menu.txt"
    menu.write_text("BOWLS\nTeriyaki Bowl $10.50\nTofu Bowl $9.50\nSIDES\nMiso Soup $3\n", encoding="utf-8")
    source, items, _ = import_menu("r", menu, "https://example.com/menu")
    assert {i.name for i in items} == {"Teriyaki Bowl", "Tofu Bowl", "Miso Soup"}
    assert all(i.origin.value == "manual" for i in items)
    assert source.item_count == 3


def test_nutrition_panel_rows_are_not_items():
    from acquisition.extract.text_menu import parse_lines

    lines = ["Latte", "Rich espresso and steamed milk.", "1", "Calories", "150", "Total Fat (g)", "6",
             "Sugars (g)", "20", "Protein (g)", "9", "Protein Bowl $12.50"]
    items = parse_lines(lines)
    assert [(i.name, str(i.price)) for i in items] == [("Protein Bowl", "12.50")]


def test_junk_names_rejected_and_leading_price_stripped():
    from acquisition.extract.text_menu import junk_name, parse_lines

    for bad in ["15% Off", "Large - Dozen", "$Bottle", "Sodium (mg)"]:
        assert junk_name(bad), bad
    for good in ["Protein Bowl", "Iron Chef Roll", "Chicken (8 pcs)"]:
        assert not junk_name(good), good
    items = parse_lines(["$20 Tekka Don", "(tuna sashimi over sushi rice)", "$20"])
    assert [(i.name, str(i.price)) for i in items] == [("Tekka Don", "20.00")]


def test_url_hints_and_sauce_choice_sections():
    from acquisition.extract.prices import url_hints

    assert url_hints("https://x.example/catering-menu")["catering"]
    assert url_hints("https://x.example/drink-menu")["not_meal"]
    assert url_hints("https://x.example/products/pumpkin-latte")["not_meal"]
    assert not any(url_hints("https://x.example/menu").values())
    # A "choose a sauce" section with full-priced pastas is not an add-on list...
    assert classify_item("Primavera", "Choose one of our sauces below", Decimal("17.00")) == (False, True)
    # ...but a cheap sauce is.
    assert classify_item("Pesto", "Sauces", Decimal("2.00"))[0] is True
    assert classify_item("Averna", "amari", Decimal("11.00")) == (False, False)


def test_sold_by_weight_is_retail():
    from acquisition.extract.prices import sold_by_weight

    assert sold_by_weight("Everything | $21.95 / | lb")
    assert sold_by_weight("Organic House Blend $29.99")
    assert not sold_by_weight("Carne Asada | $9.95")
