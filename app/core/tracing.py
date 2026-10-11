import os
import logging
from fastapi import FastAPI
from opentelemetry import trace
from opentelemetry.sdk.trace import TracerProvider
from opentelemetry.sdk.trace.export import BatchSpanProcessor
from opentelemetry.exporter.otlp.proto.http.trace_exporter import OTLPSpanExporter
from opentelemetry.instrumentation.fastapi import FastAPIInstrumentor
from opentelemetry.sdk.resources import Resource

logger = logging.getLogger(__name__)


def setup_tracing(app: FastAPI):
    """
    Sets up OpenTelemetry tracing for the FastAPI application.

    Tracing is only activated when OTEL_EXPORTER_OTLP_ENDPOINT is set.
    Without a configured collector endpoint, tracing is a no-op to avoid
    flooding logs with console span output in development/production.
    """
    otlp_endpoint = os.getenv("OTEL_EXPORTER_OTLP_ENDPOINT")

    if not otlp_endpoint:
        logger.info(
            "OpenTelemetry tracing disabled (OTEL_EXPORTER_OTLP_ENDPOINT not set). "
            "Set this variable to enable trace export to a collector."
        )
        return

    resource = Resource.create({"service.name": "coderag-api"})
    provider = TracerProvider(resource=resource)

    otlp_exporter = OTLPSpanExporter(endpoint=otlp_endpoint)
    span_processor = BatchSpanProcessor(otlp_exporter)
    logger.info(f"OpenTelemetry tracing enabled, routing to OTLP at {otlp_endpoint}")

    provider.add_span_processor(span_processor)
    trace.set_tracer_provider(provider)

    # Automatically trace the FastAPI app routes
    FastAPIInstrumentor.instrument_app(app)
