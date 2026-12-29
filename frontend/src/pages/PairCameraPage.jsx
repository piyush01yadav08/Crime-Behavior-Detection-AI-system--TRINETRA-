import React, { useState, useEffect, useRef, useCallback } from "react";
import { useParams, useNavigate } from "react-router-dom";
import { streamService } from "../services/streamService";
import {
  Camera,
  CheckCircle2,
  XCircle,
  ShieldAlert,
  FlipHorizontal2,
  Square,
  Radio,
} from "lucide-react";

export function PairCameraPage() {
  const { code: routeCode } = useParams();
  const navigate = useNavigate();

  const [codeInput, setCodeInput] = useState(routeCode || "");
  const [session, setSession] = useState(null);
  const [phase, setPhase] = useState(routeCode ? "loading" : "enter_code");
  // enter_code | loading | prompt | requesting | streaming | declined | stopped | error
  const [error, setError] = useState("");
  const [facingMode, setFacingMode] = useState("environment");
  const [framesSent, setFramesSent] = useState(0);
  const [lastAiPersons, setLastAiPersons] = useState(null);

  const videoRef = useRef(null);
  const canvasRef = useRef(null);
  const streamRef = useRef(null);
  const tokenRef = useRef("");
  const camIdRef = useRef("CAM-02");
  const timerRef = useRef(null);
  const inFlightRef = useRef(false);

  const stopCamera = useCallback(() => {
    if (timerRef.current) {
      clearInterval(timerRef.current);
      timerRef.current = null;
    }
    if (streamRef.current) {
      streamRef.current.getTracks().forEach((t) => t.stop());
      streamRef.current = null;
    }
    if (videoRef.current) {
      videoRef.current.srcObject = null;
    }
  }, []);

  useEffect(() => () => stopCamera(), [stopCamera]);

  const loadRequest = useCallback(async (targetCode) => {
    const clean = String(targetCode || "").trim();
    if (!clean) {
      setPhase("enter_code");
      return;
    }
    setPhase("loading");
    setError("");
    try {
      const data = await streamService.getPairingStatus(clean);
      setSession(data);
      camIdRef.current = data.cameraId;
      if (data.status === "pending") {
        setPhase("prompt");
      } else if (data.status === "declined") {
        setPhase("declined");
      } else if (data.status === "stopped" || data.status === "expired") {
        setError(`This pairing request is ${data.status}. Ask the monitor for a new code.`);
        setPhase("error");
      } else {
        setPhase("prompt");
      }
    } catch (err) {
      setError(err?.message || "Invalid pairing code.");
      setPhase("error");
    }
  }, []);

  useEffect(() => {
    if (!routeCode) return;
    let active = true;
    streamService
      .getPairingStatus(routeCode)
      .then((data) => {
        if (!active) return;
        setSession(data);
        camIdRef.current = data.cameraId;
        if (data.status === "declined") {
          setPhase("declined");
        } else if (data.status === "stopped" || data.status === "expired") {
          setError(`This pairing request is ${data.status}. Ask the monitor for a new code.`);
          setPhase("error");
        } else {
          setPhase("prompt");
        }
      })
      .catch((err) => {
        if (!active) return;
        setError(err?.message || "Invalid pairing code.");
        setPhase("error");
      });
    return () => {
      active = false;
    };
  }, [routeCode]);

  const startUploadLoop = useCallback(() => {
    if (timerRef.current) clearInterval(timerRef.current);
    timerRef.current = setInterval(() => {
      if (inFlightRef.current || !videoRef.current || !tokenRef.current) return;
      const video = videoRef.current;
      if (video.readyState < 2 || !video.videoWidth) return;

      const canvas = canvasRef.current || document.createElement("canvas");
      canvasRef.current = canvas;
      const maxW = 640;
      const scale = video.videoWidth > maxW ? maxW / video.videoWidth : 1;
      canvas.width = Math.round(video.videoWidth * scale);
      canvas.height = Math.round(video.videoHeight * scale);
      const ctx = canvas.getContext("2d");
      if (!ctx) return;
      ctx.drawImage(video, 0, 0, canvas.width, canvas.height);

      inFlightRef.current = true;
      canvas.toBlob(
        async (blob) => {
          try {
            if (!blob || !tokenRef.current) return;
            const res = await streamService.ingestPairedFrame(blob, camIdRef.current, tokenRef.current);
            if (res?.status === 401) {
              stopCamera();
              setError("Main monitor disconnected this session.");
              setPhase("stopped");
              return;
            }
            if (!res?.error) {
              setFramesSent((n) => n + 1);
              if (res?.telemetry && typeof res.telemetry.trackedPersons === "number") {
                setLastAiPersons(res.telemetry.trackedPersons);
              }
            }
          } finally {
            inFlightRef.current = false;
          }
        },
        "image/jpeg",
        0.72
      );
    }, 400); // ~2.5 FPS: smooth on normal Wi-Fi & CPU-friendly
  }, [stopCamera]);

  const handleAccept = async () => {
    if (!session?.code) return;
    setPhase("requesting");
    setError("");
    try {
      const accepted = await streamService.acceptPairingRequest(
        session.code,
        typeof navigator !== "undefined" ? navigator.platform || "Device" : "Device"
      );
      tokenRef.current = accepted.ingestToken;
      camIdRef.current = accepted.cameraId;

      if (!navigator.mediaDevices || !navigator.mediaDevices.getUserMedia) {
        throw new Error(
          "Camera access requires HTTPS or localhost. Open this link over HTTPS on your phone."
        );
      }

      const media = await navigator.mediaDevices.getUserMedia({
        video: { facingMode: { ideal: facingMode }, width: { ideal: 640 }, height: { ideal: 480 } },
        audio: false,
      });
      streamRef.current = media;
      const track = media.getVideoTracks?.()[0];
      if (track) {
        track.onended = () => {
          if (streamRef.current === media) {
            stopCamera();
            setError("Camera was paused or disconnected by your device. Tap Accept again to resume.");
            setPhase("prompt");
          }
        };
      }
      if (videoRef.current) {
        videoRef.current.srcObject = media;
        await videoRef.current.play().catch(() => {});
      }
      setPhase("streaming");
      startUploadLoop();
    } catch (err) {
      stopCamera();
      setError(err?.message || "Camera permission denied or unavailable.");
      setPhase("error");
    }
  };

  const handleDecline = async () => {
    if (!session?.code) return;
    await streamService.declinePairingRequest(session.code).catch(() => {});
    setPhase("declined");
  };

  const handleStopSharing = async () => {
    stopCamera();
    if (session?.code) {
      await streamService.stopPairingSession(session.code, tokenRef.current).catch(() => {});
    }
    tokenRef.current = "";
    setPhase("stopped");
  };

  const handleCodeSubmit = (e) => {
    e.preventDefault();
    const clean = codeInput.trim();
    if (clean) {
      navigate(`/pair/${encodeURIComponent(clean)}`);
      loadRequest(clean);
    }
  };

  return (
    <div className="min-h-screen bg-[#050811] text-white flex items-center justify-center p-4">
      <div className="w-full max-w-md glass-panel rounded-2xl border border-[#16274a] p-6 space-y-5 shadow-2xl">
        <div className="flex items-center gap-2.5">
          <div className="w-10 h-10 rounded-xl bg-cyan-500/15 border border-cyan-500/40 flex items-center justify-center">
            <Camera className="w-5 h-5 text-cyan-300" />
          </div>
          <div>
            <h1 className="text-base font-bold tracking-wide">TRINETRA Camera Link</h1>
            <p className="text-[11px] text-slate-400">Permission-based remote camera pairing</p>
          </div>
        </div>

        {/* Enter code manually */}
        {phase === "enter_code" && (
          <form onSubmit={handleCodeSubmit} className="space-y-3">
            <label className="block text-xs text-slate-300">Enter the 6-digit pairing code shown on the monitor:</label>
            <input
              type="text"
              inputMode="numeric"
              maxLength={6}
              value={codeInput}
              onChange={(e) => setCodeInput(e.target.value.replace(/\D/g, ""))}
              placeholder="482913"
              className="w-full px-4 py-3 rounded-xl bg-[#091122] border border-[#172748] text-center text-2xl font-mono tracking-[0.3em] text-white focus:outline-none focus:border-cyan-400"
            />
            <button
              type="submit"
              disabled={codeInput.length < 6}
              className="w-full py-2.5 rounded-xl bg-cyan-500/20 border border-cyan-400/50 text-cyan-200 font-semibold text-sm disabled:opacity-40"
            >
              Continue
            </button>
          </form>
        )}

        {phase === "loading" && (
          <p className="text-center text-xs text-slate-400 py-8 font-mono">Checking pairing request...</p>
        )}

        {phase === "prompt" && session && (
          <div className="space-y-4">
            {error && (
              <div className="p-2.5 rounded-xl bg-amber-500/15 border border-amber-500/40 text-amber-200 text-[11px] text-center">
                {error}
              </div>
            )}
            <div className="p-4 rounded-xl bg-[#070d1c] border border-cyan-500/30 space-y-2 text-center">
              <p className="text-xs text-slate-400">Incoming Camera Request</p>
              <p className="text-base font-bold text-white">{session.requesterName}</p>
              <p className="text-xs text-cyan-300">
                wants to connect your camera to <span className="font-mono font-bold">{session.cameraId}</span>
              </p>
              <p className="text-[11px] text-slate-400">Label: {session.deviceLabel}</p>
            </div>

            <div className="flex items-center justify-between px-3 py-2 rounded-xl bg-[#070d1c] border border-[#16274a] text-xs">
              <span className="text-slate-300">Camera Lens</span>
              <button
                type="button"
                onClick={() => setFacingMode((m) => (m === "environment" ? "user" : "environment"))}
                className="flex items-center gap-1.5 px-2.5 py-1 rounded-lg bg-[#0d1a33] border border-cyan-500/30 text-cyan-200"
              >
                <FlipHorizontal2 className="w-3.5 h-3.5" />
                {facingMode === "environment" ? "Back Camera" : "Front Camera"}
              </button>
            </div>

            <div className="grid grid-cols-2 gap-3">
              <button
                type="button"
                onClick={handleDecline}
                className="flex items-center justify-center gap-1.5 py-3 rounded-xl bg-slate-800/70 border border-slate-600/50 text-slate-200 font-semibold text-sm"
              >
                <XCircle className="w-4 h-4" /> Decline
              </button>
              <button
                type="button"
                onClick={handleAccept}
                className="flex items-center justify-center gap-1.5 py-3 rounded-xl bg-emerald-500/20 border border-emerald-400/60 text-emerald-200 font-semibold text-sm"
              >
                <CheckCircle2 className="w-4 h-4" /> Accept
              </button>
            </div>
          </div>
        )}

        {(phase === "requesting" || phase === "streaming") && (
          <div className="space-y-3">
            <div className="relative rounded-xl overflow-hidden bg-black border border-[#16274a]">
              <video ref={videoRef} playsInline muted className="w-full h-auto block" />
              {phase === "streaming" && (
                <div className="absolute top-2 left-2 px-2.5 py-1 rounded-full bg-red-600/90 text-white text-[10px] font-mono font-bold flex items-center gap-1.5">
                  <Radio className="w-3 h-3 animate-pulse" /> LIVE · {session?.cameraId}
                </div>
              )}
            </div>

            <div className="flex items-center justify-between text-[11px] font-mono text-slate-300">
              <span>{phase === "requesting" ? "Allow camera permission..." : `Frames sent: ${framesSent}`}</span>
              {lastAiPersons !== null && <span className="text-cyan-300">AI Persons: {lastAiPersons}</span>}
            </div>

            <button
              type="button"
              onClick={handleStopSharing}
              className="w-full flex items-center justify-center gap-2 py-3 rounded-xl bg-red-500/20 border border-red-500/50 text-red-200 font-semibold text-sm"
            >
              <Square className="w-4 h-4" /> Stop Sharing Camera
            </button>
          </div>
        )}

        {phase === "declined" && (
          <div className="text-center space-y-2 py-4">
            <XCircle className="w-8 h-8 text-red-400 mx-auto" />
            <p className="text-sm font-semibold">Request Declined</p>
            <p className="text-xs text-slate-400">Your camera was not accessed.</p>
          </div>
        )}

        {phase === "stopped" && (
          <div className="text-center space-y-2 py-4">
            <CheckCircle2 className="w-8 h-8 text-emerald-400 mx-auto" />
            <p className="text-sm font-semibold">Camera Sharing Stopped</p>
            <p className="text-xs text-slate-400">Your camera stream has been disconnected cleanly.</p>
          </div>
        )}

        {phase === "error" && (
          <div className="space-y-3 text-center py-2">
            <ShieldAlert className="w-8 h-8 text-amber-400 mx-auto" />
            <p className="text-xs text-amber-200 leading-relaxed">{error}</p>
            <button
              type="button"
              onClick={() => {
                setError("");
                setPhase("enter_code");
              }}
              className="px-4 py-2 rounded-xl bg-[#0d1a33] border border-cyan-500/30 text-cyan-200 text-xs"
            >
              Enter Another Code
            </button>
          </div>
        )}
      </div>
    </div>
  );
}

export default PairCameraPage;
