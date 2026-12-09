import io
import random
import re
from urllib.parse import urljoin

import numpy as np
import requests
from bs4 import BeautifulSoup
from cachetools import TTLCache
from flask import Flask, Response, redirect, render_template_string, request, url_for
from PIL import Image, ImageDraw, ImageFilter, ImageFont, ImageSequence

app = Flask(__name__)
CACHE = TTLCache(maxsize=128, ttl=3600)

DEFAULT_GIF_URL = "https://media.giphy.com/media/3o7TKSjRrfIPjeiOkM/giphy.gif"
REQUEST_HEADERS = {
    "User-Agent": (
        "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
        "AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36"
    ),
    "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8",
}


def load_font(size: int) -> ImageFont.ImageFont:
    for path in (
        "arialbd.ttf",
        "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf",
    ):
        try:
            return ImageFont.truetype(path, size)
        except OSError:
            continue
    return ImageFont.load_default()


def fetch_klxpy_gif_url(slug: str) -> str:
    """Scrapes a GIF URL from klxpy with a fallback URL."""
    safe_slug = re.sub(r"[^a-zA-Z0-9_-]", "", slug)
    if not safe_slug:
        return DEFAULT_GIF_URL

    page_url = f"https://klxpy.com/gifs/{safe_slug}"
    try:
        resp = requests.get(page_url, headers=REQUEST_HEADERS, timeout=10)
        resp.raise_for_status()
        soup = BeautifulSoup(resp.text, "html.parser")

        for selector in [
            {"name": "property", "val": "og:image"},
            {"name": "name", "val": "twitter:image"},
            {"name": "property", "val": "twitter:image"},
        ]:
            tag = soup.find("meta", attrs={selector["name"]: selector["val"]})
            content = (tag.get("content") or "").strip() if tag else ""
            if content:
                return urljoin(page_url, content)

        match = re.search(r'https?://[^\s"\'<>]+\.gif(?:\?[^\s"\'<>]*)?', resp.text)
        if match:
            return match.group(0)
    except requests.RequestException as exc:
        app.logger.warning("Failed to scrape %s: %s", page_url, exc)

    return DEFAULT_GIF_URL


def apply_clonerimo_effect(gif_bytes: bytes) -> bytes:
    """Applies row-smear distortion, XOR glitching, frame shuffling, and text overlay."""
    im = Image.open(io.BytesIO(gif_bytes))
    frames = []
    durations = []

    for frame in ImageSequence.Iterator(im):
        durations.append(frame.info.get("duration", 50))
        arr = np.array(frame.convert("RGBA"), dtype=np.uint8)
        h, w, _ = arr.shape

        freq = random.uniform(0.05, 0.15)
        phase = random.uniform(0, 6.28)
        y_idx = np.arange(h)
        step = np.rint(np.sin(y_idx * freq + phase) * 4).astype(int) + np.random.randint(
            -2, 3, size=h
        )
        shifts = np.clip(np.cumsum(step), -w // 3, w // 3)

        distorted = np.empty_like(arr)
        for y in range(h):
            distorted[y] = np.roll(arr[y], int(shifts[y]), axis=0)

        glitch_start = int(h * random.uniform(0.75, 0.90))
        if glitch_start < h:
            xor_mask = np.random.randint(
                0, 256, size=(h - glitch_start, w, 3), dtype=np.uint8
            )
            distorted[glitch_start:, :, :3] ^= xor_mask

        for _ in range(random.randint(3, 8)):
            row = random.randint(0, h - 1)
            distorted[row, :, :3] ^= random.randint(60, 200)

        frames.append(Image.fromarray(distorted, "RGBA"))

    if not frames:
        raise ValueError("No frames found in GIF.")

    combined = list(zip(frames, durations))
    random.shuffle(combined)

    sample_w, sample_h = combined[0][0].size
    font_size = max(20, int(sample_w * 0.15))
    font = load_font(font_size)
    text = "Clonerimo"

    final_frames = []
    final_durations = []
    for frm, dur in combined:
        w, h = frm.size
        dummy_draw = ImageDraw.Draw(frm)
        bbox = dummy_draw.textbbox((0, 0), text, font=font)
        text_w = bbox[2] - bbox[0]
        text_h = bbox[3] - bbox[1]
        x = (w - text_w) // 2
        y = (h - text_h) // 2

        shadow_layer = Image.new("RGBA", (w, h), (0, 0, 0, 0))
        shadow_draw = ImageDraw.Draw(shadow_layer)
        shadow_offset = max(2, font_size // 12)
        shadow_draw.text(
            (x + shadow_offset, y + shadow_offset),
            text,
            font=font,
            fill=(0, 0, 0, 230),
        )
        shadow_layer = shadow_layer.filter(ImageFilter.GaussianBlur(radius=3))

        out_frame = Image.alpha_composite(frm, shadow_layer)
        text_draw = ImageDraw.Draw(out_frame)
        text_draw.text((x, y), text, font=font, fill=(255, 255, 255, 255))
        final_frames.append(out_frame.convert("P", palette=Image.ADAPTIVE))
        final_durations.append(dur)

    out_io = io.BytesIO()
    final_frames[0].save(
        out_io,
        format="GIF",
        save_all=True,
        append_images=final_frames[1:],
        duration=final_durations,
        loop=0,
        disposal=2,
    )
    return out_io.getvalue()


@app.route("/")
def index():
    return redirect("https://ivorydevrimoalt.github.io/CloSubscriptSix", code=302)


@app.route("/gxfs/<slug>")
def gif_embed_page(slug):
    raw_gif_url = url_for("serve_distorted_gif", slug=slug, _external=True)
    user_agent = request.headers.get("User-Agent", "").lower()

    if "discordbot" not in user_agent and "twitterbot" not in user_agent:
        return redirect(raw_gif_url)

    html = """
    <!DOCTYPE html>
    <html>
    <head>
        <meta property="og:site_name" content="Clonerimo" />
        <meta property="og:title" content="Clonerimo" />
        <meta property="og:type" content="website" />
        <meta property="og:url" content="{{ raw_gif_url }}" />
        <meta property="og:image" content="{{ raw_gif_url }}" />
        <meta property="og:image:secure_url" content="{{ raw_gif_url }}" />
        <meta property="og:image:type" content="image/gif" />
        <meta name="twitter:card" content="summary_large_image" />
        <meta name="twitter:image" content="{{ raw_gif_url }}" />
    </head>
    <body></body>
    </html>
    """
    return render_template_string(html, raw_gif_url=raw_gif_url)


@app.route("/raw/<slug>.gif")
def serve_distorted_gif(slug):
    if slug not in CACHE:
        direct_url = fetch_klxpy_gif_url(slug)
        try:
            resp = requests.get(direct_url, headers=REQUEST_HEADERS, timeout=10)
            resp.raise_for_status()
            CACHE[slug] = apply_clonerimo_effect(resp.content)
        except Exception as exc:
            app.logger.error("Failed to process GIF for %s: %s", slug, exc)
            return Response("Unable to process GIF", status=502)

    return Response(
        CACHE[slug],
        mimetype="image/gif",
        headers={
            "Access-Control-Allow-Origin": "*",
            "Cache-Control": "public, max-age=86400",
        },
    )


if __name__ == "__main__":
    app.run(host="0.0.0.0", port=80)
