import logging
from django.http import StreamingHttpResponse, HttpResponse
from django.conf import settings
from rest_framework.views import APIView
from rest_framework.response import Response
from rest_framework import status
from .services.stream_service import stream_service
from .services.ai_engine_service import ai_engine_service
from .services.training_service import training_service
from .services.media_analyzer import analyze_uploaded_media
from .services.pairing_service import pairing_service
from .services.qr_svg import render_qr_svg

logger = logging.getLogger(__name__)


class MJPEGStreamingResponse(StreamingHttpResponse):
    """
    MJPEG Streaming Response supporting both ASGI (Daphne) and WSGI (test client / gunicorn).
    Avoids Django ASGIHandler's sync_to_async(list) buffering trap by providing an explicit
    asynchronous iterator for ASGI and synchronous iterator for WSGI.
    """
    def __init__(self, camera_id="CAM-02", *args, **kwargs):
        kwargs["content_type"] = "multipart/x-mixed-replace; boundary=frame"
        self.camera_id = camera_id
        async_gen = stream_service.generate_frames_async(camera_id)
        super().__init__(
            streaming_content=async_gen,
            *args,
            **kwargs,
        )
        self["Cache-Control"] = "no-cache, no-store, must-revalidate"
        self["Pragma"] = "no-cache"
        self["X-Accel-Buffering"] = "no"
        self._async_gen = async_gen

    def __iter__(self):
        # Fallback for synchronous consumers (e.g. Django test client or WSGI)
        return stream_service.generate_frames(self.camera_id)

    async def __aiter__(self):
        # Asynchronous frame delivery for Daphne / ASGIHandler
        async for chunk in self._async_gen:
            yield chunk


def _is_stream_request_authorized(request) -> bool:
    """Checks DRF token via ?token= query param or Authorization header when REQUIRE_AUTH=True."""
    if not getattr(settings, "REQUIRE_AUTH", False):
        return True
    if getattr(request, "user", None) and request.user.is_authenticated:
        return True
    token_key = request.GET.get("token", "").strip()
    if not token_key:
        auth_header = request.META.get("HTTP_AUTHORIZATION", "")
        if auth_header.startswith(("Token ", "Bearer ")):
            token_key = auth_header.split(" ", 1)[1].strip()
    if not token_key:
        return False
    try:
        from rest_framework.authtoken.models import Token
        return Token.objects.filter(key=token_key, user__is_active=True).exists()
    except Exception:
        return False


def live_stream_feed(request, camera_id="CAM-02"):
    """
    Returns an MJPEG stream processed in real-time by the YOLOv8 and AI Engine pipeline.
    """
    if not _is_stream_request_authorized(request):
        return HttpResponse(b"Unauthorized", status=401)
    stream_service.set_active_camera(camera_id)
    mode_param = request.GET.get("mode")
    force_mode = request.GET.get("force_mode") == "1"
    if mode_param in ["webcam", "simulated", "browser"] and mode_param != stream_service.mode:
        # Never let a passive viewer's default ?mode=webcam clobber an active browser/paired stream
        if force_mode or not (mode_param == "webcam" and stream_service.has_fresh_browser_stream()):
            stream_service.set_mode(mode_param)

    return MJPEGStreamingResponse(camera_id=camera_id)

def default_live_feed(request):
    return live_stream_feed(request, "CAM-02")

def stream_snapshot(request):
    if not _is_stream_request_authorized(request):
        return HttpResponse(b"Unauthorized", status=401)
    frame = stream_service.get_latest_snapshot()
    if frame is None:
        return HttpResponse(b"", status=404, content_type="image/jpeg")
    return HttpResponse(frame, content_type="image/jpeg")


class StreamTelemetryAPIView(APIView):
    def get(self, request):
        camera_id = request.query_params.get("camera_id")
        if camera_id:
            return Response(ai_engine_service.get_context(camera_id).latest_telemetry)
        return Response(ai_engine_service.latest_telemetry)


class StreamModeAPIView(APIView):
    """
    Manages active video stream mode: 'webcam', 'simulated', or 'browser'.
    Serializes transitions and returns confirmed camera health state.
    """
    def get(self, request):
        return Response({
            "mode": stream_service.mode,
            "active_source": stream_service.get_active_source(),
            "camera": stream_service.get_camera_status(),
        })

    def post(self, request):
        data = request.data or {}
        mode = data.get("mode")
        if not mode or mode not in ["webcam", "simulated", "browser"]:
            return Response(
                {"error": f"Invalid mode '{mode}'. Supported modes are: ['webcam', 'simulated', 'browser']"},
                status=status.HTTP_400_BAD_REQUEST,
            )

        success, message = stream_service.set_mode(mode)
        if not success:
            return Response({"error": message}, status=status.HTTP_400_BAD_REQUEST)

        return Response({
            "status": "success",
            "mode": stream_service.mode,
            "message": message,
            "active_source": stream_service.get_active_source(),
            "camera": stream_service.get_camera_status(),
        })


