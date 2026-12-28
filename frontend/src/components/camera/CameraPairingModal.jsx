import React, { useState, useEffect } from "react";
import Modal from "../ui/Modal";
import Button from "../ui/Button";
import { streamService } from "../../services/streamService";
import {
  QrCode,
  Copy,
  Check,
  Smartphone,
  ShieldCheck,
  RefreshCw,
  AlertTriangle,
  XCircle,
} from "lucide-react";

const STATUS_META = {
  pending: { label: "Waiting for device to accept...", color: "text-amber-300 bg-amber-500/15 border-amber-500/40" },
  accepted: { label: "Accepted — requesting camera permission...", color: "text-cyan-300 bg-cyan-500/15 border-cyan-500/40" },
  streaming: { label: "Streaming Live", color: "text-emerald-300 bg-emerald-500/15 border-emerald-500/40" },
  declined: { label: "Request declined by user", color: "text-red-300 bg-red-500/15 border-red-500/40" },
  stopped: { label: "Disconnected", color: "text-slate-300 bg-slate-500/15 border-slate-500/40" },
  expired: { label: "Code expired", color: "text-red-300 bg-red-500/15 border-red-500/40" },
};

export function CameraPairingModal({ isOpen, onClose, cameras = [], defaultCameraId = "CAM-02" }) {
  const [cameraId, setCameraId] = useState(defaultCameraId || "CAM-02");
  const [deviceLabel, setDeviceLabel] = useState("Shop Phone Camera");
  const [requesterName, setRequesterName] = useState("TRINETRA Monitor");
  const [session, setSession] = useState(null);
  const [busy, setBusy] = useState(false);
  const [copied, setCopied] = useState(false);
  const [error, setError] = useState(null);

  const isLocalHttp =
    typeof window !== "undefined" &&
    window.location &&
    window.location.protocol === "http:" &&
    (window.location.hostname === "localhost" || window.location.hostname === "127.0.0.1");

  const activeCode = session?.code || "";
  const activeStatus = session?.status || "";

  useEffect(() => {
    if (!isOpen || !activeCode || ["declined", "stopped", "expired"].includes(activeStatus)) {
      return undefined;
    }
    const timer = setInterval(async () => {
      try {
        const latest = await streamService.getPairingStatus(activeCode);
        setSession((prev) => (prev ? { ...prev, ...latest } : latest));
      } catch {
        // Keep current view if transient network hiccup
      }
    }, 2000);
    return () => clearInterval(timer);
  }, [isOpen, activeCode, activeStatus]);

  const handleGenerate = async () => {
    setBusy(true);
    setError(null);
    setCopied(false);
    try {
      const created = await streamService.createPairingRequest({
        cameraId,
        deviceLabel: deviceLabel.trim() || "Phone / PC Camera",
        requesterName: requesterName.trim() || "TRINETRA Monitor",
      });
      setSession(created);
    } catch (err) {
      setError(err?.message || "Could not create pairing request.");
    } finally {
      setBusy(false);
    }
  };

  const handleCopy = async () => {
    if (!session?.pairUrl) return;
    try {
      await navigator.clipboard.writeText(session.pairUrl);
      setCopied(true);
      setTimeout(() => setCopied(false), 2000);
    } catch {
      setError("Could not copy automatically — select and copy the link manually.");
    }
  };

  const handleRevoke = async () => {
    if (!session?.code) return;
    setBusy(true);
    try {
      await streamService.stopPairingSession(session.code);
      setSession((prev) => (prev ? { ...prev, status: "stopped" } : null));
    } finally {
      setBusy(false);
    }
  };

  const cameraOptions = cameras.length > 0 ? cameras : [{ id: "CAM-02", name: "Main Camera" }];
  const statusInfo = STATUS_META[session?.status] || STATUS_META.pending;
  const qrDataUrl = session?.qrSvg
    ? `data:image/svg+xml;charset=utf-8,${encodeURIComponent(session.qrSvg)}`
    : "";

  return (
    <Modal isOpen={isOpen} onClose={onClose} title="Pair Phone / Other PC Camera (QR Request)" maxWidth="max-w-xl">
      <div className="space-y-4 text-xs">
        <div className="flex items-start gap-2.5 p-3 rounded-xl bg-cyan-950/30 border border-cyan-500/30 text-cyan-200">
          <ShieldCheck className="w-4 h-4 text-cyan-400 shrink-0 mt-0.5" />
          <p className="text-[11px] leading-relaxed">
            Generate a temporary invite QR / 6-digit code. The phone or PC user simply opens it and taps{" "}
            <strong>Accept &amp; Share Camera</strong> — no IP addresses, no RTSP URLs, and no admin password shared.
          </p>
        </div>

        {isLocalHttp && (
          <div className="flex items-start gap-2 p-2.5 rounded-xl bg-amber-500/10 border border-amber-500/30 text-amber-200 text-[11px]">
            <AlertTriangle className="w-4 h-4 text-amber-400 shrink-0 mt-0.5" />
            <span>
              You are on <span className="font-mono">http://localhost</span>. For another phone/PC to open this link and
              allow camera permission, access TRINETRA via your deployed <strong>HTTPS</strong> URL (or a tunnel like
              Cloudflare Tunnel / Tailscale).
            </span>
          </div>
        )}

        {error && (
          <div className="p-2.5 rounded-xl bg-red-500/15 border border-red-500/40 text-red-300 text-[11px]">
            {error}
          </div>
        )}

        {/* Setup Form */}
        {!session || ["declined", "stopped", "expired"].includes(session.status) ? (
          <div className="space-y-3">
            <div className="grid grid-cols-1 sm:grid-cols-2 gap-3">
              <div>
                <label className="block text-slate-400 mb-1">Assign to Camera Slot</label>
                <select
                  value={cameraId}
                  onChange={(e) => setCameraId(e.target.value)}
                  className="w-full px-3 py-2 rounded-xl bg-[#091122] border border-[#172748] text-white font-mono"
                >
                  {cameraOptions.map((c) => (
                    <option key={c.id} value={c.id}>
                      {c.id} — {c.name || "Camera"}
                    </option>
                  ))}
                </select>
              </div>
              <div>
                <label className="block text-slate-400 mb-1">Device Label</label>
                <input
                  type="text"
                  value={deviceLabel}
                  onChange={(e) => setDeviceLabel(e.target.value)}
                  placeholder="e.g. Counter Phone"
                  className="w-full px-3 py-2 rounded-xl bg-[#091122] border border-[#172748] text-white"
                />
              </div>
            </div>

            <div>
              <label className="block text-slate-400 mb-1">Shown on Phone Request Screen ("From")</label>
              <input
                type="text"
                value={requesterName}
                onChange={(e) => setRequesterName(e.target.value)}
                placeholder="e.g. Main Shop Monitor"
                className="w-full px-3 py-2 rounded-xl bg-[#091122] border border-[#172748] text-white"
              />
            </div>

            <Button
              type="button"
              variant="primary"
              onClick={handleGenerate}
              disabled={busy}
              icon={<QrCode className="w-4 h-4" />}
              className="w-full justify-center"
            >
              {busy ? "Generating Request..." : "Generate QR Code & 6-Digit Request"}
            </Button>
          </div>
        ) : (
          <div className="space-y-4">
            <div className="flex flex-col sm:flex-row items-center gap-4 p-4 rounded-2xl bg-[#070d1c] border border-[#16274a]">
              {qrDataUrl && (
                <div className="p-2.5 bg-white rounded-xl shrink-0 shadow-lg">
                  <img src={qrDataUrl} alt={`Pairing QR code ${session.code}`} className="w-40 h-40 block" />
                </div>
              )}

              <div className="space-y-2.5 flex-1 text-center sm:text-left min-w-0">
                <span className={`inline-flex items-center gap-1.5 px-2.5 py-1 rounded-full text-[11px] font-medium border ${statusInfo.color}`}>
                  <Smartphone className="w-3.5 h-3.5" />
                  {statusInfo.label}
                </span>

                <div>
                  <span className="block text-[10px] font-mono text-slate-400 uppercase">6-Digit Pairing Code</span>
                  <span className="text-2xl font-mono font-bold tracking-[0.22em] text-white">
                    {session.code}
                  </span>
                </div>

                <div className="flex items-center gap-2">
                  <input
                    type="text"
                    readOnly
                    value={session.pairUrl || ""}
                    className="flex-1 min-w-0 px-2.5 py-1.5 rounded-lg bg-[#091122] border border-[#172748] text-cyan-300 font-mono text-[10px]"
                  />
                  <button
                    type="button"
                    onClick={handleCopy}
                    className="px-2.5 py-1.5 rounded-lg bg-[#0d1a33] border border-cyan-500/30 text-cyan-200 hover:bg-cyan-500/15 flex items-center gap-1 shrink-0"
                  >
                    {copied ? <Check className="w-3.5 h-3.5 text-emerald-300" /> : <Copy className="w-3.5 h-3.5" />}
                    {copied ? "Copied" : "Copy"}
                  </button>
                </div>

                <p className="text-[11px] text-slate-400 font-mono">
                  Target: <span className="text-white">{session.cameraId}</span>
                  {session.framesReceived > 0 ? ` · ${session.framesReceived} frames received` : ""}
                </p>
              </div>
            </div>

            <div className="flex items-center justify-between gap-2">
              <Button
                type="button"
                variant="outline"
                size="sm"
                onClick={handleGenerate}
                disabled={busy}
                icon={<RefreshCw className="w-3.5 h-3.5" />}
              >
                New Code
              </Button>
              <Button
                type="button"
                variant="outline"
                size="sm"
                onClick={handleRevoke}
                disabled={busy}
                icon={<XCircle className="w-3.5 h-3.5 text-red-400" />}
              >
                Revoke / Disconnect
              </Button>
            </div>
          </div>
        )}
      </div>
    </Modal>
  );
}

export default CameraPairingModal;
