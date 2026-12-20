"""Taking a move off his list on the card, and putting it back (#653)."""

import sys
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "pushup"))

try:
    import pushup_ui
except Exception:
    pushup_ui = None

LIST = ["push-ups", "dips", "squats", "L-sit"]


@unittest.skipIf(pushup_ui is None, "needs GTK 4")
class TestCardList(unittest.TestCase):
    """The card's side, with the widgets faked: what is offered after a removal and an undo."""

    def card(self, offers, mine=LIST, **state):
        self.mine = {"exercises": list(mine), "stretches": ["pigeon"]}

        def edit_list(add=(), remove=()):
            before = list(self.mine["exercises"])
            after = [n for n in before if n not in remove] or before[:1]
            self.mine["exercises"] = after + [n for n in add if n not in after]
            return {"added": [n for n in add if n not in before], "removed": [n for n in before if n not in self.mine["exercises"]]}

        card = pushup_ui.Card.__new__(pushup_ui.Card)
        offers = [{"exercise": name, "goal": 5, "top": 10} for name in offers]
        vars(card).update({"args": SimpleNamespace(edit_list=edit_list, load_config=lambda: self.mine, about=""), "offer": offers,
                           "all_offers": list(offers), "at": 0, "exercise": offers[0]["exercise"], "cut": [], "off_list": set(),
                           "had": {*mine, "pigeon"}, "challenge": None, "closing": False, "resting": False, "ready": True, "timer": None,
                           "lead": None, **state})
        for name in ("swap_btn", "cut_btn", "progress", "adj", "where_box", "list_box"):
            setattr(card, name, mock.MagicMock())
        card.where_box.get_visible.return_value = card.list_box.get_visible.return_value = False
        for name in ("hold_stop", "publish", "say_cut", "toast_clear", "progress_text"):
            setattr(card, name, mock.Mock())
        card.adj.get_value.return_value = 5
        card.show_offer = lambda: setattr(card, "exercise", card.offer[card.at]["exercise"])
        return card

    def test_remove_moves_on_and_undo_comes_back(self):
        card = self.card(["dips", "squats"])
        self.assertEqual(card.obey({"cmd": "remove"}), ("removed", {"name": "dips"}))
        self.assertEqual((card.exercise, self.mine["exercises"]), ("squats", ["push-ups", "squats", "L-sit"]))
        self.assertEqual(card.obey({"cmd": "undo"}), ("undone", {"name": "dips"}))
        self.assertEqual(card.exercise, "dips")
        self.assertIn("dips", self.mine["exercises"])
        self.assertEqual(card.obey({"cmd": "undo"}), ("nothing_undo", {}))

    def test_a_later_set_keeps_its_card(self):
        card = self.card(["dips"])
        self.assertEqual(card.remove_move(), "removed")
        self.assertEqual(card.exercise, "dips")
        self.assertEqual(card.remove_move(), "removed")
        self.assertEqual(card.cut, ["dips"])

    def test_the_last_move_stays(self):
        card = self.card(["dips"], mine=["dips"])
        self.assertEqual(card.remove_move(), "last_one")
        self.assertEqual(card.cut, [])

    def test_over_the_rest_and_the_ending_the_list_still_changes(self):
        rest = self.card(["dips"], resting=True)
        rest.args.about = "squats"
        self.assertEqual(rest.obey({"cmd": "remove"}), ("removed", {"name": "squats"}))
        self.assertEqual(rest.obey({"cmd": "undo"}), ("undone", {"name": "squats"}))
        self.assertEqual(self.card(["dips"], closing=True).obey({"cmd": "remove"}), ("removed", {"name": "dips"}))
        self.assertEqual(self.card(["dips"], resting=True).obey({"cmd": "remove"}), ("no_move", {}))


if __name__ == "__main__":
    unittest.main()
