# -*- coding: utf-8 -*-
"""Что ИИ видит и что рисует: медиа из чата и графики по ответу модели."""
import base64
import io
import json
import logging
import re
import threading
import time
from pathlib import Path

logger = logging.getLogger("femboy_bot.ai_media")

MAX_MEDIA_BYTES = 8 * 1024 * 1024
MAX_GIF_FRAMES = 4
MAX_POINTS = 200
CHART_DIR = Path("/tmp/femboy-charts")
CHART_KINDS = {"line", "bar", "pie", "scatter", "hist"}
PALETTE = ("#4f8cff", "#ff6b9a", "#37c978", "#f0a63a", "#9a6bff")

# Блок с графиком: модель кладёт его в конец ответа, бот рисует картинку.
# pyplot держит глобальное состояние, параллельная отрисовка его ломает.
CHART_LOCK = threading.Lock()
CHART_BLOCK = re.compile(r"```chart[ \t]*\n?(\{.*\})\s*```", re.DOTALL)


def capabilities() -> str:
    """Что доступно для картинок и графиков: пишем в лог при старте."""
    try:
        import matplotlib

        charts = f"matplotlib {matplotlib.__version__}"
    except Exception:
        charts = "matplotlib нет"
    try:
        import imageio_ffmpeg

        imageio_ffmpeg.get_ffmpeg_exe()
        video = "ffmpeg ок"
    except Exception:
        video = "ffmpeg нет"
    return f"{charts}, {video}, голосовые и кружки"


async def _download(bot, file) -> bytes:
    if file is None or (file.file_size or 0) > MAX_MEDIA_BYTES:
        return b""
    buffer = io.BytesIO()
    try:
        await bot.download(file, destination=buffer)
    except Exception:
        logger.warning("не смог скачать медиа %s", getattr(file, "file_id", "?"), exc_info=True)
        return b""
    return buffer.getvalue()


