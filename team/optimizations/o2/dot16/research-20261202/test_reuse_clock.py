"""Regression for a seeded rdcycle value that is much larger than the entire guest run."""
import json
from pathlib import Path
import unittest

from summarize_reuse import MASK, first_forward_timestamps, guest_epochs


class ReuseClockTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.clock = json.loads((Path(__file__).with_name("receipts")/"f149-clock-origin01.json").read_text())

    def test_frozen_nq_clock(self):
        # Original, signed NQ bytes and real f149 UART values from the frozen campaign.
        start, end = 0xcd2e1879d1563143, 0xcd2e1879d223f66e
        self.assertEqual(end-start,13485355)
        result = guest_epochs(start,end,20068095,self.clock)
        self.assertEqual(result["guest_start_to_first_logits_bounds"],[13491175,13493451])
        self.assertEqual(result["first_logits_rdcycle_hex"],"cd2e1879d223f66e")

    def test_wrong_run_or_seed_is_rejected(self):
        start, end = 0xcd2e1879d1563143, 0xcd2e1879d223f66e
        with self.assertRaises(ValueError):
            guest_epochs(start,end,100000,self.clock)
        with self.assertRaises(ValueError):
            guest_epochs(start,end,20068095,{**self.clock,"seed":2})

    def test_counter_rollover(self):
        line = f"CONSUMER_COUNTERS 7 {MASK-3:016x} {1:016x} {2:016x} {5:016x}"
        run = dict(transcript=[line],method=7,cycles=9)
        self.assertEqual(first_forward_timestamps(run),(MASK-3,5))


if __name__ == "__main__":
    unittest.main()
