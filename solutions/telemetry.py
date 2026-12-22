"""Part 5 reference solution."""


def otel_env() -> dict[str, str]:
    return {
        "CLAUDE_CODE_ENABLE_TELEMETRY": "1",
        "CLAUDE_CODE_ENHANCED_TELEMETRY_BETA": "1",  # traces are in beta; this turns them on
        "OTEL_TRACES_EXPORTER": "otlp",
        # Without a protocol, nothing reached the endpoint in the lab's tests, and the diagnostics
        # flag printed nothing either. 4318 is OTLP over HTTP; the lab's collector reads JSON.
        "OTEL_EXPORTER_OTLP_PROTOCOL": "http/json",
        "OTEL_EXPORTER_OTLP_ENDPOINT": "http://127.0.0.1:4318",
    }
