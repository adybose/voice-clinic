"""Dograh outbound calls (T7.3): start an agent run by its Agent UUID.

POST {DOGRAH_API_URL}/api/v1/public/agent/workflow/{agent_uuid} with X-API-Key and
{phone_number, initial_context}; the response carries workflow_run_id. The agent
must be published; Dograh's default outbound telephony configuration places the call.
"""

import httpx

from clinic_api.config import Settings


class DograhError(RuntimeError):
    pass


class DograhClient:
    def __init__(self, settings: Settings, http: httpx.AsyncClient | None = None) -> None:
        self.settings = settings
        self._http = http

    async def start_call(self, agent_uuid: str, phone: str, context: dict) -> str:
        s = self.settings
        if not (s.dograh_api_key and agent_uuid):
            raise DograhError("Dograh reply calls are not configured (DOGRAH_API_KEY / DOGRAH_REPLY_AGENT_*)")
        url = f"{s.dograh_api_url.rstrip('/')}/api/v1/public/agent/workflow/{agent_uuid}"
        http = self._http or httpx.AsyncClient()
        try:
            r = await http.post(url, json={"phone_number": phone, "initial_context": context},
                                headers={"X-API-Key": s.dograh_api_key}, timeout=15.0)
        except httpx.HTTPError as e:
            raise DograhError(f"Dograh not reachable: {type(e).__name__}") from e
        finally:
            if self._http is None:
                await http.aclose()
        if r.status_code >= 400:
            raise DograhError(f"Dograh HTTP {r.status_code}: {r.text[:200]}")
        data = r.json() if r.content else {}
        run_id = data.get("workflow_run_id") or data.get("run_id") or data.get("id")
        return str(run_id) if run_id is not None else ""
