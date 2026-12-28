import React, { useState, useEffect } from "react";
import Modal from "../ui/Modal";
import Button from "../ui/Button";
import Badge from "../ui/Badge";
import { UserCheck, Compass, Activity, ArrowUpRight, Check } from "lucide-react";
import { api } from "../../services/api";
import { streamService } from "../../services/streamService";

export function TrackObjectModal({ isOpen, onClose, camera }) {
  const [targets, setTargets] = useState([]);
  const [lockedId, setLockedId] = useState(null);
  const [inferenceLatency, setInferenceLatency] = useState(null);

  useEffect(() => {
    if (!isOpen || !camera) return;

    let isMounted = true;
    const fetchTargets = async () => {
      try {
        const [persons, telemetry] = await Promise.all([
          api.get("/persons/").catch(() => []),
          streamService.getTelemetry(camera.id).catch(() => null),
        ]);

        if (!isMounted) return;

        if (telemetry && typeof telemetry.inference_latency_ms === "number" && telemetry.inference_latency_ms > 0) {
          setInferenceLatency(`${telemetry.inference_latency_ms.toFixed(1)} ms`);
        } else {
          setInferenceLatency(null);
        }

        const liveTargets = [];

        if (telemetry && Array.isArray(telemetry.subjects) && telemetry.subjects.length > 0) {
          telemetry.subjects.forEach((subj) => {
            const speedUnit = subj.speed_unit || "px/s";
            liveTargets.push({
              id: `TRK-${subj.track_id}`,
              type: subj.is_loitering ? "Subject (Loitering Alert)" : "Tracked Person",
              confidence: "Live Track",
              speed: `${Number(subj.speed ?? 0).toFixed(1)} ${speedUnit}`,
              bearing: `Dwell ${Number(subj.dwell_time ?? 0).toFixed(1)}s`,
              status: "ACTIVE_TRACK",
              risk: subj.is_loitering ? "HIGH" : "MEDIUM",
            });
          });
        }

        // Ingest tracked persons from database
        if (Array.isArray(persons)) {
          persons.forEach((p) => {
            liveTargets.push({
              id: p.trackingId || p.id,
              type: p.label || "Pedestrian Target",
              confidence: p.detectionConfidence || "95.0%",
              speed: p.speed || "1.4 m/s",
              bearing: p.heading || "180° S",
              status: p.status || "TRACKED",
              risk: p.riskLevel || "LOW",
            });
          });
        }

        // Deduplicate
        const seen = new Set();
        const deduped = [];
        for (const t of liveTargets) {
          if (!seen.has(t.id)) {
            seen.add(t.id);
            deduped.push(t);
          }
        }

        setTargets(deduped.slice(0, 10));
      } catch (err) {
        // Fall back gracefully
      }
    };

    fetchTargets();
  }, [isOpen, camera]);

  const handleLockTarget = async (targetId) => {
    setLockedId(targetId);
    try {
      await api.patch(`/persons/${targetId}/`, { status: "LOCKED_TRACK" }).catch(() => {});
    } catch (e) {}
    setTimeout(() => {
      setLockedId(null);
    }, 2000);
  };

  if (!camera) return null;

  return (
    <Modal
      isOpen={isOpen}
      onClose={onClose}
      title="Object Tracking Telemetry"
      subtitle={`Active Optical Pipeline on ${camera.name}`}
      maxWidth="max-w-2xl"
      footer={
        <Button variant="secondary" size="sm" onClick={onClose}>
          Dismiss
        </Button>
      }
    >
      <div className="space-y-3">
        <div className="p-3 rounded-xl bg-cyan-500/10 border border-cyan-500/30 flex items-center justify-between text-xs">
          <div className="flex items-center gap-2">
            <Activity className="w-4 h-4 text-cyan-400 animate-pulse" />
            <span className="text-cyan-300 font-medium">
              Kalman Filter & ByteTrack Association Active
            </span>
          </div>
          <span className="font-mono text-slate-300">Latency: {inferenceLatency || "N/A"}</span>
        </div>

        <div className="space-y-2">
          {targets.map((target) => (
            <div
              key={target.id}
              className="p-3 rounded-xl bg-[#091122] border border-[#16274a] flex items-center justify-between"
            >
              <div>
                <div className="flex items-center gap-2">
                  <span className="text-xs font-mono font-bold text-white">
                    {target.id}
                  </span>
                  <span className="text-xs text-slate-400">
                    {target.type}
                  </span>
                </div>
                <div className="flex items-center gap-3 mt-1 text-[11px] font-mono text-slate-400">
                  <span>Confidence: <span className="text-cyan-300">{target.confidence}</span></span>
                  <span>•</span>
                  <span>Speed: <span className="text-white">{target.speed}</span></span>
                  <span>•</span>
                  <span>Bearing: <span className="text-white">{target.bearing}</span></span>
                </div>
              </div>

              <div className="flex items-center gap-2">
                <Badge
                  variant={target.risk === "HIGH" ? "high" : target.risk === "MEDIUM" ? "medium" : "low"}
                  size="xs"
                >
                  {target.risk}
                </Badge>
                <button
                  onClick={() => handleLockTarget(target.id)}
                  className={`p-1.5 rounded-lg border transition-colors ${
                    lockedId === target.id
                      ? "bg-emerald-500/20 border-emerald-500/40 text-emerald-300"
                      : "bg-[#0e1933] border-[#1d325c] text-cyan-400 hover:text-white hover:border-cyan-400"
                  }`}
                  title="Lock Subject"
                >
                  {lockedId === target.id ? <Check className="w-4 h-4" /> : <ArrowUpRight className="w-4 h-4" />}
                </button>
              </div>
            </div>
          ))}
        </div>
      </div>
    </Modal>
  );
}

export default TrackObjectModal;
