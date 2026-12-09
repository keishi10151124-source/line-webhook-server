"""LINE Messaging API: 署名の確認と、返信・プッシュ送信。"""

import base64
import hashlib
import hmac
import os

import requests

API = "https://api.line.me/v2/bot/message"
MAX_TEXT = 4900  # 1メッセージ5000文字まで


def verify_signature(body: bytes, signature: str) -> bool:
    """LINE_CHANNEL_SECRET があれば署名を確認する。未設定なら確認しない（開発用）。"""
    secret = os.environ.get("LINE_CHANNEL_SECRET")
    if not secret:
        return True
    digest = hmac.new(secret.encode(), body, hashlib.sha256).digest()
    expected = base64.b64encode(digest).decode()
    return hmac.compare_digest(expected, signature or "")


def _split(text):
    chunks = []
    while text:
        chunks.append(text[:MAX_TEXT])
        text = text[MAX_TEXT:]
    return [{"type": "text", "text": c} for c in chunks[:5]]


def _post(path, payload):
    token = os.environ.get("LINE_CHANNEL_ACCESS_TOKEN")
    if not token:
        print("[LINE] LINE_CHANNEL_ACCESS_TOKEN 未設定のため送信しません:", payload)
        return
    res = requests.post(
        f"{API}/{path}",
        json=payload,
        headers={"Authorization": f"Bearer {token}"},
        timeout=15,
    )
    if res.status_code != 200:
        print(f"[LINE] 送信エラー {res.status_code}: {res.text[:300]}")


def reply(reply_token, text):
    _post("reply", {"replyToken": reply_token, "messages": _split(text)})


def push(user_id, text):
    _post("push", {"to": user_id, "messages": _split(text)})
