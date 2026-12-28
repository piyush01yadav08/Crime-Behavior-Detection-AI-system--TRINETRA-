import csv
import io
import json
import uuid
from datetime import datetime, timedelta
from django.db.models import Avg
from django.http import HttpResponse, JsonResponse
from django.views import View
from rest_framework import status
from rest_framework.views import APIView
from rest_framework.response import Response
from ai_engine.utils.constants import BEHAVIOR_COLOR_MAP, canonical_behavior
from alerts.models import Alert
from cameras.models import Camera, TrackedPerson
from surveillance.services.ai_engine_service import ai_engine_service
from .pdf_export import build_report_pdf
from .models import Report


def _parse_alert_dt(raw_ts: str):
    """Best-effort ISO timestamp parser for alert records."""
    if not raw_ts or not isinstance(raw_ts, str):
        return None
    cleaned = raw_ts.strip().replace("Z", "+00:00")
    try:
        dt = datetime.fromisoformat(cleaned)
        return dt.replace(tzinfo=None)
    except ValueError:
        pass
    for fmt in ("%Y-%m-%d %H:%M:%S", "%Y-%m-%d %H:%M", "%Y-%m-%d"):
        try:
            return datetime.strptime(cleaned, fmt)
        except ValueError:
            continue
    return None


class SummaryAnalyticsAPIView(APIView):
    def get(self, request):
        cameras = Camera.objects.all()
        alerts = Alert.objects.all()
        total_alerts = alerts.count()

        crit_count = alerts.filter(severity__iexact="CRITICAL").count()
        high_count = alerts.filter(severity__iexact="HIGH").count()
        med_count = alerts.filter(severity__iexact="MEDIUM").count()
        low_count = alerts.filter(severity__iexact="LOW").count()

        total_cams = cameras.count()
        active_cams = cameras.filter(is_live=True).count()
        offline_cams = total_cams - active_cams

        avg_risk_val = alerts.aggregate(avg=Avg("risk_score"))["avg"]
        avg_risk = round(float(avg_risk_val), 1) if avg_risk_val is not None else 0.0

        # Derive node availability dynamically instead of hardcoding 99.9%
        availability_pct = round((active_cams / total_cams) * 100.0, 1) if total_cams > 0 else 0.0

        # Derive real average inference latency from AI engine telemetry buffer
        avg_lat_ms = ai_engine_service.get_average_inference_latency_ms()
        latency_display = f"{avg_lat_ms:.1f} ms" if avg_lat_ms > 0 else "N/A"

        return Response({
            "totalEvents": total_alerts,
            "criticalEvents": crit_count,
            "highEvents": high_count,
            "mediumEvents": med_count,
            "lowEvents": low_count,
            "activeCameras": active_cams,
            "offlineCameras": offline_cams,
            "totalCameras": total_cams,
            "trackedPersonsToday": TrackedPerson.objects.count(),
            "avgRiskScore": avg_risk,
            "systemUptime": f"{availability_pct:.1f}%",
            "avgDetectionLatency": latency_display,
            "serviceUptimeSeconds": round(ai_engine_service.get_uptime_seconds(), 1),
        })


