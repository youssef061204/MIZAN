"""Pure-engine gates. Run tests with unittest and benchmark via python -m ledger.test_engine."""

import random
import unittest
from copy import deepcopy
from datetime import date
from decimal import Decimal, ROUND_HALF_UP
from statistics import median
from timeit import repeat

from .engine import MAX_AMOUNT, MAX_ROWS, Problem, calculate, validate_terms


END = "2026-03-31"
CUTOFF = "2026-04-22"


def terms(pairs=((0, 500),), mode="retro", **extra):
    return {
        "supplier": "م-1",
        "start": "2026-01-01",
        "end": END,
        "deadline": "2026-04-30",
        "mode": mode,
        "tiers": [{"threshold": t, "rate": r} for t, r in pairs],
        "excluded": [],
        "target_only": [],
        **extra,
    }


def row(n, amount, kind="purchase", **extra):
    return {
        "row": n,
        "supplier": "م-1",
        "doc": f"D{n}",
        "date": END,
        "kind": kind,
        "amount": amount,
        "currency": "SAR",
        **extra,
    }


class ReconciliationTests(unittest.TestCase):
    def test_zatca_business_promotions_example_22(self):
        agreement = terms([(5_000_000, 1_000)])
        invoices = [row(2, 1_000_000), row(3, 2_000_000), row(4, 3_000_000)]
        discount = row(5, 600_000, "embedded", original="D4")
        result = calculate(agreement, invoices + [discount], END)
        self.assertEqual(result["earned"], 600_000)
        self.assertEqual(result["embedded"], 600_000)
        self.assertEqual(result["net"], 5_400_000)
        self.assertEqual(result["gap"], 0)
        self.assertEqual(result["excess"], 0)
        partial = calculate(agreement, invoices + [row(5, 240_000, "credit")], END)
        self.assertEqual(partial["gap"], 360_000)
        self.assertEqual(partial["net"], 5_760_000)

    def test_retro_cliff_and_next_threshold(self):
        agreement = terms([(100, 500), (200, 1_000)])
        for amount, earned, target, bases in [
            (99, 0, 100, [0, 0]), (100, 5, 200, [100, 0]),
            (199, 10, 200, [199, 0]), (200, 20, None, [0, 200]),
            (201, 20, None, [0, 201]),
        ]:
            with self.subTest(amount=amount):
                result = calculate(agreement, [row(1, amount)], END)
                self.assertEqual(result["earned"], earned)
                self.assertEqual(result["next_threshold"], target)
                self.assertEqual([b["base"] for b in result["bands"]], bases)

    def test_stepped_floor_and_boundaries(self):
        agreement = terms([(100, 1_000), (200, 2_000)], mode="stepped")
        for amount, earned, bases in [
            (99, 0, [0, 0]), (100, 0, [0, 0]), (105, 1, [5, 0]),
            (200, 10, [100, 0]), (250, 20, [100, 50]),
        ]:
            with self.subTest(amount=amount):
                result = calculate(agreement, [row(1, amount)], END)
                self.assertEqual(result["earned"], earned)
                self.assertEqual([b["base"] for b in result["bands"]], bases)

    def test_round_once_half_up(self):
        # Two bands worth 0.2 and 0.3 halalas. Rounding each would lose a halala.
        agreement = terms([(0, 2_000), (1, 3_000)], mode="stepped")
        self.assertEqual(calculate(agreement, [row(1, 2)], END)["earned"], 1)
        # 0.5 + 0.5 should be one halala, despite two invoices.
        self.assertEqual(calculate(terms(), [row(1, 10), row(2, 10)], END)["earned"], 1)
        self.assertEqual(calculate(terms(), [row(1, 9)], END)["earned"], 0)

    def test_separate_bases_and_inherited_return_skus(self):
        agreement = terms([(300, 1_500)], excluded=["C"], target_only=["B"])
        rows = [
            row(2, 180, sku="A", date=agreement["start"]),
            row(3, 200, sku="B", doc="D4", line="2"),
            row(4, 230, sku="C"),
            row(5, 80, "return", original="D4", original_line="2", date=CUTOFF),
            row(6, 30, "return", original="D4"),
        ]
        before = deepcopy(rows)
        result = calculate(agreement, rows, CUTOFF)
        self.assertEqual(rows, before)
        self.assertEqual((result["qualifying"], result["base"], result["earned"]), (300, 180, 27))
        self.assertEqual(result["net"], 500)
        self.assertEqual([line["qualifying"] for line in result["lines"]], [180, 200, 0, -80, 0])
        self.assertEqual([line["reason"] for line in result["lines"]],
                         ["eligible", "target_only", "excluded", "target_only", "excluded"])
        self.assertEqual(result["lines"][3]["sku"], "B")
        rows.append(row(7, 1, "return", original="D2", date=CUTOFF))
        self.assertEqual(calculate(agreement, rows, CUTOFF)["earned"], 0)

    def test_prior_benefits_and_unknowns_do_not_change_spend(self):
        rows = [
            row(8, 7, "unknown", date=CUTOFF),
            row(7, 18, "credit", date=CUTOFF),
            row(6, 10, "embedded", original="D2"),
            row(2, 500),
        ]
        result = calculate(terms(), rows, CUTOFF)
        self.assertEqual((result["unknown"], result["net"], result["earned"]), (7, 472, 25))
        self.assertEqual((result["gap"], result["excess"]), (0, 3))
        self.assertEqual([line["base"] for line in result["lines"]], [0, 0, 0, 500])
        # A full return cannot erase a previously received discount.
        rows.append(row(9, 500, "return", original="D2", date=CUTOFF))
        result = calculate(terms(), rows, CUTOFF)
        self.assertEqual((result["qualifying"], result["excess"], result["net"]), (0, 28, -28))

    def test_limits_and_precision_past_binary64_exact_range(self):
        rows = [row(n, MAX_AMOUNT) for n in range(1, MAX_ROWS + 1)]
        rows[-1]["amount"] -= 1
        self.assertEqual(calculate(terms([(0, 10_000)]), rows, END)["earned"], MAX_AMOUNT * MAX_ROWS - 1)
        with self.assertRaises(Problem):
            calculate(terms(), rows + [row(MAX_ROWS + 1, 1)], END)

    def test_invalid_contracts(self):
        for change in [
            {"mode": "growth"}, {"supplier": ""}, {"start": "20260201"},
            {"start": "2026-02-29"}, {"end": "2025-12-31"}, {"deadline": "2026-03-01"},
            {"target_only": ["A"], "mode": "stepped"}, {"excluded": ["A", "A"]},
            {"excluded": ["A"], "target_only": ["A"]}, {"excluded": [None]},
            {"target_only": "A"}, {"tiers": []}, {"tiers": [None]}, {"tiers": [{}]},
            {"tiers": [{"threshold": i, "rate": i} for i in range(51)]},
        ]:
            with self.subTest(change=change), self.assertRaises(Problem):
                validate_terms(terms() | change)
        for schedule in [
            [(-1, 10)], [(0, 0)], [(0, -1)], [(0, 10_001)], [(0, 2), (1, 1)],
            [(1, 3), (1, 4)], [(5, 2), (4, 3)], [(MAX_AMOUNT + 1, 100)],
            [(True, 1)], [(1, False)], [(0, 2.0)], [(0.1, 2)],
        ]:
            with self.subTest(schedule=schedule), self.assertRaises(Problem):
                validate_terms(terms(schedule))

    def test_invalid_rows_are_localized_and_located(self):
        original = row(3, 100, sku="A")
        for bad in [
            row(5, -1), row(5, 0), row(5, MAX_AMOUNT + 1), row(5, 1.0), row(5, True),
            row(5, 1, currency="USD"), row(5, 1, supplier="OTHER"), row(5, 1, "fee"),
            row(5, 1, date="2025-12-31"), row(5, 1, date="2026-01-32"), row(5, 1, date=CUTOFF),
            row(5, 1, "unknown", date="2026-04-23"), row(5, 1, doc="D3"),
            row(5, 1, doc="D3", line="2", date="2026-02-09"),
            row(5, 1, "credit", doc="D3", line="2"), row(5, 1, original="D3"),
            row(5, 1, doc=""), row(5, 1, line=[]), row(5, 1, sku="A\n"),
            row(5, 1, "return"), row(5, 1, "embedded", original="MISSING"),
            row(5, 1, "return", original="D3", original_line="2"),
            row(5, 1, "return", original="D3", sku="B"),
            row(5, 1, "embedded", original="D3", date="2026-03-01"),
        ]:
            with self.subTest(bad=bad), self.assertRaises(Problem) as error:
                calculate(terms(), [original, bad], CUTOFF)
            self.assertIn("Row 5", error.exception.en)
            self.assertIn("الصف 5", error.exception.ar)

    def test_invalid_sources(self):
        for rows in (None, [], [None], [row(2, 1, "credit")], [row(2, 2), row(2, 3, doc="Z")]):
            with self.subTest(rows=rows), self.assertRaises(Problem):
                calculate(terms(), rows, CUTOFF)
        for cutoff in ("2025-03-01", date(2026, 1, 1), "2026-02-29"):
            with self.subTest(cutoff=cutoff), self.assertRaises(Problem):
                calculate(terms(), [row(1, 1)], cutoff)
        with self.assertRaises(Problem):
            calculate(terms(excluded=["B"]), [row(2, 100)], CUTOFF)
        for kind in ("return", "embedded"):
            rows = [row(2, 100), row(3, 75, kind, original="D2"), row(4, 26, kind, original="D2")]
            with self.subTest(kind=kind), self.assertRaisesRegex(Problem, "Row 4"):
                calculate(terms(), rows, CUTOFF)

    def test_randomized_small_ledgers_against_per_halala_oracle(self):
        rng = random.Random(314159)
        for mode in ("retro", "stepped"):
            for _ in range(150):
                floors = sorted(rng.sample(range(180), 4))
                rates = sorted(rng.sample(range(1, 10_001), 4))
                schedule = list(zip(floors, rates))
                targets = ["B"] if mode == "retro" else []
                agreement = terms(schedule, mode, excluded=["C"], target_only=targets)
                rows = []
                q = b = total = 0
                for i, sku in enumerate("ABCABA", 1):
                    buy = rng.randint(1, 100)
                    back = rng.randint(0, buy)
                    rows.append(row(i, buy, sku=sku))
                    if back:
                        rows.append(row(i + 10, back, "return", original=f"D{i}", date=CUTOFF))
                    total += buy - back
                    if sku != "C":
                        q += buy - back
                        if sku not in targets:
                            b += buy - back
                prior = rng.randint(1, 50)
                rows.append(row(20, prior, "credit"))
                rng.shuffle(rows)
                result = calculate(agreement, rows, CUTOFF)
                reversed_result = calculate(agreement, rows[::-1], CUTOFF)
                self.assertEqual(result.pop("lines"), reversed_result.pop("lines")[::-1])
                self.assertEqual(result, reversed_result)
                # A discrete oracle prices every halala separately, using the
                # marginal rate at its left edge or the final qualifying total.
                units = 0
                for index in range(b):
                    at = q if mode == "retro" else index
                    units += max((r for f, r in schedule if f <= at), default=0)
                expected = int((Decimal(units) / 10_000).quantize(1, rounding=ROUND_HALF_UP))
                self.assertEqual((result["qualifying"], result["base"], result["net"]), (q, b, total - prior))
                self.assertEqual(result["earned"], expected)
                self.assertEqual(result["gap"] - result["excess"], expected - prior)
                self.assertEqual(min(result["gap"], result["excess"]), 0)


if __name__ == "__main__":
    agreement = terms([(i * 1_000_000, 10 + i) for i in range(50)], mode="stepped")
    data = [row(i, 25_000) for i in range(1, 5_001)]
    data += [row(i + 5_000, 5_000, "return", original=f"D{i}", date=CUTOFF) for i in range(1, 5_001)]
    assert calculate(agreement, data, CUTOFF)["qualifying"] == 100_000_000
    trials = repeat(lambda: calculate(agreement, data, CUTOFF), number=1, repeat=7)
    print(f"Engine only, 5,000 purchases + 5,000 returns, 50 tiers, 7 runs, median {median(trials)*1000:.1f} ms")
