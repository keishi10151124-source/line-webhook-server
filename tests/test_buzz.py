import base64
import hashlib
import hmac
import json
from datetime import datetime, timedelta, timezone
from unittest import mock

import pytest


@pytest.fixture(autouse=True)
def tmp_data(tmp_path, monkeypatch):
    from buzz import store
    monkeypatch.setattr(store, "DATA_DIR", str(tmp_path))
    import app as app_module
    monkeypatch.setattr(app_module, "USERS_FILE", str(tmp_path / "users.json"))
    monkeypatch.delenv("LINE_CHANNEL_SECRET", raising=False)
    monkeypatch.delenv("LINE_CHANNEL_ACCESS_TOKEN", raising=False)
    yield


def _video(vid, views, likes, hours_ago, channel="c1", duration="PT45S"):
    pub = (datetime.now(timezone.utc) - timedelta(hours=hours_ago)).strftime("%Y-%m-%dT%H:%M:%SZ")
    return {
        "id": vid,
        "snippet": {"title": f"動画{vid}", "channelId": channel, "channelTitle": "ch", "publishedAt": pub},
        "statistics": {"viewCount": str(views), "likeCount": str(likes), "commentCount": "10"},
        "contentDetails": {"duration": duration},
    }


def test_parse_duration():
    from buzz.youtube import parse_duration
    assert parse_duration("PT1M5S") == 65
    assert parse_duration("PT1H") == 3600
    assert parse_duration("P1DT2S") == 86402
    assert parse_duration(None) == 0


def test_score_prefers_fast_growth_and_small_channel():
    from buzz.youtube import score_video
    fast = score_video(_video("a", 100000, 5000, 10, channel="small"), {"small": 1000})
    slow = score_video(_video("b", 100000, 5000, 200, channel="big"), {"big": 1000000})
    assert fast["buzz_score"] > slow["buzz_score"]
    assert fast["outlier_ratio"] == 100.0
    assert fast["is_short"] is True


def test_trending_ranks(monkeypatch):
    from buzz import youtube
    monkeypatch.setenv("YOUTUBE_API_KEY", "dummy")

    def fake_get(path, params):
        if path == "videos":
            return {"items": [_video("slow", 1000, 10, 100), _video("fast", 50000, 3000, 5)]}
        if path == "channels":
            return {"items": [{"id": "c1", "statistics": {"subscriberCount": "2000"}}]}
        raise AssertionError(path)

    monkeypatch.setattr(youtube, "_get", fake_get)
    out = youtube.trending(limit=5)
    assert [v["id"] for v in out] == ["fast", "slow"]


def test_missing_key(monkeypatch):
    from buzz import youtube
    monkeypatch.delenv("YOUTUBE_API_KEY", raising=False)
    with pytest.raises(youtube.YouTubeError):
        youtube.trending()


def test_signature(monkeypatch):
    from buzz import line_api
    monkeypatch.setenv("LINE_CHANNEL_SECRET", "secret")
    body = b'{"events":[]}'
    sig = base64.b64encode(hmac.new(b"secret", body, hashlib.sha256).digest()).decode()
    assert line_api.verify_signature(body, sig)
    assert not line_api.verify_signature(body, "wrong")


def test_webhook_rejects_bad_signature(monkeypatch):
    import app as app_module
    monkeypatch.setenv("LINE_CHANNEL_SECRET", "secret")
    res = app_module.app.test_client().post(
        "/webhook", data='{"events":[]}', headers={"X-Line-Signature": "bad"})
    assert res.status_code == 403


def _fake_report():
    from buzz.ai import BuzzReport
    return BuzzReport.model_validate({
        "summary": "短い動画が伸びている",
        "patterns": [{"name": "冒頭で結論", "explanation": "反応率が高い", "example_titles": ["x"]}],
        "post_drafts": [
            {"platform": "X", "text": "投稿テスト #test", "hook": "共感"},
            {"platform": "Instagram", "text": "インスタ用", "hook": "保存"},
        ],
        "video_ideas": [{"title": "企画A", "thumbnail_text": "知らないと損",
                         "hook_first_3_sec": "実は…", "outline": ["導入", "本題"], "format": "Shorts"}],
    })


def test_full_flow_via_webhook(monkeypatch):
    """LINEで バズ分析 → 投稿案 → 承認 までの流れ"""
    import app as app_module
    from buzz import ai, commands, line_api, store, youtube

    sent = []
    monkeypatch.setattr(line_api, "reply", lambda tok, text: sent.append(("reply", text)))
    monkeypatch.setattr(line_api, "push", lambda uid, text: sent.append(("push", text)))
    monkeypatch.setattr(youtube, "search", lambda kw, shorts_only=False: [
        youtube.score_video(_video("a", 100000, 5000, 10), {"c1": 1000})])
    captured = {}

    def fake_analyze(videos, topic, business=None):
        captured["business"] = business
        return _fake_report()
    monkeypatch.setattr(ai, "analyze", fake_analyze)

    # スレッドを同期実行に
    class SyncThread:
        def __init__(self, target, args, daemon):
            self.target, self.args = target, args
        def start(self):
            self.target(*self.args)
    monkeypatch.setattr(commands.threading, "Thread", SyncThread)

    client = app_module.app.test_client()

    def send(text):
        body = {"events": [{"type": "message", "replyToken": "tok",
                            "source": {"userId": "U1"},
                            "message": {"type": "text", "text": text}}]}
        assert client.post("/webhook", data=json.dumps(body)).status_code == 200

    send("事業 大阪の整体院")
    send("バズ分析 腰痛")
    assert captured["business"] == "大阪の整体院"
    assert any(kind == "push" and "バズの型" in t for kind, t in sent)

    send("投稿案")
    assert "投稿テスト #test" in sent[-1][1]

    # X未設定 → コピー用に返す
    monkeypatch.setattr(commands.x_poster, "enabled", lambda: False)
    send("承認 1")
    assert "コピーして投稿" in sent[-1][1]
    assert store.get_drafts("U1")[0]["status"] == "approved"

    # X設定あり → 自動投稿
    monkeypatch.setattr(commands.x_poster, "enabled", lambda: True)
    monkeypatch.setattr(commands.x_poster, "post", lambda text: "https://x.com/i/web/status/1")
    send("承認 1")
    assert "Xに投稿しました" in sent[-1][1]
    send("承認 1")
    assert "投稿済み" in sent[-1][1]

    send("企画")
    assert "企画A" in sent[-1][1]
    send("承認 9")
    assert "ありません" in sent[-1][1]
    send("あいうえお")
    assert "ヘルプ" in sent[-1][1]


def test_ai_request_shape(monkeypatch):
    """Claude API への送り方（モデル・構造化出力）を確認"""
    from buzz import ai, youtube
    fake = mock.MagicMock()
    fake.beta.messages.parse.return_value = mock.MagicMock(
        stop_reason="end_turn", parsed_output=_fake_report())
    monkeypatch.setattr(ai, "_client", lambda: fake)
    v = youtube.score_video(_video("a", 100, 5, 2), {})
    out = ai.analyze([v], "テスト")
    kwargs = fake.beta.messages.parse.call_args.kwargs
    assert kwargs["model"] == "claude-opus-5-5"
    assert kwargs["output_format"] is ai.BuzzReport
    assert out.summary
