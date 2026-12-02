from __future__ import annotations

import io
import sys

from ai_usage_meter import cli


def test_key_set_reads_stdin_without_printing_the_key(
    monkeypatch, capsys
) -> None:
    captured = {}

    def store(entry, value):
        captured["entry"] = entry
        captured["value"] = value
        return True

    monkeypatch.setattr(cli, "store_kwallet_entry", store)
    monkeypatch.setattr(sys, "stdin", io.StringIO("secret-key\n"))

    assert cli.main(["key", "set", "openrouter"]) == 0

    assert captured == {"entry": "openrouter-api-key", "value": "secret-key"}
    output = capsys.readouterr().out
    assert "Saved" in output
    assert "secret-key" not in output


def test_key_set_rejects_an_empty_key(monkeypatch) -> None:
    monkeypatch.setattr(sys, "stdin", io.StringIO("\n"))
    assert cli.main(["key", "set", "zai"]) == 2


def test_key_set_reports_a_kwallet_failure(monkeypatch) -> None:
    monkeypatch.setattr(cli, "store_kwallet_entry", lambda entry, value: False)
    monkeypatch.setattr(sys, "stdin", io.StringIO("secret"))

    assert cli.main(["key", "set", "mistral"]) == 1
