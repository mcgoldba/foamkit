"""Parsing, writing, and reloading empty OpenFOAM case folders."""

import shutil
from operator import attrgetter

import pytest

import foamkit.functions as fkf
import foamkit.types as fkt
from conftest import FIXTURES
from foamkit import FoamKitError

EMPTY_FOLDERS = [
    ("constant", "constant"),
    ("system", "system"),
    ("system/include", "system.include"),
    ("0", "t_0"),
    ("0.5", "t_0_5"),
    ("0.orig", "t_0_orig"),
    ("constant/triSurface", "constant.triSurface"),
    ("constant/a/b", "constant.a.b"),
    ("logs", "logs"),
    ("dynamicCode", "dynamicCode"),
]
ADDED_EMPTY_FOLDERS = [
    (path, attr)
    for path, attr in EMPTY_FOLDERS
    if path not in {"constant", "system", "0"}
]
SKIPPED_FOLDERS = [
    ("postProcessing", "postProcessing"),
    ("postProcessing/probes/0.5", "postProcessing"),
    ("processor0", "processor0"),
    ("processor0/constant", "processor0"),
    ("constant/polyMesh", "constant.polyMesh"),
    (".cache", ".cache"),
]


def assert_empty_folder(folder):
    assert isinstance(folder, fkt._ofFolderBase)
    assert type(folder).__name__ == "ofFolder"
    assert set(dict(folder)) <= {"_path", "_type", "_name"}
    with pytest.raises(AttributeError):
        _ = folder.missing


def assert_skipped_folder(model, attr):
    if attr == "constant.polyMesh":
        assert not hasattr(model.constant, "polyMesh")
    else:
        assert not hasattr(model, attr)


def write_at_new_path(model, source, name):
    destination = source.with_name(name)
    model.setName(name)
    model.write()
    return destination


@pytest.mark.parametrize(
    ("path", "attr"), EMPTY_FOLDERS, ids=[p for p, _ in EMPTY_FOLDERS]
)
def test_init_loads_empty_folder(case, path, attr, capsys):
    folder = case / path
    folder.mkdir(parents=True, exist_ok=True)
    for file in folder.iterdir():
        file.unlink()

    model = fkf.init(case)

    assert_empty_folder(attrgetter(attr)(model))
    if path == "system":
        assert "not an OpenFOAM case" in capsys.readouterr().out


@pytest.mark.parametrize(
    ("path", "attr"), SKIPPED_FOLDERS, ids=[p for p, _ in SKIPPED_FOLDERS]
)
def test_init_skips_empty_ignored_folders(tmp_path, path, attr):
    case = tmp_path / "pitzDaily"
    shutil.copytree(
        FIXTURES / "pitzDaily", case, ignore=shutil.ignore_patterns("postProcessing")
    )
    folder = case / path
    folder.mkdir(parents=True)

    model = fkf.init(case)

    assert_skipped_folder(model, attr)
    model.write()
    assert folder.is_dir()
    loaded = fkf.load(case)
    assert loaded is not None
    assert_skipped_folder(loaded, attr)

    destination = write_at_new_path(loaded, case, "relocated")
    skipped_root = (
        path.split("/")[0] if attr in {"postProcessing", "processor0"} else path
    )
    assert not (destination / skipped_root).exists()


@pytest.mark.parametrize(
    "filenames",
    [(".gitkeep",), ("f.eMesh", "notes.txt")],
    ids=["gitkeep", "non-dictionaries"],
)
def test_write_recreates_folder_with_only_ignored_files(case, filenames):
    folder = case / "constant/x"
    folder.mkdir()
    for filename in filenames:
        (folder / filename).touch()

    model = fkf.init(case)

    assert_empty_folder(model.constant.x)
    destination = write_at_new_path(model, case, "relocated")
    relocated_folder = destination / "constant/x"
    assert relocated_folder.is_dir()
    assert list(relocated_folder.iterdir()) == []


