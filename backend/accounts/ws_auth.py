from urllib.parse import parse_qs
from channels.db import database_sync_to_async
from channels.middleware import BaseMiddleware
from django.contrib.auth.models import AnonymousUser


@database_sync_to_async
def _get_user_from_token(token_key: str):
    if not token_key:
        return AnonymousUser()
    try:
        from rest_framework.authtoken.models import Token
        token = Token.objects.select_related("user").get(key=token_key)
        if token.user and token.user.is_active:
            return token.user
    except Exception:
        pass
    return AnonymousUser()


class TokenAuthMiddleware(BaseMiddleware):
    """
    Authenticates Django Channels WebSocket connections via ?token=<key>
    or Authorization: Token <key> header.
    """
    async def __call__(self, scope, receive, send):
        token_key = ""
        query_string = scope.get("query_string", b"").decode("utf-8", errors="ignore")
        params = parse_qs(query_string)
        if "token" in params and params["token"]:
            token_key = params["token"][0].strip()

        if not token_key:
            headers = dict(scope.get("headers") or [])
            auth_header = headers.get(b"authorization", b"").decode("utf-8", errors="ignore")
            if auth_header.startswith(("Token ", "Bearer ")):
                token_key = auth_header.split(" ", 1)[1].strip()

        if token_key:
            scope["user"] = await _get_user_from_token(token_key)
        elif "user" not in scope:
            scope["user"] = AnonymousUser()

        return await super().__call__(scope, receive, send)
