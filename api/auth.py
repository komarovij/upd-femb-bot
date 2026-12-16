# -*- coding: utf-8 -*-
from __future__ import annotations

import hashlib
import hmac
import json
import time
from dataclasses import dataclass
from typing import Optional
from urllib.parse import parse_qsl

from fastapi import Header, HTTPException, status

import config
from handlers.secret_moderation import mute_until

MAX_AUTH_AGE_SECONDS = 86400


@dataclass(frozen=True)
class TelegramWebAppUser:
    user_id: int
    username: str
    first_name: str
    last_name: str
    auth_date: int


def _get_bot_token() -> str:
    token = getattr(config, "BOT_TOKEN", "") or getattr(config, "TOKEN", "")
    if not token:
        raise RuntimeError("BOT_TOKEN is not configured")
    return str(token).strip()


def verify_telegram_init_data(init_data: str) -> TelegramWebAppUser:
    if not init_data or not init_data.strip():
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="\u041e\u0442\u0441\u0443\u0442\u0441\u0442\u0432\u0443\u0435\u0442 initData Telegram",
        )

    pairs = parse_qsl(init_data.strip(), keep_blank_values=True)
    data: dict[str, str] = {}
    received_hash = ""

    for key, value in pairs:
        if key == "hash":
            received_hash = value
        else:
            data[key] = value

    if not received_hash:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="\u041d\u0435\u043a\u043e\u0440\u0440\u0435\u043a\u0442\u043d\u0430\u044f \u043f\u043e\u0434\u043f\u0438\u0441\u044c initData",
        )

    data_check_string = "\n".join(
        f"{key}={data[key]}" for key in sorted(data)
    )

    bot_token = _get_bot_token()
    secret_key = hmac.new(
        b"WebAppData",
        bot_token.encode("utf-8"),
        hashlib.sha256,
    ).digest()
    calculated_hash = hmac.new(
        secret_key,
        data_check_string.encode("utf-8"),
        hashlib.sha256,
    ).hexdigest()

    if not hmac.compare_digest(calculated_hash, received_hash):
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="\u041f\u043e\u0434\u043f\u0438\u0441\u044c initData \u043d\u0435 \u043f\u0440\u043e\u0448\u043b\u0430 \u043f\u0440\u043e\u0432\u0435\u0440\u043a\u0443",
        )

    try:
        auth_date = int(data.get("auth_date", "0"))
    except ValueError as exc:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="\u041d\u0435\u043a\u043e\u0440\u0440\u0435\u043a\u0442\u043d\u043e\u0435 \u0432\u0440\u0435\u043c\u044f \u0430\u0432\u0442\u043e\u0440\u0438\u0437\u0430\u0446\u0438\u0438",
        ) from exc

    now_ts = int(time.time())
    if auth_date <= 0 or now_ts - auth_date > MAX_AUTH_AGE_SECONDS:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="\u0421\u0435\u0441\u0441\u0438\u044f Mini App \u0443\u0441\u0442\u0430\u0440\u0435\u043b\u0430, \u043e\u0442\u043a\u0440\u043e\u0439\u0442\u0435 \u0437\u0430\u043d\u043e\u0432\u043e",
        )

    raw_user = data.get("user", "")
    if not raw_user:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="\u0414\u0430\u043d\u043d\u044b\u0435 \u043f\u043e\u043b\u044c\u0437\u043e\u0432\u0430\u0442\u0435\u043b\u044f \u043d\u0435 \u043d\u0430\u0439\u0434\u0435\u043d\u044b",
        )

    try:
        user_obj = json.loads(raw_user)
        user_id = int(user_obj["id"])
    except (ValueError, KeyError, TypeError) as exc:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="\u041e\u0448\u0438\u0431\u043a\u0430 \u0447\u0442\u0435\u043d\u0438\u044f \u043f\u0440\u043e\u0444\u0438\u043b\u044f Telegram",
        ) from exc

    return TelegramWebAppUser(
        user_id=user_id,
        username=str(user_obj.get("username") or ""),
        first_name=str(user_obj.get("first_name") or ""),
        last_name=str(user_obj.get("last_name") or ""),
        auth_date=auth_date,
    )


async def get_current_webapp_user(
    x_telegram_init_data: Optional[str] = Header(default=None, alias="X-Telegram-Init-Data"),
) -> TelegramWebAppUser:
    user = verify_telegram_init_data(x_telegram_init_data or "")

    if await mute_until(user.user_id) > 0:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="\u0414\u043e\u0441\u0442\u0443\u043f \u043a Mini App \u043e\u0433\u0440\u0430\u043d\u0438\u0447\u0435\u043d",
        )

    return user
