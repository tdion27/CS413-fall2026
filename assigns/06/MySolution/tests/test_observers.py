import unittest

from MySolution import encodings
from MySolution.observers import (
    ObservationStatus,
    observe_boolean,
    observe_natural,
    observe_pair,
)
from MySolution.target_ast import App


class ObserverTests(unittest.TestCase):
    def test_natural_observer_decodes_zero_and_two(self) -> None:
        self.assertEqual(observe_natural(encodings.numeral(0), 100).value, 0)
        self.assertEqual(observe_natural(encodings.numeral(2), 100).value, 2)

    def test_boolean_observer_decodes_both_values(self) -> None:
        self.assertTrue(observe_boolean(encodings.true(), 20).value)
        self.assertFalse(observe_boolean(encodings.false(), 20).value)

    def test_zero_can_be_observed_as_number_or_false(self) -> None:
        self.assertEqual(observe_natural(encodings.numeral(0), 100).value, 0)
        self.assertEqual(observe_boolean(encodings.numeral(0), 20).value, False)

    def test_observation_budget_is_distinct_from_success(self) -> None:
        result = observe_natural(encodings.numeral(2), 0)
        self.assertEqual(result.status, ObservationStatus.EXHAUSTED)
        self.assertIsNone(result.value)

    def test_malformed_observation_is_rejected(self) -> None:
        result = observe_natural(encodings.true(), 100)
        self.assertEqual(result.status, ObservationStatus.MALFORMED)
        self.assertIsNone(result.value)

    def test_pair_observer_decodes_nested_pair(self) -> None:
        pair_term = App(
            App(encodings.pair(), App(App(encodings.pair(), encodings.numeral(2)), encodings.true())),
            encodings.numeral(3),
        )
        result = observe_pair(
            pair_term,
            ("pair", "num", "bool"),
            "num",
            execution_budget=1000,
            observation_budget=1000,
        )
        self.assertEqual(result.status, ObservationStatus.COMPLETED)
        self.assertEqual(result.value, ((2, True), 3))


if __name__ == "__main__":
    unittest.main()

