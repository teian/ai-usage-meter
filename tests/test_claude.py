import json
import subprocess
import tempfile
import unittest
from datetime import datetime, timezone
from pathlib import Path
from unittest import mock

from ai_usage_meter.providers import claude
from ai_usage_meter.providers.claude import parse_limits, scan_local_usage


class ClaudeLocalUsageTests(unittest.TestCase):
    def test_messages_are_deduplicated_and_cache_is_counted(self):
        with tempfile.TemporaryDirectory() as temporary:
            home = Path(temporary)
            project = home / "projects" / "example"
            project.mkdir(parents=True)
            path = project / "session.jsonl"
            first = self.event("message-1", "event-1", 2, 10, 20, 5)
            duplicate = self.event("message-1", "event-2", 2, 10, 20, 5)
            second = self.event("message-2", "event-3", 3, 7, 4, 6)
            path.write_text("\n".join(json.dumps(event) for event in (first, duplicate, second)))

            usage = scan_local_usage(home)

            totals = usage["totals"]
            self.assertEqual(totals["inputTokens"], 5)
            self.assertEqual(totals["cachedInputTokens"], 17)
            self.assertEqual(totals["cacheWriteInputTokens"], 24)
            self.assertEqual(totals["outputTokens"], 11)
            self.assertEqual(totals["totalTokens"], 57)
            self.assertEqual(totals["prompts"], 2)
            self.assertEqual(totals["sessions"], 1)

    @staticmethod
    def event(message_id, event_id, input_tokens, cache_read, cache_write, output_tokens):
        return {
            "type": "assistant",
            "uuid": event_id,
            "sessionId": "session-1",
            "timestamp": datetime.now(timezone.utc).isoformat(),
            "message": {
                "id": message_id,
                "role": "assistant",
                "model": "claude-test",
                "usage": {
                    "input_tokens": input_tokens,
                    "cache_read_input_tokens": cache_read,
                    "cache_creation_input_tokens": cache_write,
                    "output_tokens": output_tokens,
                },
            },
        }


class ClaudeLimitTests(unittest.TestCase):
    def test_usage_credits_are_reported_after_plan_windows(self):
        payload = {
            "five_hour": {"utilization": 0.4, "resets_at": "2026-09-02T14:39:59+00:00"},
            "seven_day": {"utilization": 0.1, "resets_at": "2026-09-08T06:59:59+00:00"},
            "limits": [],
            "spend": {
                "used": {"amount_minor": 250, "currency": "GBP", "exponent": 2},
                "limit": {"amount_minor": 1000, "currency": "GBP", "exponent": 2},
                "percent": 25,
                "enabled": True,
            },
        }

        limits = parse_limits(payload)

        self.assertEqual([limit["id"] for limit in limits], ["five_hour", "seven_day", "credits"])
        credits = limits[-1]
        self.assertEqual(credits["label"], "Credits")
        self.assertEqual(credits["usedPercent"], 25.0)
        self.assertEqual(credits["detail"], "\u00a32.50 of \u00a310.00")
        self.assertIsNone(credits["windowMinutes"])
        self.assertIsNone(credits["resetsAt"])

    def test_disabled_credits_are_omitted(self):
        payload = {"five_hour": {"utilization": 0.0}, "spend": {"enabled": False}, "extra_usage": {"is_enabled": True}}
        self.assertEqual([limit["id"] for limit in parse_limits(payload)], ["five_hour"])

    def test_extra_usage_block_is_a_fallback(self):
        payload = {"extra_usage": {"is_enabled": True, "monthly_limit": 1000, "used_credits": 0.0, "currency": "GBP", "decimal_places": 2}}
        credits = parse_limits(payload)[0]
        self.assertEqual(credits["detail"], "\u00a30.00 of \u00a310.00")
        self.assertEqual(credits["usedPercent"], 0.0)