def test_nested_dictionary_still_loads_and_writes(case):
    dictionary = case / "constant/x/y/transportProperties"
    dictionary.parent.mkdir(parents=True)
    shutil.copyfile(case / "constant/transportProperties", dictionary)

    model = fkf.init(case)

    parsed = model.constant.x.y.transportProperties
    assert isinstance(parsed, fkt.ofDictFile)
    assert parsed.transportModel.value == "Newtonian"
    destination = write_at_new_path(model, case, "relocated")
    assert (destination / "constant/x/y/transportProperties").read_bytes() == (
        dictionary.read_bytes()
    )


@pytest.fixture
def case_with_empty_folders(case):
    for path, _ in ADDED_EMPTY_FOLDERS:
        (case / path).mkdir(parents=True)
    (case / "constant/x").mkdir()
    (case / "constant/x/.gitkeep").touch()
    (case / "constant/notes").mkdir()
    (case / "constant/notes/f.eMesh").touch()
    (case / "constant/notes/notes.txt").write_bytes(b"notes\n")
    for path, _ in SKIPPED_FOLDERS:
        (case / path).mkdir(parents=True, exist_ok=True)
    return case


def case_files(case):
    return {
        path.relative_to(case).as_posix(): path.read_bytes()
        for path in case.rglob("*")
        if path.is_file() and ".params" not in path.relative_to(case).parts
    }


def test_write_in_place_preserves_folders_and_dictionary_bytes(case_with_empty_folders):
    case = case_with_empty_folders
    baseline = case.with_name("baseline")
    shutil.copytree(FIXTURES / "pitzDaily", baseline)
    fkf.init(baseline).write()

    fkf.init(case).write()

    for path, _ in EMPTY_FOLDERS + SKIPPED_FOLDERS:
        assert (case / path).is_dir(), path
    assert case_files(case) == {
        **case_files(baseline),
        "constant/x/.gitkeep": b"",
        "constant/notes/f.eMesh": b"",
        "constant/notes/notes.txt": b"notes\n",
    }


@pytest.mark.parametrize("from_cache", [False, True], ids=["init", "cache"])
def test_write_to_new_path_recreates_all_model_folders(
    case_with_empty_folders, from_cache
):
    case = case_with_empty_folders
    model = fkf.init(case)
    if from_cache:
        model.write()
        model = fkf.load(case)
        assert model is not None

    for _, attr in ADDED_EMPTY_FOLDERS:
        assert_empty_folder(attrgetter(attr)(model))
    assert_empty_folder(model.constant.x)
    assert_empty_folder(model.constant.notes)
    destination = write_at_new_path(model, case, "relocated")

    assert {
        path.relative_to(destination).as_posix()
        for path in destination.rglob("*")
        if path.is_dir()
    } == {path for path, _ in EMPTY_FOLDERS} | {
        "constant/a",
        "constant/x",
        "constant/notes",
    }


def test_mixed_line_endings_abort_before_creating_destination(case):
    (case / "logs").mkdir()
    (case / "logs/.gitkeep").touch()
    dictionary = case / "system/controlDict"
    data = dictionary.read_bytes().replace(b"\r\n", b"\n")
    dictionary.write_bytes(data.replace(b"\n", b"\r\n", 1))
    model = fkf.init(case)
    destination = case.with_name("relocated")
    model.setName(destination.name)

    with pytest.raises(FoamKitError, match="nothing was written"):
        model.write()

    assert not destination.exists()
    assert not destination.with_suffix(".json").exists()


def test_all_renamed_entries_keep_their_original_names(case):
    constant = case / "constant"
    for name in ("p(1)", "q(2)"):
        folder = constant / name
        folder.mkdir()
        (folder / ".gitkeep").touch()
    original = constant / "transportProperties"
    dictionary = constant / "k(3)"
    shutil.copyfile(original, dictionary)
    original_bytes = original.read_bytes()
    (constant / ".gitkeep").touch()

    model = fkf.init(case)

    assert model.constant["p(1)"]._name == "p(1)"
    assert model.constant["q(2)"]._name == "q(2)"
    assert model.constant["k(3)"]._name == "k(3)"
    model.constant["k(3)"].transportModel = "powerLaw"
    model.write()
    assert (
        fkt.DictFileParser(dictionary).readDictFile().transportModel.value == "powerLaw"
    )
    assert original.read_bytes() == original_bytes
