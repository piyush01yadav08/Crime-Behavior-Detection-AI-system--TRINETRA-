"""
Scoped Camera Pairing Request Service (QR Code / 6-Digit Code).

Allows a main TRINETRA monitor to issue a short-lived pairing request for a
phone or another PC's camera. When the remote user opens the link/QR and taps
Accept, the browser requests native camera permission and streams frames using
a temporary, single-camera-scoped ingest token (never exposing admin credentials).
"""
import logging
import secrets
import threading
import time
from typing import Any, Dict, List, Optional, Tuple

logger = logging.getLogger(__name__)

DEFAULT_PAIRING_TTL_SECONDS = 300  # 5 minutes to accept
MAX_STREAM_SESSION_SECONDS = 12 * 3600  # 12 hours max active stream once accepted


class CameraPairingService:
    def __init__(self):
        self._lock = threading.Lock()
        self._sessions: Dict[str, Dict[str, Any]] = {}  # code -> session dict
        self._tokens: Dict[str, str] = {}               # ingest_token -> code

    @staticmethod
    def _broadcast(event_type: str, payload: Dict[str, Any]):
        try:
            from alerts.views import _broadcast_ws
            _broadcast_ws(event_type, payload)
        except Exception:
            pass

    def _prune_locked(self, now: float):
        expired_codes = []
        for code, s in self._sessions.items():
            if s["status"] == "pending" and now >= s["expires_at"]:
                s["status"] = "expired"
            elif s["status"] in ("accepted", "streaming") and now >= s["stream_expires_at"]:
                s["status"] = "expired"
                tok = s.get("ingest_token")
                if tok:
                    self._tokens.pop(tok, None)
            if (now - s["created_at"]) > 24 * 3600:
                expired_codes.append(code)
        for code in expired_codes:
            s = self._sessions.pop(code, None)
            if s and s.get("ingest_token"):
                self._tokens.pop(s["ingest_token"], None)

    @staticmethod
    def _public_view(s: Dict[str, Any], include_token: bool = False) -> Dict[str, Any]:
        now = time.time()
        view = {
            "code": s["code"],
            "cameraId": s["camera_id"],
            "deviceLabel": s["device_label"],
            "requesterName": s["requester_name"],
            "remoteDeviceName": s.get("remote_device_name") or "",
            "status": s["status"],
            "createdAt": s["created_at"],
            "expiresAt": s["expires_at"],
            "expiresInSeconds": max(0, int(round(s["expires_at"] - now))),
            "framesReceived": s["frames_received"],
            "lastFrameAt": s.get("last_frame_at"),
            "pairPath": f"/pair/{s['code']}",
        }
        if include_token and s.get("ingest_token"):
            view["ingestToken"] = s["ingest_token"]
        return view

    def create_request(
        self,
        camera_id: str = "CAM-02",
        device_label: str = "Phone / PC Camera",
        requester_name: str = "TRINETRA Monitor",
        ttl_seconds: int = DEFAULT_PAIRING_TTL_SECONDS,
    ) -> Dict[str, Any]:
        now = time.time()
        clean_cam = str(camera_id or "CAM-02").strip()[:40]
        clean_label = str(device_label or "Phone / PC Camera").strip()[:60]
        clean_req = str(requester_name or "TRINETRA Monitor").strip()[:60]
        ttl = max(60, min(1800, int(ttl_seconds or DEFAULT_PAIRING_TTL_SECONDS)))

        with self._lock:
            self._prune_locked(now)
            code = None
            for _ in range(50):
                cand = f"{secrets.randbelow(900000) + 100000}"
                if cand not in self._sessions or self._sessions[cand]["status"] in ("expired", "declined", "stopped"):
                    code = cand
                    break
            if code is None:
                code = f"{secrets.randbelow(900000) + 100000}"

            ingest_token = secrets.token_urlsafe(24)
            session = {
                "code": code,
                "camera_id": clean_cam,
                "device_label": clean_label,
                "requester_name": clean_req,
                "remote_device_name": "",
                "status": "pending",
                "ingest_token": ingest_token,
                "created_at": now,
                "expires_at": now + ttl,
                "stream_expires_at": now + MAX_STREAM_SESSION_SECONDS,
                "frames_received": 0,
                "last_frame_at": None,
            }
            self._sessions[code] = session
            self._tokens[ingest_token] = code
            view = self._public_view(session)

        self._broadcast("camera_pairing_update", view)
        return view

    def list_requests(self) -> List[Dict[str, Any]]:
        now = time.time()
        with self._lock:
            self._prune_locked(now)
            items = sorted(self._sessions.values(), key=lambda s: s["created_at"], reverse=True)[:20]
            return [self._public_view(s) for s in items]

    def get_request(self, code: str) -> Optional[Dict[str, Any]]:
        clean = str(code or "").strip()
        now = time.time()
        with self._lock:
            self._prune_locked(now)
            s = self._sessions.get(clean)
            if not s:
                return None
            return self._public_view(s)

    def accept_request(self, code: str, remote_device_name: str = "") -> Tuple[bool, Dict[str, Any], int]:
        clean = str(code or "").strip()
        now = time.time()
        with self._lock:
            self._prune_locked(now)
            s = self._sessions.get(clean)
            if not s:
                return False, {"error": "Pairing code not found."}, 404
            if s["status"] == "expired":
                return False, {"error": "Pairing request has expired. Generate a new code."}, 410
            if s["status"] in ("declined", "stopped"):
                return False, {"error": f"Pairing request is already {s['status']}."}, 409
            s["status"] = "accepted"
            s["stream_expires_at"] = now + MAX_STREAM_SESSION_SECONDS
            if remote_device_name:
                s["remote_device_name"] = str(remote_device_name).strip()[:60]
            view_pub = self._public_view(s)
            view_with_tok = self._public_view(s, include_token=True)

        self._broadcast("camera_pairing_update", view_pub)
        return True, view_with_tok, 200

    def decline_request(self, code: str) -> Tuple[bool, Dict[str, Any], int]:
        clean = str(code or "").strip()
        now = time.time()
        with self._lock:
            self._prune_locked(now)
            s = self._sessions.get(clean)
            if not s:
                return False, {"error": "Pairing code not found."}, 404
            s["status"] = "declined"
            tok = s.pop("ingest_token", None)
            if tok:
                self._tokens.pop(tok, None)
            view = self._public_view(s)

        self._broadcast("camera_pairing_update", view)
        return True, view, 200

    def stop_request(self, code: str, pairing_token: str = "", allow_admin: bool = False) -> Tuple[bool, Dict[str, Any], int]:
        clean = str(code or "").strip()
        now = time.time()
        with self._lock:
            self._prune_locked(now)
            s = self._sessions.get(clean)
            if not s:
                return False, {"error": "Pairing code not found."}, 404
            if not allow_admin and (not pairing_token or s.get("ingest_token") != pairing_token):
                return False, {"error": "Valid pairing token or admin auth required to stop session."}, 403
            s["status"] = "stopped"
            tok = s.pop("ingest_token", None)
            if tok:
                self._tokens.pop(tok, None)
            view = self._public_view(s)

        self._broadcast("camera_pairing_update", view)
        return True, view, 200

    def validate_and_record_frame(self, token: str, camera_id: str) -> bool:
        """
        Validates a scoped pairing ingest token strictly for its bound camera_id.
        Marks accepted session as 'streaming' on first frame.
        """
        if not token:
            return False
        now = time.time()
        notify = None
        with self._lock:
            self._prune_locked(now)
            code = self._tokens.get(token)
            if not code:
                return False
            s = self._sessions.get(code)
            if not s or s.get("ingest_token") != token:
                return False
            if s["status"] not in ("accepted", "streaming"):
                return False
            if s["camera_id"] != camera_id:
                return False
            was_accepted = s["status"] == "accepted"
            s["status"] = "streaming"
            s["frames_received"] += 1
            s["last_frame_at"] = now
            if was_accepted:
                notify = self._public_view(s)

        if notify is not None:
            self._broadcast("camera_pairing_update", notify)
        return True


pairing_service = CameraPairingService()