class CameraFrameIngestAPIView(APIView):
    """
    Accepts JPEG frames pushed from browser-permitted PC integrated or mobile phone cameras
    (or QR-paired remote cameras using a scoped single-camera pairing token)
    and routes them through TRINETRA's real YOLOv8 + Kalman-IoU + behavior pipeline.
    """
    permission_classes = []

    def post(self, request):
        content_type = (request.content_type or "").lower()
        jpeg_bytes = None
        if content_type.startswith("image/"):
            camera_id = (
                request.GET.get("camera_id")
                or request.GET.get("cameraId")
                or "CAM-02"
            ).strip()
            jpeg_bytes = request.body
        else:
            camera_id = (
                request.POST.get("camera_id")
                or request.POST.get("cameraId")
                or request.GET.get("camera_id")
                or request.GET.get("cameraId")
                or "CAM-02"
            ).strip()
            uploaded = request.FILES.get("frame")
            if uploaded is not None:
                jpeg_bytes = uploaded.read()

        # Check scoped pairing token first (works for remote QR-paired phones/PCs even when REQUIRE_AUTH=True)
        pairing_token = (
            request.META.get("HTTP_X_PAIRING_TOKEN", "")
            or request.POST.get("pairing_token", "")
            or request.GET.get("pairing_token", "")
        ).strip()
        paired_ok = bool(pairing_token and pairing_service.validate_and_record_frame(pairing_token, camera_id))

        if not paired_ok and not _is_stream_request_authorized(request):
            return Response({"error": "Authentication or valid pairing token required."}, status=status.HTTP_401_UNAUTHORIZED)

        if not jpeg_bytes:
            return Response(
                {"error": "Provide a JPEG image as multipart field 'frame' or raw 'image/jpeg' body."},
                status=status.HTTP_400_BAD_REQUEST,
            )

        ok, payload = stream_service.ingest_frame(jpeg_bytes, camera_id=camera_id)
        return Response(payload, status=status.HTTP_200_OK if ok else status.HTTP_400_BAD_REQUEST)


class AIStatusAPIView(APIView):
    def get(self, request):
        camera_id = request.query_params.get("camera_id") or ai_engine_service.active_camera_id
        ctx = ai_engine_service.get_context(camera_id)
        return Response({
            "cameraId": camera_id,
            "detectorLoaded": ai_engine_service.detector.is_loaded,
            "detectorStatus": ai_engine_service.detector.status,
            "modelPath": getattr(settings, "YOLO_MODEL_PATH", "ai_engine/models/yolov8s.pt"),
            "confidenceThreshold": getattr(settings, "CONFIDENCE_THRESHOLD", 0.45),
            "loiteringEnabled": ai_engine_service.config.is_enabled("loitering"),
            "loiteringDistanceThreshold": ctx.loitering_detector.distance_threshold,
            "loiteringTimeThreshold": ctx.loitering_detector.time_threshold,
            "activeTrackingCount": len(ctx.loitering_detector.person_states),
            "avgInferenceLatencyMs": ai_engine_service.get_average_inference_latency_ms(),
            "weaponDetector": ai_engine_service.weapon_detector.get_status_info(),
            "zones": ctx.zone_monitor.to_dict(),
            "telemetry": ctx.latest_telemetry,
        })


