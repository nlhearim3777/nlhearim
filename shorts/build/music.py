"""1화 Shorts 배경음 만들기: 잔잔한 화음 + 피아노 + 쪽지 펜 소리.
외부 음원 없이 수식으로 직접 합성한다. 사용법: python3 music.py <출력.wav>
장면 시간표와 쪽지 문구는 scene.html에서 그대로 읽어 와서 영상과 맞춘다.
"""
import re, sys, os
import numpy as np
from scipy.signal import fftconvolve, butter, sosfilt
from scipy.io import wavfile

SR = 48000
HERE = os.path.dirname(os.path.abspath(__file__))
html = open(os.path.join(HERE, 'scene.html'), encoding='utf-8').read()

# scene.html에서 시간표, 글자 속도, 영상 길이를 읽는다
scenes = [(m[0], float(m[1]), float(m[2]), float(m[3]) if m[3] else None)
          for m in re.findall(r"\['(s\d)', ([\d.]+), ([\d.]+)(?:, ([\d.]+))?\]", html)]
CPS = float(re.search(r"const CPS = ([\d.]+)", html).group(1))
DUR = float(re.search(r"window.DURATION = ([\d.]+)", html).group(1))
texts = dict(re.findall(r'<div class="scene" id="(s\d)">\s*<div class="note">.*?data-type="(.*?)"', html, re.S))
N = int(DUR * SR)
rng = np.random.default_rng(412)

def mtof(m): return 440.0 * 2 ** ((m - 69) / 12)

# 장면별 화음(MIDI 번호): Dmaj7, Bm7, Gmaj7, Em7, Asus4, Bm7, Gmaj7, Dmaj9
CHORDS = [[50, 57, 61, 66], [47, 54, 57, 62], [43, 50, 54, 59], [52, 59, 62, 67],
          [45, 52, 57, 62], [47, 54, 57, 62], [43, 50, 54, 59], [50, 57, 61, 64, 66]]

def pad(notes, start, end):
    """느리게 차오르고 느리게 사라지는 화음."""
    s0, s1 = int(start * SR), min(N, int((end + 1.6) * SR))
    t = np.arange(s1 - s0) / SR
    out = np.zeros((s1 - s0, 2))
    for k, m in enumerate(notes):
        f = mtof(m)
        for ch, det in enumerate((-0.12, 0.12)):  # 좌우 살짝 다른 음정으로 넓게
            ph = rng.uniform(0, 2 * np.pi)
            w = np.sin(2 * np.pi * (f + det) * t + ph) + 0.18 * np.sin(2 * np.pi * 2 * (f + det) * t + ph)
            out[:, ch] += w * (0.9 if k == 0 else 0.6)
    L = end - start
    env = np.clip(t / 1.4, 0, 1) * np.clip((L + 1.6 - t) / 1.6, 0, 1)
    env *= 1 + 0.06 * np.sin(2 * np.pi * 0.23 * t)  # 숨 쉬듯 미세한 흔들림
    return s0, out * env[:, None] * 0.05

def piano(m, start, vel=1.0, pan=0.0):
    """배음을 더해 만든 부드러운 피아노 음."""
    f = mtof(m)
    L = int(4.5 * SR)
    t = np.arange(L) / SR
    x = np.zeros(L)
    for n in range(1, 9):
        fn = n * f * np.sqrt(1 + 0.0004 * n * n)
        if fn > 9000: break
        x += np.sin(2 * np.pi * fn * t) * (1 / n ** 1.6) * np.exp(-t * (0.9 + 0.7 * n))
    x *= np.clip(t / 0.006, 0, 1) * vel * 0.16
    gl, gr = np.cos((pan + 1) * np.pi / 4), np.sin((pan + 1) * np.pi / 4)
    return int(start * SR), np.stack([x * gl, x * gr], 1)

def pen(start):
    """종이에 펜이 스치는 짧은 소리."""
    L = int(rng.uniform(0.045, 0.085) * SR)
    t = np.arange(L) / SR
    x = rng.standard_normal(L)
    x = sosfilt(butter(2, [1800, 6500], 'bandpass', fs=SR, output='sos'), x)
    env = np.clip(np.sin(np.pi * t / t[-1]), 0, 1) ** 1.5
    x *= env * rng.uniform(0.5, 1.0) * 0.05
    p = rng.uniform(-0.25, 0.25)
    return int(start * SR), np.stack([x * (1 - p), x * (1 + p)], 1)

def add(buf, at, sig):
    at = max(0, at)
    n = min(len(sig), len(buf) - at)
    if n > 0: buf[at:at + n] += sig[:n]

music = np.zeros((N + SR * 4, 2))
fx = np.zeros_like(music)

for i, (sid, a, b, delay) in enumerate(scenes):
    add(music, *pad(CHORDS[i], a, b))
    # 장면 시작: 화음을 위로 펼친 피아노 3~4음
    top = [m + 12 for m in CHORDS[i][1:]]
    for j, m in enumerate(top):
        add(music, *piano(m, a + 0.25 + j * 0.42, vel=0.8 - 0.1 * j, pan=-0.3 + 0.2 * j))
    # 긴 장면에는 중간에 한 음을 더
    if b - a > 6:
        add(music, *piano(CHORDS[i][-1] + 12, a + (b - a) * 0.6, vel=0.55, pan=0.25))
    # 쪽지 장면: 글자가 나타나는 순간마다 펜 소리 (scene.html의 render와 같은 계산)
    if sid in texts:
        chars = list(texts[sid])
        for k, c in enumerate(chars):
            when = a + delay + (k + 1) / CPS
            if c.strip() and when < b:
                add(fx, *pen(when))

# 마지막 장면: 낮은 D 한 음으로 마무리
add(music, *piano(38, scenes[-1][1] + 0.1, vel=0.7))

def reverb(x, secs, decay, wet):
    L = int(secs * SR)
    t = np.arange(L) / SR
    ir = rng.standard_normal((L, 2)) * np.exp(-t / decay)[:, None]
    ir /= np.sqrt((ir ** 2).sum(0))
    y = np.stack([fftconvolve(x[:, c], ir[:, c])[:len(x)] for c in range(2)], 1)
    return x * (1 - wet) + y * wet

mix = reverb(music, 3.0, 0.8, 0.38) + 0.5 * reverb(fx, 1.2, 0.25, 0.15)  # 펜 소리는 6dB 낮게
mix = mix[:N]
mix = sosfilt(butter(2, 40, 'highpass', fs=SR, output='sos'), mix, axis=0)
t = np.arange(N) / SR
mix *= (np.clip(t / 0.8, 0, 1) * np.clip((DUR - t) / 2.0, 0, 1))[:, None]
mix /= np.abs(mix).max() / 0.7
wavfile.write(sys.argv[1], SR, (mix * 32767).astype(np.int16))
print('scenes', len(scenes), 'pen notes', sum(1 for s in texts.values() for c in s if c.strip()), 'dur', DUR)
