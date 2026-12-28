import React, { useState, useEffect, useRef, useCallback } from "react";
import { streamService } from "../../services/streamService";
import {
  Brain,
  Upload,
  Play,
  Square,
  RefreshCw,
  CheckCircle2,
  AlertTriangle,
  Cpu,
  FolderArchive,
  ShieldAlert,
  Terminal,
} from "lucide-react";

const STATE_BADGE_CLASSES = {
  idle: "bg-slate-500/20 text-slate-300 border-slate-500/30",
  running: "bg-cyan-500/20 text-cyan-300 border-cyan-500/40",
  completed: "bg-emerald-500/20 text-emerald-300 border-emerald-500/40",
  failed: "bg-red-500/20 text-red-300 border-red-500/40",
  stopped: "bg-amber-500/20 text-amber-300 border-amber-500/40",
};

export function ModelTrainingPanel({ onEnvironmentDetected }) {
  const [status, setStatus] = useState(null);
  const [loading, setLoading] = useState(true);
  const [actionBusy, setActionBusy] = useState("");
  const [feedback, setFeedback] = useState(null); // { type: 'ok' | 'error', text }

  const [config, setConfig] = useState({
    baseModel: "yolov8s.pt",
    epochs: 50,
    imgsz: 640,
    batch: 16,
    patience: 15,
    device: "auto",
  });

  const datasetInputRef = useRef(null);
  const weightsInputRef = useRef(null);
  const logEndRef = useRef(null);
  const envReportedRef = useRef(false);

  const fetchStatus = useCallback(
    async (refreshEnv = false) => {
      try {
        const data = await streamService.getTrainingStatus(refreshEnv);
        setStatus(data);
        if (data?.environment && onEnvironmentDetected && (!envReportedRef.current || refreshEnv)) {
          envReportedRef.current = true;
          onEnvironmentDetected(data.environment);
        }
      } catch (err) {
        setFeedback({ type: "error", text: err?.message || "Could not load training status." });
      } finally {
        setLoading(false);
      }
    },
    [onEnvironmentDetected]
  );

  useEffect(() => {
    let active = true;
    streamService
      .getTrainingStatus(false)
      .then((data) => {
        if (!active) return;
        setStatus(data);
        if (data?.environment && onEnvironmentDetected && !envReportedRef.current) {
          envReportedRef.current = true;
          onEnvironmentDetected(data.environment);
        }
      })
      .catch((err) => {
        if (!active) return;
        setFeedback({ type: "error", text: err?.message || "Could not load training status." });
      })
      .finally(() => {
        if (active) setLoading(false);
      });
    return () => {
      active = false;
    };
  }, [onEnvironmentDetected]);

  const isRunning = Boolean(status?.job?.isRunning);

  useEffect(() => {
    if (!isRunning) return undefined;
    const timer = setInterval(() => {
      fetchStatus(false);
    }, 2000);
    return () => clearInterval(timer);
  }, [isRunning, fetchStatus]);

  useEffect(() => {
    if (isRunning && logEndRef.current) {
      logEndRef.current.scrollIntoView({ behavior: "smooth", block: "end" });
    }
  }, [isRunning, status?.job?.logs?.length]);

  const handleDatasetUpload = async (e) => {
    const file = e.target.files?.[0];
    e.target.value = "";
    if (!file) return;
    setActionBusy("dataset");
    setFeedback(null);
    try {
      const res = await streamService.uploadTrainingDataset(file);
      const imp = res?.imported || {};
      setFeedback({
        type: "ok",
        text: `Imported ${imp.images_train ?? 0} train / ${imp.images_val ?? 0} val images.`,
      });
      await fetchStatus(false);
    } catch (err) {
      setFeedback({ type: "error", text: err?.message || "Dataset upload failed." });
    } finally {
      setActionBusy("");
    }
  };

  const handleWeightsUpload = async (e) => {
    const file = e.target.files?.[0];
    e.target.value = "";
    if (!file) return;
    setActionBusy("weights");
    setFeedback(null);
    try {
      const res = await streamService.uploadWeaponWeights(file);
      const wdStatus = res?.weaponDetector?.status || "updated";
      setFeedback({
        type: "ok",
        text: `Weights uploaded and reloaded (detector status: ${wdStatus}).`,
      });
      await fetchStatus(false);
    } catch (err) {
      setFeedback({ type: "error", text: err?.message || "Weights upload failed." });
    } finally {
      setActionBusy("");
    }
  };

  const handleStart = async () => {
    setActionBusy("start");
    setFeedback(null);
    try {
      await streamService.startTraining(config);
      setFeedback({ type: "ok", text: "Training job launched in background." });
      await fetchStatus(false);
    } catch (err) {
      setFeedback({ type: "error", text: err?.message || "Failed to start training." });
    } finally {
      setActionBusy("");
    }
  };

  const handleStop = async () => {
    setActionBusy("stop");
    setFeedback(null);
    try {
      await streamService.stopTraining();
      setFeedback({ type: "ok", text: "Stop signal sent to training job." });
      await fetchStatus(false);
    } catch (err) {
      setFeedback({ type: "error", text: err?.message || "Failed to stop training." });
    } finally {
      setActionBusy("");
    }
  };

  const handleReload = async () => {
    setActionBusy("reload");
    setFeedback(null);
    try {
      const res = await streamService.reloadWeaponModel();
      const wdStatus = res?.weaponDetector?.status || "unknown";
      setFeedback({ type: "ok", text: `Weapon detector reloaded (${wdStatus}).` });
      await fetchStatus(false);
    } catch (err) {
      setFeedback({ type: "error", text: err?.message || "Reload failed." });
    } finally {
      setActionBusy("");
    }
  };

  const env = status?.environment;
  const dataset = status?.dataset;
  const models = status?.models;
  const weapon = status?.weaponDetector;
  const job = status?.job;
  const logs = job?.logs || [];
  const metrics = job?.metrics || {};
  const jobState = job?.state || "idle";
  const baseOptions = models?.baseModels?.length
    ? models.baseModels
    : [{ name: "yolov8s.pt" }, { name: "yolov8n.pt" }];

  return (
    <div className="pt-5 border-t border-[#142340] space-y-4">
      {/* Header */}
      <div className="flex flex-col sm:flex-row sm:items-center justify-between gap-3">
        <div className="flex items-center gap-2">
          <Brain className="w-4 h-4 text-cyan-400" />
          <div>
            <h4 className="text-xs font-bold text-white uppercase tracking-wider">
              Firearm & Weapon Model Training Studio
            </h4>
            <p className="text-[11px] text-slate-400">
              Upload a YOLOv8 dataset ZIP to train locally, or upload a Colab/pretrained{" "}
              <span className="font-mono text-cyan-300">.pt</span> checkpoint to hot-reload live detection.
            </p>
          </div>
        </div>

        <div className="flex items-center gap-2">
          <span
            className={`px-2.5 py-0.5 rounded-full text-[10px] font-mono font-bold border uppercase ${
              STATE_BADGE_CLASSES[jobState] || STATE_BADGE_CLASSES.idle
            }`}
          >
            {jobState}
          </span>
          <button
            type="button"
            onClick={() => fetchStatus(true)}
            disabled={loading}
            className="p-1.5 rounded-lg bg-[#091122] border border-[#172748] text-slate-300 hover:text-cyan-300 hover:border-cyan-500/40 transition"
            title="Refresh hardware & training status"
          >
            <RefreshCw className={`w-3.5 h-3.5 ${loading ? "animate-spin" : ""}`} />
          </button>
        </div>
      </div>

      {/* Feedback Banner */}
      {feedback && (
        <div
          className={`flex items-center gap-2 px-3 py-2 rounded-xl border text-[11px] ${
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

      {/* Status Cards */}
      <div className="grid grid-cols-1 md:grid-cols-3 gap-3">
        {/* Hardware Card */}
        <div className="p-3.5 rounded-xl bg-[#070d1c] border border-[#142546] space-y-2">
          <div className="flex items-center justify-between">
            <span className="flex items-center gap-1.5 text-[10px] font-mono text-slate-400 uppercase">
              <Cpu className="w-3.5 h-3.5 text-cyan-400" /> Compute Device
            </span>
            <span
              className={`px-2 py-0.5 rounded text-[10px] font-mono font-bold ${
                env?.cudaAvailable
                  ? "bg-emerald-500/20 text-emerald-300"
                  : "bg-amber-500/20 text-amber-300"
              }`}
            >
              {env?.cudaAvailable ? "CUDA GPU" : "CPU ONLY"}
            </span>
          </div>
          <p className="text-xs font-mono text-white truncate">
            {env?.cudaAvailable ? env.gpuName : `${env?.cpuThreads ?? "?"} CPU threads`}
          </p>
          <p className="text-[10px] font-mono text-slate-400">
            PyTorch {env?.pytorchVersion || "N/A"} · Ultralytics {env?.ultralyticsVersion || "N/A"}
          </p>
        </div>

        {/* Dataset Card */}
        <div className="p-3.5 rounded-xl bg-[#070d1c] border border-[#142546] space-y-2">
          <div className="flex items-center justify-between">
            <span className="flex items-center gap-1.5 text-[10px] font-mono text-slate-400 uppercase">
              <FolderArchive className="w-3.5 h-3.5 text-cyan-400" /> Dataset Splits
            </span>
            <span
              className={`px-2 py-0.5 rounded text-[10px] font-mono font-bold ${
                dataset?.ready
                  ? "bg-emerald-500/20 text-emerald-300"
                  : "bg-red-500/20 text-red-300"
              }`}
            >
              {dataset?.ready ? "READY" : "MISSING"}
            </span>
          </div>
          <p className="text-xs font-mono text-white">
            Train: {dataset?.trainImages ?? 0} imgs / {dataset?.trainLabels ?? 0} lbls
          </p>
          <p className="text-[10px] font-mono text-slate-400">
            Val: {dataset?.valImages ?? 0} imgs / {dataset?.valLabels ?? 0} lbls
            {dataset?.classes?.length ? ` · ${dataset.classes.length} classes` : ""}
          </p>
          <input
            ref={datasetInputRef}
            type="file"
            accept=".zip"
            onChange={handleDatasetUpload}
            className="hidden"
          />
          <button
            type="button"
            disabled={isRunning || actionBusy === "dataset"}
            onClick={() => datasetInputRef.current?.click()}
            className="w-full flex items-center justify-center gap-1.5 px-2.5 py-1.5 rounded-lg bg-[#0d1a33] border border-cyan-500/30 text-cyan-300 hover:bg-cyan-500/15 disabled:opacity-50 text-[11px] font-medium transition"
          >
            <Upload className="w-3.5 h-3.5" />
            {actionBusy === "dataset" ? "Uploading..." : "Upload Dataset (.zip)"}
          </button>
        </div>

        {/* Active Weapon Detector Card */}
        <div className="p-3.5 rounded-xl bg-[#070d1c] border border-[#142546] space-y-2">
          <div className="flex items-center justify-between">
            <span className="flex items-center gap-1.5 text-[10px] font-mono text-slate-400 uppercase">
              <ShieldAlert className="w-3.5 h-3.5 text-cyan-400" /> Weapon Detector
            </span>
            <span
              className={`px-2 py-0.5 rounded text-[10px] font-mono font-bold ${
                weapon?.customModelLoaded
                  ? "bg-emerald-500/20 text-emerald-300"
                  : "bg-amber-500/20 text-amber-300"
              }`}
            >
              {weapon?.customModelLoaded ? "CUSTOM" : "COCO ONLY"}
            </span>
          </div>
          <p className="text-xs font-mono text-white truncate">
            {models?.customWeaponModel?.exists
              ? `weapons.pt (${models.customWeaponModel.sizeMb} MB)`
              : "No weapons.pt installed"}
          </p>
          <p className="text-[10px] font-mono text-slate-400">
            Firearms: {weapon?.firearmDetectionAvailable ? "ENABLED" : "UNAVAILABLE"}
          </p>
          <input
            ref={weightsInputRef}
            type="file"
            accept=".pt"
            onChange={handleWeightsUpload}
            className="hidden"
          />
          <div className="flex gap-1.5">
            <button
              type="button"
              disabled={isRunning || actionBusy === "weights"}
              onClick={() => weightsInputRef.current?.click()}
              className="flex-1 flex items-center justify-center gap-1 px-2 py-1.5 rounded-lg bg-[#0d1a33] border border-cyan-500/30 text-cyan-300 hover:bg-cyan-500/15 disabled:opacity-50 text-[11px] font-medium transition"
            >
              <Upload className="w-3 h-3" />
              {actionBusy === "weights" ? "..." : "Upload .pt"}
            </button>
            <button
              type="button"
              disabled={isRunning || actionBusy === "reload"}
              onClick={handleReload}
              className="px-2.5 py-1.5 rounded-lg bg-[#0d1a33] border border-[#1d325c] text-slate-300 hover:text-white hover:border-cyan-500/40 disabled:opacity-50 text-[11px] font-medium transition"
              title="Hot-reload weapons.pt into live stream"
            >
              Reload
            </button>
          </div>
        </div>
      </div>

      {/* CPU Warning */}
      {env && !env.cudaAvailable && (
        <div className="flex items-start gap-2 px-3 py-2 rounded-xl bg-amber-500/10 border border-amber-500/30 text-amber-200 text-[11px]">
          <AlertTriangle className="w-4 h-4 text-amber-400 shrink-0 mt-0.5" />
          <span>
            This host is running on <strong>CPU only</strong>. Small test runs work with{" "}
            <span className="font-mono">yolov8n.pt</span> / batch 4–8, or train fast on a free Google Colab T4 GPU and
            upload the resulting <span className="font-mono">weapons.pt</span> right here.
          </span>
        </div>
      )}

      {/* Training Hyperparameters */}
      <div className="p-4 rounded-xl bg-[#070d1c] border border-[#142546] space-y-3">
        <div className="grid grid-cols-2 sm:grid-cols-6 gap-2.5 text-xs">
          <div>
            <label className="block text-[10px] font-mono text-slate-400 mb-1">BASE MODEL</label>
            <select
              value={config.baseModel}
              disabled={isRunning}
              onChange={(e) => setConfig({ ...config, baseModel: e.target.value })}
              className="w-full px-2.5 py-1.5 rounded-lg bg-[#091122] border border-[#172748] text-white font-mono text-[11px]"
            >
              {baseOptions.map((m) => (
                <option key={m.name} value={m.name}>
                  {m.name}
                </option>
              ))}
            </select>
          </div>

          <div>
            <label className="block text-[10px] font-mono text-slate-400 mb-1">EPOCHS</label>
            <input
              type="number"
              min={1}
              max={300}
              disabled={isRunning}
              value={config.epochs}
              onChange={(e) => setConfig({ ...config, epochs: Number(e.target.value) })}
              className="w-full px-2.5 py-1.5 rounded-lg bg-[#091122] border border-[#172748] text-white font-mono text-[11px]"
            />
          </div>

          <div>
            <label className="block text-[10px] font-mono text-slate-400 mb-1">IMGSZ</label>
            <select
              value={config.imgsz}
              disabled={isRunning}
              onChange={(e) => setConfig({ ...config, imgsz: Number(e.target.value) })}
              className="w-full px-2.5 py-1.5 rounded-lg bg-[#091122] border border-[#172748] text-white font-mono text-[11px]"
            >
              {[320, 416, 480, 640, 800].map((sz) => (
                <option key={sz} value={sz}>
                  {sz}px
                </option>
              ))}
            </select>
          </div>

          <div>
            <label className="block text-[10px] font-mono text-slate-400 mb-1">BATCH</label>
            <input
              type="number"
              min={1}
              max={64}
              disabled={isRunning}
              value={config.batch}
              onChange={(e) => setConfig({ ...config, batch: Number(e.target.value) })}
              className="w-full px-2.5 py-1.5 rounded-lg bg-[#091122] border border-[#172748] text-white font-mono text-[11px]"
            />
          </div>

          <div>
            <label className="block text-[10px] font-mono text-slate-400 mb-1">PATIENCE</label>
            <input
              type="number"
              min={1}
              max={100}
              disabled={isRunning}
              value={config.patience}
              onChange={(e) => setConfig({ ...config, patience: Number(e.target.value) })}
              className="w-full px-2.5 py-1.5 rounded-lg bg-[#091122] border border-[#172748] text-white font-mono text-[11px]"
            />
          </div>

          <div>
            <label className="block text-[10px] font-mono text-slate-400 mb-1">DEVICE</label>
            <select
              value={config.device}
              disabled={isRunning}
              onChange={(e) => setConfig({ ...config, device: e.target.value })}
              className="w-full px-2.5 py-1.5 rounded-lg bg-[#091122] border border-[#172748] text-white font-mono text-[11px]"
            >
              <option value="auto">auto</option>
              <option value="cpu">cpu</option>
              <option value="0" disabled={!env?.cudaAvailable}>
                cuda:0 {!env?.cudaAvailable ? "(N/A)" : ""}
              </option>
            </select>
          </div>
        </div>

        <div className="flex flex-wrap items-center justify-between gap-3 pt-1">
          <p className="text-[11px] text-slate-400">
            {!dataset?.ready
              ? dataset?.reason || "Upload a labeled YOLOv8 dataset ZIP to enable training."
              : isRunning
              ? `Epoch ${job.currentEpoch}/${job.totalEpochs} · Elapsed ${job.elapsedSeconds ?? 0}s`
              : dataset?.classes?.length
              ? `Classes: ${dataset.classes.join(", ")}`
              : "Dataset ready to train."}
          </p>

          <div className="flex items-center gap-2">
            {isRunning ? (
              <button
                type="button"
                onClick={handleStop}
                disabled={actionBusy === "stop"}
                className="flex items-center gap-1.5 px-3.5 py-1.5 rounded-lg bg-red-500/20 border border-red-500/40 text-red-300 hover:bg-red-500/30 text-xs font-semibold transition"
              >
                <Square className="w-3.5 h-3.5" />
                {actionBusy === "stop" ? "Stopping..." : "Stop Training"}
              </button>
            ) : (
              <button
                type="button"
                onClick={handleStart}
                disabled={!dataset?.ready || actionBusy === "start"}
                className="flex items-center gap-1.5 px-4 py-1.5 rounded-lg bg-cyan-500/20 border border-cyan-400/50 text-cyan-200 hover:bg-cyan-500/30 disabled:opacity-40 disabled:cursor-not-allowed text-xs font-semibold transition"
              >
                <Play className="w-3.5 h-3.5" />
                {actionBusy === "start" ? "Starting..." : "Start Training"}
              </button>
            )}
          </div>
        </div>

        {/* Progress Bar */}
        {(isRunning || jobState === "completed" || job.currentEpoch > 0) && (
          <div className="space-y-1.5">
            <div className="flex justify-between text-[10px] font-mono text-slate-400">
              <span>PROGRESS</span>
              <span className="text-cyan-300">
                {job.progressPercent ?? 0}% ({job.currentEpoch ?? 0}/{job.totalEpochs ?? 0})
              </span>
            </div>
            <div className="h-2 rounded-full bg-[#091122] overflow-hidden border border-[#172748]">
              <div
                className={`h-full transition-all duration-500 ${
                  jobState === "completed"
                    ? "bg-emerald-400"
                    : jobState === "failed"
                    ? "bg-red-400"
                    : "bg-cyan-400"
                }`}
                style={{ width: `${job.progressPercent ?? 0}%` }}
              />
            </div>
          </div>
        )}

        {/* Validation Metrics */}
        {Object.keys(metrics).length > 0 && (
          <div className="grid grid-cols-2 sm:grid-cols-4 gap-2 pt-1 font-mono">
            <div className="p-2 rounded-lg bg-[#091122] border border-[#172748]">
              <span className="block text-[9px] text-slate-400">mAP@50</span>
              <span className="text-sm font-bold text-emerald-300">{metrics.mAP50 ?? "—"}</span>
            </div>
            <div className="p-2 rounded-lg bg-[#091122] border border-[#172748]">
              <span className="block text-[9px] text-slate-400">mAP@50-95</span>
              <span className="text-sm font-bold text-cyan-300">{metrics.mAP50_95 ?? "—"}</span>
            </div>
            <div className="p-2 rounded-lg bg-[#091122] border border-[#172748]">
              <span className="block text-[9px] text-slate-400">PRECISION</span>
              <span className="text-sm font-bold text-white">{metrics.precision ?? "—"}</span>
            </div>
            <div className="p-2 rounded-lg bg-[#091122] border border-[#172748]">
              <span className="block text-[9px] text-slate-400">RECALL</span>
              <span className="text-sm font-bold text-white">{metrics.recall ?? "—"}</span>
            </div>
          </div>
        )}
      </div>

      {/* Live Console Logs */}
      <div className="rounded-xl bg-[#050914] border border-[#142546] overflow-hidden">
        <div className="flex items-center justify-between px-3 py-1.5 border-b border-[#142546] bg-[#080f1f]">
          <span className="flex items-center gap-1.5 text-[10px] font-mono text-slate-400 uppercase">
            <Terminal className="w-3 h-3 text-cyan-400" /> Training Console
          </span>
          <span className="text-[10px] font-mono text-slate-500">{logs.length} lines</span>
        </div>
        <div className="p-3 h-40 overflow-y-auto font-mono text-[10px] leading-relaxed text-slate-300 space-y-0.5">
          {logs.length === 0 ? (
            <p className="text-slate-500">
              No training logs yet. Upload a YOLOv8 dataset ZIP and click Start Training.
            </p>
          ) : (
            logs.map((line, i) => (
              <div key={`${i}-${line.slice(0, 12)}`} className="whitespace-pre-wrap break-all">
                {line}
              </div>
            ))
          )}
          <div ref={logEndRef} />
        </div>
      </div>
    </div>
  );
}

export default ModelTrainingPanel;
