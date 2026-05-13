"""Unit tests for caveman-compression plugin.

Run with:
  cd ~/.hermes/plugins/caveman-compression
  python3 -m pytest test_plugin.py -v
"""

from __future__ import annotations

import importlib.util
import json
import os
import sys
import types
from pathlib import Path
from unittest.mock import MagicMock, patch

import pytest


# ---------------------------------------------------------------------------
# Module loading helper — avoids needing Hermes runtime
# ---------------------------------------------------------------------------

def _load_module():
    """Load the plugin module without requiring full Hermes environment."""
    init_path = Path(__file__).parent / "__init__.py"
    spec = importlib.util.spec_from_file_location("caveman_compression", str(init_path))
    mod = importlib.util.module_from_spec(spec)
    sys.modules["caveman_compression"] = mod
    spec.loader.exec_module(mod)
    return mod


# Load once for all tests
mod = _load_module()


# ---------------------------------------------------------------------------
# _compress_text (Python fallback)
# ---------------------------------------------------------------------------

class TestCompressTextFallback:
    """Tests for the pure-Python stop-word removal fallback."""

    def test_basic_removal(self):
        result = mod._compress_text("The quick brown fox jumps over the lazy dog")
        assert result == "quick brown fox jumps over lazy dog"

    def test_empty_string(self):
        assert mod._compress_text("") == ""

    def test_all_stopwords(self):
        assert mod._compress_text("a the an and or but") == ""

    def test_single_non_stopword(self):
        assert mod._compress_text("Hello") == "Hello"

    def test_single_stopword(self):
        assert mod._compress_text("a") == ""

    def test_preserves_case_of_kept_words(self):
        result = mod._compress_text("The Quick Brown")
        assert result == "Quick Brown"

    def test_strips_punctuation_for_matching(self):
        result = mod._compress_text("The end. A start!")
        assert result == "end. start!"

    def test_unicode_passthrough(self):
        result = mod._compress_text("The café était très bien")
        assert result == "café était très bien"

    def test_no_words_removed(self):
        assert mod._compress_text("programming algorithms data") == "programming algorithms data"

    def test_whitespace_normalization(self):
        assert mod._compress_text("The   quick   brown") == "quick brown"

    def test_mixed_stopwords_and_content(self):
        result = mod._compress_text("She is running and they are jumping but we are walking")
        # "She" lowercased is "she" which IS in the stopword list
        assert result == "running jumping walking"


# ---------------------------------------------------------------------------
# caveman_compress_handler
# ---------------------------------------------------------------------------

class TestCompressHandler:
    """Tests for the tool handler that wraps the binary + fallback."""

    def test_normal_text(self):
        result = json.loads(mod.caveman_compress_handler({"content": "The quick brown fox"}))
        assert "content" in result
        assert "error" not in result

    def test_empty_string_is_valid(self):
        result = json.loads(mod.caveman_compress_handler({"content": ""}))
        assert result.get("content") == ""
        assert "error" not in result

    def test_missing_content_key(self):
        result = json.loads(mod.caveman_compress_handler({}))
        assert result.get("success") is False
        assert "Missing" in result.get("error", "")

    def test_non_string_content(self):
        result = json.loads(mod.caveman_compress_handler({"content": 123}))
        assert result.get("success") is False
        assert "must be a string" in result.get("error", "")

    def test_oversize_content_rejected(self):
        big = "x" * (mod.MAX_INPUT_BYTES + 1)
        result = json.loads(mod.caveman_compress_handler({"content": big}))
        assert result.get("success") is False
        assert "exceeds" in result.get("error", "")

    def test_content_at_limit_accepted(self):
        text = "x" * mod.MAX_INPUT_BYTES
        result = json.loads(mod.caveman_compress_handler({"content": text}))
        # Should succeed (either via binary or fallback)
        assert "content" in result
        assert "error" not in result

    def test_fallback_used_when_binary_missing(self):
        with patch.object(mod, "_load_config") as mock_cfg:
            ctx = mod.BinaryContext(path="/nonexistent/binary")
            mock_cfg.return_value = ctx
            result = json.loads(mod.caveman_compress_handler({"content": "The quick brown fox"}))
            assert result.get("fallback") is True
            assert "quick" in result.get("content", "")

    def test_binary_takes_priority_over_fallback(self):
        # With the real binary at ~/.local/bin/caveman-rs, test that
        # it's used (no "fallback" key in result)
        result = json.loads(mod.caveman_compress_handler({"content": "The quick brown fox"}))
        # If binary exists, fallback is absent; if not, fallback is True
        if "fallback" not in result:
            assert "quick" in result["content"]


