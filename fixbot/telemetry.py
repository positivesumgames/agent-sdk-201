"""Part 5: send the agent's traces somewhere you can read them.

While a run is going, the lab listens for OpenTelemetry traces on http://127.0.0.1:4318 and
saves what it receives to runs/<run>.spans.jsonl. It reads OTLP over HTTP, encoded as JSON.
Docs: https://code.claude.com/docs/en/agent-sdk/observability
"""


def otel_env() -> dict[str, str]:
    """Environment variables for the agent's process. A teammate copied these from a blog post."""
    return {
        "CLAUDE_CODE_ENABLE_TELEMETRY": "1",
        "CLAUDE_CODE_ENHANCED_TELEMETRY_BETA": "1",  # traces are in beta; this turns them on
        "OTEL_TRACES_EXPORTER": "otlp",
        "OTEL_EXPORTER_OTLP_ENDPOINT": "http://127.0.0.1:4318",
    }