def _gif_frames(data: bytes) -> list[bytes]:
    """Кадры гифки: по ним видно движение, а не только первый кадр."""
    try:
        from PIL import Image, ImageSequence

        frames: list[bytes] = []
        with Image.open(io.BytesIO(data)) as image:
            total = getattr(image, "n_frames", 1)
            step = max(1, total // MAX_GIF_FRAMES)
            for index, frame in enumerate(ImageSequence.Iterator(image)):
                if index % step:
                    continue
                buffer = io.BytesIO()
                frame.convert("RGB").save(buffer, format="JPEG", quality=82)
                frames.append(buffer.getvalue())
                if len(frames) >= MAX_GIF_FRAMES:
                    break
        return frames
    except Exception:
        logger.warning("гифку не разобрал", exc_info=True)
        return []


def _video_frames(data: bytes) -> list[bytes]:
    """Кадры видео и mp4-гифок: ffmpeg из imageio-ffmpeg, без системных пакетов."""
    try:
        import subprocess
        import tempfile

        import imageio_ffmpeg

        executable = imageio_ffmpeg.get_ffmpeg_exe()
        with tempfile.TemporaryDirectory() as folder:
            source = Path(folder) / "clip.bin"
            source.write_bytes(data)
            pattern = Path(folder) / "frame-%02d.jpg"
            subprocess.run(
                [
                    executable, "-y", "-loglevel", "error", "-i", str(source),
                    "-vf", "fps=1,scale=640:-2",
                    "-frames:v", str(MAX_GIF_FRAMES),
                    "-q:v", "4", str(pattern),
                ],
                capture_output=True,
                timeout=25,
                check=False,
            )
            return [path.read_bytes() for path in sorted(Path(folder).glob("frame-*.jpg"))]
    except Exception:
        logger.warning("видео не разобрал", exc_info=True)
        return []


def _thumbnail(message) -> object | None:
    for holder in (
        message.animation,
        message.video,
        message.video_note,
        message.sticker,
        message.document,
    ):
        if holder is not None and getattr(holder, "thumbnail", None):
            return holder.thumbnail[-1]
    return None


async def message_media(message) -> dict | None:
    """Собирает картинки сообщения в части для модели.

    Фото, стикеры и картинки уходят как есть, гифки — несколькими кадрами,
    видео и анимированные стикеры — кадром-превью с пометкой, что это видео.
    """
    bot = message.bot
    parts: list[dict] = []
    note = ""

    if message.photo:
        data = await _download(bot, message.photo[-1])
        if data:
            parts.append({"mime": "image/jpeg", "data": data})
    elif message.sticker:
        sticker = message.sticker
        if sticker.is_animated or sticker.is_video:
            data = await _download(bot, sticker.thumbnail[-1] if sticker.thumbnail else None)
            if data:
                parts.append({"mime": "image/jpeg", "data": data})
                note = "это анимированный стикер, на картинке один его кадр"
        else:
            data = await _download(bot, sticker)
            if data:
                parts.append({"mime": "image/webp", "data": data})
                note = "это стикер"
    elif message.animation:
        animation = message.animation
        data = await _download(bot, animation)
        frames = _gif_frames(data) if (animation.mime_type or "") == "image/gif" else _video_frames(data)
        parts.extend({"mime": "image/jpeg", "data": frame} for frame in frames)
        if parts:
            note = "это гифка, кадры по порядку"
        else:
            data = await _download(bot, _thumbnail(message))
            if data:
                parts.append({"mime": "image/jpeg", "data": data})
                note = "это гифка, на картинке один её кадр"
    elif message.video or (message.document and (message.document.mime_type or "").startswith("video/")):
        source = message.video or message.document
        data = await _download(bot, source)
        frames = _video_frames(data) if data else []
        parts.extend({"mime": "image/jpeg", "data": frame} for frame in frames)
        if parts:
            note = "это видео, кадры по порядку"
        else:
            data = await _download(bot, _thumbnail(message))
            if data:
                parts.append({"mime": "image/jpeg", "data": data})
                note = "это видео, на картинке один его кадр"
    elif message.voice or message.audio:
        source = message.voice or message.audio
        data = await _download(bot, source)
        if data:
            mime = (getattr(source, "mime_type", None) or "audio/ogg")
            parts.append({"mime": mime, "data": data})
            note = "это голосовое сообщение, речь в нём"
    elif message.video_note:
        # Кружок — это mp4 со звуком: целиком полезнее, чем один кадр.
        circle = message.video_note
        data = None
        if (circle.file_size or 0) <= 12 * 1024 * 1024:
            data = await _download(bot, circle)
        if data:
            parts.append({"mime": "video/mp4", "data": data})
            note = "это видео-кружок, в нём есть звук"
        else:
            data = await _download(bot, _thumbnail(message))
            if data:
                parts.append({"mime": "image/jpeg", "data": data})
                note = "это видео-кружок, на картинке один его кадр"
    elif message.document and (message.document.mime_type or "").startswith("image/"):
        document = message.document
        data = await _download(bot, document)
        if data and (document.mime_type or "") == "image/gif":
            frames = _gif_frames(data)
            parts.extend({"mime": "image/jpeg", "data": frame} for frame in frames)
            note = "это гифка, кадры по порядку"
        elif data:
            parts.append({"mime": document.mime_type or "image/jpeg", "data": data})

    if not parts:
        return None

    for part in parts:
        part["data"] = base64.b64encode(part["data"]).decode()
    return {"parts": parts, "note": note}


def _numbers(raw) -> list[float]:
    values: list[float] = []
    for item in raw or []:
        if isinstance(item, bool):
            continue
        try:
            number = float(item)
        except (TypeError, ValueError):
            continue
        if number != number or number in (float("inf"), float("-inf")):
            continue
        values.append(number)
    return values[:MAX_POINTS]


def _pairs(raw) -> list[tuple[float, float]]:
    pairs: list[tuple[float, float]] = []
    for item in raw or []:
        if not isinstance(item, (list, tuple)) or len(item) < 2:
            continue
        try:
            pairs.append((float(item[0]), float(item[1])))
        except (TypeError, ValueError):
            continue
    return pairs[:MAX_POINTS]


def take_chart(text: str) -> tuple[str, dict | None]:
    """Вынимает из ответа блок ```chart и возвращает текст без него."""
    match = CHART_BLOCK.search(text or "")
    if not match:
        return text, None
    try:
        spec = json.loads(match.group(1))
    except json.JSONDecodeError:
        return text, None
    if not isinstance(spec, dict):
        return text, None
    rest = (text[: match.start()] + text[match.end():]).strip()
    return rest, spec


def _series(spec: dict) -> list[tuple[str, list[float]]]:
    series: list[tuple[str, list[float]]] = []
    for item in (spec.get("series") or [])[:4]:
        if not isinstance(item, dict):
            continue
        values = _numbers(item.get("values"))
        if values:
            series.append((str(item.get("name") or "")[:40], values))
    return series


def render_chart(spec: dict) -> Path:
    """Рисует график по спецификации модели и отдаёт путь к картинке."""
    import matplotlib

    matplotlib.use("Agg")
    import matplotlib.pyplot as plt

    with CHART_LOCK:
        return _draw(plt, spec)


def _draw(plt, spec: dict) -> Path:
    kind = str(spec.get("kind") or "line").strip().lower()
    if kind not in CHART_KINDS:
        kind = "line"
    title = str(spec.get("title") or "")[:120]
    labels = [str(item)[:24] for item in (spec.get("labels") or [])][:MAX_POINTS]
    series = _series(spec)

    if not series and kind != "scatter":
        raise ValueError("в графике нет данных")

    figure, axes = plt.subplots(figsize=(8, 4.6), dpi=140)
    figure.patch.set_facecolor("#ffffff")
    axes.set_facecolor("#ffffff")
    axes.grid(True, color="#dfe3ea", linewidth=0.8)
    axes.set_axisbelow(True)

    if kind == "line":
        for index, (name, values) in enumerate(series):
            axes.plot(
                range(len(values)),
                values,
                marker="o",
                linewidth=2,
                color=PALETTE[index % len(PALETTE)],
                label=name or None,
            )
        longest = max(len(values) for _, values in series)
        axes.set_xticks(range(longest))
        axes.set_xticklabels(labels[:longest] or [str(i + 1) for i in range(longest)])
    elif kind == "bar":
        width = 0.8 / len(series)
        longest = max(len(values) for _, values in series)
        for index, (name, values) in enumerate(series):
            offsets = [pos - 0.4 + width * (index + 0.5) for pos in range(len(values))]
            axes.bar(
                offsets,
                values,
                width=width * 0.92,
                color=PALETTE[index % len(PALETTE)],
                label=name or None,
            )
        axes.set_xticks(range(longest))
        axes.set_xticklabels(labels[:longest] or [str(i + 1) for i in range(longest)])
    elif kind == "pie":
        values = series[0][1]
        names = labels[: len(values)] or [str(i + 1) for i in range(len(values))]
        axes.grid(False)
        axes.pie(
            values,
            labels=names,
            autopct="%1.1f%%",
            colors=[PALETTE[i % len(PALETTE)] for i in range(len(values))],
            textprops={"fontsize": 9},
        )
        axes.set_aspect("equal")
    elif kind == "hist":
        for index, (name, values) in enumerate(series):
            axes.hist(
                values,
                bins=min(20, max(3, len(values) // 2 or 3)),
                color=PALETTE[index % len(PALETTE)],
                alpha=0.75,
                label=name or None,
            )
    else:
        for index, item in enumerate((spec.get("series") or [])[:4]):
            if not isinstance(item, dict):
                continue
            pairs = _pairs(item.get("values"))
            if not pairs:
                continue
            axes.scatter(
                [pair[0] for pair in pairs],
                [pair[1] for pair in pairs],
                color=PALETTE[index % len(PALETTE)],
                s=36,
                label=str(item.get("name") or "")[:40] or None,
            )

    if title:
        axes.set_title(title, fontsize=12)
    if kind != "pie":
        if len(series) > 1:
            axes.legend(fontsize=9, frameon=False)
        axes.tick_params(labelsize=9)
        axes.spines[["top", "right"]].set_visible(False)

    figure.tight_layout()
    CHART_DIR.mkdir(parents=True, exist_ok=True)
    path = CHART_DIR / f"chart-{int(time.time() * 1000)}.png"
    figure.savefig(path, format="png")
    plt.close(figure)
    return path
