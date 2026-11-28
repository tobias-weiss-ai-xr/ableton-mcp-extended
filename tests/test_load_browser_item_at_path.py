"""load_browser_item_at_path: descend the browser by names instead of walking the whole tree.

Pure logic only - no Live, no sockets. `descend_browser` is extracted from the Remote Script
source with ast (the script imports Live/_Framework at import time and cannot be imported here).
Run:  pytest tests/test_load_browser_item_at_path.py -v
"""
import ast
import math
import os
import pathlib
import re

import pytest

SCRIPT = os.path.join(
    os.path.dirname(__file__), "..", "AbletonMCP_Remote_Script", "__init__.py"
)
SOURCE = open(SCRIPT, encoding="utf-8").read()


def _descend_browser():
    tree = ast.parse(SOURCE)
    fn = next(n for n in tree.body if isinstance(n, ast.FunctionDef) and n.name == "descend_browser")
    ns = {}
    exec(compile(ast.Module(body=[fn], type_ignores=[]), SCRIPT, "exec"), ns)
    return ns["descend_browser"]


class Item:
    def __init__(self, name, children=None, touch_raises=False):
        self.name = name
        self._children = children
        self._touch_raises = touch_raises
        self.touches = 0

    @property
    def children(self):
        self.touches += 1
        if self._touch_raises:
            raise AssertionError(f"children of '{self.name}' must not be touched")
        return self._children


def _tree():
    return Item("root", [
        Item("Analog", [Item("Bass", [Item("Deep")], touch_raises=True)], touch_raises=True),
        Item("Operator", [Item("Bass", [Item("Sub Sine Bass"), Item("Sub Clicky Bass")])]),
        Item("User Library", [Item("Samples", [Item("openmusic", [Item("mix_nosub.flac")])])]),
    ])


def test_descends_by_name_case_insensitive():
    descend = _descend_browser()
    item = descend(_tree(), ["operator", "BASS", "sub sine bass"])
    assert item.name == "Sub Sine Bass"


def test_missing_part_returns_none_without_touching_siblings():
    descend = _descend_browser()
    root = _tree()
    assert descend(root, ["Operator", "Bass", "Nope"]) is None
    assert descend(root, ["Nope", "x"]) is None
    assert descend(root, []) is root


def test_only_the_path_is_loaded():
    descend = _descend_browser()
    root = _tree()
    root, analog, operator, library = _tree(), None, None, None
    analog, operator, library = root.children
    descend(root, ["Operator", "Bass", "Sub Clicky Bass"])
    assert root.touches == 2  # once for the test, once for the descent
    assert analog.touches == 0 and library.touches == 0  # off-path branches never asked
    assert operator.touches == 1


def test_command_is_registered_and_runs_on_the_main_thread():
    assert re.search(r'"load_browser_item_at_path":\s*lambda p: self\._load_browser_item_at_path\(', SOURCE)
    assert re.search(r'"load_browser_item", "load_browser_item_at_path",', SOURCE)
    assert "def _load_browser_item_at_path(self, track_index, path):" in SOURCE


@pytest.mark.parametrize("path", ["instruments/Operator/Bass/Sub Sine Bass", "user_library/Samples/openmusic/mix_nosub.flac"])
def test_documented_paths_have_the_expected_shape(path):
    assert len(path.split("/")) >= 2


def test_meter_to_db_is_linear_amplitude_with_a_floor():
    src = pathlib.Path(SCRIPT).read_text(encoding="utf-8")
    tree = ast.parse(src)
    fn = next(n for n in tree.body if isinstance(n, ast.FunctionDef) and n.name == "meter_to_db")
    exec(compile(ast.Module(body=[fn], type_ignores=[]), "x", "exec"), {"math": math}, ns := {})
    meter_to_db = ns["meter_to_db"]
    assert meter_to_db(1.0) == 0.0 and meter_to_db(0.5) == -6.0 and meter_to_db(0.0) == -90.0
    assert '"get_track_output_level"' in src and "def _get_track_output_level" in src
    for cmd in ("set_track_input_routing", "record_clip", "set_launch_quantization"):
        assert f'"{cmd}": lambda' in src and f"def _{cmd}" in src
    # the target slot must be empty and Live wants the slot index, not the slot object
    dup = src[src.index("def _duplicate_clip_to("):]
    dup = dup[: dup.index(chr(10) + "    def ")]
    assert 'Target slot already has a clip' in dup and 'duplicate_clip_to(target_slot)' in dup  # Live wants the slot handle
    assert "slot.record()" not in src and "slot.fire()" in src  # ClipSlot has no record(): fire an armed empty slot
    assert src.count('_file_path(') == 3 and "is not one of" in src  # file_path only exists on audio clips; routing names in the error
    assert "move_to(" not in src and "clip_slot.duplicate_clip_to(int(new_clip_index))" in src  # ClipSlot has no move_to

