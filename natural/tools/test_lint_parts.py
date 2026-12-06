"""Exercise the quest linter with synthetic inputs."""
import shutil
import sys
import tempfile
import unittest
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import lint_parts as L  # noqa: E402
import run_script as RS  # noqa: E402

def flags(quest, inputs=None):
    RS.INPUTS = Path(inputs).resolve() if inputs else None
    try:
        return [(f["where"], f["flag"].split(" ")[0]) for f in L.lint(quest)]
    finally:
        RS.INPUTS = None


class Planted(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp())
        (self.tmp / "x").mkdir()

    def tearDown(self):
        shutil.rmtree(self.tmp)

    def quest(self, *lines):
        (self.tmp / "x" / "quest-1.md").write_text("# t\n\n---\n\n" + "\n".join(lines) + "\nFAIL: none\n\n---\n", encoding="utf-8")
        return flags("x/quest-1", self.tmp)

    def test_an_answer_in_a_later_sentence_closes_the_question(self):
        self.assertEqual(self.quest("PART 1: The player asks the guard for the key."), [("PART 1", "F2")])
        self.assertEqual(self.quest("PART 1: The player asks the guard for the key. The guard refuses."), [])
        self.assertEqual(self.quest("PART 1: The player tells the guard the gate is open."), [], "a statement needs no answer")

    def test_a_part_with_nothing_done_and_a_part_with_two_ways(self):
        self.assertEqual(self.quest("PART 1: In the cellar there is a chest."), [("PART 1", "F1")])
        self.assertEqual(self.quest("PART 1: Way A: the player pays the guard. Way B: the player kills the guard."), [("PART 1", "F3")])

    def test_an_offer_that_hands_a_thing_over(self):
        self.assertEqual(self.quest("OFFER: The smith gives the player a hammer and sends him to the mine.", "PART 1: The player goes to the mine."), [("OFFER", "F4")])
        self.assertEqual(self.quest("OFFER: The smith gives the player a hammer and sends him to the mine.", "OFFER GIVES: a hammer", "PART 1: The player goes to the mine."), [])
        self.assertEqual(self.quest("OFFER: The smith gives the player the quest.", "PART 1: The player goes to the mine."), [], "giving the quest is not a hand-over")


if __name__ == "__main__":
    r = unittest.main(exit=False, verbosity=1).result
    print("ALL GREEN" if r.wasSuccessful() else "RED")
    sys.exit(0 if r.wasSuccessful() else 1)
