import React, { useState, useEffect, useRef, useCallback } from "react";
import Modal from "../ui/Modal";
import Button from "../ui/Button";
import { streamService } from "../../services/streamService";
import {
  Camera,
  Laptop,
  Smartphone,
  ShieldCheck,
  AlertTriangle,
  RefreshCw,
  Power,
  Download,
  FlipHorizontal2,
  Radio,
  Lock,
} from "lucide-react";

const SECURE_CONTEXT_ERROR =
  "Camera access requires HTTPS or http://localhost. On a mobile phone over LAN, open TRINETRA via HTTPS (or use port forwarding).";

function mapMediaError(err) {
  const name = err?.name || "";
  if (name === "NotAllowedError" || name === "PermissionDeniedError") {
    return {
      code: "denied",
      title: "Camera Permission Denied",
      message:
        "Browser blocked camera access. Allow Camera permission in your browser site settings (lock icon in the address bar) and click Retry.",
    };
  }
  if (name === "NotFoundError" || name === "DevicesNotFoundError") {
    return {
      code: "not_found",
      title: "No Camera Detected",
      message:
        "No integrated or external camera was found on this device. Connect a webcam or switch to a device with a camera.",
    };
  }
  if (name === "NotReadableError" || name === "TrackStartError") {
    return {
      code: "busy",
      title: "Camera Already In Use",
      message:
        "Another application (Zoom, Teams, Camera app, or another browser tab) is using the camera. Close it and try again.",
    };
  }
  if (name === "OverconstrainedError") {
    return {
      code: "constraint",
      title: "Requested Camera Unavailable",
      message: "The selected camera lens is unavailable on this device. Try switching camera mode.",
    };
  }
  return {
    code: "unknown",
    title: "Could Not Connect Camera",
    message: err?.message || "Unexpected error while requesting camera access.",
  };
}

