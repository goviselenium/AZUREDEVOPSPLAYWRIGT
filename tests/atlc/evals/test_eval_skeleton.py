"""DeepEval evaluation suite skeleton for the ATLC `evaluate` stage.

These cases demonstrate the expected structure for DeepEval-based LLM/agent
evaluations. They are opt-in: they only execute when ``ATLC_EVAL_LIVE=1`` is
set, because DeepEval metric assertions call a real judge model (paid API).

Wire real cases to the resolved ATLC backend via environment configuration;
see ATLC_ARCHITECTURE.md section 4.
"""

import os

import pytest


pytestmark = pytest.mark.skipif(
    os.environ.get("ATLC_EVAL_LIVE") != "1",
    reason="DeepEval cases call a judge model; set ATLC_EVAL_LIVE=1 to run",
)


def test_answer_relevancy_threshold() -> None:
    from deepeval import assert_test
    from deepeval.metrics import AnswerRelevancyMetric
    from deepeval.test_case import LLMTestCase

    assert_test(
        LLMTestCase(
            input="What is the ATLC evaluate stage responsible for?",
            actual_output=(
                "The evaluate stage runs DeepEval-backed LLM/agent quality "
                "metrics and gates the run on the configured threshold."
            ),
        ),
        [AnswerRelevancyMetric(threshold=0.7)],
    )


def test_faithfulness_threshold() -> None:
    from deepeval import assert_test
    from deepeval.metrics import FaithfulnessMetric
    from deepeval.test_case import LLMTestCase

    assert_test(
        LLMTestCase(
            input="Summarize the ATLC gate policy.",
            actual_output=(
                "The gate fails the run on E2E pass ratio below the minimum, "
                "failed DeepEval evaluations, and failed red-team probes."
            ),
            retrieval_context=[
                "Gate policy: E2E pass ratio >= ATLC_GATE_MIN_E2E_PASS_RATIO; "
                "DeepEval pass ratio >= ATLC_EVAL_THRESHOLD; Promptfoo red team "
                "must have no failures."
            ],
        ),
        [FaithfulnessMetric(threshold=0.7)],
    )
