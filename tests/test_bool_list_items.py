"""Boolean words must survive list serialization, including inside groups (T-078)."""

import pytest

import foamkit.types as fkt
from foamkit import FoamKitError
from test_directives import HEADER
from test_several_lists_value import _body, _scope, _tokens, _wrap


@pytest.mark.parametrize("container", ["top", "sub"])
@pytest.mark.parametrize(
    "source, expected",
    [
        ("l (on off);", fkt.ofSplitList),
        ("l (no yes);", fkt.ofSplitList),
        ("l (on 1 a);", fkt.ofSplitList),
        ("l ( on );", fkt.ofSplitList),
        ("l\n(\n    on\n    off\n);", fkt.ofSplitList),
        ("l ((on off) (1 2));", fkt.ofSplitList),
        ("l (a (on off));", fkt.ofSplitList),
        ("box (on 0 0) (1 1 1);", fkt.ofListGroups),
        ("c (on 1) (2 3);", fkt.ofListGroups),
        ("c (on off) (true false);", fkt.ofListGroups),
        ("c (yes 1 2) (3 4 5);", fkt.ofListGroups),
        ("l (true);", fkt.ofSplitList),
        ("x on;", fkt.ofBool),
        ("l ({a on;} {b off;});", fkt.ofSplitList),
    ],
)
def test_round_trip(tmp_path, container, source, expected):
    path = tmp_path / "switches"
    body = _wrap(source + "\n", container)
    path.write_text(HEADER + body)
    doc = fkt.DictFileParser(path).readDictFile()
    # Exercise the writer even for entries that would retain their source text.
    written = doc.toString(_preserve=False)
    assert _tokens(_body(written)) == _tokens(body)
    path.write_text(written)
    reread = fkt.DictFileParser(path).readDictFile()
    entry = getattr(_scope(reread, container), source.split()[0])
    # In particular, a box containing 'on' must not become an ofBoundBox.
    assert type(entry) is expected
    assert reread.toString() == written
    assert _tokens(_body(reread.toString(_preserve=False))) == _tokens(body)


def _with_item(kind, item):
    if kind is fkt.ofListGroups:
        entry = kind(name="flags", value=[fkt.ofList(value=[]), fkt.ofList(value=[1])])
        entry.groups[0].value.append(item)
    else:
        entry = kind(name="flags", value=[])
        entry.value.append(item)
    return entry


@pytest.mark.parametrize("kind", [fkt.ofList, fkt.ofSplitList, fkt.ofListGroups])
@pytest.mark.parametrize(
    "value, word", [("on", "on"), (True, "true"), (False, "false")]
)
def test_appended_switch(kind, value, word):
    entry = _with_item(kind, fkt.ofBool(value=value))
    assert word in _tokens(entry.toString(ofRep=True))


@pytest.mark.parametrize("kind", [fkt.ofList, fkt.ofSplitList, fkt.ofListGroups])
def test_unsupported_item_names_entry_and_type(kind):
    entry = _with_item(kind, fkt.ofVector(value=[1, 2, 3]))
    with pytest.raises(FoamKitError, match="flags.*ofVector"):
        entry.toString(ofRep=True)


def test_empty_bool_is_not_silently_dropped():
    entry = _with_item(fkt.ofList, fkt.ofBool())
    with pytest.raises(FoamKitError, match="flags.*ofBool"):
        entry.toString(ofRep=True)


def test_editing_a_switch_regenerates_the_entry(tmp_path):
    path = tmp_path / "switches"
    path.write_text(HEADER + "l (on off);\n")
    doc = fkt.DictFileParser(path).readDictFile()
    doc.l.value[1].value = "yes"
    assert _tokens(_body(doc.toString())) == _tokens("l (on yes);")