class ZoneConfigAPIView(APIView):
    """Manage per-camera restricted polygon zones and virtual tripwires dynamically."""
    def get(self, request):
        camera_id = request.query_params.get("camera_id") or ai_engine_service.active_camera_id
        ctx = ai_engine_service.get_context(camera_id)
        return Response({"cameraId": camera_id, **ctx.zone_monitor.to_dict()})

    def post(self, request):
        data = request.data or {}
        camera_id = data.get("cameraId") or data.get("camera_id") or ai_engine_service.active_camera_id
        ctx = ai_engine_service.get_context(camera_id)
        kind = str(data.get("type") or "zone").lower()
        normalized = bool(data.get("normalized", True))

        if kind == "tripwire":
            wire_id = str(data.get("id") or f"TW-{len(ctx.zone_monitor.tripwires) + 1:02d}")
            pt1 = data.get("pt1")
            pt2 = data.get("pt2")
            if not (isinstance(pt1, (list, tuple)) and len(pt1) == 2 and isinstance(pt2, (list, tuple)) and len(pt2) == 2):
                return Response({"error": "Tripwire requires 'pt1' and 'pt2' [x, y] pairs."}, status=status.HTTP_400_BAD_REQUEST)
            ctx.zone_monitor.add_tripwire(
                wire_id,
                (float(pt1[0]), float(pt1[1])),
                (float(pt2[0]), float(pt2[1])),
                name=str(data.get("name") or wire_id),
                normalized=normalized,
            )
            return Response({"status": "saved", "cameraId": camera_id, **ctx.zone_monitor.to_dict()}, status=status.HTTP_201_CREATED)

        zone_id = str(data.get("id") or f"ZONE-{len(ctx.zone_monitor.zones) + 1:02d}")
        polygon = data.get("polygon")
        if not (isinstance(polygon, list) and len(polygon) >= 3):
            return Response({"error": "Restricted zone requires 'polygon' with at least 3 [x, y] points."}, status=status.HTTP_400_BAD_REQUEST)
        pts = [(float(p[0]), float(p[1])) for p in polygon]
        ctx.zone_monitor.add_zone(
            zone_id,
            pts,
            name=str(data.get("name") or zone_id),
            normalized=normalized,
        )
        return Response({"status": "saved", "cameraId": camera_id, **ctx.zone_monitor.to_dict()}, status=status.HTTP_201_CREATED)

    def delete(self, request):
        camera_id = request.query_params.get("camera_id") or (request.data or {}).get("cameraId") or ai_engine_service.active_camera_id
        target_id = request.query_params.get("id") or (request.data or {}).get("id")
        if not target_id:
            return Response({"error": "Missing 'id' parameter."}, status=status.HTTP_400_BAD_REQUEST)
        ctx = ai_engine_service.get_context(camera_id)
        removed = ctx.zone_monitor.remove_zone(target_id) or ctx.zone_monitor.remove_tripwire(target_id)
        if not removed:
            return Response({"error": f"Zone or tripwire '{target_id}' not found."}, status=status.HTTP_404_NOT_FOUND)
        return Response({"status": "deleted", "cameraId": camera_id, **ctx.zone_monitor.to_dict()})


class AlertTogglesAPIView(APIView):
    """Read or update per-behavior ON/OFF alert toggles (persisted in DB, enforced in _persist_alert)."""
    def get(self, request):
        return Response(ai_engine_service.get_alert_toggles())

    def post(self, request):
        data = request.data or {}
        raw_toggles = data.get("toggles") if isinstance(data.get("toggles"), dict) else data
        updated = ai_engine_service.apply_alert_toggles(raw_toggles, persist=True)
        return Response({"status": "updated", **updated})


class LoiteringSettingsAPIView(APIView):
    """Read or update loitering alert enable toggle & user-defined dwell time threshold (persisted in DB)."""
    def get(self, request):
        return Response(ai_engine_service.get_loitering_settings())

    def post(self, request):
        data = request.data or {}
        camera_id = data.get("cameraId") or data.get("camera_id")

        enabled = None
        if "enabled" in data:
            enabled = bool(data["enabled"])

        time_threshold = None
        if "timeThreshold" in data:
            try:
                val = float(data["timeThreshold"])
            except (TypeError, ValueError):
                return Response({"error": "timeThreshold must be a number (seconds)."}, status=status.HTTP_400_BAD_REQUEST)
            if not (1.0 <= val <= 3600.0):
                return Response({"error": "timeThreshold must be between 1 and 3600 seconds."}, status=status.HTTP_400_BAD_REQUEST)
            time_threshold = val

        distance_threshold = None
        if "distanceThreshold" in data:
            try:
                val = float(data["distanceThreshold"])
            except (TypeError, ValueError):
                return Response({"error": "distanceThreshold must be a number (pixels)."}, status=status.HTTP_400_BAD_REQUEST)
            if not (10.0 <= val <= 500.0):
                return Response({"error": "distanceThreshold must be between 10 and 500 pixels."}, status=status.HTTP_400_BAD_REQUEST)
            distance_threshold = val

        updated = ai_engine_service.apply_loitering_settings(
            enabled=enabled,
            time_threshold=time_threshold,
            distance_threshold=distance_threshold,
            camera_id=camera_id,
            persist=True,
        )
        return Response({"status": "updated", **updated})