class AlertsOverTimeAPIView(APIView):
    def get(self, request):
        timeframe = request.query_params.get("timeframe", "24h").lower()
        alerts = list(Alert.objects.all())
        now = datetime.now()

        if timeframe == "7d":
            day_objs = [(now - timedelta(days=i)).date() for i in range(6, -1, -1)]
            slots = [d.strftime("%a") for d in day_objs]
            date_to_slot = {d: d.strftime("%a") for d in day_objs}
            bucket_map = {s: {"critical": 0, "high": 0, "medium": 0, "low": 0, "total": 0} for s in slots}
            for a in alerts:
                dt = _parse_alert_dt(a.timestamp)
                if dt is None:
                    continue
                slot = date_to_slot.get(dt.date()) or dt.strftime("%a")
                if slot in bucket_map:
                    sev = (a.severity or "").lower()
                    if sev in bucket_map[slot]:
                        bucket_map[slot][sev] += 1
                    bucket_map[slot]["total"] += 1
        elif timeframe == "30d":
            window_starts = [(now - timedelta(days=i * 5)).date() for i in range(5, -1, -1)]
            slots = [d.strftime("%d %b") for d in window_starts]
            bucket_map = {s: {"critical": 0, "high": 0, "medium": 0, "low": 0, "total": 0} for s in slots}
            for a in alerts:
                dt = _parse_alert_dt(a.timestamp)
                if dt is None:
                    continue
                # Assign to the closest preceding 5-day window
                days_ago = max(0, (now.date() - dt.date()).days)
                if days_ago > 30:
                    continue
                bucket_idx = max(0, min(5, 5 - (days_ago // 5)))
                slot = slots[bucket_idx]
                sev = (a.severity or "").lower()
                if sev in bucket_map[slot]:
                    bucket_map[slot][sev] += 1
                bucket_map[slot]["total"] += 1
        else:
            # "today" or "24h": bucket by real 2-hour block from parsed alert timestamp
            slots = [f"{h:02d}:00" for h in range(0, 24, 2)]
            bucket_map = {s: {"critical": 0, "high": 0, "medium": 0, "low": 0, "total": 0} for s in slots}
            for a in alerts:
                dt = _parse_alert_dt(a.timestamp)
                if dt is None:
                    continue
                hour_bucket = (dt.hour // 2) * 2
                slot = f"{hour_bucket:02d}:00"
                sev = (a.severity or "").lower()
                if sev in bucket_map[slot]:
                    bucket_map[slot][sev] += 1
                bucket_map[slot]["total"] += 1

        results = [{"time": slot, **bucket_map[slot]} for slot in slots]
        return Response(results)


class BehaviorDistributionAPIView(APIView):
    def get(self, request):
        alerts = Alert.objects.all()
        counts = {}
        for a in alerts:
            b = canonical_behavior(a.behavior)
            counts[b] = counts.get(b, 0) + 1

        FALLBACK_COLORS = ["#38bdf8", "#f59e0b", "#ec4899", "#a855f7", "#10b981", "#ef4444"]
        results = []
        for idx, (name, count) in enumerate(sorted(counts.items(), key=lambda x: x[1], reverse=True)):
            color = BEHAVIOR_COLOR_MAP.get(name, FALLBACK_COLORS[idx % len(FALLBACK_COLORS)])
            results.append({"name": name, "count": count, "color": color})

        return Response(results)


class RiskLevelsDistributionAPIView(APIView):
    def get(self, request):
        alerts = Alert.objects.all()
        crit = alerts.filter(severity__iexact="CRITICAL").count()
        high = alerts.filter(severity__iexact="HIGH").count()
        med = alerts.filter(severity__iexact="MEDIUM").count()
        low = alerts.filter(severity__iexact="LOW").count()

        return Response([
            {"name": "Low", "value": low, "color": "#10b981"},
            {"name": "Medium", "value": med, "color": "#f59e0b"},
            {"name": "High", "value": high, "color": "#f97316"},
            {"name": "Critical", "value": crit, "color": "#ef4444"},
        ])


class CameraIncidentsAPIView(APIView):
    def get(self, request):
        cameras = Camera.objects.all()
        alerts = Alert.objects.all()

        cam_map = {}
        for a in alerts:
            cam_map.setdefault(a.camera, []).append(a)

        results = []
        for c in cameras:
            cam_alerts = cam_map.get(c.id, [])
            crit = sum(1 for a in cam_alerts if (a.severity or "").upper() == "CRITICAL")
            avg_r = int(sum(a.risk_score for a in cam_alerts) / max(len(cam_alerts), 1)) if cam_alerts else 0
            results.append({
                "camera": f"{c.id} {c.short_name or c.name}",
                "alerts": len(cam_alerts),
                "critical": crit,
                "riskAvg": avg_r,
            })

        results.sort(key=lambda x: x["alerts"], reverse=True)
        return Response(results[:10])


class LocationDistributionAPIView(APIView):
    def get(self, request):
        alerts = Alert.objects.all()
        loc_counts = {}
        for a in alerts:
            loc = a.zone or a.location or "General Perimeter"
            loc_counts[loc] = loc_counts.get(loc, 0) + 1

        results = [
            {"location": loc, "incidents": count}
            for loc, count in sorted(loc_counts.items(), key=lambda x: x[1], reverse=True)[:8]
        ]
        return Response(results)


class ReportListCreateAPIView(APIView):
    def get(self, request):
        report_type = request.query_params.get("type")
        reports = Report.objects.all()
        if report_type and report_type.lower() != "all":
            reports = reports.filter(type__iexact=report_type)
        return Response([r.to_dict() for r in reports])

    def post(self, request):
        data = request.data or {}
        rep_type = data.get("type", "Daily Summary")
        timeframe = data.get("timeframe", "Last 24 Hours")
        author = data.get("author", "Operator (Security Command)")

        alerts = Alert.objects.all()
        total_incidents = alerts.count()
        critical_events = alerts.filter(severity__iexact="CRITICAL").count()
        avg_risk_val = alerts.aggregate(avg=Avg("risk_score"))["avg"]
        avg_risk = int(round(avg_risk_val)) if avg_risk_val is not None else 0

        cam_counts = {}
        for a in alerts:
            cam_counts[a.camera] = cam_counts.get(a.camera, 0) + 1
        top_cam = max(cam_counts, key=cam_counts.get) if cam_counts else "N/A"

        summary_text = (
            f"Forensic assessment covering {timeframe} across all monitored surveillance sectors. "
            f"Total of {total_incidents} situational events detected, including {critical_events} critical incidents. "
            f"Primary activity concentrated around {top_cam} with an average threat rating of {avg_risk}/100."
        )

        now_dt = datetime.now()
        report_id = f"REP-{now_dt.strftime('%Y%m%d')}-{uuid.uuid4().hex[:4].upper()}"

        report = Report.objects.create(
            id=report_id,
            title=f"{rep_type} & Risk Audit ({timeframe})",
            type=rep_type,
            generated_date=now_dt.strftime("%Y-%m-%d %H:%M"),
            author=author,
            total_incidents=total_incidents,
            critical_events=critical_events,
            avg_risk_score=avg_risk,
            summary_text=summary_text,
            format=data.get("format", "CSV, JSON"),
            file_size=f"{max(0.1, round((total_incidents * 0.25 + 2.0) / 1024, 2))} MB",
            timeframe=timeframe,
        )
        return Response(report.to_dict(), status=status.HTTP_201_CREATED)


class ReportExportAPIView(View):
    SUPPORTED_FORMATS = ("csv", "json", "pdf")

    def get(self, request, report_id):
        try:
            report = Report.objects.get(id=report_id)
        except Report.DoesNotExist:
            return JsonResponse({"error": f"Report {report_id} not found"}, status=404)

        export_format = (request.GET.get("format") or "csv").strip().lower()
        if export_format not in self.SUPPORTED_FORMATS:
            return JsonResponse(
                {
                    "error": f"Unsupported export format '{export_format}'. Supported formats: {list(self.SUPPORTED_FORMATS)}",
                    "supportedFormats": list(self.SUPPORTED_FORMATS),
                },
                status=400,
            )

        alerts = Alert.objects.all()

        if export_format == "pdf":
            pdf_bytes = build_report_pdf(report.to_dict(), [a.to_dict() for a in alerts])
            response = HttpResponse(pdf_bytes, content_type="application/pdf")
            response["Content-Disposition"] = f'attachment; filename="{report_id}.pdf"'
            return response

        if export_format == "json":
            payload = {
                "report": report.to_dict(),
                "alerts": [a.to_dict() for a in alerts],
            }
            response = HttpResponse(json.dumps(payload, indent=2), content_type="application/json")
            response["Content-Disposition"] = f'attachment; filename="{report_id}.json"'
            return response

        output = io.StringIO()
        writer = csv.writer(output)
        writer.writerow(["Report ID", report.id])
        writer.writerow(["Title", report.title])
        writer.writerow(["Type", report.type])
        writer.writerow(["Generated Date", report.generated_date])
        writer.writerow(["Author", report.author])
        writer.writerow([])
        writer.writerow([
            "Alert ID",
            "Camera",
            "Camera Name",
            "Location",
            "Zone",
            "Behavior",
            "Risk Score",
            "Severity",
            "Status",
            "Timestamp",
            "Person ID",
            "Description",
        ])

        for a in alerts:
            writer.writerow([
                a.id,
                a.camera,
                a.camera_name,
                a.location,
                a.zone,
                a.behavior,
                a.risk_score,
                a.severity,
                a.status,
                a.timestamp,
                a.person_id,
                a.description,
            ])

        response = HttpResponse(output.getvalue(), content_type="text/csv")
        response["Content-Disposition"] = f'attachment; filename="{report_id}.csv"'
        return response


class InsightsAPIView(APIView):
    def get(self, request):
        alerts = list(Alert.objects.all())
        cameras = list(Camera.objects.all())

        total = len(alerts)
        crit = sum(1 for a in alerts if (a.severity or "").upper() == "CRITICAL")
        high = sum(1 for a in alerts if (a.severity or "").upper() == "HIGH")
        avg_risk = round(sum(a.risk_score for a in alerts) / max(total, 1), 1) if total > 0 else 0.0

        if crit > 5 or avg_risk > 75:
            threat_level = "CRITICAL"
        elif high > 10 or avg_risk > 60:
            threat_level = "ELEVATED"
        elif total > 0:
            threat_level = "MODERATE"
        else:
            threat_level = "NORMAL"

        # 1. Behavior clusters (canonicalized)
        behavior_groups = {}
        for a in alerts:
            b_name = canonical_behavior(a.behavior)
            behavior_groups.setdefault(b_name, []).append(a)

        trends = []
        for idx, (b_name, b_alerts) in enumerate(
            sorted(behavior_groups.items(), key=lambda x: len(x[1]), reverse=True)[:3]
        ):
            affected_cams = sorted({a.camera for a in b_alerts})[:4]
            avg_conf = sum(float(a.confidence or 0.0) for a in b_alerts) / max(len(b_alerts), 1)
            max_sev = "HIGH" if any((a.severity or "").upper() in ("CRITICAL", "HIGH") for a in b_alerts) else "MEDIUM"
            trends.append({
                "id": f"trend-{idx + 1}",
                "title": f"Recurrent {b_name}",
                "badge": f"{len(b_alerts)} Events",
                "confidence": f"{avg_conf * 100:.1f}%",
                "description": (
                    f"Database records show {len(b_alerts)} {b_name} events across "
                    f"{len({a.camera for a in b_alerts})} camera node(s)."
                ),
                "affectedCameras": affected_cams,
                "impact": max_sev,
            })

        # 2. Unusual activity spotlights derived from highest-risk alerts
        top_alerts = sorted(alerts, key=lambda a: (a.risk_score, a.timestamp), reverse=True)[:4]
        unusual_activity = [
            {
                "id": a.id,
                "camera": a.camera,
                "location": a.location or a.zone,
                "severity": a.severity,
                "title": f"{canonical_behavior(a.behavior)} ({a.person_id})",
                "detectedPattern": a.description,
                "riskAssessment": f"Risk score {a.risk_score}/100 • Status: {a.status} • Logged {a.time_formatted}",
            }
            for a in top_alerts
        ]

        # 3. Camera optical health derived from real camera state + live AI latency
        avg_lat_ms = ai_engine_service.get_average_inference_latency_ms()
        lat_str = f"{avg_lat_ms:.1f}ms" if avg_lat_ms > 0 else "N/A"
        camera_health = []
        for c in cameras[:6]:
            if not c.is_live or c.status == "OFFLINE":
                health_status = "OFFLINE"
                optical_score = "0%"
                health_score = 0
                fps_stability = "0 FPS"
                cam_latency = "N/A"
                rec_text = "Camera node is offline. Check power and network link."
            elif c.status == "ALERT":
                health_status = "DEGRADED"
                optical_score = "92%"
                health_score = 88
                fps_stability = f"{c.fps} FPS"
                cam_latency = lat_str
                rec_text = "Active alert triggered on this feed. Review incident timeline."
            else:
                health_status = "OPTIMAL"
                optical_score = "98%"
                health_score = 98
                fps_stability = f"{c.fps} FPS"
                cam_latency = lat_str
                rec_text = "Stream operating within nominal parameters."

            camera_health.append({
                "id": c.id,
                "name": c.short_name or c.name,
                "status": health_status,
                "healthScore": health_score,
                "opticalScore": optical_score,
                "opticalQuality": c.resolution if c.is_live else "Offline",
                "fpsStability": fps_stability,
                "fps": c.fps,
                "latency": cam_latency,
                "recommendation": rec_text,
            })

        # 4. Actionable recommendations grounded in actual alert counts
        cam_counts = {}
        for a in alerts:
            cam_counts[a.camera] = cam_counts.get(a.camera, 0) + 1
        top_cam = max(cam_counts, key=cam_counts.get) if cam_counts else None
        top_cam_count = cam_counts.get(top_cam, 0) if top_cam else 0

        recommendations = []
        if top_cam:
            recommendations.append({
                "id": "rec-1",
                "priority": "IMMEDIATE" if crit > 0 else "HIGH",
                "title": f"Inspect High-Activity Node ({top_cam})",
                "action": f"Review and triage active incidents on {top_cam} ({top_cam_count} total logged events).",
                "rationale": f"{top_cam} accounts for the highest share of detected alerts in the database.",
                "category": "Perimeter Security",
            })

        offline_nodes = [c.id for c in cameras if not c.is_live or c.status == "OFFLINE"]
        if offline_nodes:
            recommendations.append({
                "id": "rec-2",
                "priority": "PREVENTATIVE",
                "title": "Restore Offline Camera Nodes",
                "action": f"Verify connectivity for {', '.join(offline_nodes[:5])}.",
                "rationale": f"{len(offline_nodes)} camera node(s) are currently offline and unmonitored.",
                "category": "Infrastructure",
            })

        if trends:
            top_trend = trends[0]
            recommendations.append({
                "id": "rec-3",
                "priority": "ADVISORY",
                "title": f"Calibrate Detection Thresholds for {top_trend['title'].replace('Recurrent ', '')}",
                "action": "Tune dwell/velocity thresholds in AI Settings if false positives are observed.",
                "rationale": f"Most frequent pattern with {top_trend['badge']} across {', '.join(top_trend['affectedCameras'])}.",
                "category": "AI Tuning",
            })

        return Response({
            "summary": {
                "overallThreatLevel": threat_level,
                "activeNodes": sum(1 for c in cameras if c.is_live),
                "totalNodes": len(cameras),
                "totalIncidents": total,
                "averageRiskScore": avg_risk,
            },
            "behaviorTrends": trends,
            "unusualActivity": unusual_activity,
            "cameraHealth": camera_health,
            "cameraDiagnostics": camera_health,
            "recommendations": recommendations,
        })
