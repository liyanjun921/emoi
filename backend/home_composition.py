"""Validate an editable score and synthesize a short, deterministic instrumental."""
from array import array
from io import BytesIO
import json
import math
from random import Random
import re
import sys
import wave

from fastapi import HTTPException


STEPS = 16
RATE = 22050
ROOTS = {"C": 60, "D": 62, "F": 65, "G": 67, "A": 69}
MODES = {"major": (0, 2, 4, 5, 7, 9, 11, 12), "minor": (0, 2, 3, 5, 7, 8, 10, 12)}
TRACKS = {"bells": 8, "bass": 8, "kick": 1, "hat": 1}


def normalize(score):
    if not isinstance(score, dict):
        raise HTTPException(422, "谱面格式不正确")
    tempo, repeats = score.get("tempo"), score.get("repeats")
    key, mode, tracks = score.get("key"), score.get("mode"), score.get("tracks")
    if (type(tempo) is not int or not 60 <= tempo <= 150 or type(repeats) is not int or not 1 <= repeats <= 8
            or key not in tuple(ROOTS) or mode not in tuple(MODES) or not isinstance(tracks, dict)
            or tracks.keys() != TRACKS.keys()):
        raise HTTPException(422, "请选择 60–150 BPM、调式和 1–8 次重复")
    for name, bound in TRACKS.items():
        notes = tracks[name]
        if (not isinstance(notes, list) or len(notes) != STEPS
                or any(type(note) is not int or not 0 <= note <= bound for note in notes)):
            raise HTTPException(422, "每条轨道须包含 16 拍位和有效音符")
    if not any(any(notes) for notes in tracks.values()):
        raise HTTPException(422, "谱面至少要有一个音符")
    return {"tempo": tempo, "repeats": repeats, "key": key, "mode": mode,
            "tracks": {name: tracks[name] for name in TRACKS}}


def draft_messages(person, prompt):
    rules = (
        "为 Émoi 编一段原创器乐循环。只输出一个 JSON 对象，字段为 title 和 score。"
        "title 是 1 到 80 字的曲名。score 含 tempo（60–150 的整数）、repeats（1–8 的整数）、"
        "key（C、D、F、G、A 之一）、mode（major 或 minor）以及 tracks。"
        "tracks 恰有 bells、bass、kick、hat 四个数组。每个数组恰有 16 个整数，表示 4/4 一小节的十六分拍。"
        "0 表示休止。bells 和 bass 的 1–8 表示调内音级，kick 和 hat 只有 0 或 1。"
        "请留出休止，用简单重复和少量变化表达氛围。谱面不可全静音。"
    )
    return [{"role": "system", "content": rules + "\n编曲联系人的风格参考\n" + person["persona"]},
            {"role": "user", "content": prompt}]


def draft_result(answer):
    cleaned = re.sub(r"^\s*```(?:json)?\s*|\s*```\s*$", "", answer, flags=re.I)
    try:
        data = json.loads(cleaned)
        title = data.get("title") if isinstance(data, dict) else None
        if not isinstance(title, str) or not 0 < len(title.strip()) <= 80:
            raise ValueError
        return {"title": title.strip(), "score": normalize(data.get("score"))}
    except (ValueError, HTTPException) as error:
        raise HTTPException(502, "联系人返回的谱面格式不完整，请重试") from error


def _tone(name, pitch, step_frames):
    frequency = 440 * 2 ** ((pitch - 69) / 12)
    angular = math.tau * frequency
    duration = {"bells": 0.54, "bass": min(0.55, 2 * step_frames / RATE),
                "kick": 0.16, "hat": 0.085}[name]
    noise = Random(42)
    waveform = []
    for frame in range(round(duration * RATE)):
        time = frame / RATE
        attack = min(1, time / 0.006)
        tail = min(1, (duration - time) / 0.028)
        if name == "bells":
            sample = 0.28 * (math.sin(angular * time) + 0.32 * math.sin(angular * time * 2.02)) * math.exp(-7 * time)
        elif name == "bass":
            sample = 0.24 * (math.sin(angular * time) + 0.22 * math.sin(angular * time * 2)) * math.exp(-4 * time)
        elif name == "kick":
            phase = math.tau * (48 * time + 4.2 * (1 - math.exp(-36 * time)))
            sample = 0.34 * math.sin(phase) * math.exp(-25 * time)
        else:
            sample = 0.11 * noise.uniform(-1, 1) * math.exp(-45 * time)
        waveform.append(sample * attack * tail)
    return waveform


def render(score, *, preview=False):
    step_frames = round(RATE * 60 / (score["tempo"] * 4))
    bar_frames = STEPS * step_frames
    bar = [0.0] * bar_frames
    sounds = {}
    for name, notes in score["tracks"].items():
        for step, note in enumerate(notes):
            if not note:
                continue
            pitch = ROOTS[score["key"]] + MODES[score["mode"]][note - 1] - (24 if name == "bass" else 0)
            if (name, pitch) not in sounds:
                sounds[name, pitch] = _tone(name, pitch, step_frames)
            start = step * step_frames
            for offset, sample in enumerate(sounds[name, pitch]):
                bar[(start + offset) % bar_frames] += sample
    samples = array("h", (round(max(-1, min(1, sample)) * 32767) for sample in bar))
    if sys.byteorder != "little":
        samples.byteswap()
    buffer = BytesIO()
    with wave.open(buffer, "wb") as audio:
        audio.setparams((1, 2, RATE, 0, "NONE", "not compressed"))
        audio.writeframes(samples.tobytes() * (1 if preview else score["repeats"]))
    return buffer.getvalue()
