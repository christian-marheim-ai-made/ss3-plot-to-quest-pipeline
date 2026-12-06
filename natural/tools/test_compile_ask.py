"""Rows for our prompt frame (slice Q0, M53): the priors in order as labelled blocks, the ask last, no Story Loom
preamble, the thinking suffix kept, an empty prior dropped.

    python -X utf8 -I natural/tools/test_compile_ask.py
"""
import sys
import unittest
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
from compile_ask import compile_ask, RULE  # noqa: E402

REQ = {"stage": "QC - the people", "ask": "You check the people.\nPERSON <x> | ...",
       "prior": [{"label": "THE OWNER'S PLOT", "text": "The lantern keeper told him..."},
                 {"label": "EMPTY", "text": "   "},
                 {"label": "THE RUN'S PLAN", "text": "B1  WHAT HAPPENS\nBEATS:\n1. ..."}]}


class Frame(unittest.TestCase):
    def test_no_story_loom_preamble_and_the_ask_last(self):
        p = compile_ask(REQ, {"prompt_suffix": "/think"})
        self.assertNotIn("STAGED STORY BUILD", p)
        self.assertNotIn("prose writer", p)
        self.assertNotIn("SETTLED BY AN EARLIER STAGE", p)
        self.assertTrue(p.startswith("THE OWNER'S PLOT\n" + RULE + "\nThe lantern keeper"))
        self.assertLess(p.index("THE RUN'S PLAN"), p.index("THE TASK"))
        self.assertTrue(p.rstrip().endswith("/think"))
        self.assertIn("THE TASK\n" + RULE + "\nYou check the people.", p)

    def test_an_empty_prior_is_dropped_and_no_suffix_without_gen(self):
        p = compile_ask(REQ)
        self.assertNotIn("EMPTY", p)
        self.assertFalse(p.endswith("/think"))


if __name__ == "__main__":
    unittest.main(verbosity=1)
