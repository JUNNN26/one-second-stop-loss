#!/usr/bin/env python3
"""Render the demo video: PIL title/evidence slides -> ffmpeg concat -> demo.mp4 (<3 min)."""
import os
import subprocess
import textwrap

from PIL import Image, ImageDraw, ImageFont

ROOT = os.path.join(os.path.dirname(__file__), "..")
SLIDES = os.path.join(ROOT, "video_slides")
os.makedirs(SLIDES, exist_ok=True)
W, H = 1280, 720
BG = (13, 17, 23)
FG = (230, 237, 243)
ACCENT = (88, 166, 255)
GREEN = (63, 185, 80)
DIM = (139, 148, 158)
FD = "/usr/share/fonts/truetype/dejavu"
F_TITLE = ImageFont.truetype(f"{FD}/DejaVuSans-Bold.ttf", 54)
F_H = ImageFont.truetype(f"{FD}/DejaVuSans-Bold.ttf", 40)
F_B = ImageFont.truetype(f"{FD}/DejaVuSans.ttf", 27)
F_S = ImageFont.truetype(f"{FD}/DejaVuSans.ttf", 22)
F_MONO = ImageFont.truetype(f"{FD}/DejaVuSansMono.ttf", 20)
F_MONO_B = ImageFont.truetype(f"{FD}/DejaVuSansMono-Bold.ttf", 21)


def slide(draw_fn):
    img = Image.new("RGB", (W, H), BG)
    d = ImageDraw.Draw(img)
    d.rectangle([0, 0, W, 8], fill=ACCENT)
    draw_fn(d)
    return img


def lines(d, items, x=70, y=150, lh=44):
    for text, font, color in items:
        d.text((x, y), text, font=font, fill=color)
        y += lh
    return y


def wrap(text, n=62):
    return textwrap.wrap(text, n)


SLIDES_SPEC = []


def s1(d):
    d.text((70, 200), "ONE-SECOND STOP-LOSS", font=F_TITLE, fill=FG)
    d.text((70, 285), "An AI-gated reactive guardian for DEX positions", font=F_H, fill=ACCENT)
    y = 400
    for t in ["Reactive Omni Buildathon — Track: Reactive Meets AI",
              "Base Sepolia  ->  Reactive Lasna  ->  Base Sepolia",
              "Median full-loop latency: 1 second, measured on-chain"]:
        d.text((70, y), t, font=F_B, fill=DIM)
        y += 48


SLIDES_SPEC.append((s1, 12))


def s2(d):
    d.text((70, 80), "The problem", font=F_H, fill=FG)
    y = 170
    for t in wrap("A DEX position is unprotected the moment you look away. The usual fix — an off-chain bot — sleeps, crashes, and holds your keys.", 58):
        d.text((70, y), t, font=F_B, fill=FG); y += 42
    y += 26
    for t in wrap("This guardian lives on-chain instead: a reactive contract on Lasna watches the price feed and fires the protective sale itself — and an AI model decides how it should react.", 58):
        d.text((70, y), t, font=F_B, fill=ACCENT); y += 42


SLIDES_SPEC.append((s2, 18))


def s3(d):
    d.text((70, 80), "Architecture", font=F_H, fill=FG)
    rows = [
        ("MockPair (Base Sepolia)", "emits PriceUpdated(price, ts)"),
        ("AIStopLossReactive (Lasna)", "subscribed via SYSTEM.subscribe; threshold logic"),
        ("StopLossVault (Base Sepolia)", "callback sells the position on MockDEX"),
        ("AI agent (off-chain LLM)", "posts decisions on-chain: postDecision(...)"),
    ]
    y = 180
    for a, b in rows:
        d.text((70, y), a, font=F_MONO_B, fill=GREEN)
        d.text((70, y + 34), b, font=F_S, fill=FG)
        y += 100
    d.text((70, y + 6), "origin event  ->  reactive tx  ->  callback tx   (all on-chain, all verifiable)", font=F_S, fill=DIM)


SLIDES_SPEC.append((s3, 20))


