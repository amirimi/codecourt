import pytest

from app.illustration import MAX_BYTES, DrawingError, load_drawing


def drawing(body: str, root: str = 'viewBox="0 0 100 100"') -> str:
    return f'<svg xmlns="http://www.w3.org/2000/svg" {root}>{body}</svg>'


VALID = drawing(
    '<defs><marker id="arrow" viewBox="0 0 6 6" refX="5" refY="3" markerWidth="6" markerHeight="6" orient="auto">'
    '<path class="wire-head" d="M0,0 L6,3 L0,6 z"/></marker></defs>'
    '<g id="client" class="node"><rect x="0" y="0" width="40" height="20" rx="4"/>'
    '<text class="label" x="4" y="12">Session A</text>'
    '<text id="cert" class="detail after-call" x="4" y="18">cert=client.pem</text></g>'
    '<path id="wire" class="wire" d="M20,20 L20,40" marker-end="url(#arrow)"/>'
    '<g id="server" class="node"><rect x="0" y="40" width="40" height="20"/><text class="label" x="4" y="52">Server</text>'
    '<g class="after-call"><text id="sees" class="detail" x="4" y="58">sees client.pem</text></g></g>'
)


def test_a_drawing_lists_its_parts_and_which_appear_only_after_the_call():
    loaded = load_drawing(VALID)
    assert loaded.parts == frozenset({"arrow", "client", "cert", "wire", "server", "sees"})
    assert loaded.after_call_parts == frozenset({"cert", "sees"})


def test_the_drawing_before_the_call_holds_no_after_call_part():
    loaded = load_drawing(VALID)
    assert "client.pem" in loaded.full
    assert "client.pem" not in loaded.before_call
    assert "Session A" in loaded.before_call
    assert 'viewBox="0 0 100 100"' in loaded.before_call
    assert "ns0:" not in loaded.before_call and "ns0:" not in loaded.full
    assert loaded.before_call.startswith("<svg")


@pytest.mark.parametrize(
    ("svg", "message"),
    [
        (drawing("<script>alert(1)</script>"), "element script"),
        (drawing("<foreignObject><div/></foreignObject>"), "element foreignObject"),
        (drawing("<image/>"), "element image"),
        (drawing('<rect style="fill:red"/>'), "attribute style"),
        (drawing('<rect fill="red"/>'), "attribute fill"),
        (drawing('<rect onclick="go()"/>'), "attribute onclick"),
        (drawing('<path xmlns:xlink="http://www.w3.org/1999/xlink" xlink:href="#a"/>'), "attribute"),
        (drawing('<rect class="node lit"/>'), "class lit"),
        (drawing('<rect id="a"/><rect id="a"/>'), "id a twice"),
        (drawing('<path marker-end="url(https://example.com/a)"/>'), "marker-end"),
        (drawing('<rect id="box"/><path marker-end="url(#box)"/>'), "marker-end"),
        ('<!DOCTYPE svg [<!ENTITY a "b">]>' + drawing(""), "DOCTYPE"),
        ('<div xmlns="http://www.w3.org/1999/xhtml"/>', "an svg"),
        (drawing("<g>"), "not well-formed"),
    ],
)
def test_anything_but_plain_drawing_markup_is_refused(svg, message):
    with pytest.raises(DrawingError, match=message):
        load_drawing(svg)


def test_a_drawing_past_the_size_limit_is_refused():
    big = drawing("<rect/>" * (MAX_BYTES // 7 + 1))
    with pytest.raises(DrawingError, match="24 KB"):
        load_drawing(big)
