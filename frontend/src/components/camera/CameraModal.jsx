import React, { useState, useEffect } from "react";
import Modal from "../ui/Modal";
import CameraStreamView from "./CameraStreamView";
import Button from "../ui/Button";
import { ZoomIn, ZoomOut, VolumeX, Camera, Check, AlertCircle } from "lucide-react";
import { streamService } from "../../services/streamService";

export function CameraModal({
  isOpen,
  onClose,
  camera,
  mode = "fullscreen", // "fullscreen" or "focus"
}) {
  const [zoomLevel, setZoomLevel] = useState(1);
  const [showHud, setShowHud] = useState(true);
  const [telemetry, setTelemetry] = useState(null);
  const [snapshotStatus, setSnapshotStatus] = useState(null); // { type: "ok"|"error", msg: string }
  const [isCapturing, setIsCapturing] = useState(false);

  useEffect(() => {
    if (!isOpen || !camera) return;
    let mounted = true;

    const loadTelemetry = async () => {
      const data = await streamService.getTelemetry(camera.id);
      if (mounted && data) {
        setTelemetry(data);
      }
    };

    loadTelemetry();
    const timer = setInterval(loadTelemetry, 2000);
    return () => {
      mounted = false;
      clearInterval(timer);
    };
  }, [isOpen, camera]);

  if (!camera) return null;

  const handleCaptureSnapshot = async () => {
    if (isCapturing) return;
    setIsCapturing(true);
    setSnapshotStatus(null);
    try {
      const snapshotUrl = streamService.getSnapshotUrl();
      const response = await fetch(snapshotUrl);
      if (!response.ok) {
        throw new Error(
          response.status === 401
            ? "Authentication required for snapshot."
            : response.status === 404
            ? "No live frame available yet."
            : `Snapshot failed (${response.status}).`
        );
      }
      const blob = await response.blob();
      const blobUrl = URL.createObjectURL(blob);
      const link = document.createElement("a");
      const stamp = new Date().toISOString().replace(/[:.]/g, "-");
      link.href = blobUrl;
      link.download = `${camera.id}_snapshot_${stamp}.jpg`;
      document.body.appendChild(link);
      link.click();
      document.body.removeChild(link);
      URL.revokeObjectURL(blobUrl);
      setSnapshotStatus({ type: "ok", msg: `Snapshot saved (${camera.id})` });
    } catch (err) {
      setSnapshotStatus({
        type: "error",
        msg: err?.message || "Could not capture snapshot.",
      });
    } finally {
      setIsCapturing(false);
      setTimeout(() => setSnapshotStatus(null), 4000);
    }
  };

  const handlePopOut = () => {
    const popWin = window.open(
      "",
      `TRINETRA_${camera.id}`,
      "width=960,height=640,menubar=no,toolbar=no,location=no,status=no"
    );
    if (!popWin) return;

    const liveUrl = streamService.getStreamUrl(camera.id);
    const safeTitle = String(camera.name || camera.id).replace(/[<>]/g, "");
    const safeLoc = String(camera.location || "").replace(/[<>]/g, "");
    const safeId = String(camera.id || "").replace(/[<>]/g, "");

    popWin.document.title = `TRINETRA LIVE - ${safeTitle}`;
    popWin.document.body.style.margin = "0";
    popWin.document.body.style.background = "#050811";
    popWin.document.body.style.color = "#ffffff";
    popWin.document.body.style.fontFamily = "monospace";
    popWin.document.body.innerHTML = `
      <div style="max-width:940px;margin:0 auto;padding:16px;box-sizing:border-box;">
        <div style="display:flex;justify-content:space-between;align-items:center;margin-bottom:12px;border-bottom:1px solid #1e293b;padding-bottom:8px;">
          <div>
            <h2 style="margin:0;font-size:15px;color:#00e5ff;">${safeTitle} [${safeId}]</h2>
            <p style="margin:4px 0 0 0;font-size:11px;color:#94a3b8;">${safeLoc} • ${camera.resolution || "N/A"} @ ${camera.fps || 0} FPS</p>
          </div>
          <span style="background:#ef4444;color:white;padding:2px 8px;border-radius:4px;font-size:10px;font-weight:bold;">● LIVE</span>
        </div>
        <div style="background:#020617;border:1px solid #00e5ff50;border-radius:12px;overflow:hidden;position:relative;aspect-ratio:16/9;">
          <img src="${liveUrl}" alt="Live Stream ${safeId}" style="width:100%;height:100%;object-fit:cover;display:block;" />
        </div>
        <div style="margin-top:8px;font-size:11px;color:#64748b;display:flex;justify-content:space-between;">
          <span>TRINETRA AI // KALMAN-IOU TRACKING</span>
          <span>Codec: ${camera.codec || "MJPEG"} • Bitrate: ${camera.bitrate || "N/A"}</span>
        </div>
      </div>
    `;
  };

  const trackedPersons =
    typeof telemetry?.trackedPersons === "number"
      ? telemetry.trackedPersons
      : (camera.detections?.trackedPersons ?? 0);

  const vehicleCount =
    typeof telemetry?.vehicles === "number"
      ? telemetry.vehicles
      : (camera.detections?.vehicles ?? 0);

  const latencyDisplay =
    typeof telemetry?.inference_latency_ms === "number" && telemetry.inference_latency_ms > 0
      ? `${telemetry.inference_latency_ms.toFixed(1)} ms`
      : "N/A";

  const riskDisplay = camera.activeAlert
    ? `${camera.activeAlert.riskScore}/100`
    : telemetry?.loiteringPersons > 0
    ? "HIGH"
    : "NORMAL";

  return (
    <Modal
      isOpen={isOpen}
      onClose={onClose}
      title={`${camera.name} (${camera.id})`}
      subtitle={`${camera.location} • ${camera.resolution} @ ${camera.fps} FPS`}
      maxWidth="max-w-5xl"
      data-mode={mode}
      footer={
        <div className="w-full flex items-center justify-between">
          <div className="flex items-center gap-3 text-xs font-mono text-slate-400">
            <span>Bitrate: {camera.bitrate}</span>
            <span>•</span>
            <span>Uptime: {camera.uptime}</span>
            <span>•</span>
            <span>Codec: {camera.codec}</span>
          </div>
          <div className="flex items-center gap-2">
            <Button variant="outline" size="sm" onClick={handlePopOut}>
              Pop-out Window ↗
            </Button>
            <Button variant="secondary" size="sm" onClick={onClose}>
              Close Feed
            </Button>
          </div>
        </div>
      }
    >
      <div className="space-y-4">
        {/* Stream View Container */}
        <div className="relative aspect-video rounded-2xl overflow-hidden border border-cyan-500/40 bg-black shadow-[0_0_30px_rgba(0,0,0,0.8)]">
          <div
            className="w-full h-full transition-transform duration-200"
            style={{ transform: `scale(${zoomLevel})` }}
          >
            <CameraStreamView camera={camera} isFocused={true} showHud={showHud} />
          </div>

          {snapshotStatus && (
            <div
              className={`absolute top-3 left-1/2 -translate-x-1/2 z-30 flex items-center gap-1.5 px-3 py-1 rounded-full text-xs font-mono border shadow-lg ${
                snapshotStatus.type === "ok"
                  ? "bg-emerald-950/95 border-emerald-500/60 text-emerald-200"
                  : "bg-red-950/95 border-red-500/60 text-red-200"
              }`}
            >
              {snapshotStatus.type === "ok" ? (
                <Check className="w-3.5 h-3.5" />
              ) : (
                <AlertCircle className="w-3.5 h-3.5" />
              )}
              <span>{snapshotStatus.msg}</span>
            </div>
          )}

          {/* Controls Bar Overlay */}
          <div className="absolute bottom-3 left-3 right-3 flex items-center justify-between pointer-events-auto bg-black/80 backdrop-blur-md px-3.5 py-2 rounded-xl border border-white/10">
            {/* Zoom Controls */}
            <div className="flex items-center gap-1.5">
              <button
                onClick={() => setZoomLevel((z) => Math.min(2.5, z + 0.25))}
                className="p-1.5 text-slate-300 hover:text-cyan-300 hover:bg-slate-800 rounded-lg transition-colors"
                title="Zoom In"
              >
                <ZoomIn className="w-4 h-4" />
              </button>
              <span className="text-xs font-mono text-cyan-300 px-1">
                {zoomLevel.toFixed(1)}x
              </span>
              <button
                onClick={() => setZoomLevel((z) => Math.max(1, z - 0.25))}
                className="p-1.5 text-slate-300 hover:text-cyan-300 hover:bg-slate-800 rounded-lg transition-colors"
                title="Zoom Out"
              >
                <ZoomOut className="w-4 h-4" />
              </button>
            </div>

            {/* Audio (not supported) & Real Forensic Snapshot Capture */}
            <div className="flex items-center gap-2">
              <button
                disabled
                className="p-1.5 text-slate-600 cursor-not-allowed rounded-lg"
                title="Audio channel not available on video-only stream"
              >
                <VolumeX className="w-4 h-4" />
              </button>

              <button
                onClick={handleCaptureSnapshot}
                disabled={isCapturing}
                className="p-1.5 text-slate-300 hover:text-cyan-300 hover:bg-slate-800 disabled:opacity-50 rounded-lg transition-colors"
                title="Download Live Frame Snapshot (JPEG)"
              >
                <Camera className="w-4 h-4" />
              </button>
            </div>

            {/* AI HUD Overlay Toggle */}
            <button
              onClick={() => setShowHud((prev) => !prev)}
              className={`px-2.5 py-1 rounded-lg text-xs font-mono font-medium transition-all ${
                showHud
                  ? "bg-cyan-500/20 text-cyan-300 border border-cyan-500/40"
                  : "bg-slate-800 text-slate-400 border border-slate-700"
              }`}
              title="Toggle AI HUD Overlays"
            >
              AI HUD: {showHud ? "ENABLED" : "OFF"}
            </button>
          </div>
        </div>

        {/* Camera Details & Live AI Telemetry Grid */}
        <div className="grid grid-cols-2 sm:grid-cols-4 gap-3">
          <div className="p-3 rounded-xl bg-[#0a1224] border border-[#172748]">
            <span className="text-[10px] text-slate-400 uppercase tracking-wider font-semibold">
              Tracked Persons
            </span>
            <p className="text-lg font-bold font-mono text-cyan-300 mt-0.5">
              {trackedPersons}
            </p>
          </div>

          <div className="p-3 rounded-xl bg-[#0a1224] border border-[#172748]">
            <span className="text-[10px] text-slate-400 uppercase tracking-wider font-semibold">
              Vehicle Count
            </span>
            <p className="text-lg font-bold font-mono text-white mt-0.5">
              {vehicleCount}
            </p>
          </div>

          <div className="p-3 rounded-xl bg-[#0a1224] border border-[#172748]">
            <span className="text-[10px] text-slate-400 uppercase tracking-wider font-semibold">
              AI Latency
            </span>
            <p className="text-lg font-bold font-mono text-emerald-400 mt-0.5">
              {latencyDisplay}
            </p>
          </div>

          <div className="p-3 rounded-xl bg-[#0a1224] border border-[#172748]">
            <span className="text-[10px] text-slate-400 uppercase tracking-wider font-semibold">
              AI Risk Index
            </span>
            <p className="text-lg font-bold font-mono text-orange-400 mt-0.5">
              {riskDisplay}
            </p>
          </div>
        </div>
      </div>
    </Modal>
  );
}

export default CameraModal;
