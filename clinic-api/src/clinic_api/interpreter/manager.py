"""Runs one interpreter pipeline per session and owns the WebRTC signalling."""

import asyncio
import hmac
import logging
import secrets
from collections.abc import Callable
from dataclasses import dataclass, field

from pipecat.pipeline.runner import PipelineRunner
from pipecat.transports.smallwebrtc.connection import IceServer
from pipecat.transports.smallwebrtc.request_handler import (
    IceCandidate,
    SmallWebRTCPatchRequest,
    SmallWebRTCRequest,
    SmallWebRTCRequestHandler,
)

from clinic_api.config import Settings
from clinic_api.interpreter.pipeline import SessionInfo, build_task

log = logging.getLogger(__name__)


class PipelineStartError(RuntimeError):
    """Building or starting a session's pipeline failed."""


@dataclass
class Running:
    info: SessionInfo
    key: str
    task: object | None = None
    runner_task: asyncio.Task | None = None
    pc_ids: set[str] = field(default_factory=set)


def ice_servers(settings: Settings) -> list[str]:
    return [u.strip() for u in settings.webrtc_ice_servers.split(",") if u.strip()]


class SessionManager:
    def __init__(self, settings: Settings, build: Callable = build_task) -> None:
        self.settings = settings
        self._build = build
        self._handler = SmallWebRTCRequestHandler(ice_servers=[IceServer(urls=u) for u in ice_servers(settings)])
        self._sessions: dict[int, Running] = {}

    def register(self, info: SessionInfo) -> str:
        key = secrets.token_urlsafe(24)
        self._sessions[info.session_id] = Running(info=info, key=key)
        return key

    def check(self, session_id: int, key: str) -> Running | None:
        run = self._sessions.get(session_id)
        if run is None or not hmac.compare_digest(run.key, key or ""):
            return None
        return run

    def is_running(self, session_id: int) -> bool:
        run = self._sessions.get(session_id)
        return bool(run and run.runner_task and not run.runner_task.done())

    async def offer(self, run: Running, body: dict) -> dict:
        request = SmallWebRTCRequest.from_dict(dict(body))
        if request.pc_id and request.pc_id not in run.pc_ids:
            request.pc_id = None  # never reuse another session's peer connection

        failure: list[BaseException] = []

        async def start(connection) -> None:
            try:
                if run.runner_task and not run.runner_task.done():
                    await self._cancel(run)
                run.task = self._build(connection, run.info, self.settings)
                runner = PipelineRunner(handle_sigint=False, name=f"session-{run.info.session_id}")
                await runner.add_workers(run.task)
                run.runner_task = asyncio.create_task(runner.run())
                log.info("session %s: pipeline started", run.info.session_id)
            except BaseException as e:  # noqa: BLE001  the handler would only log it; surface it instead
                log.exception("session %s: pipeline failed to start", run.info.session_id)
                failure.append(e)
                raise

        log.info("session %s: offer received", run.info.session_id)
        answer = await self._handler.handle_web_request(request, start)
        if failure:
            raise PipelineStartError(f"The interpreter could not start: {failure[0]}") from failure[0]
        if answer:
            run.pc_ids.add(answer["pc_id"])
        return answer

    async def patch(self, run: Running, body: dict) -> None:
        if body.get("pc_id") not in run.pc_ids:
            return
        request = SmallWebRTCPatchRequest(
            pc_id=body["pc_id"], candidates=[IceCandidate(**c) for c in body.get("candidates", [])]
        )
        await self._handler.handle_patch_request(request)

    async def _cancel(self, run: Running) -> None:
        if run.task is not None:
            try:
                await run.task.cancel()
            except Exception as e:  # noqa: BLE001  stopping must never fail the request
                log.warning("cancel failed for session %s: %s", run.info.session_id, e)
        if run.runner_task is not None:
            try:
                await asyncio.wait_for(asyncio.shield(run.runner_task), timeout=5)
            except (asyncio.TimeoutError, Exception):  # noqa: BLE001
                run.runner_task.cancel()

    async def stop(self, session_id: int) -> None:
        run = self._sessions.pop(session_id, None)
        if run:
            await self._cancel(run)

    async def stop_appointment(self, appointment_id: int) -> list[int]:
        ids = [sid for sid, r in self._sessions.items() if r.info.appointment_id == appointment_id]
        for sid in ids:
            await self.stop(sid)
        return ids

    async def shutdown(self) -> None:
        for sid in list(self._sessions):
            await self.stop(sid)
        await self._handler.close()
