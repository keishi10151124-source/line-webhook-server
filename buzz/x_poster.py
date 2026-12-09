"""X (旧Twitter) に投稿する。X API の有料プランと4つのキーが必要。"""

import os

from requests_oauthlib import OAuth1Session

KEYS = ("X_API_KEY", "X_API_SECRET", "X_ACCESS_TOKEN", "X_ACCESS_SECRET")


def enabled():
    return all(os.environ.get(k) for k in KEYS)


def post(text):
    """投稿して URL を返す。"""
    session = OAuth1Session(
        os.environ["X_API_KEY"],
        client_secret=os.environ["X_API_SECRET"],
        resource_owner_key=os.environ["X_ACCESS_TOKEN"],
        resource_owner_secret=os.environ["X_ACCESS_SECRET"],
    )
    res = session.post("https://api.x.com/2/tweets", json={"text": text}, timeout=20)
    if res.status_code not in (200, 201):
        raise RuntimeError(f"X投稿エラー ({res.status_code}): {res.text[:200]}")
    tweet_id = res.json()["data"]["id"]
    return f"https://x.com/i/web/status/{tweet_id}"
