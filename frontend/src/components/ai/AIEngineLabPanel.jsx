import React, { useState, useEffect, useRef } from "react";
import { streamService } from "../../services/streamService";
import {
  SlidersHorizontal,
  Upload,
  ShieldCheck,
  AlertTriangle,
  CheckCircle2,
  Cpu,
  Image as ImageIcon,
  Clock,
  RefreshCw,
} from "lucide-react";

const STATUS_STYLE = {
  FULLY_IMPLEMENTED: "bg-emerald-500/20 text-emerald-300 border-emerald-500/40",
  PARTIALLY_IMPLEMENTED: "bg-cyan-500/20 text-cyan-300 border-cyan-500/40",
  EXPERIMENTAL: "bg-amber-500/20 text-amber-300 border-amber-500/40",
  NOT_IMPLEMENTED: "bg-slate-600/20 text-slate-300 border-slate-500/40",
};

const MODULE_LABELS = {
  object_detection: "Object Detection (COCO)",
  tracking: "Multi-Object Tracking (Kalman-IoU)",
  weapon_detection: "Weapon Detection (COCO / Custom)",
  loitering: "Loitering Alerts (Off by default — set time in Settings)",
  behavior: "Kinetic Behavior (Fall/Run/Fight/Chase)",
  zone_monitoring: "Restricted Zones & Tripwires",
  crowd_analysis: "Crowd Density, Queue & Flow",
  vehicle_analysis: "Vehicle Tracking & Traffic Events",
  object_interaction: "Unattended Bags & Object Events",
  anomaly_detection: "Adaptive Anomaly Baseline",
  pose_estimation: "Pose & Skeleton (yolov8n-pose.pt)",
  fire_smoke_detection: "Fire & Smoke (fire_smoke.pt / Exp.)",
};