class ClaudeCliUsageTests(unittest.TestCase):
    def test_usage_text_is_parsed_with_reset_times(self):
        now = datetime(2026, 12, 1, 12, 0, tzinfo=timezone.utc)
        text = "\n".join((
            "Current session: 42% used \u00b7 resets Dec 1, 6:30pm (Europe/Madrid)",
            "Current week (all models): 36% used \u00b7 resets Dec 8, 12:05am (Europe/Madrid)",
            "Current week (Sonnet only): 12.5% used \u00b7 resets Dec 8, 12:05am (Europe/Madrid)",
        ))

        limits = claude.parse_cli_usage(text, now)

        self.assertEqual([limit["label"] for limit in limits], ["5-hour", "Weekly", "Sonnet \u00b7 Weekly"])
        self.assertEqual([limit["id"] for limit in limits], ["five_hour", "seven_day", "scoped:cli:sonnet"])
        self.assertEqual(limits[0]["usedPercent"], 42.0)
        self.assertEqual(limits[0]["resetsAt"], "2026-12-01T17:30:00+00:00")
        self.assertEqual(limits[1]["usedPercent"], 36.0)
        self.assertEqual(limits[1]["windowMinutes"], 10080)
        self.assertEqual(limits[1]["resetsAt"], "2026-12-07T23:05:00+00:00")
        self.assertEqual(limits[2]["windowMinutes"], None)

    def test_unrecognized_usage_output_is_ignored(self):
        self.assertEqual(claude.parse_cli_usage("Estimated cost: $0.0000\nUsage: 0 input"), [])

    def test_cli_command_uses_local_usage_command(self):
        completed = subprocess.CompletedProcess(
            ["claude"], 0, json.dumps({"is_error": False, "result": "Current session: 5% used"}), ""
        )
        with mock.patch.object(claude, "resolve_claude", return_value="/usr/bin/claude"), \
                mock.patch.object(claude.subprocess, "run", return_value=completed) as run:
            limits = claude.fetch_cli_limits()

        args = run.call_args.args[0]
        self.assertEqual(args[0], "/usr/bin/claude")
        self.assertIn("/usage", args)
        self.assertIn("--output-format", args)
        self.assertEqual([limit["label"] for limit in limits], ["5-hour"])

    def test_merge_prefers_cli_windows_and_keeps_credits(self):
        api_limits = [
            {"id": "five_hour", "label": "5-hour", "usedPercent": 10.0, "windowMinutes": 300, "resetsAt": "2026-12-01T17:00:00+00:00"},
            {"id": "seven_day", "label": "Weekly", "usedPercent": 20.0, "windowMinutes": 10080, "resetsAt": "2026-12-07T23:00:00+00:00"},
            {"id": "credits", "label": "Credits", "usedPercent": 25.0, "windowMinutes": None, "resetsAt": None, "detail": "\u00a32.50 of \u00a310.00"},
        ]
        cli_limits = [
            {"id": "five_hour", "label": "5-hour", "usedPercent": 42.0, "windowMinutes": 300, "resetsAt": "2026-12-01T17:30:00+00:00"},
            {"id": "scoped:cli:sonnet", "label": "Sonnet \u00b7 Weekly", "usedPercent": 12.5, "windowMinutes": None, "resetsAt": None},
        ]

        merged = claude.merge_limits(api_limits, cli_limits)

        self.assertEqual([limit["id"] for limit in merged], ["five_hour", "seven_day", "scoped:cli:sonnet", "credits"])
        self.assertEqual(merged[0]["usedPercent"], 42.0)
        self.assertEqual(merged[0]["resetsAt"], "2026-12-01T17:30:00+00:00")
        self.assertEqual(merged[1]["usedPercent"], 20.0)
        self.assertEqual(merged[-1]["detail"], "\u00a32.50 of \u00a310.00")

    def test_api_failure_falls_back_to_cli_limits(self):
        cli_limits = [{"id": "five_hour", "label": "5-hour", "usedPercent": 42.0, "windowMinutes": 300, "resetsAt": None}]
        with tempfile.TemporaryDirectory() as temporary:
            cache_path = Path(temporary) / "claude.json"
            with mock.patch.object(claude, "usage_cache_path", return_value=cache_path), \
                    mock.patch.object(claude, "fetch_cli_limits", return_value=cli_limits), \
                    mock.patch.object(claude, "fetch_limits", side_effect=OSError("offline")):
                result = claude.poll_account_usage(Path(temporary), "token", 0, "Max 5x")

        self.assertEqual(result["status"], "ok")
        self.assertEqual(result["limits"], cli_limits)

    def test_account_without_saved_token_still_uses_cli(self):
        cli_limits = [{"id": "five_hour", "label": "5-hour", "usedPercent": 42.0, "windowMinutes": 300, "resetsAt": None}]
        with tempfile.TemporaryDirectory() as temporary:
            with mock.patch.object(claude, "oauth_login", return_value=("", 0, None)), \
                    mock.patch.object(claude, "fetch_cli_limits", return_value=cli_limits):
                result = claude.account_usage(Path(temporary), False)

        self.assertEqual(result["status"], "ok")
        self.assertEqual(result["limits"], cli_limits)