export function DeviceCameraModal({
  isOpen,
  onClose,
  cameras = [],
  defaultCameraId = "CAM-02",
  onConnected,
}) {
  const [sourcePreset, setSourcePreset] = useState("pc"); // "pc" | "mobile_rear" | "mobile_front"
  const [facingMode, setFacingMode] = useState("user"); // "user" | "environment"
  const [devices, setDevices] = useState([]);
  const [selectedDeviceId, setSelectedDeviceId] = useState("");
  const [targetCameraId, setTargetCameraId] = useState(defaultCameraId || "CAM-02");

  // Permission / Connection states: "idle" | "requesting" | "connected" | "error"
  const [status, setStatus] = useState("idle");
  const [errorInfo, setErrorInfo] = useState(null);
  const [activeTrackLabel, setActiveTrackLabel] = useState("");
  const [isMirrored, setIsMirrored] = useState(false);

  // Backend AI frame streaming state
  const [streamToAi, setStreamToAi] = useState(true);
  const [framesSent, setFramesSent] = useState(0);
  const [uploadError, setUploadError] = useState(null);
  const [aiTelemetry, setAiTelemetry] = useState(null);

  const videoRef = useRef(null);
  const canvasRef = useRef(null);
  const streamRef = useRef(null);
  const uploadInFlightRef = useRef(false);

  const stopTracks = useCallback(() => {
    if (streamRef.current) {
      streamRef.current.getTracks().forEach((track) => track.stop());
      streamRef.current = null;
    }
    if (videoRef.current) {
      videoRef.current.srcObject = null;
    }
    setActiveTrackLabel("");
  }, []);

  const refreshDevices = useCallback(async () => {
    if (!navigator?.mediaDevices?.enumerateDevices) return [];
    try {
      const all = await navigator.mediaDevices.enumerateDevices();
      const videoInputs = all.filter((d) => d.kind === "videoinput");
      setDevices(videoInputs);
      return videoInputs;
    } catch {
      return [];
    }
  }, []);

  const connectCamera = useCallback(
    async ({ deviceId = "", desiredFacing = facingMode } = {}) => {
      if (typeof window !== "undefined" && !window.isSecureContext) {
        setStatus("error");
        setErrorInfo({
          code: "insecure",
          title: "HTTPS Required for Mobile Camera",
          message: SECURE_CONTEXT_ERROR,
        });
        return;
      }

      if (!navigator?.mediaDevices?.getUserMedia) {
        setStatus("error");
        setErrorInfo({
          code: "unsupported",
          title: "Camera API Not Supported",
          message: "This browser does not support WebRTC getUserMedia camera access.",
        });
        return;
      }

      setStatus("requesting");
      setErrorInfo(null);
      setUploadError(null);
      stopTracks();

      const videoConstraints = deviceId
        ? { deviceId: { exact: deviceId }, width: { ideal: 640 }, height: { ideal: 360 } }
        : { facingMode: { ideal: desiredFacing }, width: { ideal: 640 }, height: { ideal: 360 } };

      try {
        const mediaStream = await navigator.mediaDevices.getUserMedia({
          video: videoConstraints,
          audio: false,
        });

        streamRef.current = mediaStream;
        const track = mediaStream.getVideoTracks()[0];
        if (track) {
          track.onended = () => {
            if (streamRef.current === mediaStream) {
              stopTracks();
              setStatus("error");
              setErrorInfo({
                code: "ended",
                title: "Camera Disconnected",
                message:
                  "Your device or browser ended the camera stream (unplugged, switched app, or permission revoked). Click Retry to reconnect.",
              });
            }
          };
        }
        const label = track?.label || "Connected Camera";
        setActiveTrackLabel(label);

        if (videoRef.current) {
          videoRef.current.srcObject = mediaStream;
          await videoRef.current.play().catch(() => {});
        }

        const list = await refreshDevices();
        const activeSettings = track?.getSettings?.() || {};
        if (activeSettings.deviceId) {
          setSelectedDeviceId(activeSettings.deviceId);
        } else if (list.length > 0 && !deviceId) {
          setSelectedDeviceId(list[0].deviceId);
        }

        setFramesSent(0);
        setStatus("connected");
        if (onConnected) {
          onConnected({
            cameraId: targetCameraId,
            label,
            deviceId: activeSettings.deviceId || deviceId || "",
          });
        }
      } catch (err) {
        stopTracks();
        setStatus("error");
        setErrorInfo(mapMediaError(err));
      }
    },
    [facingMode, onConnected, refreshDevices, stopTracks, targetCameraId]
  );

  // Stop camera cleanly when modal closes or component unmounts
  useEffect(() => {
    if (!isOpen) {
      stopTracks();
      return undefined;
    }
    return () => {
      stopTracks();
    };
  }, [isOpen, stopTracks]);

  // Keep targetCameraId synced if defaultCameraId changes while disconnected
  useEffect(() => {
    if (defaultCameraId && status !== "connected") {
      setTargetCameraId(defaultCameraId);
    }
  }, [defaultCameraId, status]);

  // Adaptive frame uploader -> pushes real JPEG frames to TRINETRA backend AI pipeline
  useEffect(() => {
    if (!isOpen || status !== "connected" || !streamToAi) return undefined;

    const canvas = canvasRef.current || document.createElement("canvas");
    canvasRef.current = canvas;
    let cancelled = false;

    const tick = async () => {
      if (cancelled || uploadInFlightRef.current) return;
      const video = videoRef.current;
      if (!video || video.readyState < 2 || video.videoWidth === 0) return;

      const maxW = 640;
      const scale = Math.min(1, maxW / video.videoWidth);
      canvas.width = Math.max(1, Math.round(video.videoWidth * scale));
      canvas.height = Math.max(1, Math.round(video.videoHeight * scale));
      const ctx = canvas.getContext("2d");
      if (!ctx) return;
      ctx.drawImage(video, 0, 0, canvas.width, canvas.height);

      uploadInFlightRef.current = true;
      canvas.toBlob(
        async (blob) => {
          try {
            if (!blob || cancelled) return;
            const res = await streamService.ingestFrame(blob, targetCameraId);
            if (cancelled) return;
            if (res && res.status === "ok") {
              setFramesSent((n) => n + 1);
              setUploadError(null);
              if (res.telemetry) setAiTelemetry(res.telemetry);
            } else {
              setUploadError(res?.error || "Backend AI ingest rejected frame.");
            }
          } finally {
            uploadInFlightRef.current = false;
          }
        },
        "image/jpeg",
        0.72
      );
    };

    const interval = setInterval(tick, 280); // ~3.5 FPS adaptive backpressure
    return () => {
      cancelled = true;
      clearInterval(interval);
      uploadInFlightRef.current = false;
    };
  }, [isOpen, status, streamToAi, targetCameraId]);

  const handleSelectPreset = (preset) => {
    setSourcePreset(preset);
    if (preset === "mobile_rear") {
      setFacingMode("environment");
      setIsMirrored(false);
    } else if (preset === "mobile_front") {
      setFacingMode("user");
      setIsMirrored(true);
    } else {
      setFacingMode("user");
      setIsMirrored(false);
    }
  };

  const handleFlipCamera = () => {
    const nextFacing = facingMode === "user" ? "environment" : "user";
    setFacingMode(nextFacing);
    setSourcePreset(nextFacing === "environment" ? "mobile_rear" : "mobile_front");
    setIsMirrored(nextFacing === "user");
    connectCamera({ desiredFacing: nextFacing });
  };

  const handleDeviceChange = (newDeviceId) => {
    setSelectedDeviceId(newDeviceId);
    if (status === "connected") {
      connectCamera({ deviceId: newDeviceId });
    }
  };

  const handleDisconnect = () => {
    stopTracks();
    setStatus("idle");
    setAiTelemetry(null);
    setFramesSent(0);
    setUploadError(null);
  };

  const handleSaveSnapshot = () => {
    const video = videoRef.current;
    if (!video || video.videoWidth === 0) return;
    const canvas = document.createElement("canvas");
    canvas.width = video.videoWidth;
    canvas.height = video.videoHeight;
    const ctx = canvas.getContext("2d");
    if (!ctx) return;
    ctx.drawImage(video, 0, 0);
    const link = document.createElement("a");
    link.href = canvas.toDataURL("image/jpeg", 0.9);
    link.download = `${targetCameraId}_device_snapshot_${new Date().toISOString().replace(/[:.]/g, "-")}.jpg`;
    document.body.appendChild(link);
    link.click();
    document.body.removeChild(link);
  };

  const isInsecureHttp = typeof window !== "undefined" && !window.isSecureContext;

  return (
    <Modal
      isOpen={isOpen}
      onClose={() => {
        stopTracks();
        onClose();
      }}
      title="Connect PC / Mobile Integrated Camera"
      subtitle="Grant browser camera permission to stream your webcam or phone camera into TRINETRA AI"
      maxWidth="max-w-3xl"
      footer={
        <div className="w-full flex flex-wrap items-center justify-between gap-2">
          <div className="flex items-center gap-2 text-[11px] font-mono text-slate-400">
            <Lock className="w-3.5 h-3.5 text-emerald-400 shrink-0" />
            <span>Keep this window open while streaming (closing disconnects camera). Use Pair via QR for background streaming.</span>
          </div>
          <div className="flex items-center gap-2">
            {status === "connected" && (
              <Button
                variant="danger"
                size="sm"
                onClick={handleDisconnect}
                icon={<Power className="w-3.5 h-3.5" />}
              >
                Disconnect Camera
              </Button>
            )}
            <Button
              variant="secondary"
              size="sm"
              onClick={() => {
                stopTracks();
                onClose();
              }}
            >
              Close
            </Button>
          </div>
        </div>
      }
    >
      <div className="space-y-4 text-xs">
        {/* Insecure Context Warning (crucial for mobile LAN HTTP testing) */}
        {isInsecureHttp && (
          <div className="p-3 rounded-xl bg-amber-950/60 border border-amber-500/50 text-amber-200 flex items-start gap-2.5">
            <AlertTriangle className="w-4 h-4 text-amber-400 shrink-0 mt-0.5" />
            <div>
              <p className="font-semibold">HTTPS Required on Mobile / Remote Devices</p>
              <p className="text-[11px] text-amber-100/80 mt-0.5">{SECURE_CONTEXT_ERROR}</p>
            </div>
          </div>
        )}

        {/* Source Selector (PC Webcam vs Mobile Front/Rear) */}
        <div className="grid grid-cols-1 sm:grid-cols-3 gap-2.5">
          {[
            {
              id: "pc",
              label: "PC / Laptop Webcam",
              sub: "Integrated or USB camera",
              icon: Laptop,
            },
            {
              id: "mobile_rear",
              label: "Mobile Rear Camera",
              sub: "Main back lens (environment)",
              icon: Smartphone,
            },
            {
              id: "mobile_front",
              label: "Mobile Front Camera",
              sub: "Selfie lens (user)",
              icon: Camera,
            },
          ].map((opt) => {
            const Icon = opt.icon;
            const active = sourcePreset === opt.id;
            return (
              <button
                key={opt.id}
                type="button"
                onClick={() => handleSelectPreset(opt.id)}
                className={`p-3 rounded-xl border text-left transition-all flex items-start gap-2.5 ${
                  active
                    ? "bg-cyan-500/15 border-cyan-400/70 text-white"
                    : "bg-[#091122] border-[#172748] text-slate-300 hover:border-cyan-500/40"
                }`}
              >
                <Icon className={`w-4 h-4 mt-0.5 shrink-0 ${active ? "text-cyan-300" : "text-slate-400"}`} />
                <div>
                  <div className="font-semibold text-[11px]">{opt.label}</div>
                  <div className="text-[10px] text-slate-400 mt-0.5">{opt.sub}</div>
                </div>
              </button>
            );
          })}
        </div>

        {/* Assign Node & AI Streaming Toggle */}
        <div className="grid grid-cols-1 sm:grid-cols-2 gap-3 p-3 rounded-xl bg-[#070d1a] border border-[#172748]">
          <div>
            <label className="block text-[10px] font-mono uppercase tracking-wider text-slate-400 mb-1">
              Assign to Camera Node
            </label>
            <select
              value={targetCameraId}
              onChange={(e) => setTargetCameraId(e.target.value)}
              className="w-full px-3 py-1.5 rounded-lg bg-[#091122] border border-[#172748] text-white font-mono text-[11px] focus:outline-none focus:border-cyan-400"
            >
              {(cameras.length > 0 ? cameras : [{ id: defaultCameraId || "CAM-02", name: "Default Node" }]).map(
                (cam) => (
                  <option key={cam.id} value={cam.id}>
                    {cam.id} — {cam.name || cam.shortName || "Surveillance Node"}
                  </option>
                )
              )}
            </select>
          </div>

          <div className="flex items-end">
            <label className="flex items-center gap-2.5 cursor-pointer p-2 rounded-lg bg-[#091122] border border-[#172748] w-full">
              <input
                type="checkbox"
                checked={streamToAi}
                onChange={(e) => setStreamToAi(e.target.checked)}
                className="accent-cyan-400 w-4 h-4"
              />
              <div>
                <div className="text-[11px] font-semibold text-white">Stream to Backend AI (YOLOv8)</div>
                <div className="text-[10px] text-slate-400">
                  Run real detection, tracking & alerts on frames
                </div>
              </div>
            </label>
          </div>
        </div>

        {/* Video Preview / Permission Prompt Stage */}
        <div className="relative aspect-video rounded-2xl overflow-hidden bg-[#050811] border border-[#172748] flex items-center justify-center">
          <video
            ref={videoRef}
            autoPlay
            playsInline
            muted
            className={`w-full h-full object-cover ${status === "connected" ? "block" : "hidden"} ${
              isMirrored ? "-scale-x-100" : ""
            }`}
          />

          {status === "idle" && (
            <div className="p-6 text-center max-w-md space-y-3">
              <div className="w-12 h-12 rounded-2xl bg-cyan-500/10 border border-cyan-500/30 flex items-center justify-center mx-auto">
                <ShieldCheck className="w-6 h-6 text-cyan-400" />
              </div>
              <h3 className="text-sm font-semibold text-white">Camera Permission Required</h3>
              <p className="text-[11px] text-slate-400 leading-relaxed">
                Click the button below to ask your browser for permission to access your{" "}
                <strong className="text-slate-200">
                  {sourcePreset === "pc"
                    ? "PC integrated / USB camera"
                    : sourcePreset === "mobile_rear"
                    ? "mobile rear camera"
                    : "mobile front camera"}
                </strong>
                . You can disconnect or revoke access at any time.
              </p>
              <Button
                variant="primary"
                size="sm"
                onClick={() => connectCamera({ desiredFacing: facingMode })}
                icon={<Camera className="w-4 h-4" />}
              >
                Grant Camera Permission &amp; Connect
              </Button>
            </div>
          )}

          {status === "requesting" && (
            <div className="p-6 text-center space-y-2">
              <RefreshCw className="w-6 h-6 text-cyan-400 animate-spin mx-auto" />
              <p className="text-xs font-mono text-cyan-200">
                Waiting for browser camera permission prompt...
              </p>
              <p className="text-[10px] text-slate-400">
                Click &quot;Allow&quot; in the browser popup at the top of your screen.
              </p>
            </div>
          )}

          {status === "error" && errorInfo && (
            <div className="p-6 text-center max-w-md space-y-3">
              <div className="w-12 h-12 rounded-2xl bg-red-500/10 border border-red-500/40 flex items-center justify-center mx-auto">
                <AlertTriangle className="w-6 h-6 text-red-400" />
              </div>
              <h3 className="text-sm font-semibold text-red-200">{errorInfo.title}</h3>
              <p className="text-[11px] text-slate-300 leading-relaxed">{errorInfo.message}</p>
              <Button
                variant="outline"
                size="sm"
                onClick={() => connectCamera({ desiredFacing: facingMode })}
                icon={<RefreshCw className="w-3.5 h-3.5" />}
              >
                Retry Permission Request
              </Button>
            </div>
          )}

          {/* Live Overlay Bar when Connected */}
          {status === "connected" && (
            <>
              <div className="absolute top-2.5 left-2.5 flex items-center gap-1.5 bg-black/80 px-2.5 py-1 rounded-full border border-emerald-500/40 text-[10px] font-mono text-emerald-300">
                <Radio className="w-3 h-3 animate-pulse text-emerald-400" />
                <span>CONNECTED: {activeTrackLabel || "Live Camera"}</span>
              </div>

              <div className="absolute bottom-2.5 left-2.5 right-2.5 flex flex-wrap items-center justify-between gap-2 bg-black/80 backdrop-blur px-3 py-1.5 rounded-xl border border-white/10">
                <div className="flex items-center gap-2">
                  <button
                    type="button"
                    onClick={handleFlipCamera}
                    className="px-2 py-1 rounded-lg bg-slate-800 hover:bg-slate-700 text-slate-200 text-[10px] font-mono flex items-center gap-1"
                    title="Switch Front / Rear camera"
                  >
                    <RefreshCw className="w-3 h-3" />
                    Flip Lens
                  </button>
                  <button
                    type="button"
                    onClick={() => setIsMirrored((m) => !m)}
                    className={`px-2 py-1 rounded-lg text-[10px] font-mono flex items-center gap-1 ${
                      isMirrored
                        ? "bg-cyan-500/25 text-cyan-200 border border-cyan-500/50"
                        : "bg-slate-800 text-slate-300 hover:bg-slate-700"
                    }`}
                    title="Mirror Preview"
                  >
                    <FlipHorizontal2 className="w-3 h-3" />
                    Mirror
                  </button>
                  <button
                    type="button"
                    onClick={handleSaveSnapshot}
                    className="px-2 py-1 rounded-lg bg-slate-800 hover:bg-slate-700 text-slate-200 text-[10px] font-mono flex items-center gap-1"
                    title="Save Snapshot JPEG"
                  >
                    <Download className="w-3 h-3" />
                    Snapshot
                  </button>
                </div>

                <div className="text-[10px] font-mono text-cyan-300">
                  {streamToAi
                    ? `AI Frames Sent: ${framesSent} | Persons: ${aiTelemetry?.trackedPersons ?? 0} | Loitering: ${aiTelemetry?.loiteringPersons ?? 0}`
                    : "Preview Only (Backend AI OFF)"}
                </div>
              </div>
            </>
          )}
        </div>

        {/* Specific Device Dropdown (populated after permission is granted) */}
        {devices.length > 0 && (
          <div className="flex flex-col sm:flex-row sm:items-center gap-2">
            <label className="text-[10px] font-mono uppercase tracking-wider text-slate-400 shrink-0">
              Select Hardware Camera:
            </label>
            <select
              value={selectedDeviceId}
              onChange={(e) => handleDeviceChange(e.target.value)}
              className="flex-1 px-3 py-1.5 rounded-lg bg-[#091122] border border-[#172748] text-white font-mono text-[11px] focus:outline-none focus:border-cyan-400"
            >
              {devices.map((d, idx) => (
                <option key={d.deviceId || idx} value={d.deviceId}>
                  {d.label || `Camera Device ${idx + 1}`}
                </option>
              ))}
            </select>
          </div>
        )}

        {uploadError && (
          <div className="p-2.5 rounded-xl bg-red-950/60 border border-red-500/40 text-red-200 text-[11px] font-mono">
            AI Upload Warning: {uploadError}
          </div>
        )}
      </div>
    </Modal>
  );
}

export default DeviceCameraModal;
