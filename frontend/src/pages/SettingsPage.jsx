import React, { useState, useEffect } from "react";
import Tabs from "../components/ui/Tabs";
import Button from "../components/ui/Button";
import Badge from "../components/ui/Badge";
import DeviceCameraModal from "../components/camera/DeviceCameraModal";
import CameraPairingModal from "../components/camera/CameraPairingModal";
import ModelTrainingPanel from "../components/settings/ModelTrainingPanel";
import { cameraService } from "../services/cameraService";
import { streamService } from "../services/streamService";
import { api } from "../services/api";
import {
  User,
  Video,
  Bell,
  Sliders,
  Palette,
  Shield,
  Save,
  CheckCircle,
  Cpu,
  RefreshCw,
  PlusCircle,
  Camera,
  MapPin,
  Tag,
  Layers,
  Database,
  Power,
  Trash2,
  QrCode,
} from "lucide-react";

export function SettingsPage() {
  const [activeTab, setActiveTab] = useState("profile");
  const [saveSuccess, setSaveSuccess] = useState(false);
  const [cameraAddedSuccess, setCameraAddedSuccess] = useState(false);
  const [cameraList, setCameraList] = useState([]);
  const [dbStatus, setDbStatus] = useState(null);
  const [isDeviceCameraModalOpen, setIsDeviceCameraModalOpen] = useState(false);
  const [isPairingModalOpen, setIsPairingModalOpen] = useState(false);

  // New Camera Form State
  const [newCamera, setNewCamera] = useState({
    name: "",
    camNumber: "",
    location: "",
    type: "cctv", // "cctv", "webcam", "ptz", "thermal", "dome"
    zone: "Default Perimeter",
    streamUrl: "",
    previewType: "traffic",
  });

  // Settings local state (declared before useEffect that hydrates them)
  const [profile, setProfile] = useState({
    name: "Piyush Yadav",
    role: "Administrator",
    email: "piyush01yadav08@trinetra.ai",
    badgeNumber: "ADM-0881",
    department: "AI Surveillance & Threat Intelligence",
  });

  const [cameraSettings, setCameraSettings] = useState({
    defaultResolution: "1080p",
    defaultFps: "30",
    streamProtocol: "RTSP-WebRTC",
    motionSensitivity: 75,
    autoReconnection: true,
  });

  const [alertPreferences, setAlertPreferences] = useState({
    criticalRiskThreshold: 85,
    highRiskThreshold: 70,
    audioAlerts: true,
    autoEscalateCritical: true,
    requireOperatorAck: true,
  });

  const [loiteringSettings, setLoiteringSettings] = useState({
    enabled: false,
    timeThreshold: 30,
    distanceThreshold: 60,
  });
  const [loiteringSavedMsg, setLoiteringSavedMsg] = useState("");

  const [alertToggleDefs, setAlertToggleDefs] = useState([]);
  const [alertToggles, setAlertToggles] = useState({
    weapon: true,
    fight: true,
    crowd_panic: true,
    restricted_area: true,
    aggression: true,
    fall: true,
    pursuit: true,
    running: true,
    loitering: false,
  });
  const [togglesSavedMsg, setTogglesSavedMsg] = useState("");

  const [notifications, setNotifications] = useState({
    desktopPush: true,
    emailDigest: true,
    smsEmergencyAlerts: false,
    soundVolume: 60,
  });

  const [systemSettings, setSystemSettings] = useState({
    yoloModel: "yolov8s.pt",
    trackerBackend: "ByteTrack-Kalman",
    retentionDays: 30,
    inferenceDevice: "Detecting...",
    hardwareDecoding: true,
  });

  const [appearance, setAppearance] = useState({
    accentColor: "cyan",
    showHudOverlays: true,
    scanlinesEffect: true,
    highContrastMode: false,
  });

  useEffect(() => {
    cameraService.getAll().then((list) => {
      if (list) setCameraList(list);
    });
    const unsub = cameraService.subscribe((list) => setCameraList(list));

    // Load persisted settings from database
    api.get("/settings/").then((saved) => {
      if (saved && typeof saved === "object") {
        if (saved.profile) setProfile((p) => ({ ...p, ...saved.profile }));
        if (saved.cameraSettings) setCameraSettings((c) => ({ ...c, ...saved.cameraSettings }));
        if (saved.alertPreferences) setAlertPreferences((a) => ({ ...a, ...saved.alertPreferences }));
        if (saved.loiteringSettings) setLoiteringSettings((l) => ({ ...l, ...saved.loiteringSettings }));
        if (saved.notifications) setNotifications((n) => ({ ...n, ...saved.notifications }));
        if (saved.systemSettings) setSystemSettings((s) => ({ ...s, ...saved.systemSettings }));
        if (saved.appearance) setAppearance((ap) => ({ ...ap, ...saved.appearance }));
      }
    }).catch(() => {});

    // Fetch live per-behavior ON/OFF alert toggles
    streamService.getAlertToggles().then((res) => {
      if (res && typeof res === "object") {
        if (res.toggles) setAlertToggles((prev) => ({ ...prev, ...res.toggles }));
        if (Array.isArray(res.definitions)) setAlertToggleDefs(res.definitions);
      }
    }).catch(() => {});

    // Fetch live loitering alert rule state from AI engine
    streamService.getLoiteringSettings().then((ls) => {
      if (ls && typeof ls === "object") {
        setLoiteringSettings((prev) => ({
          enabled: typeof ls.enabled === "boolean" ? ls.enabled : prev.enabled,
          timeThreshold: typeof ls.timeThreshold === "number" ? ls.timeThreshold : prev.timeThreshold,
          distanceThreshold: typeof ls.distanceThreshold === "number" ? ls.distanceThreshold : prev.distanceThreshold,
        }));
      }
    }).catch(() => {});

    // Fetch database connection health
    api.get("/db/status").then((status) => {
      if (status) setDbStatus(status);
    }).catch(() => {});

    return unsub;
  }, []);


  const handleAddCamera = async (e) => {
    e.preventDefault();
    if (!newCamera.camNumber.trim() && !newCamera.location.trim()) return;

    const formattedCamId = newCamera.camNumber.trim().toUpperCase().startsWith("CAM-")
      ? newCamera.camNumber.trim().toUpperCase()
      : `CAM-${newCamera.camNumber.trim().padStart(2, "0")}`;

    const newCamPayload = {
      id: formattedCamId,
      name: newCamera.name.trim() || `Cam ${newCamera.camNumber.trim()} - ${newCamera.location.trim()}`,
      shortName: newCamera.name.trim() || newCamera.location.trim(),
      location: newCamera.location.trim() || "Perimeter Corridor",
      type: newCamera.type === "webcam" ? "Direct Webcam Input" : newCamera.type === "cctv" ? "High-Speed CCTV Fixed" : newCamera.type.toUpperCase(),
      cameraCategory: newCamera.type, // "cctv", "webcam", etc.
      zone: newCamera.zone || "Perimeter",
      streamUrl: (newCamera.streamUrl || "").trim(),
      aiEnabled: true,
      previewType: newCamera.previewType || (newCamera.type === "cctv" ? "gate" : "hallway"),
      status: "NORMAL",
      isLive: true,
      fps: 30,
      resolution: "1920 x 1080",
    };

    await cameraService.addCamera(newCamPayload);
    setCameraAddedSuccess(true);
    setTimeout(() => setCameraAddedSuccess(false), 3000);

    // Reset form
    setNewCamera({
      name: "",
      camNumber: "",
      location: "",
      type: "cctv",
      zone: "Default Perimeter",
      streamUrl: "",
      previewType: "traffic",
    });
  };

  const handleSave = async (e) => {
    e.preventDefault();
    try {
      await Promise.all([
        api.post("/settings/profile", profile),
        api.post("/settings/cameraSettings", cameraSettings),
        api.post("/settings/alertPreferences", alertPreferences),
        streamService.updateAlertToggles(alertToggles),
        streamService.updateLoiteringSettings(
          loiteringSettings.distanceThreshold,
          loiteringSettings.timeThreshold,
          alertToggles.loitering
        ),
        api.post("/settings/notifications", notifications),
        api.post("/settings/systemSettings", systemSettings),
        api.post("/settings/appearance", appearance),
      ]);
    } catch (err) {
      console.warn("Failed to persist settings to database:", err);
    }
    setSaveSuccess(true);
    setTimeout(() => setSaveSuccess(false), 2500);
  };


  const tabs = [
    { id: "profile", label: "Profile", icon: <User className="w-3.5 h-3.5" /> },
    { id: "camera", label: "Camera Feeds", icon: <Video className="w-3.5 h-3.5" /> },
    { id: "alerts", label: "Alert Triggers", icon: <Bell className="w-3.5 h-3.5" /> },
    { id: "notifications", label: "Notifications", icon: <Shield className="w-3.5 h-3.5" /> },
    { id: "system", label: "AI Models & System", icon: <Cpu className="w-3.5 h-3.5" /> },
    { id: "appearance", label: "Appearance", icon: <Palette className="w-3.5 h-3.5" /> },
  ];

  return (
    <div className="space-y-6 max-w-5xl">
      {/* Header */}
      <div className="flex flex-col sm:flex-row items-start sm:items-center justify-between gap-4 pb-2 border-b border-[#14223d]">
        <div>
          <div className="flex items-center gap-2">
            <h1 className="text-xl font-bold tracking-wide text-white">
              System Settings & Preferences
            </h1>
            <span className="px-2 py-0.5 rounded-full text-[10px] font-mono font-bold bg-cyan-500/20 text-cyan-300 border border-cyan-500/40">
              OPERATOR CONFIG
            </span>
          </div>
          <p className="text-xs text-slate-400 mt-0.5">
            Configure node optical streams, detection thresholds, credentials, and notification channels
          </p>
        </div>

        {saveSuccess && (
          <div className="flex items-center gap-2 px-3 py-1.5 rounded-xl bg-emerald-500/20 border border-emerald-500/40 text-emerald-300 text-xs font-medium animate-in fade-in">
            <CheckCircle className="w-4 h-4" />
            <span>Preferences Saved Successfully</span>
          </div>
        )}
      </div>

      {/* Settings Navigation Tabs */}
      <Tabs tabs={tabs} activeTab={activeTab} onChange={setActiveTab} />

      {/* Main Settings Form Container */}
      <form onSubmit={handleSave} className="glass-panel p-6 rounded-2xl border border-[#16274a] shadow-xl space-y-6">
        {/* Profile Tab */}
        {activeTab === "profile" && (
          <div className="space-y-4">
            <h3 className="text-sm font-bold text-white uppercase tracking-wider">
              Operator Identification & Security Credentials
            </h3>

            <div className="grid grid-cols-1 sm:grid-cols-2 gap-4 text-xs">
              <div>
                <label className="block text-slate-400 font-medium mb-1">Full Name</label>
                <input
                  type="text"
                  value={profile.name}
                  onChange={(e) => setProfile({ ...profile, name: e.target.value })}
                  className="w-full px-3 py-2 rounded-xl bg-[#091122] border border-[#172748] text-white focus:outline-none focus:border-cyan-400 font-medium"
                />
              </div>

              <div>
                <label className="block text-slate-400 font-medium mb-1">Operator Role</label>
                <input
                  type="text"
                  value={profile.role}
                  disabled
                  className="w-full px-3 py-2 rounded-xl bg-[#060a14] border border-[#142035] text-slate-400 cursor-not-allowed font-mono"
                />
              </div>

              <div>
                <label className="block text-slate-400 font-medium mb-1">Email Dispatch Address</label>
                <input
                  type="email"
                  value={profile.email}
                  onChange={(e) => setProfile({ ...profile, email: e.target.value })}
                  className="w-full px-3 py-2 rounded-xl bg-[#091122] border border-[#172748] text-white focus:outline-none focus:border-cyan-400"
                />
              </div>

              <div>
                <label className="block text-slate-400 font-medium mb-1">Security Badge Number</label>
                <input
                  type="text"
                  value={profile.badgeNumber}
                  disabled
                  className="w-full px-3 py-2 rounded-xl bg-[#060a14] border border-[#142035] text-slate-400 font-mono"
                />
              </div>
            </div>
          </div>
        )}

        {/* Camera Feeds Tab */}
        {activeTab === "camera" && (
          <div className="space-y-4 text-xs">
            <h3 className="text-sm font-bold text-white uppercase tracking-wider">
              Camera Stream & Video Processing Options
            </h3>

            {/* Existing Camera Options */}
            <div className="grid grid-cols-1 sm:grid-cols-2 gap-4">
              <div>
                <label className="block text-slate-400 font-medium mb-1">Default Ingestion Resolution</label>
                <select
                  value={cameraSettings.defaultResolution}
                  onChange={(e) => setCameraSettings({ ...cameraSettings, defaultResolution: e.target.value })}
                  className="w-full px-3 py-2 rounded-xl bg-[#091122] border border-[#172748] text-white focus:outline-none focus:border-cyan-400"
                >
                  <option value="720p">1280 x 720 (HD - High Framerate)</option>
                  <option value="1080p">1920 x 1080 (Full HD - Recommended)</option>
                  <option value="4k">3840 x 2160 (4K Ultra HD)</option>
                </select>
              </div>

              <div>
                <label className="block text-slate-400 font-medium mb-1">Default FPS Target</label>
                <select
                  value={cameraSettings.defaultFps}
                  onChange={(e) => setCameraSettings({ ...cameraSettings, defaultFps: e.target.value })}
                  className="w-full px-3 py-2 rounded-xl bg-[#091122] border border-[#172748] text-white focus:outline-none focus:border-cyan-400"
                >
                  <option value="15">15 FPS (Low Bandwidth)</option>
                  <option value="25">25 FPS (PAL Standard)</option>
                  <option value="30">30 FPS (Fluid Surveillance)</option>
                </select>
              </div>

              <div className="sm:col-span-2">
                <label className="block text-slate-400 font-medium mb-1">
                  Optical Motion Sensitivity: <span className="text-cyan-400 font-mono">{cameraSettings.motionSensitivity}%</span>
                </label>
                <input
                  type="range"
                  min="30"
                  max="100"
                  value={cameraSettings.motionSensitivity}
                  onChange={(e) => setCameraSettings({ ...cameraSettings, motionSensitivity: Number(e.target.value) })}
                  className="w-full accent-cyan-400 cursor-pointer"
                />
              </div>
            </div>

            {/* ADD NEW CAMERA SECTION */}
            <div className="pt-6 border-t border-[#142340] space-y-4">
              <div className="flex items-center justify-between">
                <div className="flex items-center gap-2">
                  <PlusCircle className="w-4 h-4 text-cyan-400" />
                  <h4 className="text-sm font-bold text-white uppercase tracking-wider">
                    Add New Surveillance Camera
                  </h4>
                </div>
                <div className="flex items-center gap-2">
                  <Button
                    type="button"
                    variant="outline"
                    size="sm"
                    onClick={() => setIsDeviceCameraModalOpen(true)}
                    icon={<Camera className="w-3.5 h-3.5" />}
                  >
                    Connect PC / Mobile Camera
                  </Button>
                  <Button
                    type="button"
                    variant="outline"
                    size="sm"
                    onClick={() => setIsPairingModalOpen(true)}
                    icon={<QrCode className="w-3.5 h-3.5" />}
                  >
                    Pair via QR
                  </Button>
                  {cameraAddedSuccess && (
                    <span className="px-2.5 py-1 rounded-full text-[10px] font-mono font-semibold bg-emerald-500/20 text-emerald-300 border border-emerald-500/40 flex items-center gap-1.5 animate-in fade-in">
                      <CheckCircle className="w-3 h-3" />
                      New Camera Added to System
                    </span>
                  )}
                </div>
              </div>

              <div className="p-4 rounded-xl bg-[#070d1a] border border-cyan-500/20 space-y-4">
                <div className="grid grid-cols-1 sm:grid-cols-3 gap-3">
                  <div>
                    <label className="block text-slate-300 font-medium mb-1 flex items-center gap-1">
                      <Tag className="w-3 h-3 text-cyan-400" />
                      <span>Camera Number / ID *</span>
                    </label>
                    <input
                      type="text"
                      placeholder="e.g. 15 or CAM-15"
                      value={newCamera.camNumber}
                      onChange={(e) => setNewCamera({ ...newCamera, camNumber: e.target.value })}
                      className="w-full px-3 py-2 rounded-xl bg-[#091122] border border-[#172748] text-white focus:outline-none focus:border-cyan-400 font-mono"
                    />
                  </div>

                  <div>
                    <label className="block text-slate-300 font-medium mb-1 flex items-center gap-1">
                      <MapPin className="w-3 h-3 text-cyan-400" />
                      <span>Camera Location *</span>
                    </label>
                    <input
                      type="text"
                      placeholder="e.g. North Gate Parking"
                      value={newCamera.location}
                      onChange={(e) => setNewCamera({ ...newCamera, location: e.target.value })}
                      className="w-full px-3 py-2 rounded-xl bg-[#091122] border border-[#172748] text-white focus:outline-none focus:border-cyan-400"
                    />
                  </div>

                  <div>
                    <label className="block text-slate-300 font-medium mb-1 flex items-center gap-1">
                      <Camera className="w-3 h-3 text-cyan-400" />
                      <span>Camera Type *</span>
                    </label>
                    <select
                      value={newCamera.type}
                      onChange={(e) => setNewCamera({ ...newCamera, type: e.target.value })}
                      className="w-full px-3 py-2 rounded-xl bg-[#091122] border border-[#172748] text-white focus:outline-none focus:border-cyan-400"
                    >
                      <option value="cctv">CCTV (Fixed IP / RTSP)</option>
                      <option value="webcam">Webcam (USB / DirectShow)</option>
                      <option value="ptz">PTZ High-Speed Optical</option>
                      <option value="thermal">Thermal IR Surveillance</option>
                      <option value="dome">Indoor 360° Dome</option>
                    </select>
                  </div>
                </div>

                <div className="grid grid-cols-1 sm:grid-cols-2 gap-3">
                  <div>
                    <label className="block text-slate-400 font-medium mb-1">Custom Camera Name (Optional)</label>
                    <input
                      type="text"
                      placeholder="e.g. Cam 15 - North Parking"
                      value={newCamera.name}
                      onChange={(e) => setNewCamera({ ...newCamera, name: e.target.value })}
                      className="w-full px-3 py-2 rounded-xl bg-[#091122] border border-[#172748] text-white focus:outline-none focus:border-cyan-400"
                    />
                  </div>

                  <div>
                    <label className="block text-slate-400 font-medium mb-1">Zone / Sector</label>
                    <input
                      type="text"
                      placeholder="e.g. Sector 7 Perimeter"
                      value={newCamera.zone}
                      onChange={(e) => setNewCamera({ ...newCamera, zone: e.target.value })}
                      className="w-full px-3 py-2 rounded-xl bg-[#091122] border border-[#172748] text-white focus:outline-none focus:border-cyan-400"
                    />
                  </div>
                </div>

                <div>
                  <label className="block text-slate-400 font-medium mb-1">
                    Stream Source URL (RTSP / HTTP / Device Index)
                  </label>
                  <input
                    type="text"
                    placeholder="e.g. rtsp://user:pass@ip:554/stream1 or 0"
                    value={newCamera.streamUrl}
                    onChange={(e) => setNewCamera({ ...newCamera, streamUrl: e.target.value })}
                    className="w-full px-3 py-2 rounded-xl bg-[#091122] border border-[#172748] text-white font-mono text-[11px] focus:outline-none focus:border-cyan-400"
                  />
                </div>

                <div className="flex items-center justify-end pt-1">
                  <Button
                    type="button"
                    onClick={handleAddCamera}
                    variant="primary"
                    size="sm"
                    icon={<PlusCircle className="w-3.5 h-3.5" />}
                  >
                    Add Camera Feed
                  </Button>
                </div>
              </div>
            </div>

            {/* REGISTERED CAMERAS DIRECTORY */}
            <div className="pt-4 border-t border-[#142340] space-y-3">
              <div className="flex items-center justify-between">
                <span className="font-semibold text-slate-300">
                  Registered Camera Nodes ({cameraList.length})
                </span>
                <span className="text-[10px] font-mono text-cyan-400">
                  {cameraList.filter((c) => c.status !== "OFFLINE").length} Active Online
                </span>
              </div>

              <div className="max-h-52 overflow-y-auto space-y-2 pr-1">
                {cameraList.slice(0, 15).map((cam) => (
                  <div
                    key={cam.id}
                    className="flex items-center justify-between p-2.5 rounded-xl bg-[#070c18] border border-slate-800/80 text-[11px]"
                  >
                    <div className="flex items-center gap-2.5">
                      <span
                        className={`w-2 h-2 rounded-full ${
                          cam.status === "ALERT"
                            ? "bg-red-400 animate-pulse"
                            : cam.status === "WARNING"
                            ? "bg-amber-400"
                            : cam.status === "OFFLINE"
                            ? "bg-slate-500"
                            : "bg-emerald-400"
                        }`}
                      />
                      <span className="font-mono font-bold text-white">{cam.id}</span>
                      <span className="text-slate-300">{cam.name || cam.shortName}</span>
                      <span className="text-slate-500">•</span>
                      <span className="text-slate-400">{cam.location}</span>
                    </div>

                    <div className="flex items-center gap-2">
                      <span className="px-2 py-0.5 rounded bg-black/50 text-[10px] font-mono text-cyan-300 border border-white/10">
                        {cam.type || "CCTV"}
                      </span>
                      <button
                        type="button"
                        onClick={async () => {
                          const newStatus = cam.status === "OFFLINE" ? "NORMAL" : "OFFLINE";
                          await cameraService.updateCamera(cam.id, {
                            status: newStatus,
                            is_live: newStatus !== "OFFLINE",
                          });
                        }}
                        className={`px-2 py-0.5 rounded text-[10px] font-mono font-semibold transition-colors flex items-center gap-1 ${
                          cam.status === "OFFLINE"
                            ? "bg-slate-800 text-slate-400 hover:text-white"
                            : "bg-emerald-500/20 text-emerald-300 border border-emerald-500/40 hover:bg-emerald-500/30"
                        }`}
                        title={cam.status === "OFFLINE" ? "Activate Feed" : "Deactivate Feed"}
                      >
                        <Power className="w-2.5 h-2.5" />
                        <span>{cam.status}</span>
                      </button>
                      <button
                        type="button"
                        onClick={async () => {
                          if (window.confirm(`Decommission camera node ${cam.id}?`)) {
                            await cameraService.deleteCamera(cam.id);
                          }
                        }}
                        className="p-1 text-slate-500 hover:text-red-400 transition-colors"
                        title="Decommission Camera"
                      >
                        <Trash2 className="w-3 h-3" />
                      </button>
                    </div>
                  </div>
                ))}
              </div>
            </div>
          </div>
        )}

        {/* Alert Triggers Tab */}
        {activeTab === "alerts" && (
          <div className="space-y-4 text-xs">
            <h3 className="text-sm font-bold text-white uppercase tracking-wider">
              AI Risk Thresholds & Escalation Policies
            </h3>

            <div className="grid grid-cols-1 sm:grid-cols-2 gap-4">
              <div>
                <label className="block text-slate-400 font-medium mb-1">
                  Critical Alert Minimum Risk Score: <span className="text-red-400 font-mono font-bold">{alertPreferences.criticalRiskThreshold}</span>
                </label>
                <input
                  type="range"
                  min="75"
                  max="95"
                  value={alertPreferences.criticalRiskThreshold}
                  onChange={(e) => setAlertPreferences({ ...alertPreferences, criticalRiskThreshold: Number(e.target.value) })}
                  className="w-full accent-red-400 cursor-pointer"
                />
              </div>

              <div>
                <label className="block text-slate-400 font-medium mb-1">
                  High Alert Minimum Risk Score: <span className="text-orange-400 font-mono font-bold">{alertPreferences.highRiskThreshold}</span>
                </label>
                <input
                  type="range"
                  min="55"
                  max="74"
                  value={alertPreferences.highRiskThreshold}
                  onChange={(e) => setAlertPreferences({ ...alertPreferences, highRiskThreshold: Number(e.target.value) })}
                  className="w-full accent-orange-400 cursor-pointer"
                />
              </div>
            </div>

            {/* ALL-BEHAVIOR ON/OFF ALERT TOGGLES */}
            <div className="p-4 rounded-xl bg-[#070d1c] border border-[#16274a] space-y-3">
              <div className="flex flex-col sm:flex-row sm:items-center justify-between gap-2">
                <div>
                  <h4 className="text-xs font-bold text-white uppercase tracking-wider">
                    Behavior Alert Toggles (ON / OFF)
                  </h4>
                  <p className="text-[11px] text-slate-400">
                    Turn individual alert types on or off globally across all cameras. Disabled alerts are never saved to the database or pushed over WebSocket.
                  </p>
                </div>
                <div className="flex items-center gap-1.5 shrink-0">
                  <span className="px-2 py-0.5 rounded-full text-[10px] font-mono bg-cyan-500/15 text-cyan-300 border border-cyan-500/30">
                    {Object.values(alertToggles).filter(Boolean).length} / {Object.keys(alertToggles).length} ON
                  </span>
                  <button
                    type="button"
                    onClick={() => {
                      const next = Object.fromEntries(Object.keys(alertToggles).map((k) => [k, true]));
                      setAlertToggles(next);
                      setLoiteringSettings((l) => ({ ...l, enabled: true }));
                    }}
                    className="px-2 py-1 rounded-lg bg-[#091122] border border-[#172748] text-[10px] text-emerald-300 hover:border-emerald-500/40"
                  >
                    All On
                  </button>
                  <button
                    type="button"
                    onClick={() => {
                      const next = Object.fromEntries(Object.keys(alertToggles).map((k) => [k, false]));
                      setAlertToggles(next);
                      setLoiteringSettings((l) => ({ ...l, enabled: false }));
                    }}
                    className="px-2 py-1 rounded-lg bg-[#091122] border border-[#172748] text-[10px] text-slate-300 hover:border-red-500/40"
                  >
                    All Off
                  </button>
                </div>
              </div>

              <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-3 gap-2.5">
                {(alertToggleDefs.length > 0
                  ? alertToggleDefs
                  : [
                      { key: "weapon", label: "Weapon Detected", severity: "CRITICAL", description: "COCO weapons & custom firearms" },
                      { key: "fight", label: "Fight / Altercation Detected", severity: "CRITICAL", description: "Sustained contact & agitation" },
                      { key: "crowd_panic", label: "Crowd Panic Pattern", severity: "CRITICAL", description: "3+ subjects sprinting together" },
                      { key: "restricted_area", label: "Restricted Area Violation", severity: "CRITICAL", description: "Zone entry or tripwire crossing" },
                      { key: "aggression", label: "Aggressive Interaction", severity: "HIGH", description: "Rapid closing convergence" },
                      { key: "fall", label: "Fall / Collapse Detected", severity: "HIGH", description: "Horizontal collapse >= 1.5s" },
                      { key: "pursuit", label: "Pursuit / Chase Detection", severity: "HIGH", description: "Aligned high-speed chase" },
                      { key: "running", label: "Running / Sprinting Detected", severity: "MEDIUM", description: "Sustained running velocity" },
                      { key: "loitering", label: "Loitering Pattern Confirmed", severity: "HIGH", description: "Custom dwell time threshold" },
                    ]
                ).map((item) => {
                  const isOn = Boolean(alertToggles[item.key]);
                  const sevClass =
                    item.severity === "CRITICAL"
                      ? "bg-red-500/20 text-red-300 border-red-500/30"
                      : item.severity === "HIGH"
                      ? "bg-orange-500/20 text-orange-300 border-orange-500/30"
                      : "bg-amber-500/20 text-amber-300 border-amber-500/30";
                  return (
                    <label
                      key={item.key}
                      className={`flex items-start justify-between gap-2.5 p-3 rounded-xl border cursor-pointer transition ${
                        isOn
                          ? "bg-[#0a1428] border-cyan-500/40"
                          : "bg-[#060b16] border-[#132038] opacity-70"
                      }`}
                    >
                      <div className="space-y-1 min-w-0">
                        <div className="flex flex-wrap items-center gap-1.5">
                          <span className="font-semibold text-white text-[11px] leading-tight">
                            {item.label}
                          </span>
                          <span className={`px-1.5 py-0.5 rounded text-[9px] font-mono font-bold border ${sevClass}`}>
                            {item.severity}
                          </span>
                        </div>
                        <p className="text-[10px] text-slate-400 leading-snug">{item.description}</p>
                      </div>
                      <input
                        type="checkbox"
                        checked={isOn}
                        onChange={(e) => {
                          const checked = e.target.checked;
                          setAlertToggles((prev) => ({ ...prev, [item.key]: checked }));
                          if (item.key === "loitering") {
                            setLoiteringSettings((l) => ({ ...l, enabled: checked }));
                          }
                        }}
                        className="accent-cyan-400 w-4 h-4 mt-0.5 shrink-0"
                      />
                    </label>
                  );
                })}
              </div>

              <div className="flex items-center justify-between gap-2 pt-1">
                <span className="text-[11px] font-mono text-emerald-300">{togglesSavedMsg}</span>
                <button
                  type="button"
                  onClick={async () => {
                    const res = await streamService.updateAlertToggles(alertToggles);
                    if (res && res.toggles) {
                      setAlertToggles((prev) => ({ ...prev, ...res.toggles }));
                      setLoiteringSettings((l) => ({ ...l, enabled: Boolean(res.toggles.loitering) }));
                      const onCount = Object.values(res.toggles).filter(Boolean).length;
                      setTogglesSavedMsg(`Saved: ${onCount} / ${Object.keys(res.toggles).length} alerts enabled`);
                      setTimeout(() => setTogglesSavedMsg(""), 3000);
                    }
                  }}
                  className="px-3.5 py-1.5 rounded-lg bg-cyan-500/20 border border-cyan-400/50 text-cyan-200 hover:bg-cyan-500/30 text-xs font-semibold transition"
                >
                  Apply Alert Toggles
                </button>
              </div>
            </div>

            {/* LOITERING ALERT TIMER CONTROL */}
            <div className="p-4 rounded-xl bg-[#070d1c] border border-cyan-500/30 space-y-4">
              <div className="flex flex-col sm:flex-row sm:items-center justify-between gap-2">
                <div>
                  <h4 className="text-xs font-bold text-white uppercase tracking-wider">
                    Loitering Alert Rules
                  </h4>
                  <p className="text-[11px] text-slate-400">
                    Disabled by default so no unwanted loitering alerts fire. Enable and choose the exact duration a person must stay in one spot before triggering an alert.
                  </p>
                </div>
                <span
                  className={`px-2.5 py-1 rounded-full text-[10px] font-mono font-bold border shrink-0 ${
                    loiteringSettings.enabled
                      ? "bg-amber-500/20 text-amber-300 border-amber-500/40"
                      : "bg-emerald-500/20 text-emerald-300 border-emerald-500/40"
                  }`}
                >
                  {loiteringSettings.enabled
                    ? `ACTIVE (${loiteringSettings.timeThreshold}s)`
                    : "OFF — NO ALERTS"}
                </span>
              </div>

              <label className="flex items-center gap-3 p-3 rounded-xl bg-[#091122] border border-[#16274a] cursor-pointer">
                <input
                  type="checkbox"
                  checked={loiteringSettings.enabled}
                  onChange={(e) => {
                    const checked = e.target.checked;
                    setLoiteringSettings({ ...loiteringSettings, enabled: checked });
                    setAlertToggles((prev) => ({ ...prev, loitering: checked }));
                  }}
                  className="accent-cyan-400 w-4 h-4 rounded"
                />
                <div>
                  <p className="font-semibold text-white">Enable Loitering Alerts</p>
                  <p className="text-slate-400 text-[11px]">
                    When unchecked, zero loitering alerts are generated across all cameras.
                  </p>
                </div>
              </label>

              <div className={`grid grid-cols-1 sm:grid-cols-2 gap-4 ${loiteringSettings.enabled ? "" : "opacity-60"}`}>
                <div className="space-y-2">
                  <label className="block text-slate-300 font-medium">
                    Alert After Staying Still For:{" "}
                    <span className="text-cyan-300 font-mono font-bold">
                      {loiteringSettings.timeThreshold} seconds
                    </span>
                  </label>
                  <div className="flex items-center gap-2">
                    <input
                      type="range"
                      min="5"
                      max="300"
                      step="5"
                      value={Math.min(300, Math.max(5, loiteringSettings.timeThreshold))}
                      onChange={(e) =>
                        setLoiteringSettings({
                          ...loiteringSettings,
                          timeThreshold: Number(e.target.value),
                        })
                      }
                      className="flex-1 accent-cyan-400 cursor-pointer"
                    />
                    <input
                      type="number"
                      min="1"
                      max="3600"
                      value={loiteringSettings.timeThreshold}
                      onChange={(e) =>
                        setLoiteringSettings({
                          ...loiteringSettings,
                          timeThreshold: Math.max(1, Math.min(3600, Number(e.target.value) || 1)),
                        })
                      }
                      className="w-20 px-2.5 py-1.5 rounded-lg bg-[#091122] border border-[#172748] text-white font-mono text-center"
                    />
                  </div>
                  <div className="flex flex-wrap gap-1.5">
                    {[15, 30, 60, 120, 300].map((sec) => (
                      <button
                        key={sec}
                        type="button"
                        onClick={() =>
                          setLoiteringSettings({ ...loiteringSettings, timeThreshold: sec })
                        }
                        className={`px-2 py-0.5 rounded-md text-[10px] font-mono border transition ${
                          Number(loiteringSettings.timeThreshold) === sec
                            ? "bg-cyan-500/20 text-cyan-300 border-cyan-400/50"
                            : "bg-[#091122] text-slate-400 border-[#172748] hover:text-white"
                        }`}
                      >
                        {sec < 60 ? `${sec}s` : `${sec / 60}m`}
                      </button>
                    ))}
                  </div>
                </div>

                <div className="space-y-2">
                  <label className="block text-slate-300 font-medium">
                    Movement Radius (px):{" "}
                    <span className="text-cyan-300 font-mono font-bold">
                      {loiteringSettings.distanceThreshold} px
                    </span>
                  </label>
                  <input
                    type="range"
                    min="20"
                    max="200"
                    step="5"
                    value={Math.min(200, Math.max(20, loiteringSettings.distanceThreshold))}
                    onChange={(e) =>
                      setLoiteringSettings({
                        ...loiteringSettings,
                        distanceThreshold: Number(e.target.value),
                      })
                    }
                    className="w-full accent-cyan-400 cursor-pointer"
                  />
                  <p className="text-[11px] text-slate-500">
                    A person must stay inside this radius for the full time above to trigger an alert.
                  </p>
                </div>
              </div>

              <div className="flex items-center justify-between gap-2 pt-1">
                <span className="text-[11px] font-mono text-emerald-300">{loiteringSavedMsg}</span>
                <button
                  type="button"
                  onClick={async () => {
                    const res = await streamService.updateLoiteringSettings(
                      loiteringSettings.distanceThreshold,
                      loiteringSettings.timeThreshold,
                      loiteringSettings.enabled
                    );
                    if (res) {
                      setLoiteringSavedMsg(
                        res.enabled
                          ? `Saved: Alert after ${res.timeThreshold}s`
                          : "Saved: Loitering alerts disabled"
                      );
                      setTimeout(() => setLoiteringSavedMsg(""), 3000);
                    }
                  }}
                  className="px-3.5 py-1.5 rounded-lg bg-cyan-500/20 border border-cyan-400/50 text-cyan-200 hover:bg-cyan-500/30 text-xs font-semibold transition"
                >
                  Apply Loitering Settings
                </button>
              </div>
            </div>

            <div className="space-y-2 pt-2 border-t border-[#142340]">
              <label className="flex items-center gap-3 p-3 rounded-xl bg-[#091122] border border-[#16274a] cursor-pointer">
                <input
                  type="checkbox"
                  checked={alertPreferences.audioAlerts}
                  onChange={(e) => setAlertPreferences({ ...alertPreferences, audioAlerts: e.target.checked })}
                  className="accent-cyan-400 w-4 h-4 rounded"
                />
                <div>
                  <p className="font-semibold text-white">Audio Alarm on Critical Incident</p>
                  <p className="text-slate-400 text-[11px]">Play siren tone in control room when breach occurs</p>
                </div>
              </label>

              <label className="flex items-center gap-3 p-3 rounded-xl bg-[#091122] border border-[#16274a] cursor-pointer">
                <input
                  type="checkbox"
                  checked={alertPreferences.autoEscalateCritical}
                  onChange={(e) => setAlertPreferences({ ...alertPreferences, autoEscalateCritical: e.target.checked })}
                  className="accent-cyan-400 w-4 h-4 rounded"
                />
                <div>
                  <p className="font-semibold text-white">Auto-Escalate Unacknowledged Alerts</p>
                  <p className="text-slate-400 text-[11px]">Dispatch alert to supervisor if unacknowledged within 3 minutes</p>
                </div>
              </label>
            </div>
          </div>
        )}

        {/* System & AI Models Tab */}
        {activeTab === "system" && (
          <div className="space-y-4 text-xs">
            <h3 className="text-sm font-bold text-white uppercase tracking-wider">
              Computer Vision Models & Infrastructure
            </h3>

            <div className="grid grid-cols-1 sm:grid-cols-2 gap-4">
              <div>
                <label className="block text-slate-400 font-medium mb-1">Active Object Detection Weights</label>
                <select
                  value={systemSettings.yoloModel}
                  onChange={(e) => setSystemSettings({ ...systemSettings, yoloModel: e.target.value })}
                  className="w-full px-3 py-2 rounded-xl bg-[#091122] border border-[#172748] text-white focus:outline-none focus:border-cyan-400 font-mono"
                >
                  <option value="yolov8n.pt">yolov8n.pt (Nano — High FPS, 6.5 MB)</option>
                  <option value="yolov8s.pt">yolov8s.pt (Small — Higher Accuracy, 22.5 MB)</option>
                </select>
              </div>

              <div>
                <label className="block text-slate-400 font-medium mb-1">Tracking Algorithm</label>
                <select
                  value={systemSettings.trackerBackend}
                  onChange={(e) => setSystemSettings({ ...systemSettings, trackerBackend: e.target.value })}
                  className="w-full px-3 py-2 rounded-xl bg-[#091122] border border-[#172748] text-white focus:outline-none focus:border-cyan-400 font-mono"
                >
                  <option value="Kalman-IoU">Kalman + IoU Tracker (ByteTrack-style)</option>
                  <option value="DeepSORT-Kalman">Legacy label (runs Kalman + IoU)</option>
                </select>
              </div>

              <div>
                <label className="block text-slate-400 font-medium mb-1">Forensic Data Retention Period</label>
                <select
                  value={systemSettings.retentionDays}
                  onChange={(e) => setSystemSettings({ ...systemSettings, retentionDays: Number(e.target.value) })}
                  className="w-full px-3 py-2 rounded-xl bg-[#091122] border border-[#172748] text-white focus:outline-none focus:border-cyan-400 font-mono"
                >
                  <option value="15">15 Days Rolling Archive</option>
                  <option value="30">30 Days Standard</option>
                  <option value="90">90 Days Statutory Compliance</option>
                </select>
              </div>

              <div>
                <label className="block text-slate-400 font-medium mb-1">Inference Processing Target</label>
                <input
                  type="text"
                  value={systemSettings.inferenceDevice}
                  disabled
                  className="w-full px-3 py-2 rounded-xl bg-[#060a14] border border-[#142035] text-cyan-300 font-mono"
                />
              </div>
            </div>

            {/* In-App Model Training Studio */}
            <ModelTrainingPanel
              onEnvironmentDetected={(env) => {
                const label = env.cudaAvailable
                  ? `CUDA GPU (${env.gpuName || "device 0"})`
                  : `CPU Only (${env.cpuThreads ?? "?"} threads)`;
                setSystemSettings((prev) =>
                  prev.inferenceDevice === label ? prev : { ...prev, inferenceDevice: label }
                );
              }}
            />

            {/* Database Connection & Persistence Telemetry */}
            <div className="pt-4 border-t border-[#142340] space-y-3">
              <div className="flex items-center justify-between">
                <div className="flex items-center gap-2">
                  <Database className="w-4 h-4 text-cyan-400" />
                  <h4 className="text-xs font-bold text-white uppercase tracking-wider">
                    Database Persistence & Telemetry Engine
                  </h4>
                </div>
                <span
                  className={`px-2.5 py-0.5 rounded-full text-[10px] font-mono font-bold border ${
                    dbStatus?.connected
                      ? "bg-emerald-500/20 text-emerald-300 border-emerald-500/40"
                      : "bg-amber-500/20 text-amber-300 border-amber-500/40"
                  }`}
                >
                  {dbStatus?.connected ? `ONLINE (${dbStatus.dialect?.toUpperCase()})` : "CONNECTING..."}
                </span>
              </div>

              {dbStatus && dbStatus.connected && (
                <div className="grid grid-cols-2 sm:grid-cols-5 gap-2.5 p-3 rounded-xl bg-[#070d1c] border border-[#142546] font-mono">
                  <div>
                    <span className="text-[10px] text-slate-400 block">CAMERAS</span>
                    <span className="text-sm font-bold text-cyan-300">{dbStatus.tables?.cameras ?? 0}</span>
                  </div>
                  <div>
                    <span className="text-[10px] text-slate-400 block">ALERTS</span>
                    <span className="text-sm font-bold text-orange-400">{dbStatus.tables?.alerts ?? 0}</span>
                  </div>
                  <div>
                    <span className="text-[10px] text-slate-400 block">SUBJECTS</span>
                    <span className="text-sm font-bold text-white">{dbStatus.tables?.tracked_persons ?? 0}</span>
                  </div>
                  <div>
                    <span className="text-[10px] text-slate-400 block">AUDIT LOGS</span>
                    <span className="text-sm font-bold text-emerald-300">{dbStatus.tables?.activity_logs ?? 0}</span>
                  </div>
                  <div>
                    <span className="text-[10px] text-slate-400 block">DB LATENCY</span>
                    <span className="text-sm font-bold text-cyan-400">{dbStatus.latencyMs} ms</span>
                  </div>
                </div>
              )}
            </div>
          </div>
        )}

        {/* Appearance Tab */}
        {activeTab === "appearance" && (
          <div className="space-y-4 text-xs">
            <h3 className="text-sm font-bold text-white uppercase tracking-wider">
              Control Room HUD & Aesthetic Tweaks
            </h3>

            <div className="space-y-3">
              <label className="flex items-center gap-3 p-3 rounded-xl bg-[#091122] border border-[#16274a] cursor-pointer">
                <input
                  type="checkbox"
                  checked={appearance.showHudOverlays}
                  onChange={(e) => setAppearance({ ...appearance, showHudOverlays: e.target.checked })}
                  className="accent-cyan-400 w-4 h-4 rounded"
                />
                <div>
                  <p className="font-semibold text-white">Enable Tactical HUD Overlays</p>
                  <p className="text-slate-400 text-[11px]">Display corner brackets, scanlines, and telemetry watermarks</p>
                </div>
              </label>

              <label className="flex items-center gap-3 p-3 rounded-xl bg-[#091122] border border-[#16274a] cursor-pointer">
                <input
                  type="checkbox"
                  checked={appearance.scanlinesEffect}
                  onChange={(e) => setAppearance({ ...appearance, scanlinesEffect: e.target.checked })}
                  className="accent-cyan-400 w-4 h-4 rounded"
                />
                <div>
                  <p className="font-semibold text-white">CCTV Scanline Shader</p>
                  <p className="text-slate-400 text-[11px]">Simulate CRT surveillance phosphor texture on video channels</p>
                </div>
              </label>
            </div>
          </div>
        )}

        {/* Notifications Tab */}
        {activeTab === "notifications" && (
          <div className="space-y-4 text-xs">
            <h3 className="text-sm font-bold text-white uppercase tracking-wider">
              Operator Alert Broadcast Channels
            </h3>

            <div className="space-y-3">
              <label className="flex items-center gap-3 p-3 rounded-xl bg-[#091122] border border-[#16274a] cursor-pointer">
                <input
                  type="checkbox"
                  checked={notifications.desktopPush}
                  onChange={(e) => setNotifications({ ...notifications, desktopPush: e.target.checked })}
                  className="accent-cyan-400 w-4 h-4 rounded"
                />
                <div>
                  <p className="font-semibold text-white">Browser Desktop Notifications</p>
                  <p className="text-slate-400 text-[11px]">Receive push notification on Critical behavior breaches</p>
                </div>
              </label>

              <label className="flex items-center gap-3 p-3 rounded-xl bg-[#091122] border border-[#16274a] cursor-pointer">
                <input
                  type="checkbox"
                  checked={notifications.emailDigest}
                  onChange={(e) => setNotifications({ ...notifications, emailDigest: e.target.checked })}
                  className="accent-cyan-400 w-4 h-4 rounded"
                />
                <div>
                  <p className="font-semibold text-white">Daily Threat Digest Email</p>
                  <p className="text-slate-400 text-[11px]">Automated 06:00 AM summary sent to administrator</p>
                </div>
              </label>
            </div>
          </div>
        )}

        {/* Footer with Save Button */}
        <div className="pt-4 border-t border-[#142340] flex items-center justify-end">
          <Button
            type="submit"
            variant="primary"
            size="md"
            icon={<Save className="w-4 h-4" />}
          >
            Save All Preferences
          </Button>
        </div>
      </form>

      <DeviceCameraModal
        isOpen={isDeviceCameraModalOpen}
        onClose={() => setIsDeviceCameraModalOpen(false)}
        cameras={cameraList}
        defaultCameraId={cameraList[0]?.id || "CAM-02"}
      />
      <CameraPairingModal
        isOpen={isPairingModalOpen}
        onClose={() => setIsPairingModalOpen(false)}
        cameras={cameraList}
        defaultCameraId={cameraList[0]?.id || "CAM-02"}
      />
    </div>
  );
}

export default SettingsPage;
