"""YouTube Data API v3 からバズ動画を集めて、数字で順位をつける。

クォータ（1日10,000ユニット）の目安:
  急上昇の取得  videos.list   = 1
  キーワード検索 search.list   = 100
  チャンネル情報 channels.list = 1
"""

import os
import re
from datetime import datetime, timezone

import requests

API = "https://www.googleapis.com/youtube/v3"
TIMEOUT = 20


class YouTubeError(Exception):
    pass


def _key():
    key = os.environ.get("YOUTUBE_API_KEY")
    if not key:
        raise YouTubeError("YOUTUBE_API_KEY が設定されていません")
    return key


def _get(path, params):
    params = {**params, "key": _key()}
    res = requests.get(f"{API}/{path}", params=params, timeout=TIMEOUT)
    if res.status_code != 200:
        try:
            msg = res.json()["error"]["message"]
        except Exception:
            msg = res.text[:200]
        raise YouTubeError(f"YouTube API エラー ({res.status_code}): {msg}")
    return res.json()


def parse_duration(iso):
    """'PT1M5S' → 65 秒"""
    m = re.fullmatch(r"P(?:(\d+)D)?T?(?:(\d+)H)?(?:(\d+)M)?(?:(\d+)S)?", iso or "")
    if not m:
        return 0
    d, h, mi, s = (int(x or 0) for x in m.groups())
    return d * 86400 + h * 3600 + mi * 60 + s


def _video_details(ids):
    if not ids:
        return []
    data = _get("videos", {
        "part": "snippet,statistics,contentDetails",
        "id": ",".join(ids[:50]),
    })
    return data.get("items", [])


def _channel_subscribers(channel_ids):
    ids = list(dict.fromkeys(channel_ids))[:50]
    if not ids:
        return {}
    data = _get("channels", {"part": "statistics", "id": ",".join(ids)})
    out = {}
    for item in data.get("items", []):
        stats = item.get("statistics", {})
        if stats.get("hiddenSubscriberCount"):
            continue
        out[item["id"]] = int(stats.get("subscriberCount", 0))
    return out


def score_video(item, subscribers, now=None):
    """1本の動画の数字をまとめ、バズ度を計算する。"""
    now = now or datetime.now(timezone.utc)
    sn = item.get("snippet", {})
    st = item.get("statistics", {})
    views = int(st.get("viewCount", 0))
    likes = int(st.get("likeCount", 0))
    comments = int(st.get("commentCount", 0))
    published = datetime.fromisoformat(sn["publishedAt"].replace("Z", "+00:00"))
    hours = max((now - published).total_seconds() / 3600, 1.0)
    duration = parse_duration(item.get("contentDetails", {}).get("duration"))
    subs = subscribers.get(sn.get("channelId"))

    views_per_hour = views / hours
    engagement = (likes + comments) / views if views else 0.0
    # 登録者数の何倍再生されたか（チャンネルの実力以上に伸びた＝バズ）
    outlier = views / subs if subs else None

    # バズ度: 伸びる速さ × 反応率 × 登録者比の補正（数字は相対比較用）
    score = views_per_hour * (1 + engagement * 10)
    if outlier is not None:
        score *= min(1 + outlier, 20)

    return {
        "id": item["id"],
        "url": f"https://www.youtube.com/watch?v={item['id']}",
        "title": sn.get("title", ""),
        "channel": sn.get("channelTitle", ""),
        "description": (sn.get("description") or "")[:300],
        "tags": (sn.get("tags") or [])[:15],
        "published_at": sn.get("publishedAt"),
        "duration_sec": duration,
        "is_short": 0 < duration <= 180,
        "views": views,
        "likes": likes,
        "comments": comments,
        "subscribers": subs,
        "hours_since_publish": round(hours, 1),
        "views_per_hour": round(views_per_hour),
        "engagement_rate": round(engagement * 100, 2),
        "outlier_ratio": round(outlier, 2) if outlier is not None else None,
        "buzz_score": round(score),
    }


def _rank(items, limit):
    subs = _channel_subscribers([i["snippet"]["channelId"] for i in items])
    scored = [score_video(i, subs) for i in items]
    scored.sort(key=lambda v: v["buzz_score"], reverse=True)
    return scored[:limit]


def trending(region="JP", limit=10, category_id=None):
    """急上昇（人気）動画を取得してバズ度順に並べる。"""
    params = {
        "part": "snippet,statistics,contentDetails",
        "chart": "mostPopular",
        "regionCode": region,
        "maxResults": 50,
    }
    if category_id:
        params["videoCategoryId"] = category_id
    items = _get("videos", params).get("items", [])
    return _rank(items, limit)


def search(keyword, days=7, region="JP", limit=10, shorts_only=False):
    """キーワードで直近 days 日の動画を探し、バズ度順に並べる。"""
    after = datetime.now(timezone.utc).timestamp() - days * 86400
    params = {
        "part": "id",
        "q": keyword,
        "type": "video",
        "order": "viewCount",
        "regionCode": region,
        "relevanceLanguage": "ja",
        "publishedAfter": datetime.fromtimestamp(after, timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "maxResults": 50,
    }
    if shorts_only:
        params["videoDuration"] = "short"  # 4分未満
    ids = [i["id"]["videoId"] for i in _get("search", params).get("items", [])]
    return _rank(_video_details(ids), limit)
