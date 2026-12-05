import io
import random
import re
import numpy as np
import requests
from bs4 import BeautifulSoup
from flask import Flask, Response, redirect, render_template_string, request, url_for
from PIL import Image, ImageDraw, ImageFilter, ImageFont, ImageSequence

app = Flask(__name__)

# In-memory cache so Discord's multiple requests don't re-process every single second
CACHE = {}


def fetch_klipy_gif_url(slug: str) -> str:
    """Scrapes the direct .gif URL from a Klipy page."""
    page_url = f"https://klipy.com/gifs/{slug}"
    headers = {"User-Agent": "Mozilla/5.0"}
    resp = requests.get(page_url, headers=headers, timeout=10)
    resp.raise_for_status()

    soup = BeautifulSoup(resp.text, "html.parser")

    # 1. Check Open Graph / Twitter meta tags first
    for prop in ["og:image", "twitter:image"]:
        tag = soup.find("meta", property=prop) or soup.find("meta", attrs={"name": prop})
        if tag and tag.get("content") and ".gif" in tag["content"]:
            return tag["content"]

    # 2. Fallback: search raw HTML for direct gif links
    match = re.search(r'https://[^"\']+\.gif', resp.text)
    if match:
        return match.group(0)

    raise ValueError("Could not find direct GIF URL on Klipy page.")


def apply_clonerimo_effect(gif_bytes: bytes) -> bytes:
    """Applies row-smear distortion, XOR glitching, frame shuffling, and text overlay."""
    im = Image.open(io.BytesIO(gif_bytes))
    frames = []
    durations = []

    for frame in ImageSequence.Iterator(im):
        durations.append(frame.info.get("duration", 50))
        rgba = frame.convert("RGBA")
        arr = np.array(rgba, dtype=np.uint8)
        h, w, _ = arr.shape

        # 1. Cumulative horizontal wave/smear distortion (matches the echoed look in the example)
        distorted = np.zeros_like(arr)
        shift = 0
        freq = random.uniform(0.05, 0.15)
        phase = random.uniform(0, 6.28)
        for y in range(h):
            # Accumulate small shifts to create the horizontal streak/echo effect
            shift += int(np.sin(y * freq + phase) * 4 + random.randint(-2, 2))
            shift = max(-w // 3, min(w // 3, shift))
            distorted[y] = np.roll(arr[y], shift, axis=0)

        # 2. XOR glitching on random slices and the bottom edge (like the rainbow noise at the bottom)
        glitch_start = int(h * random.uniform(0.75, 0.90))
        xor_mask = np.random.randint(0, 255, size=(h - glitch_start, w, 3), dtype=np.uint8)
        distorted[glitch_start:, :, :3] ^= xor_mask

        # Occasional horizontal XOR scanlines
        for _ in range(random.randint(3, 8)):
            row = random.randint(0, h - 1)
            distorted[row, :, :3] ^= random.randint(60, 200)

        frames.append(Image.fromarray(distorted, "RGBA"))

    # 3. Shuffle the frames so the animation is chaotic
    combined = list(zip(frames, durations))
    random.shuffle(combined)
    shuffled_frames, shuffled_durations = zip(*combined)

    # 4. Add centered white text "Clonerimo" with a soft black drop shadow
    final_frames = []
    for frm in shuffled_frames:
        w, h = frm.size
        font_size = max(20, int(w * 0.15))
        try:
            # Uses Arial/DejaVu Bold if available on your OS
            font = ImageFont.truetype("arialbd.ttf", font_size)
        except IOError:
            try:
                font = ImageFont.truetype("/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf", font_size)
            except IOError:
                font = ImageFont.load_default()

        text = "Clonerimo"
        dummy_draw = ImageDraw.Draw(frm)
        bbox = dummy_draw.textbbox((0, 0), text, font=font)
        text_w = bbox[2] - bbox[0]
        text_h = bbox[3] - bbox[1]
        x = (w - text_w) // 2
        y = (h - text_h) // 2

        # Create blurred shadow layer
        shadow_layer = Image.new("RGBA", (w, h), (0, 0, 0, 0))
        shadow_draw = ImageDraw.Draw(shadow_layer)
        shadow_offset = max(2, font_size // 12)
        shadow_draw.text((x + shadow_offset, y + shadow_offset), text, font=font, fill=(0, 0, 0, 230))
        shadow_layer = shadow_layer.filter(ImageFilter.GaussianBlur(radius=3))

        # Composite shadow + crisp white text onto the frame
        out_frame = Image.alpha_composite(frm, shadow_layer)
        text_draw = ImageDraw.Draw(out_frame)
        text_draw.text((x, y), text, font=font, fill=(255, 255, 255, 255))

        # Convert back to palette mode ('P') for GIF export
        final_frames.append(out_frame.convert("P", palette=Image.ADAPTIVE))

    out_io = io.BytesIO()
    final_frames[0].save(
        out_io,
        format="GIF",
        save_all=True,
        append_images=final_frames[1:],
        duration=list(shuffled_durations),
        loop=0,
        disposal=2,
    )
    return out_io.getvalue()


@app.route("/")
def index():
    """Visiting the root domain redirects straight to your GitHub page."""
    return redirect("https://ivorydevrimoalt.github.io/CloSubscriptSix", code=302)


@app.route("/gifs/<slug>")
def gif_embed_page(slug):
    """
    When Discordbot scrapes this URL, it reads the Open Graph meta tags
    and renders the distorted GIF inside a full-width Discord embed.
    """
    raw_gif_url = url_for("serve_distorted_gif", slug=slug, _external=True)
    user_agent = request.headers.get("User-Agent", "").lower()

    # If a normal user opens the link directly in a browser, serve the raw GIF
    if "discordbot" not in user_agent and "twitterbot" not in user_agent:
        return redirect(raw_gif_url)

    html = """
    <!DOCTYPE html>
    <html>
    <head>
        <meta property="og:type" content="video.other" />
        <meta property="og:site_name" content="Clonerimo" />
        <meta property="og:url" content="{{ raw_gif_url }}" />
        <meta property="og:image" content="{{ raw_gif_url }}" />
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
    """Downloads, distorts, caches, and returns the actual GIF binary."""
    if slug not in CACHE:
        direct_url = fetch_klipy_gif_url(slug)
        gif_data = requests.get(direct_url, timeout=10).content
        CACHE[slug] = apply_clonerimo_effect(gif_data)

    return Response(CACHE[slug], mimetype="image/gif")


if __name__ == "__main__":
    app.run(host="0.0.0.0", port=5000)
