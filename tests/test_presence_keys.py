import importlib.util
from pathlib import Path

spec = importlib.util.spec_from_file_location("presence_keys", Path(__file__).parent.parent / "presence" / "keys.py")
keys = importlib.util.module_from_spec(spec)
spec.loader.exec_module(keys)


def test_a_keyboard_with_control_counts():
    assert keys.has_ctrl("1000000000007 ff9f207ac14057ff febeffdfffefffff fffffffffffffffe")


def test_right_control_alone_counts():
    assert keys.has_ctrl(hex(1 << 97)[2:])


def test_a_mouse_without_keys_does_not():
    assert not keys.has_ctrl("1f0000 0 0 0 0")
    assert not keys.has_ctrl("0")


def test_capability_words_are_read_highest_first():
    assert keys.has_ctrl(f"1 {1 << 29:x}")
    assert not keys.has_ctrl(f"{1 << 29:x} 0")
