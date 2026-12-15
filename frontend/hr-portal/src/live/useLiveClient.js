import { PipecatClient } from "@pipecat-ai/client-js";
import { SmallWebRTCTransport } from "@pipecat-ai/small-webrtc-transport";
import { useCallback, useEffect, useRef, useState } from "react";

import { API_URL, fetchJson, getApiToken } from "../api/client";

const JOIN_TIMEOUT_MS = 20_000;

function getInterviewClientId() {
  const key = "ai-interview-client-id";
  try {
    let id = window.sessionStorage.getItem(key);
    if (!id) {
      id = window.crypto?.randomUUID?.() || `${Date.now()}-${Math.random().toString(36).slice(2)}`;
      window.sessionStorage.setItem(key, id);
    }
    return id;
  } catch {
    return "";
  }
}

function createClient(dispatch, onDisconnected) {
  return new PipecatClient({
    transport: new SmallWebRTCTransport({
      iceServers: [{ urls: "stun:stun.l.google.com:19302" }],
    }),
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

  const connect = useCallback(async () => {
    let timeoutId;
    const timeout = new Promise((_, reject) => {
      timeoutId = window.setTimeout(() => reject(new Error(
        "Interview setup took longer than 20 seconds. Check camera and microphone permissions, then try joining again.",
      )), JOIN_TIMEOUT_MS);
    });
    try {
      return await Promise.race([
        client.connect({
          webrtcRequestParams: {
            endpoint: `${API_URL}/live/sessions/${sessionId}/offer`,
            headers: new Headers({
              Authorization: `Bearer ${getApiToken()}`,
              "X-Interview-Client": getInterviewClientId(),
            }),
          },
        }),
        timeout,
      ]);
    } finally {
      window.clearTimeout(timeoutId);
    }
  }, [client, sessionId]);

  const end = useCallback(async () => {
    try {
      await fetchJson(`/live/sessions/${sessionId}/end`, { method: "POST" });
    } finally {
      await client.disconnect().catch(() => {});
    }
  }, [client, sessionId]);

  const reportIntegrity = useCallback((kind, active) => {
    fetchJson(`/live/sessions/${sessionId}/integrity`, {
      method: "POST",
      body: JSON.stringify({ kind, active }),
      keepalive: true,
    }).then((result) => {
      if (result.alert) dispatch({ type: "server-message", data: result.alert });
      else dispatch({ type: "integrity-counts", counts: result.counts });
    }).catch(() => {
      // The signal is best-effort if the API itself is unreachable.
    });
  }, [dispatch, sessionId]);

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
