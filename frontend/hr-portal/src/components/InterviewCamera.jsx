import { useEffect, useRef, useState } from "react";

const warningText = {
  phone_visible: "A phone may be in view. Please put it away.",
  multiple_people: "Another person may be in view. Please continue on your own.",
};

export default function InterviewCamera({ onWarning }) {
  const previewRef = useRef(null);
  const warningCallback = useRef(onWarning);
  const [enabled, setEnabled] = useState(false);
  const [status, setStatus] = useState("");
  const [warnings, setWarnings] = useState([]);

  useEffect(() => {
    warningCallback.current = onWarning;
  }, [onWarning]);

  useEffect(() => {
    if (!enabled) return;
    let stopped = false;
    let stream;
    let detector;
    let timer;
    const preview = previewRef.current;
    const consecutive = { phone_visible: 0, multiple_people: 0 };
    const active = new Set();
    const lastLogged = {};

    async function start() {
      try {
        stream = await navigator.mediaDevices.getUserMedia({
          video: { width: { ideal: 640 }, height: { ideal: 480 }, facingMode: "user" },
        });
        if (stopped) {
          stream.getTracks().forEach((track) => track.stop());
          return;
        }
        preview.srcObject = stream;
        await preview.play();
        const [{ ObjectDetector }, { default: wasmLoaderPath }, { default: wasmBinaryPath }] = await Promise.all([
          import("@mediapipe/tasks-vision"),
          import("@mediapipe/tasks-vision/vision_wasm_internal.js?url"),
          import("@mediapipe/tasks-vision/vision_wasm_internal.wasm?url"),
        ]);
        if (stopped) return;
        detector = await ObjectDetector.createFromOptions({ wasmLoaderPath, wasmBinaryPath }, {
          baseOptions: { modelAssetPath: `${import.meta.env.BASE_URL}models/efficientdet_lite0.tflite` },
          runningMode: "VIDEO",
          scoreThreshold: 0.55,
          categoryAllowlist: ["person", "cell phone"],
          maxResults: 8,
        });
        if (stopped) {
          detector.close();
          return;
        }
        setStatus("Camera checks active");
        stream.getVideoTracks()[0]?.addEventListener("ended", () => {
          if (!stopped) {
            setStatus("Camera disconnected. Enable it again to resume checks.");
            setEnabled(false);
          }
        });
        timer = window.setInterval(checkFrame, 800);
      } catch {
        if (!stopped) {
          setStatus("Camera checks unavailable. Check camera permissions and try again.");
          setEnabled(false);
        }
      }
    }

    function checkFrame() {
      if (document.hidden || preview.readyState < 2 || preview.paused) return;
      try {
        const now = performance.now();
        const { detections } = detector.detectForVideo(preview, now);
        const categories = detections.map((item) => item.categories[0]?.categoryName);
        const observed = {
          phone_visible: categories.includes("cell phone"),
          multiple_people: categories.filter((name) => name === "person").length > 1,
        };
        let changed = false;
        for (const kind of Object.keys(observed)) {
          consecutive[kind] = observed[kind] ? Math.max(0, consecutive[kind]) + 1 : Math.min(0, consecutive[kind]) - 1;
          if (consecutive[kind] >= 3 && !active.has(kind)) {
            active.add(kind);
            changed = true;
            if (lastLogged[kind] === undefined || now - lastLogged[kind] >= 15000) {
              lastLogged[kind] = now;
              warningCallback.current(kind);
            }
          } else if (consecutive[kind] <= -3 && active.delete(kind)) {
            changed = true;
          }
        }
        if (changed) setWarnings([...active]);
      } catch {
        setStatus("Camera checks stopped. Enable the camera to try again.");
        setEnabled(false);
      }
    }

    setStatus("Starting camera checks…");
    void start();
    return () => {
      stopped = true;
      window.clearInterval(timer);
      stream?.getTracks().forEach((track) => track.stop());
      detector?.close();
      if (preview) preview.srcObject = null;
    };
  }, [enabled]);

  return (
    <section className="mb-5 rounded-lg border border-slate-200 p-3">
      <h2 className="text-sm font-semibold text-slate-900">Camera integrity check</h2>
      <p className="mt-1 text-xs text-slate-600">Checks for phones and additional people. Video stays in your browser.</p>
      {enabled && <video ref={previewRef} muted playsInline aria-label="Local camera preview" className="mt-2 w-full rounded-md bg-slate-900" />}
      {status && <p role="status" className="mt-2 text-xs text-slate-600">{status}</p>}
      {enabled && warnings.length > 0 && (
        <ul role="alert" className="mt-2 space-y-1 rounded bg-amber-100 p-2 text-sm font-medium text-amber-950">
          {warnings.map((kind) => <li key={kind}>{warningText[kind]}</li>)}
        </ul>
      )}
      <button type="button" className="btn-secondary mt-3" onClick={() => {
        setWarnings([]);
        setStatus("");
        setEnabled(!enabled);
      }}>
        {enabled ? "Disable camera" : "Enable camera checks"}
      </button>
    </section>
  );
}
