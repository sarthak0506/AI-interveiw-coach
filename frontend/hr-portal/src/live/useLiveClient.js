import { PipecatClient } from "@pipecat-ai/client-js";
import { SmallWebRTCTransport } from "@pipecat-ai/small-webrtc-transport";
import { useCallback, useEffect, useRef, useState } from "react";

import { API_URL, fetchJson, getApiToken } from "../api/client";

function createClient(dispatch, onDisconnected) {
  return new PipecatClient({
    transport: new SmallWebRTCTransport(),
    enableMic: true,
    enableCam: true,
    callbacks: {
      onUserStartedSpeaking: () => dispatch({ type: "user-started" }),
      onUserStoppedSpeaking: () => dispatch({ type: "user-stopped" }),
      onUserTranscript: (data) => dispatch({ type: "user-transcript", text: data.text, final: Boolean(data.final) }),
      onBotStartedSpeaking: () => dispatch({ type: "bot-started" }),
      onBotStoppedSpeaking: () => dispatch({ type: "bot-stopped" }),
      onBotTtsText: (data) => dispatch({ type: "bot-tts-text", text: data.text }),
      onBotOutput: (data) => dispatch({
        type: "bot-output",
        text: data.text,
        spoken: data.spoken,
        outputType: data.output_type || data.aggregated_by,
      }),
      onServerMessage: (data) => dispatch({ type: "server-message", data }),
      onDisconnected: () => onDisconnected(),
    },
  });
}

export function useLiveClient(sessionId, dispatch, onDisconnected) {
  const disconnectedRef = useRef(onDisconnected);
  disconnectedRef.current = onDisconnected;
  const [client, setClient] = useState(() => createClient(dispatch, () => disconnectedRef.current()));

  const reset = useCallback(() => {
    setClient(createClient(dispatch, () => disconnectedRef.current()));
  }, [dispatch]);

  useEffect(() => () => {
    client.disconnect().catch(() => {});
  }, [client]);

  const connect = useCallback(() => client.connect({
    webrtcRequestParams: {
      endpoint: `${API_URL}/live/sessions/${sessionId}/offer`,
      headers: new Headers({ Authorization: `Bearer ${getApiToken()}` }),
    },
  }), [client, sessionId]);

  const end = useCallback(async () => {
    try {
      await fetchJson(`/live/sessions/${sessionId}/end`, { method: "POST" });
    } finally {
      await client.disconnect().catch(() => {});
    }
  }, [client, sessionId]);

  const reportIntegrity = useCallback((kind, active) => {
    try {
      client.sendClientMessage("integrity", { kind, active });
    } catch {
      // Not connected yet; nothing to report.
    }
  }, [client]);

  return { client, connect, end, reset, reportIntegrity };
}

export function mediaErrorMessage(error) {
  switch (error?.name) {
    case "NotAllowedError":
    case "SecurityError":
      return "Allow camera and microphone for this site in your browser, then try again.";
    case "NotFoundError":
    case "OverconstrainedError":
      return "No camera or microphone was found. Connect one and try again.";
    case "NotReadableError":
      return "Your camera or microphone is being used by another app. Close it and try again.";
    default:
      return "We couldn't start your camera and microphone. Check your devices and try again.";
  }
}
