/**
 * Stream & AI Engine Integration Service
 * TRINETRA AI Surveillance System
 */

import { api, getStoredToken } from "./api.js";

const STREAM_URL =
  (typeof import.meta !== "undefined" && import.meta.env && import.meta.env.VITE_STREAM_URL) ||
  "http://localhost:8000/api/v1/stream";

class StreamService {
  _withToken(url) {
    const token = getStoredToken();
    if (!token) return url;
    const sep = url.includes("?") ? "&" : "?";
    return `${url}${sep}token=${encodeURIComponent(token)}`;
  }

  getStreamUrl(cameraId = "CAM-02") {
    return this._withToken(`${STREAM_URL}/feed/${encodeURIComponent(cameraId)}`);
  }

  getLiveStreamUrl() {
    return this._withToken(`${STREAM_URL}/live`);
  }

  getSnapshotUrl() {
    return this._withToken(`${STREAM_URL}/snapshot`);
  }

  async _fetchWithTimeout(url, options = {}, timeoutMs = 8000) {
    const controller = typeof AbortController !== "undefined" ? new AbortController() : null;
    const timer = controller ? setTimeout(() => controller.abort(), timeoutMs) : null;
    try {
      return await fetch(url, controller ? { ...options, signal: controller.signal } : options);
    } finally {
      if (timer) clearTimeout(timer);
    }
  }

  async ingestFrame(blob, cameraId = "CAM-02") {
    try {
      const formData = new FormData();
      formData.append("frame", blob, "frame.jpg");
      formData.append("camera_id", cameraId);

      const headers = {};
      const token = getStoredToken();
      if (token) {
        headers.Authorization = `Token ${token}`;
      }

      const response = await this._fetchWithTimeout(
        `${STREAM_URL}/ingest`,
        {
          method: "POST",
          headers,
          body: formData,
        },
        8000
      );
      if (!response.ok) {
        return { error: `Ingest failed (${response.status})` };
      }
      return await response.json();
    } catch (e) {
      if (e?.name === "AbortError") {
        return { error: "Frame upload timed out — retrying..." };
      }
      return { error: e?.message || "Could not upload camera frame." };
    }
  }

  async getTelemetry(cameraId = null) {
    try {
      const params = cameraId ? { camera_id: cameraId } : {};
      return await api.get("/stream/telemetry", params);
    } catch {
      return null;
    }
  }

  async getStreamMode() {
    try {
      return await api.get("/stream/mode");
    } catch (e) {
      console.warn("Could not get stream mode from backend:", e);
      return null;
    }
  }

  async setStreamMode(mode) {
    try {
      return await api.post("/stream/mode", { mode });
    } catch (e) {
      console.warn("Could not set stream mode on backend:", e);
      return null;
    }
  }

  async getAiStatus(cameraId = null) {
    try {
      const params = cameraId ? { camera_id: cameraId } : {};
      return await api.get("/stream/ai/status", params);
    } catch {
      return null;
    }
  }

  async getAlertToggles() {
    try {
      return await api.get("/stream/ai/alert-toggles");
    } catch (e) {
      console.warn("Could not load alert toggles:", e);
      return null;
    }
  }

  async updateAlertToggles(toggles) {
    try {
      return await api.post("/stream/ai/alert-toggles", { toggles });
    } catch (e) {
      console.warn("Could not update alert toggles:", e);
      return null;
    }
  }

  async getLoiteringSettings() {
    try {
      return await api.get("/stream/ai/loitering/settings");
    } catch (e) {
      console.warn("Could not load loitering settings:", e);
      return null;
    }
  }

  async updateLoiteringSettings(distanceThreshold, timeThreshold, enabled = null) {
    try {
      const payload = {};
      if (distanceThreshold !== undefined && distanceThreshold !== null) {
        payload.distanceThreshold = Number(distanceThreshold);
      }
      if (timeThreshold !== undefined && timeThreshold !== null) {
        payload.timeThreshold = Number(timeThreshold);
      }
      if (enabled !== null && enabled !== undefined) {
        payload.enabled = Boolean(enabled);
      }
      return await api.post("/stream/ai/loitering/settings", payload);
    } catch (e) {
      console.warn("Could not update loitering settings:", e);
      return null;
    }
  }

  async triggerLoiteringDemo(cameraId = null) {
    try {
      return await api.post("/stream/ai/trigger-loitering-demo", cameraId ? { cameraId } : {});
    } catch (e) {
      console.warn("Could not trigger demo loitering alert:", e);
      return null;
    }
  }

  async getTrainingStatus(refresh = false) {
    const params = refresh ? { refresh: "1" } : {};
    return await api.get("/stream/ai/training/status", params);
  }

  async startTraining(config) {
    return await api.post("/stream/ai/training/start", config);
  }

  async stopTraining() {
    return await api.post("/stream/ai/training/stop", {});
  }

