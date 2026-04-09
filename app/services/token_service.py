from __future__ import annotations

import base64
import json
from datetime import datetime, timedelta, timezone
from typing import Any

import httpx

from app.models import TokenBundle, utc_now_iso


class TokenService:
    TOKEN_URL = "https://auth.openai.com/oauth/token"
    DEFAULT_CLIENT_ID = "app_EMoamEEZ73f0CkXaXp7hrann"
    DEFAULT_REDIRECT_URI = "http://localhost:1455/auth/callback"

    @staticmethod
    def decode_jwt_payload(token: str | None) -> dict[str, Any]:
        text = str(token or "").strip()
        if not text or "." not in text:
            return {}
        try:
            parts = text.split(".")
            if len(parts) < 2:
                return {}
            payload_b64 = parts[1]
            padding = "=" * (-len(payload_b64) % 4)
            payload_raw = base64.urlsafe_b64decode((payload_b64 + padding).encode("utf-8"))
            payload = json.loads(payload_raw.decode("utf-8"))
            return payload if isinstance(payload, dict) else {}
        except Exception:
            return {}

    def extract_profile(self, tokens: TokenBundle) -> dict[str, Any]:
        access_claims = self.decode_jwt_payload(tokens.access_token)
        id_claims = self.decode_jwt_payload(tokens.id_token)
        auth_claims = {}
        for claims in (access_claims, id_claims):
            auth_obj = claims.get("https://api.openai.com/auth")
            if isinstance(auth_obj, dict):
                auth_claims = auth_obj
                break
        profile_claims = {}
        for claims in (access_claims, id_claims):
            profile_obj = claims.get("https://api.openai.com/profile")
            if isinstance(profile_obj, dict):
                profile_claims = profile_obj
                break

        email = (
            profile_claims.get("email")
            or id_claims.get("email")
            or access_claims.get("email")
            or ""
        )
        plan_type = auth_claims.get("chatgpt_plan_type") or "free"
        account_id = (
            tokens.account_id
            or auth_claims.get("chatgpt_account_id")
            or ""
        )
        return {
            "email": str(email or "").strip().lower(),
            "plan_type": str(plan_type or "free").strip().lower(),
            "account_id": str(account_id or "").strip(),
        }

    def infer_client_id(self, tokens: TokenBundle) -> str:
        access_claims = self.decode_jwt_payload(tokens.access_token)
        id_claims = self.decode_jwt_payload(tokens.id_token)
        aud = id_claims.get("aud")
        if isinstance(aud, list) and aud:
            return str(aud[0])
        if isinstance(aud, str) and aud:
            return aud
        return str(access_claims.get("client_id") or self.DEFAULT_CLIENT_ID)

    def token_expires_at(self, token: str | None) -> datetime | None:
        claims = self.decode_jwt_payload(token)
        exp = claims.get("exp")
        if not exp:
            return None
        try:
            return datetime.fromtimestamp(int(exp), tz=timezone.utc)
        except Exception:
            return None

    def is_access_token_fresh(self, tokens: TokenBundle, min_ttl_seconds: int = 300) -> bool:
        expires_at = self.token_expires_at(tokens.access_token)
        if not expires_at:
            return False
        return expires_at > datetime.now(timezone.utc) + timedelta(seconds=min_ttl_seconds)

    def refresh_tokens(self, tokens: TokenBundle, timeout: int = 30) -> TokenBundle:
        refresh_token = str(tokens.refresh_token or "").strip()
        if not refresh_token:
            raise ValueError("账号缺少 refresh_token，无法刷新")

        data = {
            "client_id": self.infer_client_id(tokens),
            "grant_type": "refresh_token",
            "refresh_token": refresh_token,
        }
        headers = {
            "Accept": "application/json",
            "Content-Type": "application/x-www-form-urlencoded",
            "User-Agent": (
                "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
                "AppleWebKit/537.36 (KHTML, like Gecko) Chrome/123.0.0.0 Safari/537.36"
            ),
        }
        with httpx.Client(timeout=timeout, follow_redirects=True) as client:
            response = client.post(self.TOKEN_URL, data=data, headers=headers)
            if response.status_code >= 400:
                data["redirect_uri"] = self.DEFAULT_REDIRECT_URI
                response = client.post(self.TOKEN_URL, data=data, headers=headers)
            response.raise_for_status()
            payload = response.json()

        refreshed = TokenBundle(
            access_token=str(payload.get("access_token") or "").strip(),
            id_token=str(payload.get("id_token") or tokens.id_token or "").strip(),
            refresh_token=str(payload.get("refresh_token") or refresh_token).strip(),
            account_id=str(tokens.account_id or "").strip(),
        )
        profile = self.extract_profile(refreshed)
        if profile["account_id"] and not refreshed.account_id:
            refreshed.account_id = profile["account_id"]
        if not refreshed.access_token:
            raise ValueError("刷新成功但未返回 access_token")
        return refreshed

    def ensure_fresh_tokens(self, tokens: TokenBundle) -> tuple[TokenBundle, str | None]:
        if self.is_access_token_fresh(tokens):
            return tokens, None
        refreshed = self.refresh_tokens(tokens)
        return refreshed, utc_now_iso()