def s4(d):
    d.text((70, 80), "The AI is inside the system", font=F_H, fill=FG)
    rows = [
        ("APPROVE", "execute on base thresholds (SL 900 / TP 1,100)"),
        ("ADJUST", "execute on the model's own thresholds"),
        ("VETO", "suppress execution (e.g. likely wick)"),
    ]
    y = 175
    for a, b in rows:
        d.text((70, y), a, font=F_MONO_B, fill=ACCENT)
        d.text((250, y), b, font=F_B, fill=FG)
        y += 52
    y += 18
    for t in wrap('Real model decision, posted on-chain: "the current dip to 87000 is a volatility-driven liquidity sweep rather than a breakdown" -> ADJUST, stop-loss widened to 840.', 60):
        d.text((70, y), t, font=F_S, fill=DIM); y += 34
    y += 14
    d.text((70, y), "Stale AI (>10 min) -> deterministic fallback. The position is never unprotected.", font=F_S, fill=FG)


SLIDES_SPEC.append((s4, 26))


def s5(d):
    d.text((70, 80), "Live loops — measured on-chain", font=F_H, fill=FG)
    rows = [
        ("#1 stop-loss @880", "origin 5f63835e  reactive 0bc69c8a  callback f2c89be7", "1 s"),
        ("#2 take-profit @1120", "origin 02d1ab8d  reactive 8a3e0837  callback a62d364d", "1 s"),
        ("#3 stop-loss @870", "origin f12b0cb6  reactive 4ccc9388  callback 7cd001e8", "1 s"),
        ("#4 stop-loss @855*", "origin b2cf11fe  reactive a2d52c2d  callback c1366b5e", "0 s"),
    ]
    y = 185
    for a, b, c in rows:
        d.text((70, y), a, font=F_MONO_B, fill=FG)
        d.text((70, y + 32), b, font=F_MONO, fill=DIM)
        d.text((1130, y + 8), c, font=F_H, fill=GREEN)
        y += 95
    d.text((70, y + 4), "* after the AI veto was lifted by a fresh model decision", font=F_S, fill=DIM)


SLIDES_SPEC.append((s5, 28))


def s6(d):
    d.text((70, 80), "The veto proof", font=F_H, fill=FG)
    y = 175
    for t in wrap("With a fresh AI VETO on-chain, the price was dropped to 860 — straight through the 900 stop-loss.", 58):
        d.text((70, y), t, font=F_B, fill=FG); y += 42
    y += 20
    d.text((70, y), "Reactive contract:  ExecutionVetoed  (tx b6c1e9d2...)", font=F_MONO_B, fill=ACCENT); y += 46
    d.text((70, y), "Vault executions:   3  ->  3   (suppressed)", font=F_MONO_B, fill=FG); y += 70
    for t in wrap("Next model decision: APPROVE — 'sustained breakdown... trend reversal'. Execution resumed (loop #4).", 58):
        d.text((70, y), t, font=F_B, fill=GREEN); y += 42


SLIDES_SPEC.append((s6, 24))


def s7(d):
    d.text((70, 120), "One-Second Stop-Loss", font=F_TITLE, fill=FG)
    rows = [
        "AIStopLossReactive (Lasna):     0x06cC69204fFAf25c73583A373de255be2A1B2B19",
        "StopLossVault (Base Sepolia):   0x054D60332e2bF157D2eFf710AC2479a43A7dC232",
        "MockPair (Base Sepolia):        0x574D028707f46a7b3309283A6E205Cf0385DDcc5",
        "",
        "Full evidence: evidence.json - AI journal: agent/decisions.log",
        "Built in the buildathon window - testnets only - MIT",
    ]
    y = 250
    for t in rows:
        d.text((70, y), t, font=F_MONO, fill=DIM if "0x" in t else FG)
        y += 44


SLIDES_SPEC.append((s7, 14))

frames = []
for i, (fn, dur) in enumerate(SLIDES_SPEC, start=1):
    p = os.path.join(SLIDES, f"slide{i}.png")
    slide(fn).save(p)
    frames.append((p, dur))
    print("slide", i, "dur", dur)

concat = os.path.join(SLIDES, "concat.txt")
with open(concat, "w") as f:
    for p, dur in frames:
        f.write(f"file '{p}'\nduration {dur}\n")
    f.write(f"file '{frames[-1][0]}'\n")

out = os.path.join(ROOT, "demo.mp4")
cmd = ["ffmpeg", "-y", "-f", "concat", "-safe", "0", "-i", concat,
       "-f", "lavfi", "-i", "anullsrc=r=44100:cl=stereo",
       "-shortest", "-pix_fmt", "yuv420p", "-c:v", "libx264", "-r", "30",
       "-c:a", "aac", out]
subprocess.run(cmd, check=True, capture_output=True)
total = sum(d for _, d in frames)
print("demo.mp4 written, nominal duration", total, "s")
