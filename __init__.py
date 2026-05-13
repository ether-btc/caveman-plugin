"""Caveman Compression Plugin — lightweight text compression via Rust binary.

Registers:
  - caveman_compress tool (stop-word removal via caveman-rs binary, Python fallback)
  - caveman_health tool (binary health check)
  - /caveman_cleanup slash command (remove plugin config before uninstall)
"""

from __future__ import annotations

import json
import logging
import subprocess
import time
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Dict, Optional, Tuple

logger = logging.getLogger(__name__)

# ---------------------------------------------------------------------------
# Configuration
# ---------------------------------------------------------------------------

DEFAULT_BINARY_PATH = str(
    Path.home() / ".local" / "bin" / "caveman-rs"
)
DEFAULT_TIMEOUT = 30       # seconds
DEFAULT_MAX_RETRIES = 3
DEFAULT_RETRY_DELAY = 1.0  # seconds
MAX_INPUT_BYTES = 1_000_000  # 1 MB — defensive limit for subprocess piping


@dataclass
class BinaryContext:
    """Context for running the caveman-rs binary."""
    path: str
    timeout: float = DEFAULT_TIMEOUT
    max_retries: int = DEFAULT_MAX_RETRIES
    retry_delay: float = DEFAULT_RETRY_DELAY


def _load_config() -> BinaryContext:
    """Load configuration from config.yaml, falling back to defaults."""
    binary_path = DEFAULT_BINARY_PATH
    timeout = DEFAULT_TIMEOUT
    max_retries = DEFAULT_MAX_RETRIES
    retry_delay = DEFAULT_RETRY_DELAY

    try:
        from hermes_cli.config import cfg_get
        _path = cfg_get("caveman", "binary_path", None)
        _timeout = cfg_get("caveman", "timeout", None)
        _retries = cfg_get("caveman", "max_retries", None)
        _delay = cfg_get("caveman", "retry_delay", None)
        if _path is not None:
            binary_path = str(_path)
        if _timeout is not None:
            timeout = float(_timeout)
        if _retries is not None:
            max_retries = int(_retries)
        if _delay is not None:
            retry_delay = float(_delay)
    except Exception as exc:
        logger.warning("Failed to read caveman config (%s). Using defaults.", exc)

    return BinaryContext(
        path=binary_path,
        timeout=timeout,
        max_retries=max_retries,
        retry_delay=retry_delay,
    )


# ---------------------------------------------------------------------------
# Binary helpers
# ---------------------------------------------------------------------------

def _check_binary(ctx: BinaryContext) -> Tuple[bool, Optional[str]]:
    """Check if the binary exists and is executable."""
    p = Path(ctx.path)
    if not p.exists():
        return False, f"Binary not found: {ctx.path}"
    if not p.is_file():
        return False, f"Not a file: {ctx.path}"
    if not p.stat().st_mode & 0o111:
        return False, f"Not executable: {ctx.path}"
    return True, None


def _run_binary_with_retry(
    ctx: BinaryContext,
    input_json: str,
) -> Optional[Tuple[int, str, str]]:
    """Run the binary with exponential-backoff retry."""
    for attempt in range(1, ctx.max_retries + 1):
        try:
            proc = subprocess.Popen(
                [ctx.path],
                stdin=subprocess.PIPE,
                stdout=subprocess.PIPE,
                stderr=subprocess.PIPE,
                text=True,
            )
        except FileNotFoundError:
            return None
        except Exception as exc:
            logger.debug("Failed to start process: %s", exc)
            return None

        try:
            stdout, stderr = proc.communicate(input=input_json, timeout=ctx.timeout)
            return proc.returncode, stdout, stderr
        except subprocess.TimeoutExpired:
            proc.kill()
            proc.wait()
            logger.warning("Binary timeout (attempt %d/%d)", attempt, ctx.max_retries)
        except Exception as exc:
            logger.debug("Unexpected error: %s", exc)
            proc.kill()
            proc.wait()

        if attempt < ctx.max_retries:
            time.sleep(ctx.retry_delay * (2 ** (attempt - 1)))

    return None


# ---------------------------------------------------------------------------
# Fallback compression (pure Python)
# ---------------------------------------------------------------------------

_STOPWORDS = frozenset({
    "a", "an", "the", "and", "or", "but", "is", "are", "was", "were",
    "be", "been", "being", "have", "has", "had", "do", "does", "did",
    "will", "would", "shall", "should", "can", "could", "may", "might",
    "must", "i", "you", "he", "she", "it", "we", "they", "my", "your",
    "his", "her", "its", "our", "their", "this", "that", "these", "those",
})


