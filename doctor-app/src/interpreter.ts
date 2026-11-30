import { PipecatClient } from "@pipecat-ai/client-js";
import { SmallWebRTCTransport } from "@pipecat-ai/small-webrtc-transport";
import { api } from "./api";
import type { Gender, InterpreterStatus, InterpreterTurn, LangCode, SessionKind, SessionStart } from "./types";

export interface InterpreterEvents {
  onStatus: (status: InterpreterStatus) => void;
  onTurn: (turn: InterpreterTurn) => void;
  onTiming: (id: number, ttsFirstAudioMs: number, totalMs: number) => void;
  /** A skipped cut-off was joined with its continuation; the joined turn replaces it. */
  onTurnRemoved?: (id: number) => void;
  onError: (message: string) => void;
  onEnded: () => void;
}

export interface InterpreterClient {
  start: (
    appointmentId: number, kind: SessionKind, patientLang: LangCode, patientGender: Gender | null,
    doctorGender: Gender | null,
  ) => Promise<SessionStart>;
  stop: () => Promise<InterpreterTurn[]>;
}

export type InterpreterFactory = (events: InterpreterEvents, audio: HTMLAudioElement) => InterpreterClient;

export function playTrack(audio: HTMLAudioElement, track: MediaStreamTrack) {
  audio.srcObject = new MediaStream([track]);
  void audio.play()?.catch(() => undefined);
}

/** Call inside the Start tap: a play() during a user gesture lets later audio autoplay. */
export function unlockAudio(audio: HTMLAudioElement) {
  try {
    void audio.play()?.catch(() => undefined);
  } catch {
    // nothing to unlock (tests, old browsers)
  }
}

export const CONNECT_TIMEOUT_MS = 20_000;

/** Rejects if `promise` does not settle within `ms`. */
export function withTimeout<T>(promise: Promise<T>, ms: number, message: () => string): Promise<T> {
  return new Promise<T>((resolve, reject) => {
    const timer = setTimeout(() => reject(new Error(message())), ms);
    promise.then(
      (v) => {
        clearTimeout(timer);
        resolve(v);
      },
      (e) => {
        clearTimeout(timer);
        reject(e);
      },
    );
  });
}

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
  let transportState = "new";

  return {
    async start(appointmentId, kind, patientLang, patientGender, doctorGender) {
      unlockAudio(audio);
      events.onStatus("connecting");
      session = await api.startSession(appointmentId, kind, patientLang, patientGender, doctorGender);
      stopping = false;
      client = new PipecatClient({
        transport: new SmallWebRTCTransport({ iceServers: session.ice_servers.map((urls) => ({ urls })) }),
        enableMic: true,
        enableCam: false,
        callbacks: {
          onServerMessage: (data: { type?: string } & Record<string, unknown>) => {
            if (data?.type === "status") events.onStatus(data.status as InterpreterStatus);
            else if (data?.type === "turn") events.onTurn(data as unknown as InterpreterTurn);
            else if (data?.type === "turn_removed") events.onTurnRemoved?.(Number(data.id));
            else if (data?.type === "turn_timing")
              events.onTiming(Number(data.id), Number(data.tts_first_audio_ms), Number(data.total_ms));
          },
          // The SmallWebRTC transport reports the interpreter's audio with no participant;
          // only the local microphone comes with (local) participant details.
          onTrackStarted: (track, participant) => {
            if (track.kind === "audio" && !participant?.local) playTrack(audio, track);
          },
          onError: (message) => events.onError(String((message as { data?: { message?: string } })?.data?.message ?? "Connection error")),
          onTransportStateChanged: (state) => {
            transportState = String(state);
          },
          onDisconnected: () => {
            if (!stopping) events.onEnded();
          },
        },
      });
      try {
        await withTimeout(
          client.connect({ webrtcRequestParams: { endpoint: session.connection_url } }),
          CONNECT_TIMEOUT_MS,
          () => `Could not connect to the interpreter (connection state: ${transportState}). Check that the tablet is on the same Wi-Fi as the clinic computer, then try again.`,
        );
      } catch (err) {
        stopping = true;
        await client.disconnect().catch(() => undefined);
        await api.stopSession(session.session_id).catch(() => undefined);
        client = null;
        throw new Error(err instanceof Error && err.message.startsWith("Could not connect") ? err.message : micMessage(err));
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