  async uploadTrainingDataset(file) {
    const formData = new FormData();
    formData.append("dataset", file);
    const headers = {};
    const token = getStoredToken();
    if (token) {
      headers.Authorization = `Token ${token}`;
    }
    const response = await fetch(`${STREAM_URL}/ai/training/upload-dataset`, {
      method: "POST",
      headers,
      body: formData,
    });
    const payload = await response.json().catch(() => ({}));
    if (!response.ok) {
      throw new Error(payload.error || payload.detail || `Upload failed (${response.status})`);
    }
    return payload;
  }

  async uploadWeaponWeights(file) {
    const formData = new FormData();
    formData.append("weights", file);
    const headers = {};
    const token = getStoredToken();
    if (token) {
      headers.Authorization = `Token ${token}`;
    }
    const response = await fetch(`${STREAM_URL}/ai/training/upload-weights`, {
      method: "POST",
      headers,
      body: formData,
    });
    const payload = await response.json().catch(() => ({}));
    if (!response.ok) {
      throw new Error(payload.error || payload.detail || `Upload failed (${response.status})`);
    }
    return payload;
  }

  async reloadWeaponModel(confidenceThreshold = null) {
    const body = confidenceThreshold != null ? { confidenceThreshold } : {};
    return await api.post("/stream/ai/training/reload-weapon-model", body);
  }

  async getAiCapabilities() {
    return await api.get("/stream/ai/capabilities");
  }

  async getAiConfig() {
    return await api.get("/stream/ai/config");
  }

  async updateAiConfig(payload) {
    return await api.post("/stream/ai/config", payload);
  }

  async analyzeMedia(file, maxFrames = 16) {
    const formData = new FormData();
    formData.append("file", file);
    formData.append("maxFrames", String(maxFrames));
    const headers = {};
    const token = getStoredToken();
    if (token) {
      headers.Authorization = `Token ${token}`;
    }
    const response = await fetch(`${STREAM_URL}/ai/analyze-media`, {
      method: "POST",
      headers,
      body: formData,
    });
    const payload = await response.json().catch(() => ({}));
    if (!response.ok) {
      throw new Error(payload.error || payload.detail || `Analysis failed (${response.status})`);
    }
    return payload;
  }

  async createPairingRequest({ cameraId = "CAM-02", deviceLabel = "Phone / PC Camera", requesterName = "TRINETRA Monitor" } = {}) {
    const origin = typeof window !== "undefined" && window.location ? window.location.origin : "";
    return await api.post("/stream/pairing/create", {
      cameraId,
      deviceLabel,
      requesterName,
      origin,
    });
  }

  async getPairingStatus(code) {
    const response = await fetch(`${STREAM_URL}/pairing/${encodeURIComponent(code)}`);
    const payload = await response.json().catch(() => ({}));
    if (!response.ok) {
      throw new Error(payload.error || `Pairing code not found (${response.status})`);
    }
    return payload;
  }

  async acceptPairingRequest(code, deviceName = "") {
    const response = await fetch(`${STREAM_URL}/pairing/${encodeURIComponent(code)}/accept`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ deviceName }),
    });
    const payload = await response.json().catch(() => ({}));
    if (!response.ok) {
      throw new Error(payload.error || `Could not accept pairing request (${response.status})`);
    }
    return payload;
  }

  async declinePairingRequest(code) {
    const response = await fetch(`${STREAM_URL}/pairing/${encodeURIComponent(code)}/decline`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({}),
    });
    const payload = await response.json().catch(() => ({}));
    if (!response.ok) {
      throw new Error(payload.error || `Could not decline pairing request (${response.status})`);
    }
    return payload;
  }

  async stopPairingSession(code, ingestToken = "") {
    const headers = { "Content-Type": "application/json" };
    if (ingestToken) {
      headers["X-Pairing-Token"] = ingestToken;
    } else {
      const token = getStoredToken();
      if (token) headers.Authorization = `Token ${token}`;
    }
    const response = await fetch(`${STREAM_URL}/pairing/${encodeURIComponent(code)}/stop`, {
      method: "POST",
      headers,
      body: JSON.stringify(ingestToken ? { ingestToken } : {}),
    });
    return await response.json().catch(() => ({}));
  }

  async ingestPairedFrame(blob, cameraId, pairingToken) {
    try {
      const formData = new FormData();
      formData.append("frame", blob, "frame.jpg");
      formData.append("camera_id", cameraId);
      formData.append("pairing_token", pairingToken);
      const response = await this._fetchWithTimeout(
        `${STREAM_URL}/ingest`,
        {
          method: "POST",
          headers: { "X-Pairing-Token": pairingToken },
          body: formData,
        },
        8000
      );
      if (!response.ok) {
        const payload = await response.json().catch(() => ({}));
        return { error: payload.error || `Upload failed (${response.status})`, status: response.status };
      }
      return await response.json();
    } catch (e) {
      if (e?.name === "AbortError") {
        return { error: "Frame upload timed out — retrying..." };
      }
      return { error: e?.message || "Could not upload camera frame." };
    }
  }
}

export const streamService = new StreamService();
export default streamService;
