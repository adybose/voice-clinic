"""Voice Clinic API."""


def main() -> None:
    """Entry point for `uv run clinic-api`: serve the API on CLINIC_API_PORT."""
    import uvicorn

    from clinic_api.config import get_settings

    uvicorn.run("clinic_api.main:app", host="0.0.0.0", port=get_settings().clinic_api_port)
