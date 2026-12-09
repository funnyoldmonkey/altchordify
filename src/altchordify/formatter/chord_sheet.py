"""Chord-to-lyric alignment and exact [Chords]\\n[Lyrics] .txt formatter."""

from __future__ import annotations

from altchordify.models import AnalysisResult, ChordSegment, LanguageMode, LyricLine
from altchordify.music.theory import transpose_chord, transpose_key


def _format_mmss(seconds: float) -> str:
    secs = max(0, int(round(seconds)))
    return f"{secs // 60:02d}:{secs % 60:02d}"


def collect_unique_chords(chords: list[ChordSegment]) -> list[str]:
    seen: list[str] = []
    for seg in chords:
        if seg.label != "N" and seg.label not in seen:
            seen.append(seg.label)
    return seen


def _build_word_column_map(line: LyricLine) -> tuple[str, list[tuple[float, float, int]]]:
    """Reconstruct line text and record (word_start, word_end, char_col) for every word."""
    if not line.words:
        return line.text.strip(), []

    parts: list[str] = []
    spans: list[tuple[float, float, int]] = []
    col = 0
    for idx, w in enumerate(line.words):
        token = w.text.strip()
        if not token:
            continue
        if idx > 0 and token[0] not in (",", ".", ";", ":", "!", "?"):
            parts.append(" ")
            col += 1
        spans.append((w.start, w.end, col))
        parts.append(token)
        col += len(token)
    return "".join(parts), spans


def _chord_at_time(chords: list[ChordSegment], t: float) -> ChordSegment | None:
    for seg in chords:
        if seg.start <= t < seg.end:
            return seg
    return None


def _time_to_column(
    t: float,
    line: LyricLine,
    line_text: str,
    word_spans: list[tuple[float, float, int]],
) -> int:
    if not word_spans:
        if line.end <= line.start:
            return 0
        frac = max(0.0, min(1.0, (t - line.start) / (line.end - line.start)))
        return int(round(frac * max(0, len(line_text) - 1)))

    # If before or inside the first word
    if t <= word_spans[0][1]:
        return word_spans[0][2]

    for idx, (w_s, w_e, col) in enumerate(word_spans):
        if w_s <= t < w_e:
            return col
        if idx == len(word_spans) - 1 and t <= w_e:
            return col
        if idx + 1 < len(word_spans) and w_e <= t < word_spans[idx + 1][0]:
            # Between two words (or right on boundary): snap to next word if boundary or closer
            if (word_spans[idx + 1][0] - t) <= (t - w_e):
                return word_spans[idx + 1][2]
            return col

    # After the last word (held trailing note)
    return len(line_text) + 1


def _render_aligned_line_pair(line: LyricLine, chords: list[ChordSegment]) -> tuple[str, str]:
    """Produce exact two-line ([Chords], [Lyrics]) pair for a single lyric line."""
    line_text, word_spans = _build_word_column_map(line)
    if not line_text:
        return "", ""

    placements: list[tuple[int, str]] = []

    # 1. Chord active right at the start of this lyric line
    start_chord = _chord_at_time(chords, line.start + 0.02)
    if start_chord and start_chord.label != "N":
        placements.append((0, start_chord.label))

    # 2. All chord changes whose onset occurs within [line.start - 0.12, line.end + 0.15]
    for seg in chords:
        if seg.label == "N":
            continue
        if abs(seg.start - line.start) <= 0.12:
            if not placements:
                placements.append((0, seg.label))
            elif placements[-1][1] != seg.label:
                placements[0] = (0, seg.label)
            continue
        if (line.start + 0.12) < seg.start <= (line.end + 0.05):
            if placements and placements[-1][1] == seg.label:
                continue
            col = _time_to_column(seg.start, line, line_text, word_spans)
            placements.append((col, seg.label))

    if not placements:
        return "", line_text

    # Prevent chord labels from overlapping on the chord line
    buf: list[str] = []
    pos = 0
    for desired_col, label in placements:
        min_col = 0 if not buf else pos + 1  # enforce >= 1 space between adjacent chord names
        col = max(desired_col, min_col)
        if col > pos:
            buf.append(" " * (col - pos))
        buf.append(label)
        pos = col + len(label)

    chord_line = "".join(buf).rstrip()
    return chord_line, line_text


