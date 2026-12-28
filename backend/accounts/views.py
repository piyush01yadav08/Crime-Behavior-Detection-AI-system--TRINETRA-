from django.contrib.auth import authenticate, get_user_model
from django.contrib.auth.password_validation import validate_password
from django.core.exceptions import ValidationError
from rest_framework import status
from rest_framework.authentication import TokenAuthentication
from rest_framework.authtoken.models import Token
from rest_framework.permissions import AllowAny, IsAuthenticated
from rest_framework.response import Response
from rest_framework.views import APIView

User = get_user_model()


def serialize_user(user) -> dict:
    full_name = f"{user.first_name} {user.last_name}".strip() or user.username
    return {
        "id": user.id,
        "username": user.username,
        "email": user.email,
        "name": full_name,
        "role": "Administrator" if (user.is_staff or user.is_superuser) else "Operator",
        "isStaff": bool(user.is_staff),
        "isSuperuser": bool(user.is_superuser),
        "dateJoined": user.date_joined.isoformat() if user.date_joined else None,
        "lastLogin": user.last_login.isoformat() if user.last_login else None,
    }


class RegisterAPIView(APIView):
    permission_classes = [AllowAny]
    authentication_classes = []

    def post(self, request):
        data = request.data or {}
        username = str(data.get("username") or "").strip()
        email = str(data.get("email") or "").strip().lower()
        password = str(data.get("password") or "")
        name = str(data.get("name") or "").strip()

        if not username:
            if email and "@" in email:
                username = email.split("@")[0]
            else:
                return Response({"error": "Username or valid email is required."}, status=status.HTTP_400_BAD_REQUEST)

        if User.objects.filter(username__iexact=username).exists():
            return Response({"error": "Username is already registered."}, status=status.HTTP_400_BAD_REQUEST)

        if email and User.objects.filter(email__iexact=email).exists():
            return Response({"error": "Email address is already registered."}, status=status.HTTP_400_BAD_REQUEST)

        if len(password) < 8:
            return Response({"error": "Password must be at least 8 characters long."}, status=status.HTTP_400_BAD_REQUEST)

        try:
            validate_password(password)
        except ValidationError as exc:
            return Response({"error": " ".join(exc.messages)}, status=status.HTTP_400_BAD_REQUEST)

        first_name, last_name = "", ""
        if name:
            parts = name.split(" ", 1)
            first_name = parts[0]
            last_name = parts[1] if len(parts) > 1 else ""

        # First registered account becomes administrator for clean bootstrap
        is_first_user = not User.objects.exists()
        user = User.objects.create_user(
            username=username,
            email=email,
            password=password,
            first_name=first_name,
            last_name=last_name,
            is_staff=is_first_user,
            is_superuser=is_first_user,
        )
        token, _ = Token.objects.get_or_create(user=user)
        return Response(
            {
                "token": token.key,
                "user": serialize_user(user),
                "isFirstUser": is_first_user,
            },
            status=status.HTTP_201_CREATED,
        )


class LoginAPIView(APIView):
    permission_classes = [AllowAny]
    authentication_classes = []

    def post(self, request):
        data = request.data or {}
        identifier = str(data.get("username") or data.get("email") or "").strip()
        password = str(data.get("password") or "")

        if not identifier or not password:
            return Response({"error": "Username/email and password are required."}, status=status.HTTP_400_BAD_REQUEST)

        username = identifier
        if "@" in identifier:
            matched = User.objects.filter(email__iexact=identifier).first()
            if matched:
                username = matched.username

        user = authenticate(request, username=username, password=password)
        if user is None or not user.is_active:
            return Response({"error": "Invalid credentials or inactive account."}, status=status.HTTP_401_UNAUTHORIZED)

        token, _ = Token.objects.get_or_create(user=user)
        return Response({"token": token.key, "user": serialize_user(user)})


class LogoutAPIView(APIView):
    permission_classes = [AllowAny]

    def post(self, request):
        auth_header = request.META.get("HTTP_AUTHORIZATION", "")
        if auth_header.startswith(("Token ", "Bearer ")):
            key = auth_header.split(" ", 1)[1].strip()
            Token.objects.filter(key=key).delete()
        elif request.user and request.user.is_authenticated:
            Token.objects.filter(user=request.user).delete()
        return Response({"status": "logged_out"})


class MeAPIView(APIView):
    authentication_classes = [TokenAuthentication]
    permission_classes = [IsAuthenticated]

    def get(self, request):
        return Response({"user": serialize_user(request.user)})


class UsersCountAPIView(APIView):
    """Allows the login page to show whether first-time admin setup is needed."""
    permission_classes = [AllowAny]
    authentication_classes = []

    def get(self, request):
        return Response({"hasUsers": User.objects.exists(), "count": User.objects.count()})
