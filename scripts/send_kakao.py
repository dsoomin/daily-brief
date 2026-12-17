"""Send today's Daily Brief link to the owner's KakaoTalk ("나에게 보내기").

Reads latest.json and sends a short text message (title + summary + link button).
Required GitHub Actions secrets:
  KAKAO_REST_API_KEY   - Kakao Developers app REST API key
  KAKAO_REFRESH_TOKEN  - refresh token obtained once via Kakao login
Optional:
  KAKAO_CLIENT_SECRET  - only if "Client Secret" is enabled in the Kakao app
"""
import json
import os
import sys
import urllib.parse
import urllib.request

TOKEN_URL = "https://kauth.kakao.com/oauth/token"
MEMO_URL = "https://kapi.kakao.com/v2/api/talk/memo/default/send"
TEXT_LIMIT = 200  # Kakao text template limit


def post(url, data, headers=None, attempts=5):
    """POST with retries on network errors/timeouts (Kakao servers occasionally time out)."""
    import time
    body = urllib.parse.urlencode(data).encode()
    for i in range(attempts):
        req = urllib.request.Request(url, data=body, headers=headers or {}, method="POST")
        req.add_header("Content-Type", "application/x-www-form-urlencoded;charset=utf-8")
        try:
            with urllib.request.urlopen(req, timeout=45) as resp:
                return json.loads(resp.read().decode())
        except urllib.error.HTTPError as e:
            msg = e.read().decode()
            print(f"HTTP {e.code} from {url}: {msg}", file=sys.stderr)
            if e.code < 500 or i == attempts - 1:
                raise
        except (urllib.error.URLError, TimeoutError, ConnectionError) as e:
            print(f"network error from {url} (attempt {i + 1}/{attempts}): {e}", file=sys.stderr)
            if i == attempts - 1:
                raise
        time.sleep([15, 45, 90, 180][min(i, 3)])


def get_access_token():
    data = {
        "grant_type": "refresh_token",
        "client_id": os.environ["KAKAO_REST_API_KEY"],
        "refresh_token": os.environ["KAKAO_REFRESH_TOKEN"],
    }
    secret = os.environ.get("KAKAO_CLIENT_SECRET")
    if secret:
        data["client_secret"] = secret
    result = post(TOKEN_URL, data)
    if "refresh_token" in result:
        # Kakao issued a new refresh token (old one nearing expiry).
        print("::warning::Kakao issued a NEW refresh token. Update the "
              "KAKAO_REFRESH_TOKEN secret soon (see README).")
    return result["access_token"]


def build_text(brief):
    text = f"📊 {brief['title']}\n\n{brief['summary']}"
    if len(text) > TEXT_LIMIT:
        text = text[: TEXT_LIMIT - 1] + "…"
    return text


def main():
    with open("latest.json", encoding="utf-8") as f:
        brief = json.load(f)
    url = brief["url"]
    template = {
        "object_type": "text",
        "text": build_text(brief),
        "link": {"web_url": url, "mobile_web_url": url},
        "button_title": "브리핑 보기",
    }
    token = get_access_token()
    result = post(
        MEMO_URL,
        {"template_object": json.dumps(template, ensure_ascii=False)},
        {"Authorization": f"Bearer {token}"},
    )
    if result.get("result_code") != 0:
        print(f"Kakao send failed: {result}", file=sys.stderr)
        sys.exit(1)
    print(f"Sent to KakaoTalk: {brief['title']}")


if __name__ == "__main__":
    main()