export function AIEngineLabPanel() {
  const [section, setSection] = useState("modules"); // modules | media | capabilities
  const [capData, setCapData] = useState(null);
  const [config, setConfig] = useState(null);
  const [busy, setBusy] = useState(false);
  const [feedback, setFeedback] = useState(null);
  const [mediaResult, setMediaResult] = useState(null);
  const [analyzing, setAnalyzing] = useState(false);
  const fileInputRef = useRef(null);

  useEffect(() => {
    let active = true;
    streamService
      .getAiCapabilities()
      .then((data) => {
        if (!active) return;
        setCapData(data);
        setConfig(data?.config || null);
      })
      .catch((err) => {
        if (!active) return;
        setFeedback({ type: "error", text: err?.message || "Could not load AI engine capabilities." });
      });
    return () => {
      active = false;
    };
  }, []);

  const refreshAll = async () => {
    setBusy(true);
    setFeedback(null);
    try {
      const data = await streamService.getAiCapabilities();
      setCapData(data);
      setConfig(data?.config || null);
    } catch (err) {
      setFeedback({ type: "error", text: err?.message || "Refresh failed." });
    } finally {
      setBusy(false);
    }
  };

  const applyConfigUpdate = async (patch, successText) => {
    setBusy(true);
    setFeedback(null);
    try {
      const updated = await streamService.updateAiConfig(patch);
      setConfig(updated);
      const caps = await streamService.getAiCapabilities();
      setCapData(caps);
      setFeedback({ type: "ok", text: successText });
    } catch (err) {
      setFeedback({ type: "error", text: err?.message || "Could not update AI configuration." });
    } finally {
      setBusy(false);
    }
  };

  const handleMediaUpload = async (e) => {
    const file = e.target.files?.[0];
    e.target.value = "";
    if (!file) return;
    setAnalyzing(true);
    setFeedback(null);
    setMediaResult(null);
    try {
      const res = await streamService.analyzeMedia(file, 16);
      setMediaResult(res);
      setFeedback({
        type: "ok",
        text: `Analyzed ${res.mediaType} (${res.framesAnalyzed} frame${res.framesAnalyzed === 1 ? "" : "s"}) in ${res.processingMs} ms.`,
      });
    } catch (err) {
      setFeedback({ type: "error", text: err?.message || "Media analysis failed." });
    } finally {
      setAnalyzing(false);
    }
  };

  const presets = config?.availablePresets || [];
  const modules = config?.modules || {};
  const matrix = capData?.matrix || [];
  const models = capData?.models || {};

  return (
    <div className="space-y-4">
      {/* Sub-navigation */}
      <div className="flex flex-wrap items-center justify-between gap-3">
        <div className="flex items-center gap-1.5 p-1 rounded-xl bg-[#070d1c] border border-[#16274a]">
          {[
            { id: "modules", label: "Modules & Shop Presets", icon: SlidersHorizontal },
            { id: "media", label: "Image / Video Analyzer", icon: ImageIcon },
            { id: "capabilities", label: "Capability Matrix (Honest)", icon: ShieldCheck },
          ].map((item) => {
            const Icon = item.icon;
            const active = section === item.id;
            return (
              <button
                key={item.id}
                type="button"
                onClick={() => setSection(item.id)}
                className={`flex items-center gap-1.5 px-3 py-1.5 rounded-lg text-xs font-medium transition ${
                  active
                    ? "bg-cyan-500/20 text-cyan-200 border border-cyan-500/40"
                    : "text-slate-400 hover:text-white"
                }`}
              >
                <Icon className="w-3.5 h-3.5" />
                {item.label}
              </button>
            );
          })}
        </div>

        <button
          type="button"
          onClick={refreshAll}
          disabled={busy}
          className="flex items-center gap-1.5 px-3 py-1.5 rounded-lg bg-[#091122] border border-[#172748] text-xs text-slate-300 hover:text-cyan-300"
        >
          <RefreshCw className={`w-3.5 h-3.5 ${busy ? "animate-spin" : ""}`} />
          Refresh
        </button>
      </div>

      {feedback && (
        <div
          className={`flex items-center gap-2 px-3 py-2 rounded-xl border text-xs ${
            feedback.type === "ok"
              ? "bg-emerald-500/15 border-emerald-500/40 text-emerald-300"
              : "bg-red-500/15 border-red-500/40 text-red-300"
          }`}
        >
          {feedback.type === "ok" ? (
            <CheckCircle2 className="w-4 h-4 shrink-0" />
          ) : (
            <AlertTriangle className="w-4 h-4 shrink-0" />
          )}
          <span>{feedback.text}</span>
        </div>
      )}

      {/* SECTION 1: Modules & Performance Presets */}
      {section === "modules" && (
        <div className="space-y-4">
          {/* Performance Presets */}
          <div className="glass-panel p-4 rounded-2xl border border-[#16274a] space-y-3">
            <div className="flex items-center gap-2">
              <Cpu className="w-4 h-4 text-cyan-400" />
              <h3 className="text-xs font-bold uppercase tracking-wider text-white">
                Performance Presets (Normal Shop PC → GPU Server)
              </h3>
            </div>
            <div className="grid grid-cols-1 md:grid-cols-3 gap-3">
              {presets.map((p) => {
                const isActive = config?.preset === p.id;
                return (
                  <button
                    key={p.id}
                    type="button"
                    disabled={busy}
                    onClick={() => applyConfigUpdate({ preset: p.id }, `Switched preset to ${p.label}.`)}
                    className={`text-left p-3.5 rounded-xl border transition space-y-1.5 ${
                      isActive
                        ? "bg-cyan-500/15 border-cyan-400/60"
                        : "bg-[#070d1c] border-[#16274a] hover:border-cyan-500/30"
                    }`}
                  >
                    <div className="flex items-center justify-between">
                      <span className="text-xs font-bold text-white">{p.label}</span>
                      <span className="text-[10px] font-mono text-cyan-300">{p.modelFile}</span>
                    </div>
                    <p className="text-[11px] text-slate-400 leading-relaxed">{p.description}</p>
                  </button>
                );
              })}
            </div>
          </div>

          {/* Model Weights Health */}
          <div className="grid grid-cols-2 md:grid-cols-4 gap-3 font-mono text-[11px]">
            {[
              { label: "Object Detector", status: models.objectDetector?.status || "unknown", ok: models.objectDetector?.loaded },
              { label: "Weapon Model", status: models.weaponDetector?.status || "unknown", ok: models.weaponDetector?.customModelLoaded },
              { label: "Pose Model", status: models.poseAnalyzer?.status || "unknown", ok: models.poseAnalyzer?.loaded },
              { label: "Fire/Smoke Model", status: models.fireSmokeDetector?.status || "unknown", ok: models.fireSmokeDetector?.customModelLoaded },
            ].map((m) => (
              <div key={m.label} className="p-3 rounded-xl bg-[#070d1c] border border-[#16274a]">
                <span className="block text-[10px] text-slate-400 uppercase">{m.label}</span>
                <span className={`font-bold ${m.ok ? "text-emerald-300" : "text-amber-300"}`}>
                  {m.status}
                </span>
              </div>
            ))}
          </div>

          {/* Individual Module Toggles */}
          <div className="glass-panel p-4 rounded-2xl border border-[#16274a] space-y-3">
            <h3 className="text-xs font-bold uppercase tracking-wider text-white">
              Individual AI Module Toggles
            </h3>
            <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-3 gap-2.5">
              {Object.entries(MODULE_LABELS).map(([key, label]) => {
                const enabled = Boolean(modules[key]);
                return (
                  <label
                    key={key}
                    className="flex items-center justify-between gap-2 p-2.5 rounded-xl bg-[#070d1c] border border-[#16274a] cursor-pointer text-xs"
                  >
                    <span className="text-slate-200">{label}</span>
                    <input
                      type="checkbox"
                      checked={enabled}
                      disabled={busy}
                      onChange={(e) =>
                        applyConfigUpdate(
                          { modules: { [key]: e.target.checked } },
                          `${label} ${e.target.checked ? "enabled" : "disabled"}.`
                        )
                      }
                      className="accent-cyan-400 w-4 h-4"
                    />
                  </label>
                );
              })}
            </div>

            <div className="pt-2 border-t border-[#142340] flex flex-wrap gap-4 text-xs">
              <label className="flex items-center gap-2 text-slate-300 cursor-pointer">
                <input
                  type="checkbox"
                  checked={Boolean(config?.motionGating)}
                  disabled={busy}
                  onChange={(e) =>
                    applyConfigUpdate(
                      { motionGating: e.target.checked },
                      `Motion-gating ${e.target.checked ? "enabled" : "disabled"}.`
                    )
                  }
                  className="accent-cyan-400 w-4 h-4"
                />
                Motion-Gated CPU Saver
              </label>

              <label className="flex items-center gap-2 text-slate-300 cursor-pointer">
                <input
                  type="checkbox"
                  checked={Boolean(config?.enableOpticalFlow)}
                  disabled={busy}
                  onChange={(e) =>
                    applyConfigUpdate(
                      { enableOpticalFlow: e.target.checked },
                      `Optical flow ${e.target.checked ? "enabled" : "disabled"}.`
                    )
                  }
                  className="accent-cyan-400 w-4 h-4"
                />
                Farnebäck Optical Flow
              </label>

              <label className="flex items-center gap-2 text-amber-300 cursor-pointer">
                <input
                  type="checkbox"
                  checked={Boolean(config?.experimentalFireHeuristic)}
                  disabled={busy}
                  onChange={(e) =>
                    applyConfigUpdate(
                      { experimentalFireHeuristic: e.target.checked },
                      `Experimental fire/smoke heuristic ${e.target.checked ? "enabled" : "disabled"}.`
                    )
                  }
                  className="accent-amber-400 w-4 h-4"
                />
                Experimental Fire/Smoke Heuristic
              </label>
            </div>
          </div>
        </div>
      )}

      {/* SECTION 2: Uploaded Image / Video Analyzer */}
      {section === "media" && (
        <div className="glass-panel p-5 rounded-2xl border border-[#16274a] space-y-4">
          <div className="flex flex-col sm:flex-row sm:items-center justify-between gap-3">
            <div>
              <h3 className="text-sm font-bold text-white">Upload Image or Video for Multi-Module Analysis</h3>
              <p className="text-xs text-slate-400">
                Runs your enabled modules in an isolated pass (does not alter live camera feeds).
              </p>
            </div>
            <input
              ref={fileInputRef}
              type="file"
              accept=".jpg,.jpeg,.png,.bmp,.webp,.mp4,.avi,.mov,.mkv,.webm"
              onChange={handleMediaUpload}
              className="hidden"
            />
            <button
              type="button"
              disabled={analyzing}
              onClick={() => fileInputRef.current?.click()}
              className="flex items-center gap-2 px-4 py-2 rounded-xl bg-cyan-500/20 border border-cyan-400/50 text-cyan-200 hover:bg-cyan-500/30 disabled:opacity-50 text-xs font-semibold"
            >
              <Upload className="w-4 h-4" />
              {analyzing ? "Analyzing..." : "Choose Image / Video"}
            </button>
          </div>

          {mediaResult && (
            <div className="grid grid-cols-1 lg:grid-cols-12 gap-4 pt-2 border-t border-[#142340]">
              <div className="lg:col-span-7 space-y-2">
                {mediaResult.previewImageBase64 ? (
                  <img
                    src={`data:image/jpeg;base64,${mediaResult.previewImageBase64}`}
                    alt="Annotated analysis preview"
                    className="w-full rounded-xl border border-[#16274a] bg-black"
                  />
                ) : null}
                <p className="text-[11px] font-mono text-slate-400">
                  {mediaResult.filename} · {mediaResult.mediaType.toUpperCase()} ·{" "}
                  {mediaResult.framesAnalyzed} frame(s) · {mediaResult.processingMs} ms
                </p>
              </div>

              <div className="lg:col-span-5 space-y-3 text-xs">
                <div className="p-3 rounded-xl bg-[#070d1c] border border-[#16274a] space-y-1.5 font-mono">
                  <span className="text-[10px] text-cyan-400 uppercase block">Detected Categories</span>
                  {Object.keys(mediaResult.summary?.categoryCounts || {}).length === 0 ? (
                    <span className="text-slate-400">No objects detected above threshold.</span>
                  ) : (
                    Object.entries(mediaResult.summary.categoryCounts).map(([cat, count]) => (
                      <div key={cat} className="flex justify-between">
                        <span className="text-slate-300">{cat}</span>
                        <span className="text-white font-bold">{count}</span>
                      </div>
                    ))
                  )}
                </div>

                <div className="p-3 rounded-xl bg-[#070d1c] border border-[#16274a] space-y-1 font-mono text-[11px]">
                  <span className="text-[10px] text-cyan-400 uppercase block">Crowd / Vehicle / Anomaly</span>
                  <p>Crowd density: {mediaResult.summary?.crowd?.densityLevel || "LOW"} ({mediaResult.summary?.crowd?.count ?? 0})</p>
                  <p>Vehicles active: {mediaResult.summary?.vehicles?.activeCount ?? 0} ({mediaResult.summary?.vehicles?.congestionLevel || "LOW"})</p>
                  <p>Unattended items: {mediaResult.summary?.objects?.unattendedCount ?? 0}</p>
                  <p>Anomalies flagged: {mediaResult.summary?.anomaly?.anomalyCount ?? 0}</p>
                </div>

                {mediaResult.timeline?.length > 0 && (
                  <div className="p-3 rounded-xl bg-[#070d1c] border border-[#16274a] space-y-1.5 max-h-40 overflow-y-auto">
                    <span className="flex items-center gap-1 text-[10px] font-mono text-cyan-400 uppercase">
                      <Clock className="w-3 h-3" /> Video Event Timeline
                    </span>
                    {mediaResult.timeline.map((row) => (
                      <div key={row.frameIndex} className="text-[11px] font-mono text-slate-300">
                        <span className="text-cyan-300">{row.timeSec}s</span> — {row.events.join(", ")}
                      </div>
                    ))}
                  </div>
                )}
              </div>
            </div>
          )}
        </div>
      )}

      {/* SECTION 3: Honest Capability Matrix */}
      {section === "capabilities" && (
        <div className="glass-panel p-4 rounded-2xl border border-[#16274a] space-y-3">
          <p className="text-xs text-slate-400">
            Live runtime status across all 20 requested AI capabilities. No unimplemented or unverified feature is marked complete.
          </p>
          <div className="space-y-2 max-h-[540px] overflow-y-auto pr-1">
            {matrix.map((row) => (
              <div
                key={row.category}
                className="p-3.5 rounded-xl bg-[#070d1c] border border-[#16274a] space-y-2 text-xs"
              >
                <div className="flex flex-wrap items-center justify-between gap-2">
                  <span className="font-bold text-white">{row.category}</span>
                  <span
                    className={`px-2 py-0.5 rounded-full text-[10px] font-mono font-bold border ${
                      STATUS_STYLE[row.status] || STATUS_STYLE.NOT_IMPLEMENTED
                    }`}
                  >
                    {row.status}
                  </span>
                </div>
                {row.implemented?.length > 0 && (
                  <p className="text-[11px] text-emerald-300/90 leading-relaxed">
                    <strong>Working:</strong> {row.implemented.join(" • ")}
                  </p>
                )}
                {row.missing?.length > 0 && (
                  <p className="text-[11px] text-slate-400 leading-relaxed">
                    <strong>Not yet implemented:</strong> {row.missing.join(" • ")}
                  </p>
                )}
              </div>
            ))}
          </div>
        </div>
      )}
    </div>
  );
}

export default AIEngineLabPanel;
