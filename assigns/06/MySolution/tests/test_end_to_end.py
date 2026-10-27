import unittest

from MySolution import encodings
from MySolution.compiler import compile_expr
from MySolution.demo import examples
from MySolution.observers import ObservationStatus, observe_boolean, observe_natural
from MySolution.source_ast import D0Eapp, D0Eint, D0Eop2
from MySolution.target_ast import App
from MySolution.target_reducer import EvaluationStatus, evaluate_target


class EndToEndTests(unittest.TestCase):
    def test_required_demonstrations(self) -> None:
        for example in examples():
            with self.subTest(example=example.name):
                target = compile_expr(example.expression)
                reduction = evaluate_target(target, 5_000)
                if example.diverges:
                    self.assertEqual(reduction.status, EvaluationStatus.EXHAUSTED)
                    continue
                self.assertEqual(reduction.status, EvaluationStatus.COMPLETED)
                assert reduction.value is not None
                decoder = observe_natural if example.kind == "num" else observe_boolean
                observed = decoder(reduction.value, 5_000)
                self.assertEqual(observed.status, ObservationStatus.COMPLETED)
                self.assertEqual(observed.value, example.expected)

    def test_arithmetic_and_comparison_encodings(self) -> None:
        def run(term, decoder=observe_natural):
            reduction = evaluate_target(term, 10_000)
            self.assertEqual(reduction.status, EvaluationStatus.COMPLETED)
            assert reduction.value is not None
            result = decoder(reduction.value, 10_000)
            self.assertEqual(result.status, ObservationStatus.COMPLETED)
            return result.value

        self.assertEqual(
            run(App(App(encodings.addition(), encodings.numeral(2)), encodings.numeral(3))),
            5,
        )
        self.assertEqual(
            run(App(App(encodings.subtraction(), encodings.numeral(2)), encodings.numeral(5))),
            0,
        )
        self.assertEqual(
            run(App(App(encodings.multiplication(), encodings.numeral(3)), encodings.numeral(4))),
            12,
        )
        self.assertEqual(
            run(App(encodings.predecessor(), encodings.numeral(0))),
            0,
        )
        self.assertTrue(
            run(App(App(encodings.less_than(), encodings.numeral(2)), encodings.numeral(3)), observe_boolean)
        )
        self.assertFalse(
            run(App(App(encodings.equal(), encodings.numeral(2)), encodings.numeral(3)), observe_boolean)
        )
        self.assertTrue(
            run(App(App(encodings.greater_equal(), encodings.numeral(3)), encodings.numeral(3)), observe_boolean)
        )


if __name__ == "__main__":
    unittest.main()