class TriggerLoiteringDemoAPIView(APIView):
    def post(self, request):
        data = request.data or {}
        camera_id = data.get("cameraId") or data.get("camera_id") or ai_engine_service.active_camera_id
        ai_engine_service._handle_loitering_alert({
            "track_id": 104,
            "dwell_time": 12.5,
            "displacement": 24.0,
            "pos": (320, 240),
        }, camera_id=camera_id)
        return Response({"status": "alert_emitted", "subjectId": "TRK-104", "camera": camera_id})


def _is_training_admin(request) -> bool:
    """Enforces authenticated staff access for mutating model/training operations when REQUIRE_AUTH=True."""
    if not getattr(settings, "REQUIRE_AUTH", False):
        return True
    user = getattr(request, "user", None)
    return bool(user and user.is_authenticated and (user.is_staff or user.is_superuser))


class TrainingStatusAPIView(APIView):
    """Returns hardware capabilities, dataset readiness, weapon model status, and live training job state."""
    def get(self, request):
        refresh = str(request.query_params.get("refresh", "")).lower() in ("1", "true", "yes")
        if refresh:
            training_service.get_environment_info(force_refresh=True)
        return Response(training_service.get_status())


class TrainingStartAPIView(APIView):
    def post(self, request):
        if not _is_training_admin(request):
            return Response({"error": "Administrator privileges required."}, status=status.HTTP_403_FORBIDDEN)
        ok, message, code = training_service.start_training(request.data or {})
        payload = {"status": "started" if ok else "error", "message" if ok else "error": message}
        if ok:
            payload["training"] = training_service.get_status()
        return Response(payload, status=code)


class TrainingStopAPIView(APIView):
    def post(self, request):
        if not _is_training_admin(request):
            return Response({"error": "Administrator privileges required."}, status=status.HTTP_403_FORBIDDEN)
        ok, message, code = training_service.stop_training()
        payload = {"status": "stopping" if ok else "error", "message" if ok else "error": message}
        if ok:
            payload["training"] = training_service.get_status()
        return Response(payload, status=code)


class TrainingDatasetUploadAPIView(APIView):
    def post(self, request):
        if not _is_training_admin(request):
            return Response({"error": "Administrator privileges required."}, status=status.HTTP_403_FORBIDDEN)
        uploaded = request.FILES.get("dataset") or request.FILES.get("file")
        if uploaded is None:
            return Response({"error": "Upload a YOLOv8 dataset archive using field 'dataset'."}, status=status.HTTP_400_BAD_REQUEST)
        ok, payload, code = training_service.import_dataset_zip(uploaded)
        return Response(payload, status=code)


class TrainingWeightsUploadAPIView(APIView):
    def post(self, request):
        if not _is_training_admin(request):
            return Response({"error": "Administrator privileges required."}, status=status.HTTP_403_FORBIDDEN)
        uploaded = request.FILES.get("weights") or request.FILES.get("file")
        if uploaded is None:
            return Response({"error": "Upload a YOLOv8 .pt checkpoint using field 'weights'."}, status=status.HTTP_400_BAD_REQUEST)
        ok, payload, code = training_service.import_weights_file(uploaded)
        return Response(payload, status=code)


class TrainingReloadWeaponModelAPIView(APIView):
    def post(self, request):
        if not _is_training_admin(request):
            return Response({"error": "Administrator privileges required."}, status=status.HTTP_403_FORBIDDEN)
        conf_thresh = None
        raw_conf = (request.data or {}).get("confidenceThreshold")
        if raw_conf is not None:
            try:
                conf_thresh = max(0.1, min(0.95, float(raw_conf)))
            except (TypeError, ValueError):
                return Response({"error": "Invalid confidenceThreshold."}, status=status.HTTP_400_BAD_REQUEST)
        weapon_status = ai_engine_service.reload_weapon_detector(conf_thresh=conf_thresh)
        return Response({"status": "reloaded", "weaponDetector": weapon_status})


class AICapabilitiesAPIView(APIView):
    """Returns the honest, runtime-verified capability matrix across all 20 AI categories."""
    def get(self, request):
        return Response(ai_engine_service.get_capabilities())


class AIConfigAPIView(APIView):
    """Read or update modular AI toggles and Shop-Lite / Balanced / Accurate performance presets."""
    def get(self, request):
        return Response(ai_engine_service.config.to_dict())

    def post(self, request):
        if not _is_training_admin(request):
            return Response({"error": "Administrator privileges required."}, status=status.HTTP_403_FORBIDDEN)
        try:
            updated = ai_engine_service.apply_config(request.data or {})
            return Response({"status": "updated", **updated})
        except ValueError as exc:
            return Response({"error": str(exc)}, status=status.HTTP_400_BAD_REQUEST)