def _chords_in_window(chords: list[ChordSegment], t0: float, t1: float) -> list[str]:
    items: list[str] = []
    for seg in chords:
        if seg.label == "N":
            continue
        if seg.end > t0 and seg.start < t1:
            if not items or items[-1] != seg.label:
                items.append(seg.label)
    return items


def _format_instrumental_chart(chords: list[ChordSegment]) -> list[str]:
    valid = [c for c in chords if c.label != "N"]
    if not valid:
        return ["[No chords detected]"]

    lines: list[str] = []
    for i in range(0, len(valid), 4):
        group = valid[i : i + 4]
        ts = _format_mmss(group[0].start)
        cols = "  ".join(f"{seg.label:<7}" for seg in group).rstrip()
        lines.append(f"[{ts}]  {cols}")
    return lines


def format_chord_sheet(
    title: str,
    key: str,
    tempo_bpm: float,
    language: str,
    chords: list[ChordSegment],
    lyric_lines: list[LyricLine],
) -> str:
    """Format key, chords, and (for English) aligned lyrics into clean .txt output."""
    unique = collect_unique_chords(chords)
    chords_used_str = ", ".join(unique) if unique else "None"
    lang_label = "English" if language == LanguageMode.ENGLISH.value else "Other (Chords & Key Only)"

    out: list[str] = [
        f"Title: {title}",
        f"Key: {key}",
        f"Tempo: {round(tempo_bpm)} BPM",
        f"Chords Used: {chords_used_str}",
        f"Language: {lang_label}",
        "=" * 60,
        "",
    ]

    if language != LanguageMode.ENGLISH.value:
        out.extend(_format_instrumental_chart(chords))
        out.append("")
        return "\n".join(out)

    # English mode with no detected vocals (pure instrumental)
    if not lyric_lines:
        out.append("[Instrumental - No vocals detected]")
        out.append("")
        out.extend(_format_instrumental_chart(chords))
        out.append("")
        return "\n".join(out)

    # Intro chords before first vocal line
    first_lyric_t = lyric_lines[0].start
    if first_lyric_t > 1.5:
        intro_chords = _chords_in_window(chords, 0.0, first_lyric_t - 0.15)
        if intro_chords:
            out.append("[Intro]")
            out.append("  ".join(intro_chords))
            out.append("")

    for idx, line in enumerate(lyric_lines):
        if idx > 0:
            gap_start = lyric_lines[idx - 1].end + 0.15
            gap_end = line.start - 0.15
            if gap_end - gap_start >= 4.0:
                inter_chords = _chords_in_window(chords, gap_start, gap_end)
                if inter_chords:
                    out.append("[Instrumental]")
                    out.append("  ".join(inter_chords))
                    out.append("")

        chord_line, text_line = _render_aligned_line_pair(line, chords)
        if chord_line:
            out.append(chord_line)
        out.append(text_line)
        out.append("")

    # Outro chords after last vocal line
    last_lyric_t = lyric_lines[-1].end
    total_end = chords[-1].end if chords else last_lyric_t
    if total_end - last_lyric_t > 2.0:
        outro_chords = _chords_in_window(chords, last_lyric_t + 0.15, total_end)
        if outro_chords:
            out.append("[Outro]")
            out.append("  ".join(outro_chords))
            out.append("")

    return "\n".join(out).rstrip() + "\n"


def format_transposed_result(
    result: AnalysisResult,
    semitones: int,
) -> tuple[str, list[str], str]:
    """Transpose key, chords, and formatted sheet cleanly without re-analyzing audio."""
    steps = semitones % 12
    if steps == 0:
        return result.key, list(result.unique_chords), result.formatted_text

    new_key, target_use_flats = transpose_key(result.key, steps)
    new_chords = [
        ChordSegment(
            start=seg.start,
            end=seg.end,
            label=transpose_chord(seg.label, steps, target_use_flats),
            confidence=seg.confidence,
        )
        for seg in result.chords
    ]
    new_unique = collect_unique_chords(new_chords)
    new_text = format_chord_sheet(
        title=result.title,
        key=new_key,
        tempo_bpm=result.tempo_bpm,
        language=result.language,
        chords=new_chords,
        lyric_lines=result.lyric_lines,
    )
    return new_key, new_unique, new_text
