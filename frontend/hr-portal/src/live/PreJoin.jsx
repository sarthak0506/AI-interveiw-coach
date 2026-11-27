import {
  PipecatClientVideo,
  usePipecatClient,
  usePipecatClientMediaDevices,
  VoiceVisualizer,
} from "@pipecat-ai/client-react";
import { useCallback, useEffect, useState } from "react";
import { Link } from "react-router-dom";

import { INTEGRITY_NOTICE } from "./callState";
import { mediaErrorMessage } from "./useLiveClient";

export default function PreJoin({ sessionId, onJoin, joining, joinError, rejoin }) {
  const client = usePipecatClient();
  const { availableCams, availableMics, selectedCam, selectedMic, updateCam, updateMic } = usePipecatClientMediaDevices();
  const [ready, setReady] = useState(false);
  const [deviceError, setDeviceError] = useState("");

  const checkDevices = useCallback(async () => {
    setReady(false);
    setDeviceError("");
    try {
      // Ask for both devices up front so permission problems give a clear message.
      const stream = await navigator.mediaDevices.getUserMedia({ audio: true, video: true });
      stream.getTracks().forEach((track) => track.stop());
      await client.initDevices();
      setReady(true);
    } catch (error) {
      setDeviceError(mediaErrorMessage(error));
    }
  }, [client]);

  useEffect(() => {
    if (!navigator.mediaDevices?.getUserMedia) {
      setDeviceError("This browser can't use a camera and microphone. Use a recent Chrome, Edge, or Firefox.");
      return;
    }
    checkDevices();
  }, [checkDevices]);

  const canJoin = ready && availableCams.length > 0 && availableMics.length > 0 && !joining;

  return (
    <main className="min-h-screen bg-[#202124] px-4 py-8 text-slate-100">
      <div className="mx-auto max-w-5xl">
        <Link to={`/practice/${sessionId}`} className="text-sm font-medium text-slate-300 hover:text-white">← Back to practice</Link>
        <div className="mt-6 grid items-center gap-8 lg:grid-cols-[minmax(0,1fr)_360px]">
          <div className="relative aspect-video overflow-hidden rounded-2xl bg-black">
            {ready
              ? <PipecatClientVideo participant="local" fit="cover" mirror className="h-full w-full" />
              : <div className="flex h-full items-center justify-center text-sm text-slate-400">{deviceError ? "Camera unavailable" : "Starting camera…"}</div>}
            {ready && <div className="absolute bottom-3 left-3 flex h-8 items-center rounded-full bg-black/60 px-3">
              <VoiceVisualizer participantType="local" barCount={6} barWidth={4} barGap={3} barMaxHeight={18} barColor="#8ab4f8" backgroundColor="transparent" />
            </div>}
          </div>
          <section>
            <h1 className="text-2xl font-semibold text-white">{rejoin ? "Rejoin your interview" : "Ready to join?"}</h1>
            <p className="mt-2 text-sm leading-6 text-slate-300">
              {rejoin
                ? "Your connection dropped. You have 2 minutes to rejoin, and the interviewer will continue where you left off."
                : "You'll talk with an AI interviewer, just like a video call. Speak naturally; there's nothing to type."}
            </p>
            <p className="mt-4 rounded-lg border border-slate-600 bg-white/5 p-3 text-sm leading-6 text-slate-200">{INTEGRITY_NOTICE}</p>
            {ready && <div className="mt-4 grid gap-3">
              <DevicePicker label="Camera" devices={availableCams} selected={selectedCam} onChange={updateCam} />
              <DevicePicker label="Microphone" devices={availableMics} selected={selectedMic} onChange={updateMic} />
            </div>}
            {(deviceError || joinError) && <div role="alert" className="mt-4 rounded-lg bg-red-500/15 p-3 text-sm text-red-200">
              <p>{deviceError || joinError}</p>
              {deviceError && <button type="button" onClick={checkDevices} className="mt-2 font-semibold underline">Try again</button>}
            </div>}
            <button type="button" onClick={onJoin} disabled={!canJoin}
              className="mt-6 w-full rounded-full bg-[#8ab4f8] px-6 py-3 text-sm font-semibold text-[#202124] transition hover:bg-[#aecbfa] disabled:cursor-not-allowed disabled:opacity-50">
              {joining ? "Joining…" : rejoin ? "Rejoin interview" : "Join interview"}
            </button>
          </section>
        </div>
      </div>
    </main>
  );
}

function DevicePicker({ label, devices, selected, onChange }) {
  const id = `device-${label.toLowerCase()}`;
  return (
    <label htmlFor={id} className="text-xs font-medium text-slate-300">
      {label}
      <select id={id} value={selected?.deviceId || ""} onChange={(event) => onChange(event.target.value)}
        className="mt-1 w-full rounded-lg border border-slate-600 bg-[#303134] px-3 py-2 text-sm text-slate-100">
        {devices.map((device) => <option key={device.deviceId} value={device.deviceId}>{device.label || label}</option>)}
      </select>
    </label>
  );
}
