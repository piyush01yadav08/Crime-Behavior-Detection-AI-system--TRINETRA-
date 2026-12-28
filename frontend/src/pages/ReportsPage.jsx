import React, { useState, useEffect } from "react";
import Tabs from "../components/ui/Tabs";
import Button from "../components/ui/Button";
import Modal from "../components/ui/Modal";
import Badge from "../components/ui/Badge";
import { analyticsService } from "../services/analyticsService";
import {
  FileText,
  Download,
  Calendar,
  Filter,
  PlusCircle,
  Eye,
  CheckCircle,
  Clock,
  Printer,
  FileSpreadsheet,
} from "lucide-react";

export function ReportsPage() {
  const [activeTab, setActiveTab] = useState("all");
  const [selectedReport, setSelectedReport] = useState(null);
  const [isGenerateModalOpen, setIsGenerateModalOpen] = useState(false);
  const [isExporting, setIsExporting] = useState(false);
  const [exportError, setExportError] = useState(null);
  const [isGenerating, setIsGenerating] = useState(false);
  const [reports, setReports] = useState([]);

  useEffect(() => {
    let isMounted = true;
    analyticsService.getReports().then((data) => {
      if (isMounted && Array.isArray(data)) {
        setReports(data);
      }
    });
    return () => {
      isMounted = false;
    };
  }, []);

  const reportTabs = [
    { id: "all", label: "All Reports", count: reports.length },
    { id: "Daily Summary", label: "Daily Summary" },
    { id: "Incident Reports", label: "Incident Reports" },
    { id: "Camera Reports", label: "Camera Reports" },
    { id: "Behavior Reports", label: "Behavior Reports" },
    { id: "Risk Reports", label: "Risk Reports" },
  ];

  // Filter reports by active category tab
  const filteredReports =
    activeTab === "all"
      ? reports
      : reports.filter((r) => r.type === activeTab);

  // Report Generation Form State
  const [newReportType, setNewReportType] = useState("Incident Reports");
  const [newReportDateRange, setNewReportDateRange] = useState("Last 24 Hours");

  const handleCreateReport = async () => {
    setIsGenerating(true);
    try {
      const created = await analyticsService.generateReport({
        type: newReportType,
        timeframe: newReportDateRange,
        author: "Piyush Yadav (Admin)",
      });
      if (created && created.id) {
        setReports((prev) => [created, ...prev]);
        setSelectedReport(created);
      }
    } catch (err) {
      console.warn("Report generation error:", err);
    } finally {
      setIsGenerating(false);
      setIsGenerateModalOpen(false);
    }
  };

  const handleExport = async (format) => {
    if (!selectedReport) return;
    setIsExporting(true);
    setExportError(null);
    const result = await analyticsService.exportReport(selectedReport.id, format);
    if (!result?.ok) {
      setExportError(result?.error || "Export failed.");
    }
    setIsExporting(false);
  };

  return (
    <div className="space-y-6">
      {/* Header */}
      <div className="flex flex-col sm:flex-row items-start sm:items-center justify-between gap-4 pb-2 border-b border-[#14223d]">
        <div>
          <div className="flex items-center gap-2">
            <h1 className="text-xl font-bold tracking-wide text-white">
              Surveillance & Incident Reports
            </h1>
            <span className="px-2 py-0.5 rounded-full text-[10px] font-mono font-bold bg-cyan-500/20 text-cyan-300 border border-cyan-500/40">
              AUDIT ARCHIVE
            </span>
          </div>
          <p className="text-xs text-slate-400 mt-0.5">
            Executive threat digests, daily operational logs, and forensic compliance dossiers
          </p>
        </div>

        <Button
          variant="primary"
          size="sm"
          onClick={() => setIsGenerateModalOpen(true)}
          icon={<PlusCircle className="w-4 h-4" />}
        >
          Generate New Report
        </Button>
      </div>

      {/* Categories Tabs */}
      <Tabs
        tabs={reportTabs}
        activeTab={activeTab}
        onChange={setActiveTab}
      />

      {/* Reports Grid */}
      <div className="grid grid-cols-1 md:grid-cols-2 lg:grid-cols-3 gap-4">
        {filteredReports.length === 0 ? (
          <div className="col-span-full py-16 text-center text-slate-400 glass-panel rounded-2xl border border-[#16274a]">
            <FileText className="w-10 h-10 mx-auto text-slate-500 mb-2 opacity-50" />
            <p className="font-semibold text-white">No reports found</p>
            <p className="text-xs text-slate-400 mt-1">Generate a new report or select another filter tab.</p>
          </div>
        ) : (
          filteredReports.map((report) => (
            <div
              key={report.id}
              className="glass-panel p-5 rounded-2xl border border-[#16274a] space-y-4 hover:border-cyan-500/40 transition-all shadow-xl flex flex-col justify-between"
            >
              <div className="space-y-2">
                <div className="flex items-center justify-between">
                  <span className="px-2 py-0.5 rounded text-[10px] font-mono bg-[#0f1d3a] text-cyan-300 border border-cyan-500/30">
                    {report.id}
                  </span>
                  <Badge variant="cyan" size="xs">
                    {report.type}
                  </Badge>
                </div>

                <h3 className="text-sm font-bold text-white leading-snug">
                  {report.title}
                </h3>

                <p className="text-xs text-slate-300 line-clamp-3 leading-relaxed">
                  {report.summaryText}
                </p>
              </div>

              <div className="space-y-3 pt-3 border-t border-[#142340]">
                <div className="grid grid-cols-3 gap-2 text-center text-xs font-mono">
                  <div className="p-2 rounded-lg bg-[#070d1c] border border-[#132039]">
                    <span className="text-[10px] text-slate-500 block">EVENTS</span>
                    <span className="font-bold text-white">{report.totalIncidents}</span>
                  </div>
                  <div className="p-2 rounded-lg bg-[#070d1c] border border-[#132039]">
                    <span className="text-[10px] text-slate-500 block">CRITICAL</span>
                    <span className="font-bold text-red-400">{report.criticalEvents}</span>
                  </div>
                  <div className="p-2 rounded-lg bg-[#070d1c] border border-[#132039]">
                    <span className="text-[10px] text-slate-500 block">AVG RISK</span>
                    <span className="font-bold text-amber-400">{report.avgRiskScore}</span>
                  </div>
                </div>

                <div className="flex items-center justify-between text-[11px] text-slate-400">
                  <span>{report.generatedDate}</span>
                  <span className="font-mono">{report.fileSize}</span>
                </div>

                <div className="flex items-center gap-2 pt-1">
                  <Button
                    variant="secondary"
                    size="sm"
                    className="flex-1 text-xs"
                    onClick={() => setSelectedReport(report)}
                    icon={<Eye className="w-3.5 h-3.5" />}
                  >
                    View Report
                  </Button>
                  <button
                    onClick={() => {
                      setSelectedReport(report);
                      handleExport("CSV");
                    }}
                    className="p-2 rounded-lg bg-[#0c162c] text-cyan-400 hover:text-white border border-[#192b4d] hover:border-cyan-400 transition-colors"
                    title="Export CSV"
                  >
                    <Download className="w-3.5 h-3.5" />
                  </button>
                </div>
              </div>
            </div>
          ))
        )}
      </div>

      {/* Report Detail Modal */}
      {selectedReport && (
        <Modal
          isOpen={Boolean(selectedReport)}
          onClose={() => setSelectedReport(null)}
          title={selectedReport.title}
          subtitle={`Report ID: ${selectedReport.id} • Generated: ${selectedReport.generatedDate}`}
          maxWidth="max-w-3xl"
          footer={
            <div className="w-full flex items-center justify-between">
              <span className="text-xs text-slate-400">
                Audited by: <strong className="text-white">{selectedReport.author}</strong>
              </span>
              <div className="flex items-center gap-2">
                <Button
                  variant="secondary"
                  size="sm"
                  onClick={() => handleExport("CSV")}
                  disabled={isExporting}
                  icon={<FileSpreadsheet className="w-3.5 h-3.5 text-emerald-400" />}
                >
                  {isExporting ? "Exporting..." : "CSV"}
                </Button>
                <Button
                  variant="secondary"
                  size="sm"
                  onClick={() => handleExport("JSON")}
                  disabled={isExporting}
                  icon={<Download className="w-3.5 h-3.5 text-cyan-400" />}
                >
                  JSON
                </Button>
                <Button
                  variant="primary"
                  size="sm"
                  onClick={() => handleExport("PDF")}
                  disabled={isExporting}
                  icon={<FileText className="w-3.5 h-3.5" />}
                >
                  {isExporting ? "Exporting..." : "Export PDF"}
                </Button>
              </div>
            </div>
          }
        >
          <div className="space-y-4 text-xs">
            <div className="p-4 rounded-xl bg-[#091122] border border-[#16274a] space-y-2">
              <h4 className="font-bold text-white uppercase tracking-wider text-xs">
                Executive Overview
              </h4>
              <p className="text-slate-300 leading-relaxed">
                {selectedReport.summaryText}
              </p>
            </div>

            <div className="grid grid-cols-3 gap-3 font-mono">
              <div className="p-3 rounded-xl bg-[#070d1c] border border-[#142340]">
                <span className="text-[10px] text-slate-400 uppercase">Monitored Influx</span>
                <p className="text-lg font-bold text-white mt-1">{selectedReport.totalIncidents} detections</p>
              </div>
              <div className="p-3 rounded-xl bg-[#070d1c] border border-[#142340]">
                <span className="text-[10px] text-slate-400 uppercase">Risk Index</span>
                <p className="text-lg font-bold text-amber-400 mt-1">{selectedReport.avgRiskScore} / 100</p>
              </div>
              <div className="p-3 rounded-xl bg-[#070d1c] border border-[#142340]">
                <span className="text-[10px] text-slate-400 uppercase">Perimeter Status</span>
                <p
                  className={`text-lg font-bold mt-1 ${
                    selectedReport.criticalEvents > 0
                      ? "text-red-400"
                      : selectedReport.avgRiskScore >= 60
                      ? "text-amber-400"
                      : "text-emerald-400"
                  }`}
                >
                  {selectedReport.criticalEvents > 0
                    ? "CRITICAL"
                    : selectedReport.avgRiskScore >= 60
                    ? "ELEVATED"
                    : "SECURED"}
                </p>
              </div>
            </div>

            {exportError && (
              <div className="p-2.5 rounded-xl bg-red-500/15 border border-red-500/40 text-red-300 text-[11px]">
                {exportError}
              </div>
            )}

            <div className="p-3 rounded-xl bg-cyan-950/20 border border-cyan-500/30 text-slate-300 text-[11px] leading-relaxed">
              <strong>Audit Verification:</strong> This report is dynamically generated from real forensic records persisted in the configured TRINETRA database.
            </div>
          </div>
        </Modal>
      )}

      {/* Generate Report Modal */}
      <Modal
        isOpen={isGenerateModalOpen}
        onClose={() => setIsGenerateModalOpen(false)}
        title="Generate Custom Surveillance Report"
        subtitle="Compile situational logs, risk aggregations, and behavioral alerts from persistent database"
        maxWidth="max-w-lg"
        footer={
          <div className="flex items-center gap-2">
            <Button variant="secondary" size="sm" onClick={() => setIsGenerateModalOpen(false)}>
              Cancel
            </Button>
            <Button variant="primary" size="sm" onClick={handleCreateReport} disabled={isGenerating}>
              {isGenerating ? "Compiling..." : "Generate Report"}
            </Button>
          </div>
        }
      >
        <div className="space-y-4 text-xs">
          <div>
            <label className="block text-slate-300 font-semibold mb-1">
              Report Category
            </label>
            <select
              value={newReportType}
              onChange={(e) => setNewReportType(e.target.value)}
              className="w-full px-3 py-2 rounded-xl bg-[#091122] border border-[#172748] text-white text-xs focus:outline-none focus:border-cyan-400"
            >
              <option value="Daily Summary">Daily Summary</option>
              <option value="Incident Reports">Incident Reports</option>
              <option value="Camera Reports">Camera Reports</option>
              <option value="Behavior Reports">Behavior Reports</option>
              <option value="Risk Reports">Risk Reports</option>
            </select>
          </div>

          <div>
            <label className="block text-slate-300 font-semibold mb-1">
              Timeframe Window
            </label>
            <select
              value={newReportDateRange}
              onChange={(e) => setNewReportDateRange(e.target.value)}
              className="w-full px-3 py-2 rounded-xl bg-[#091122] border border-[#172748] text-white text-xs focus:outline-none focus:border-cyan-400"
            >
              <option value="Last 24 Hours">Last 24 Hours</option>
              <option value="Last 7 Days">Last 7 Days</option>
              <option value="Last 30 Days">Last 30 Days</option>
              <option value="Custom Shift (Night 20:00 - 06:00)">Custom Shift (Night 20:00 - 06:00)</option>
            </select>
          </div>

          <div>
            <label className="block text-slate-300 font-semibold mb-1">
              Export Format
            </label>
            <div className="flex items-center gap-3 text-slate-300">
              <label className="flex items-center gap-1.5 cursor-pointer">
                <input type="checkbox" defaultChecked className="accent-cyan-400" />
                <span>CSV Spreadsheet</span>
              </label>
              <label className="flex items-center gap-1.5 cursor-pointer">
                <input type="checkbox" defaultChecked className="accent-cyan-400" />
                <span>JSON Archive</span>
              </label>
              <label className="flex items-center gap-1.5 cursor-pointer">
                <input type="checkbox" defaultChecked className="accent-cyan-400" />
                <span>PDF Report</span>
              </label>
            </div>
          </div>
        </div>
      </Modal>
    </div>
  );
}

export default ReportsPage;