def _compress_text(content: str) -> str:
    """Simple stop-word removal (Python fallback).

    Note: Rust binary uses trim_matches(!is_alphanumeric) which strips a
    broader set of non-alphanumeric chars from word edges. This Python
    fallback uses a fixed punctuation set -- close enough for when the
    binary is unavailable, but not bit-identical.
    """
    words = content.split()
    filtered = [
        w for w in words
        if w.lower().strip(".,!?;:(){}[]") not in _STOPWORDS
    ]
    return " ".join(filtered)


# ---------------------------------------------------------------------------
# Tool handlers
# ---------------------------------------------------------------------------

def caveman_compress_handler(args: Dict[str, Any], **kwargs) -> str:
    """Handler for the caveman_compress tool."""
    content = args.get("content")
    if content is None:
        return json.dumps({"error": "Missing required field: content", "success": False})
    if not isinstance(content, str):
        return json.dumps({"error": "content must be a string", "success": False})
    if len(content.encode("utf-8")) > MAX_INPUT_BYTES:
        return json.dumps({"error": f"content exceeds {MAX_INPUT_BYTES} byte limit", "success": False})

    input_json = json.dumps({"content": content})
    ctx = _load_config()

    # Try binary first
    ok, err_msg = _check_binary(ctx)
    if ok:
        result = _run_binary_with_retry(ctx, input_json)
        if result is not None:
            exit_code, stdout, stderr = result
            if exit_code == 0:
                try:
                    return json.dumps(json.loads(stdout))
                except json.JSONDecodeError as exc:
                    logger.warning("Invalid JSON from binary: %s", exc)
            else:
                logger.warning("Binary exited %d: %s", exit_code, stderr.strip())
    else:
        logger.warning("Binary check failed: %s — using fallback.", err_msg)

    # Fallback to Python implementation
    try:
        compressed = _compress_text(content)
        return json.dumps({"content": compressed, "fallback": True})
    except Exception as exc:
        logger.error("Fallback compression failed: %s", exc)
        return json.dumps({"error": "Compression failed", "success": False})


def _caveman_health_handler(args: Dict[str, Any], **kwargs) -> str:
    """Handler for the caveman_health tool."""
    ctx = _load_config()
    ok, msg = _check_binary(ctx)
    if not ok:
        return json.dumps({"status": "unhealthy", "error": msg})

    # Verify binary responds to --version
    try:
        proc = subprocess.run(
            [ctx.path, "--version"],
            capture_output=True,
            text=True,
            timeout=5,
        )
        version = proc.stdout.strip() if proc.returncode == 0 else None
    except Exception:
        version = None

    return json.dumps({
        "status": "healthy" if version else "degraded",
        "version": version or "unknown",
        "binary_path": ctx.path,
        "timeout": ctx.timeout,
        "max_retries": ctx.max_retries,
    })


# ---------------------------------------------------------------------------
# Slash-command handler
# ---------------------------------------------------------------------------

def _caveman_cleanup_handler(raw_args: str) -> str:
    """Handler for /caveman_cleanup slash command.

    Removes caveman-related configuration from config.yaml.
    """
    try:
        from hermes_cli.config import load_config, save_config
        config = load_config()
        if "caveman" in config:
            del config["caveman"]
            save_config(config)
            return "Removed caveman configuration from config.yaml."
        return "No caveman configuration found — nothing to clean up."
    except Exception as exc:
        logger.error("Cleanup failed: %s", exc)
        return f"Cleanup failed: {exc}"


# ---------------------------------------------------------------------------
# Plugin registration
# ---------------------------------------------------------------------------

def register(ctx) -> None:
    """Register the caveman tools and slash command."""
    ctx.register_tool(
        name="caveman_compress",
        toolset="text-processing",
        schema={
            "type": "object",
            "properties": {
                "content": {
                    "type": "string",
                    "description": "Text content to compress via stop-word removal",
                },
            },
            "required": ["content"],
        },
        handler=caveman_compress_handler,
        check_fn=lambda: True,
        description="Compress text using Rust-based caveman algorithm (stop-word removal)",
        emoji="🗜",
    )

    ctx.register_tool(
        name="caveman_health",
        toolset="system",
        schema={"type": "object", "properties": {}, "required": []},
        handler=_caveman_health_handler,
        check_fn=lambda: True,
        description="Check health of caveman-rs binary",
        emoji="🏥",
    )

    ctx.register_command(
        name="caveman_cleanup",
        handler=_caveman_cleanup_handler,
        description="Clean up plugin configuration (run before uninstalling)",
    )
