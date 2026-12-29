/**
 * Persistent Device Camera Session Service
 * TRINETRA AI Surveillance System
 *
 * Owns the active WebRTC MediaStream, background <video> decoder element, and
 * adaptive JPEG frame uploader outside React modal lifecycle so closing the
 * "Connect PC / Mobile Camera" modal does NOT disconnect the camera.
 *
 * The camera stays connected until the user explicitly calls disconnect()
 * (via the "Disconnect Camera" button) or the device/browser ends the track.
 */

import { streamService } from "./streamService.js";

const SECURE_CONTEXT_ERROR =
  "Camera access requires HTTPS or http://localhost. On a mobile phone over LAN, open TRINETRA via HTTPS (or use port forwarding).";

export function mapMediaError(err) {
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

class DeviceCameraSession {
  constructor() {
    this._listeners = new Set();
    this._stream = null;
    this._videoEl = null;
    this._canvasEl = null;
    this._uploadTimer = null;
    this._uploadInFlight = false;
    this._state = {
      status: "idle", // "idle" | "requesting" | "connected" | "error"
      sourcePreset: "pc", // "pc" | "mobile_rear" | "mobile_front"
      facingMode: "user", // "user" | "environment"
      devices: [],
      selectedDeviceId: "",
      targetCameraId: "CAM-02",
      activeTrackLabel: "",
      isMirrored: false,
      streamToAi: true,
      framesSent: 0,
      uploadError: null,
      aiTelemetry: null,
      errorInfo: null,
    };
  }

  getState() {
    return { ...this._state, stream: this._stream };
  }

  getStream() {
    return this._stream;
  }

  subscribe(listener) {
    this._listeners.add(listener);
    return () => this._listeners.delete(listener);
  }

  _emit(patch = null) {
    if (patch) {
      this._state = { ...this._state, ...patch };
    }
    const snapshot = this.getState();
    this._listeners.forEach((fn) => {
      try {
        fn(snapshot);
      } catch {
        // Ignore subscriber errors so camera session stays healthy
      }
    });
  }

  _ensureBackgroundVideo() {
    if (typeof document === "undefined") return null;
    if (!this._videoEl) {
      const video = document.createElement("video");
      video.autoplay = true;
      video.playsInline = true;
      video.muted = true;
      video.setAttribute("playsinline", "");
      video.setAttribute("muted", "");
      this._videoEl = video;
    }
    return this._videoEl;
  }

  _ensureCanvas() {
    if (typeof document === "undefined") return null;
    if (!this._canvasEl) {
      this._canvasEl = document.createElement("canvas");
    }
    return this._canvasEl;
  }

  _stopUploadLoop() {
    if (this._uploadTimer) {
      clearInterval(this._uploadTimer);
      this._uploadTimer = null;
    }
    this._uploadInFlight = false;
  }

  _startUploadLoop() {
    this._stopUploadLoop();
    if (!this._stream || this._state.status !== "connected" || !this._state.streamToAi) {
      return;
    }
    if (typeof document === "undefined") return;

    const canvas = this._ensureCanvas();
    if (!canvas) return;

    const tick = () => {
      if (
        this._uploadInFlight ||
        !this._stream ||
        this._state.status !== "connected" ||
        !this._state.streamToAi
      ) {
        return;
      }
      const video = this._videoEl;
      if (!video || video.readyState < 2 || video.videoWidth === 0) return;

      const maxW = 640;
      const scale = Math.min(1, maxW / video.videoWidth);
      canvas.width = Math.max(1, Math.round(video.videoWidth * scale));
      canvas.height = Math.max(1, Math.round(video.videoHeight * scale));
      const ctx = canvas.getContext("2d");
      if (!ctx) return;
      ctx.drawImage(video, 0, 0, canvas.width, canvas.height);

      const activeStream = this._stream;
      const cameraId = this._state.targetCameraId || "CAM-02";
      this._uploadInFlight = true;
      canvas.toBlob(
        async (blob) => {
          try {
            if (!blob || this._stream !== activeStream || !this._state.streamToAi) return;
            const res = await streamService.ingestFrame(blob, cameraId);
            if (this._stream !== activeStream) return;
            if (res && res.status === "ok") {
              this._emit({
                framesSent: this._state.framesSent + 1,
                uploadError: null,
                aiTelemetry: res.telemetry || this._state.aiTelemetry,
              });
            } else {
              this._emit({
                uploadError: res?.error || "Backend AI ingest rejected frame.",
              });
            }
          } finally {
            this._uploadInFlight = false;
          }
        },
        "image/jpeg",
        0.72
      );
    };

    this._uploadTimer = setInterval(tick, 280); // ~3.5 FPS adaptive backpressure
  }

  _stopTracksOnly() {
    this._stopUploadLoop();
    if (this._stream) {
      this._stream.getTracks().forEach((track) => {
        try {
          track.onended = null;
          track.stop();
        } catch {
          // Ignore track stop errors
        }
      });
      this._stream = null;
    }
    if (this._videoEl) {
      this._videoEl.srcObject = null;
    }
  }

  async refreshDevices() {
    if (typeof navigator === "undefined" || !navigator?.mediaDevices?.enumerateDevices) {
      return [];
    }
    try {
      const all = await navigator.mediaDevices.enumerateDevices();
      const videoInputs = all.filter((d) => d.kind === "videoinput");
      this._emit({ devices: videoInputs });
      return videoInputs;
    } catch {
      return [];
    }
  }

  setSourcePreset(preset) {
    if (preset === "mobile_rear") {
      this._emit({ sourcePreset: preset, facingMode: "environment", isMirrored: false });
    } else if (preset === "mobile_front") {
      this._emit({ sourcePreset: preset, facingMode: "user", isMirrored: true });
    } else {
      this._emit({ sourcePreset: preset, facingMode: "user", isMirrored: false });
    }
  }

  setTargetCameraId(cameraId) {
    if (!cameraId) return;
    this._emit({ targetCameraId: cameraId });
  }

  setIsMirrored(isMirrored) {
    this._emit({ isMirrored: Boolean(isMirrored) });
  }

  setStreamToAi(enabled) {
    const next = Boolean(enabled);
    this._emit({ streamToAi: next });
    if (next && this._state.status === "connected") {
      this._startUploadLoop();
    } else {
      this._stopUploadLoop();
    }
  }

  async connect({ deviceId = "", desiredFacing = this._state.facingMode, cameraId = "" } = {}) {
    if (typeof window !== "undefined" && !window.isSecureContext) {
      this._emit({
        status: "error",
        errorInfo: {
          code: "insecure",
          title: "HTTPS Required for Mobile Camera",
          message: SECURE_CONTEXT_ERROR,
        },
      });
      return false;
    }

    if (typeof navigator === "undefined" || !navigator?.mediaDevices?.getUserMedia) {
      this._emit({
        status: "error",
        errorInfo: {
          code: "unsupported",
          title: "Camera API Not Supported",
          message: "This browser does not support WebRTC getUserMedia camera access.",
        },
      });
      return false;
    }

    const nextCameraId = cameraId || this._state.targetCameraId || "CAM-02";
    this._emit({
      status: "requesting",
      targetCameraId: nextCameraId,
      errorInfo: null,
      uploadError: null,
    });
    this._stopTracksOnly();

    const videoConstraints = deviceId
      ? { deviceId: { exact: deviceId }, width: { ideal: 640 }, height: { ideal: 360 } }
      : { facingMode: { ideal: desiredFacing }, width: { ideal: 640 }, height: { ideal: 360 } };

    try {
      const mediaStream = await navigator.mediaDevices.getUserMedia({
        video: videoConstraints,
        audio: false,
      });

      this._stream = mediaStream;
      const track = mediaStream.getVideoTracks()[0];
      if (track) {
        track.onended = () => {
          if (this._stream === mediaStream) {
            this._stopTracksOnly();
            this._emit({
              status: "error",
              activeTrackLabel: "",
              errorInfo: {
                code: "ended",
                title: "Camera Disconnected",
                message:
                  "Your device or browser ended the camera stream (unplugged, switched app, or permission revoked). Click Retry to reconnect.",
              },
            });
          }
        };
      }

      const bgVideo = this._ensureBackgroundVideo();
      if (bgVideo) {
        bgVideo.srcObject = mediaStream;
        await bgVideo.play().catch(() => {});
      }

      const label = track?.label || "Connected Camera";
      const list = await this.refreshDevices();
      const activeSettings = track?.getSettings?.() || {};
      const selectedDeviceId = activeSettings.deviceId || deviceId || list[0]?.deviceId || "";

      this._emit({
        status: "connected",
        activeTrackLabel: label,
        selectedDeviceId,
        facingMode: desiredFacing,
        framesSent: 0,
        uploadError: null,
        errorInfo: null,
      });

      if (this._state.streamToAi) {
        this._startUploadLoop();
      }
      return true;
    } catch (err) {
      this._stopTracksOnly();
      this._emit({
        status: "error",
        activeTrackLabel: "",
        errorInfo: mapMediaError(err),
      });
      return false;
    }
  }

  async flipCamera() {
    const nextFacing = this._state.facingMode === "user" ? "environment" : "user";
    this._emit({
      facingMode: nextFacing,
      sourcePreset: nextFacing === "environment" ? "mobile_rear" : "mobile_front",
      isMirrored: nextFacing === "user",
    });
    return await this.connect({ desiredFacing: nextFacing });
  }

  async selectDevice(newDeviceId) {
    this._emit({ selectedDeviceId: newDeviceId });
    if (this._state.status === "connected") {
      return await this.connect({ deviceId: newDeviceId });
    }
    return false;
  }

  disconnect() {
    this._stopTracksOnly();
    this._emit({
      status: "idle",
      activeTrackLabel: "",
      aiTelemetry: null,
      framesSent: 0,
      uploadError: null,
      errorInfo: null,
    });
  }

  saveSnapshot(videoEl = null) {
    const video = videoEl || this._videoEl;
    if (!video || video.videoWidth === 0 || typeof document === "undefined") return false;
    const canvas = document.createElement("canvas");
    canvas.width = video.videoWidth;
    canvas.height = video.videoHeight;
    const ctx = canvas.getContext("2d");
    if (!ctx) return false;
    ctx.drawImage(video, 0, 0);
    const link = document.createElement("a");
    link.href = canvas.toDataURL("image/jpeg", 0.9);
    link.download = `${this._state.targetCameraId}_device_snapshot_${new Date().toISOString().replace(/[:.]/g, "-")}.jpg`;
    document.body.appendChild(link);
    link.click();
    document.body.removeChild(link);
    return true;
  }
}

export const deviceCameraSession = new DeviceCameraSession();
export default deviceCameraSession;
