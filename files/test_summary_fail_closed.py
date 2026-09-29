import os
import unittest
from unittest.mock import patch

import main
from net import HttpJsonError


def paper():
    return {
        "id": "2609.99999v1",
        "title": "A Generic LLM Benchmark",
        "abstract": "We evaluate a large language model on a benchmark.",
        "url": "https://arxiv.org/abs/2609.99999v1",
        "authors": ["Test Author"],
        "published": "2026-09-29",
        "source": "arXiv",
        "categories": ["cs.CL"],
    }


class SummaryFailClosedTests(unittest.TestCase):
    def test_summarize_raises_instead_of_sending_fallback(self):
        with (
            patch.dict(
                os.environ,
                {"OPENAI_API_KEY": "test-key", "SUMMARY_PROVIDER": "openai"},
                clear=False,
            ),
            patch.object(
                main,
                "generate_precise_summary",
                side_effect=main.SummaryGenerationError("HTTP 401"),
            ),
        ):
            with self.assertRaisesRegex(main.SummaryGenerationError, "HTTP 401"):
                main.summarize(paper())

    def test_transient_api_error_retries_then_succeeds(self):
        temporary_error = HttpJsonError(
            503,
            {"error": {"code": "server_is_overloaded"}},
            retry_after=0,
        )
        with (
            patch.object(main, "PRECISE_RETRY_ATTEMPTS", 2),
            patch.object(
                main,
                "summarize_with_openai",
                side_effect=[temporary_error, "提出一种更可靠的数值解码方法。"],
            ) as model_call,
        ):
            summary = main.generate_precise_summary(paper(), "openai")

        self.assertEqual(summary, "提出一种更可靠的数值解码方法。")
        self.assertEqual(model_call.call_count, 2)

    def test_auth_error_is_not_retried(self):
        auth_error = HttpJsonError(
            401,
            {"error": {"code": "invalid_api_key"}},
        )
        with (
            patch.object(main, "PRECISE_RETRY_ATTEMPTS", 2),
            patch.object(
                main,
                "summarize_with_openai",
                side_effect=auth_error,
            ) as model_call,
        ):
            with self.assertRaisesRegex(main.SummaryGenerationError, "HTTP 401"):
                main.generate_precise_summary(paper(), "openai")

        self.assertEqual(model_call.call_count, 1)

    def test_quota_error_is_not_retried(self):
        quota_error = HttpJsonError(
            429,
            {"error": {"code": "insufficient_quota"}},
        )
        with (
            patch.object(main, "PRECISE_RETRY_ATTEMPTS", 2),
            patch.object(
                main,
                "summarize_with_openai",
                side_effect=quota_error,
            ) as model_call,
        ):
            with self.assertRaisesRegex(main.SummaryGenerationError, "insufficient_quota"):
                main.generate_precise_summary(paper(), "openai")

        self.assertEqual(model_call.call_count, 1)

    def test_main_does_not_send_when_any_summary_fails(self):
        selected = [paper()]
        with (
            patch.dict(
                os.environ,
                {"USE_SAMPLE_PAPERS": "1", "DRY_RUN": "", "VERBOSE_SELECTION": ""},
                clear=False,
            ),
            patch.object(main, "load_sent_history", return_value={}),
            patch.object(main, "prune_sent_history", return_value=0),
            patch.object(main, "select_daily_papers", return_value=(selected, {})),
            patch.object(
                main,
                "summarize",
                side_effect=main.SummaryGenerationError("model unavailable"),
            ),
            patch.object(main, "send_card_to_open_ids") as send_card,
        ):
            with self.assertRaisesRegex(main.SummaryGenerationError, "model unavailable"):
                main.main()

        send_card.assert_not_called()


if __name__ == "__main__":
    unittest.main()
