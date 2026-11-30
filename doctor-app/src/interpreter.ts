import { PipecatClient } from "@pipecat-ai/client-js";
import { SmallWebRTCTransport } from "@pipecat-ai/small-webrtc-transport";
import { api } from "./api";
import type { InterpreterStatus, InterpreterTurn, LangCode, SessionKind, SessionStart } from "./types";

export interface InterpreterEvents {
  onStatus: (status: InterpreterStatus) => void;
  onTurn: (turn: InterpreterTurn) => void;
  onTiming: (id: number, ttsFirstAudioMs: number, totalMs: number) => void;
  onError: (message: string) => void;
  onEnded: () => void;
}

export interface InterpreterClient {
  start: (appointmentId: number, kind: SessionKind, patientLang: LangCode) => Promise<SessionStart>;
  stop: () => Promise<InterpreterTurn[]>;
}

export type InterpreterFactory = (events: InterpreterEvents, audio: HTMLAudioElement) => InterpreterClient;

function micMessage(err: unknown): string {
  const name = (err as { name?: string })?.name;
  if (name === "NotAllowedError") return "Microphone permission was denied. Allow the microphone for this site and try again.";
  if (name === "NotFoundError") return "No microphone was found on this device.";
  if (typeof window !== "undefined" && !window.isSecureContext)
    return "The microphone needs HTTPS. Open the app through the tunnel address (https://…) or on this Mac at localhost.";
  return (err as Error)?.message ?? String(err);
}

/** Real client: Pipecat over SmallWebRTC, bot audio played through `audio`. */
export const createInterpreter: InterpreterFactory = (events, audio) => {
  let client: PipecatClient | null = null;
  let session: SessionStart | null = null;
  let stopping = false;

  return {
    async start(appointmentId, kind, patientLang) {
      events.onStatus("connecting");
      session = await api.startSession(appointmentId, kind, patientLang);
      stopping = false;
      client = new PipecatClient({
        transport: new SmallWebRTCTransport({ iceServers: session.ice_servers.map((urls) => ({ urls })) }),
        enableMic: true,
        enableCam: false,
        callbacks: {
          onServerMessage: (data: { type?: string } & Record<string, unknown>) => {
            if (data?.type === "status") events.onStatus(data.status as InterpreterStatus);
            else if (data?.type === "turn") events.onTurn(data as unknown as InterpreterTurn);
            else if (data?.type === "turn_timing")
              events.onTiming(Number(data.id), Number(data.tts_first_audio_ms), Number(data.total_ms));
          },
          onTrackStarted: (track, participant) => {
            if (participant && !participant.local && track.kind === "audio") {
              audio.srcObject = new MediaStream([track]);
              void audio.play().catch(() => undefined);
            }
          },
          onError: (message) => events.onError(String((message as { data?: { message?: string } })?.data?.message ?? "Connection error")),
          onDisconnected: () => {
            if (!stopping) events.onEnded();
          },
        },
      });
      try {
        await client.connect({ webrtcRequestParams: { endpoint: session.connection_url } });
      } catch (err) {
        await api.stopSession(session.session_id).catch(() => undefined);
        client = null;
        throw new Error(micMessage(err));
      }
      return session;
    },

    async stop() {
      stopping = true;
      try {
        await client?.disconnect();
      } catch {
        // already gone
      }
      client = null;
      audio.srcObject = null;
      if (!session) return [];
      const out = await api.stopSession(session.session_id);
      session = null;
      return out.turns;
    },
  };
};