class AnalyzeMediaAPIView(APIView):
    """Accepts an uploaded image or short video and returns multi-module detections + annotated preview."""
    def post(self, request):
        if not _is_stream_request_authorized(request):
            return Response({"error": "Authentication required."}, status=status.HTTP_401_UNAUTHORIZED)
        uploaded = request.FILES.get("file") or request.FILES.get("media")
        if uploaded is None:
            return Response({"error": "Upload an image or video file using field 'file'."}, status=status.HTTP_400_BAD_REQUEST)
        try:
            max_frames = max(1, min(40, int(request.POST.get("maxFrames", 16))))
        except (TypeError, ValueError):
            max_frames = 16
        ok, payload, code = analyze_uploaded_media(uploaded, ai_engine_service, max_video_frames=max_frames)
        return Response(payload, status=code)


def _resolve_pair_url(request, code: str) -> str:
    origin = (request.data or {}).get("origin") if hasattr(request, "data") and isinstance(request.data, dict) else None
    if not origin:
        origin = request.GET.get("origin") or request.META.get("HTTP_ORIGIN")
    if origin and str(origin).startswith(("http://", "https://")):
        return f"{str(origin).rstrip('/')}/pair/{code}"
    return request.build_absolute_uri(f"/pair/{code}")


class PairingListCreateAPIView(APIView):
    """List recent pairing requests or create a new QR/6-digit phone/PC camera pairing request."""
    def get(self, request):
        if not _is_stream_request_authorized(request):
            return Response({"error": "Authentication required."}, status=status.HTTP_401_UNAUTHORIZED)
        return Response({"sessions": pairing_service.list_requests()})

    def post(self, request):
        if not _is_stream_request_authorized(request):
            return Response({"error": "Authentication required."}, status=status.HTTP_401_UNAUTHORIZED)
        data = request.data or {}
        session = pairing_service.create_request(
            camera_id=data.get("cameraId") or data.get("camera_id") or "CAM-02",
            device_label=data.get("deviceLabel") or "Phone / PC Camera",
            requester_name=data.get("requesterName") or "TRINETRA Monitor",
            ttl_seconds=data.get("ttlSeconds") or 300,
        )
        pair_url = _resolve_pair_url(request, session["code"])
        try:
            qr_svg = render_qr_svg(pair_url)
        except Exception:
            qr_svg = ""
        return Response({**session, "pairUrl": pair_url, "qrSvg": qr_svg}, status=status.HTTP_201_CREATED)


class PairingDetailAPIView(APIView):
    """Public read endpoint so the invited phone/PC can inspect the incoming request before accepting."""
    permission_classes = []

    def get(self, request, code: str):
        session = pairing_service.get_request(code)
        if not session:
            return Response({"error": "Pairing code not found or expired."}, status=status.HTTP_404_NOT_FOUND)
        return Response(session)


def pairing_qr_svg_view(request, code: str):
    """Serves a locally generated QR SVG encoding the pairing URL (zero third-party services)."""
    session = pairing_service.get_request(code)
    if not session:
        return HttpResponse(b"Not found", status=404)
    pair_url = _resolve_pair_url(request, code)
    svg = render_qr_svg(pair_url)
    return HttpResponse(svg, content_type="image/svg+xml")


class PairingAcceptAPIView(APIView):
    """Public endpoint called when the invited phone/PC user taps 'Accept & Share Camera'."""
    permission_classes = []

    def post(self, request, code: str):
        device_name = (request.data or {}).get("deviceName", "")
        ok, payload, code_http = pairing_service.accept_request(code, remote_device_name=device_name)
        return Response(payload, status=code_http)


class PairingDeclineAPIView(APIView):
    """Public endpoint called when the invited phone/PC user taps 'Decline'."""
    permission_classes = []

    def post(self, request, code: str):
        ok, payload, code_http = pairing_service.decline_request(code)
        return Response(payload, status=code_http)


class PairingStopAPIView(APIView):
    """Stops sharing & immediately revokes the scoped ingest token."""
    permission_classes = []

    def post(self, request, code: str):
        data = request.data or {}
        tok = (
            request.META.get("HTTP_X_PAIRING_TOKEN", "")
            or data.get("ingestToken", "")
            or data.get("pairingToken", "")
        ).strip()
        is_admin = _is_stream_request_authorized(request) and not tok
        ok, payload, code_http = pairing_service.stop_request(code, pairing_token=tok, allow_admin=is_admin)
        return Response(payload, status=code_http)
