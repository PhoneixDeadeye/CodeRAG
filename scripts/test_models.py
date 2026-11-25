"""List Gemini models using the configured API key without generating content."""

from google import genai
from google.genai.errors import APIError


def list_models():
    from app.core.config import settings

    if not settings.GOOGLE_API_KEY:
        raise SystemExit("Configure GOOGLE_API_KEY before listing models.")
    try:
        with genai.Client(api_key=settings.GOOGLE_API_KEY) as client:
            for model in client.models.list():
                print(model.name, ", ".join(model.supported_actions or []))
    except APIError as exc:
        raise SystemExit(f"Model lookup failed (HTTP {exc.code}).") from None


if __name__ == "__main__":
    list_models()
