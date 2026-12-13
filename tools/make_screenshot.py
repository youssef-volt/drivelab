"""Regenerate results/demo_screenshot.png from demo/index.html with headless Chrome.

The demo page is the source of truth for that image, so the README cannot drift away from
the page it advertises. Needs google-chrome (or chromium) on PATH.
"""
import os, shutil, subprocess, tempfile

root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
page = os.path.join(root, "demo", "index.html")
out = os.path.join(root, "results", "demo_screenshot.png")
W, H = 1150, 1600

browser = next((p for p in (shutil.which(n) for n in ("google-chrome", "chromium", "chromium-browser")) if p), None)
if browser is None:
    raise SystemExit("no google-chrome or chromium on PATH")

with tempfile.TemporaryDirectory() as profile:
    subprocess.run([browser, "--headless=new", "--disable-gpu", "--hide-scrollbars",
                    "--force-device-scale-factor=1", f"--window-size={W},{H}",
                    f"--screenshot={out}", f"--user-data-dir={profile}",
                    "file://" + page], check=True, capture_output=True)

try:  # trim the empty page below the content, so the image ends where the page does
    from PIL import Image
    im = Image.open(out).convert("RGB")
    w, h = im.size
    px = im.load()
    bg = px[2, 2]
    last = h - 1
    for y in range(h - 1, -1, -1):
        if any(sum(abs(a - b) for a, b in zip(px[x, y], bg)) > 12 for x in range(0, w, 7)):
            last = y
            break
    im.crop((0, 0, w, min(h, last + 25))).save(out)
except ImportError:
    print("PIL not installed: keeping the untrimmed %dx%d capture" % (W, H))

print("wrote", out, os.path.getsize(out), "bytes")
