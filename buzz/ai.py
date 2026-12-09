"""Claude でバズの理由を分析し、SNS投稿案とYouTube企画案を作る。"""

import json
import os
from typing import List, Literal

import anthropic
from pydantic import BaseModel, Field

MODEL = os.environ.get("CLAUDE_MODEL", "claude-opus-5-5")


class Pattern(BaseModel):
    name: str = Field(description="バズの型の名前（例: 冒頭3秒で結論）")
    explanation: str = Field(description="なぜ伸びたのか。数字を根拠に")
    example_titles: List[str]


class PostDraft(BaseModel):
    platform: Literal["X", "Instagram", "Threads", "TikTok", "YouTube Shorts"]
    text: str = Field(description="そのまま投稿できる本文。ハッシュタグを含む")
    hook: str = Field(description="最初の一文で狙う反応")


class VideoIdea(BaseModel):
    title: str
    thumbnail_text: str = Field(description="サムネイルに入れる短い文字")
    hook_first_3_sec: str = Field(description="冒頭3秒のセリフ")
    outline: List[str] = Field(description="構成（3〜6項目）")
    format: Literal["Shorts", "通常動画"]


class BuzzReport(BaseModel):
    summary: str = Field(description="全体の傾向を3〜4文で")
    patterns: List[Pattern]
    post_drafts: List[PostDraft]
    video_ideas: List[VideoIdea]


SYSTEM = """あなたは日本のSNSとYouTubeに詳しいマーケターです。
渡された動画データ（再生数、1時間あたり再生数、反応率、登録者比など）から、
なぜその動画が伸びたのかを数字を根拠に分析し、真似できる「型」を取り出します。

ルール:
- 推測と事実を分ける。データにないことを断定しない。
- 他人の動画の文章・企画をそのままコピーした案は出さない。型だけを使う。
- 投稿案は日本語で、各SNSの文字数と文化に合わせる（Xは140字以内）。
- ユーザーの事業情報があれば、それに合わせた投稿案と企画案にする。"""


def _client():
    return anthropic.Anthropic()


def analyze(videos, topic, business=None, n_posts=5, n_ideas=3):
    """動画リストを分析して BuzzReport を返す。"""
    slim = [
        {k: v[k] for k in (
            "title", "channel", "tags", "duration_sec", "is_short", "views",
            "views_per_hour", "engagement_rate", "outlier_ratio",
            "hours_since_publish", "buzz_score", "description",
        )}
        for v in videos
    ]
    prompt = (
        f"テーマ: {topic}\n"
        f"事業情報: {business or '（未登録。一般向けの案にする）'}\n\n"
        f"バズ度の高い順の動画データ:\n{json.dumps(slim, ensure_ascii=False, indent=1)}\n\n"
        f"バズの型を3〜5個、SNS投稿案を{n_posts}本（X・Instagram・Threadsなどに分散）、"
        f"YouTube企画案を{n_ideas}本作ってください。"
    )
    response = _client().beta.messages.parse(
        model=MODEL,
        max_tokens=16000,
        system=SYSTEM,
        output_config={"effort": "medium"},
        betas=["server-side-fallback-2026-07-01"],
        fallbacks="default",
        messages=[{"role": "user", "content": prompt}],
        output_format=BuzzReport,
    )
    if response.stop_reason == "refusal":
        raise RuntimeError("AIが分析を断りました。キーワードを変えて試してください")
    if response.parsed_output is None:
        raise RuntimeError(f"分析結果を読み取れませんでした (stop_reason={response.stop_reason})")
    return response.parsed_output
