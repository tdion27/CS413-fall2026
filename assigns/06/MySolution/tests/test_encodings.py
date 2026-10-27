import unittest

from MySolution import encodings
from MySolution.target_ast import Lam, free_vars, print_term


class EncodingTests(unittest.TestCase):
    def test_every_library_builder_returns_a_closed_term(self) -> None:
        builders = (
            encodings.identity,
            encodings.true,
            encodings.false,
            lambda: encodings.numeral(0),
            lambda: encodings.numeral(3),
            encodings.pair,
            encodings.first_projection,
            encodings.second_projection,
            encodings.successor,
            encodings.predecessor,
            encodings.is_zero,
            encodings.addition,
            encodings.subtraction,
            encodings.multiplication,
            encodings.negation,
            encodings.conjunction,
            encodings.disjunction,
            encodings.less_than,
            encodings.less_equal,
            encodings.greater_than,
            encodings.greater_equal,
            encodings.equal,
            encodings.not_equal,
            encodings.z_combinator,
        )
        for builder in builders:
            with self.subTest(builder=getattr(builder, "__name__", repr(builder))):
                term = builder()
                self.assertIsInstance(term, Lam)
                self.assertEqual(free_vars(term), frozenset())

    def test_numeral_zero_and_two_have_expected_shapes(self) -> None:
        self.assertEqual(print_term(encodings.numeral(0)), "(lam s. (lam z. z))")
        self.assertEqual(
            print_term(encodings.numeral(2)),
            "(lam s. (lam z. (s (s z))))",
        )

    def test_negative_numerals_are_rejected(self) -> None:
        with self.assertRaises(ValueError):
            encodings.numeral(-1)


if __name__ == "__main__":
    unittest.main()