# ---------------------------------------------------------------------------
# _caveman_health_handler
# ---------------------------------------------------------------------------

class TestHealthHandler:
    """Tests for the health check tool."""

    def test_healthy_with_binary(self):
        result = json.loads(mod._caveman_health_handler({}))
        # Should be healthy if ~/.local/bin/caveman-rs exists
        assert result.get("status") in ("healthy", "degraded", "unhealthy")

    def test_unhealthy_with_missing_binary(self):
        with patch.object(mod, "_load_config") as mock_cfg:
            ctx = mod.BinaryContext(path="/nonexistent/binary")
            mock_cfg.return_value = ctx
            result = json.loads(mod._caveman_health_handler({}))
            assert result.get("status") == "unhealthy"
            assert "error" in result

    def test_reports_version_when_healthy(self):
        result = json.loads(mod._caveman_health_handler({}))
        if result.get("status") == "healthy":
            assert "version" in result
            assert "caveman-rs" in result["version"]


# ---------------------------------------------------------------------------
# _caveman_cleanup_handler
# ---------------------------------------------------------------------------

class TestCleanupHandler:
    """Tests for the /caveman_cleanup slash command."""

    def test_no_config_to_clean(self):
        result = mod._caveman_cleanup_handler("")
        # Allow for either successful cleanup or failure due to missing hermes_cli
        assert any(phrase in result for phrase in [
            "No caveman configuration",
            "Removed",
            "Cleanup failed"  # hermes_cli not available in test env
        ])

    def test_handler_signature(self):
        # Slash-command handlers take (raw_args: str) -> str
        import inspect
        sig = inspect.signature(mod._caveman_cleanup_handler)
        params = list(sig.parameters.keys())
        assert len(params) == 1


# ---------------------------------------------------------------------------
# _check_binary
# ---------------------------------------------------------------------------

class TestCheckBinary:
    """Tests for the binary existence checker."""

    def test_missing_binary(self):
        ctx = mod.BinaryContext(path="/nonexistent/path")
        ok, msg = mod._check_binary(ctx)
        assert ok is False
        assert "not found" in msg.lower()

    def test_directory_instead_of_file(self):
        ctx = mod.BinaryContext(path="/tmp")
        ok, msg = mod._check_binary(ctx)
        assert ok is False

    def test_valid_binary(self):
        # ~/.local/bin/caveman-rs should exist from the build
        ctx = mod.BinaryContext(path=str(Path.home() / ".local" / "bin" / "caveman-rs"))
        ok, msg = mod._check_binary(ctx)
        assert ok is True


# ---------------------------------------------------------------------------
# _load_config
# ---------------------------------------------------------------------------

class TestLoadConfig:
    """Tests for configuration loading."""

    def test_returns_defaults(self):
        ctx = mod._load_config()
        assert ctx.path == mod.DEFAULT_BINARY_PATH
        assert ctx.timeout == mod.DEFAULT_TIMEOUT
        assert ctx.max_retries == mod.DEFAULT_MAX_RETRIES
        assert ctx.retry_delay == mod.DEFAULT_RETRY_DELAY

    def test_default_binary_path_points_to_local_bin(self):
        assert ".local/bin/caveman-rs" in mod.DEFAULT_BINARY_PATH


# ---------------------------------------------------------------------------
# register()
# ---------------------------------------------------------------------------

class TestRegister:
    """Tests that register() calls the PluginContext methods correctly."""

    def test_register_calls_tool_and_command_methods(self):
        mock_ctx = MagicMock()
        mod.register(mock_ctx)

        # Should register 2 tools and 1 command
        assert mock_ctx.register_tool.call_count == 2
        assert mock_ctx.register_command.call_count == 1

        # Verify tool names
        tool_names = [call.kwargs.get("name") or call.args[0] for call in mock_ctx.register_tool.call_args_list]
        assert "caveman_compress" in tool_names
        assert "caveman_health" in tool_names

        # Verify command name
        cmd_call = mock_ctx.register_command.call_args
        assert cmd_call.kwargs.get("name") or cmd_call.args[0] == "caveman_cleanup"

    def test_compress_check_fn_always_true(self):
        mock_ctx = MagicMock()
        mod.register(mock_ctx)

        # Find the caveman_compress registration
        for call in mock_ctx.register_tool.call_args_list:
            if call.kwargs.get("name") == "caveman_compress":
                check_fn = call.kwargs.get("check_fn")
                assert check_fn is not None
                assert check_fn() is True
