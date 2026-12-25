"""Conservative local regrouping of ASR words. No enrollment or persistent voice profiles.

The caller creates one Session per meeting. A session retains only the previous
usable block's temporary averages. A skipped block breaks continuity.
"""

from collections import Counter

try:
    import numpy as np
except ImportError:
    np = None


def _features(pcm):
    # 40 ms Hann windows at 15 ms strides. Each turn is bounded to 12 s.
    x = np.frombuffer(pcm, "<i2").astype(np.float64) / 32768.0
    if len(x) < 14400:
        return None
    frames = np.lib.stride_tricks.sliding_window_view(x, 640)[::240]
    frames = frames - frames.mean(1, keepdims=True)
    energy = np.mean(frames**2, axis=1)
    frames = frames[energy > max(energy.max() * 0.006, 1e-8)]
    if len(frames) < 20:
        return None
    power = abs(np.fft.rfft(frames * np.hanning(640), 1024)) ** 2
    # Estimate pitch only on periodic frames. Suppress silence and unvoiced noise.
    corr = np.fft.irfft(power, 1024)[:, :250]
    corr /= np.maximum(corr[:, :1], 1e-8)
    corr /= (0.5 + 0.5 * np.cos(np.pi * np.arange(250) / 500)) ** 2
    peaks = (corr[:, 1:-1] > corr[:, 2:]) & (corr[:, 1:-1] > corr[:, :-2])
    peaks[:, :38] = False
    strength = np.where(peaks, corr[:, 1:-1], -1.0)
    lag = np.argmax(strength, axis=1) + 1
    good = strength.max(axis=1) > 0.44
    if np.count_nonzero(good) < 10:
        return None
    pitch = np.percentile(np.log(16000.0 / lag[good]), [25, 50, 75])

    # Log-band energy moments complement pitch. Normalize each frame for gain.
    freq = np.arange(513) * (16000 / 1024)
    edges = np.geomspace(780, 7950, 36) - 700
    left, mid, right = (p[:, None] for p in (edges[:-2], edges[1:-1], edges[2:]))
    bank = np.maximum(
        0.0, np.minimum((freq - left) / (mid - left), (right - freq) / (right - mid))
    )
    bands = power[good] @ bank.T
    spec = np.log(bands + bands.max(axis=1, keepdims=True) * 1e-6 + 1e-10)
    spec -= spec.mean(axis=1, keepdims=True)
    # Weights and link distance are heuristics on short synthetic English turns.
    return np.concatenate(
        [
            v * scale / np.sqrt(v.size)
            for v, scale in zip(
                (pitch, spec.mean(axis=0), spec.std(axis=0)), (3.0, 0.82, 0.60)
            )
        ]
    )


def _groups(pcm, words):
    original = [w.get("speaker") for w in words]
    if not words or not 2 <= len(set(original) - {None}) <= 12:
        return None
    if any(
        w["start"] < 0 or w["end"] < w["start"] or w["end"] > len(pcm) / 32000 + 0.5
        for w in words
    ):
        return None
    if any(b["start"] < a["start"] for a, b in zip(words, words[1:])):
        return None
    edges = (
        [0]
        + [
            i
            for i in range(1, len(words))
            if words[i]["start"] - words[i - 1]["end"] > 0.30
        ]
        + [len(words)]
    )
    if not 4 <= len(edges) - 1 <= 60:
        return None
    parts = list(zip(edges, edges[1:]))
    # Skip speech without enough pauses and blocks with many mixed-label turns.
    if sum(Counter(original[i:j]).most_common(1)[0][1] for i, j in parts) < 0.88 * len(
        words
    ):
        return None
    vectors = []
    for i, j in parts:
        a, b = int(words[i]["start"] * 16000), int(words[j - 1]["end"] * 16000)
        if not 14400 <= b - a <= 192000:
            return None
        v = _features(pcm[a * 2 : b * 2])
        if v is None or not np.isfinite(v).all():
            return None
        vectors.append(v)

    # Average-link clustering, without an expected speaker count.
    features = np.stack(vectors)
    dist = np.linalg.norm(features[:, None, :] - features[None, :, :], axis=2)
    groups = [[k] for k in range(len(parts))]
    np.fill_diagonal(dist, np.inf)
    for _ in range(len(parts) - 1):
        i, j = sorted(np.unravel_index(dist.argmin(), dist.shape))
        if dist[i, j] > 0.72:
            break
        d = (dist[i] * len(groups[i]) + dist[j] * len(groups[j])) / (
            len(groups[i]) + len(groups[j])
        )
        d[i] = d[j] = np.inf
        dist[i] = dist[:, i] = d
        dist[j] = dist[:, j] = np.inf
        groups[i].extend(groups[j])
        groups[j] = []
    groups = [g for g in groups if g]
    if not 2 <= len(groups) <= 8 or sum(len(g) >= 2 for g in groups) < 2:
        return None
    return [(features[g].mean(axis=0), [parts[k] for k in g]) for g in groups]


def _links(previous, groups):
    # Only use mutual nearest neighbours with a margin on both sides.
    if not previous:
        return {}
    d = np.linalg.norm(
        np.stack([p for p, _ in groups])[:, None, :]
        - np.stack([p for p, _ in previous])[None, :, :],
        axis=2,
    )
    links = {}
    for i, j in enumerate(d.argmin(axis=1)):
        if d[i, j] > 0.55 or d[:, j].argmin() != i:
            continue
        if min(np.sort(d[i])[1], np.sort(d[:, j])[1]) - d[i, j] >= 0.14:
            links[i] = previous[j][1]
    return links


class Session:
    def __init__(self):
        self.previous = []
        self.serial = 0

    def apply(self, pcm, block):
        """Return a labeled copy or None. Leave the cached transcript intact."""
        old, self.previous = self.previous, []
        if (
            np is None
            or not hasattr(np.lib.stride_tricks, "sliding_window_view")
            or len(pcm) > 4800000
        ):
            return None
        try:
            words = block["words"]
            groups = _groups(pcm, words)
            if not groups:
                return None
            links = _links(old, groups)
            out = [dict(w) for w in words]
            current = []
            for i, (vector, spans) in enumerate(groups):
                label = links.get(i)
                if label is None:
                    label = self.serial
                    self.serial += 1
                current.append((vector, label))
                for lo, hi in spans:
                    for word in out[lo:hi]:
                        word["speaker"] = label
            self.previous = current
            return dict(block, words=out)
        except (
            ArithmeticError,
            KeyError,
            TypeError,
            ValueError,
            IndexError,
            MemoryError,
        ):
            return None
