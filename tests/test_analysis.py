"""Pruebas unitarias para audio.analysis."""

from __future__ import annotations

import numpy as np

from audio.analysis import AudioAnalyzer, QualityLevel


def test_analyze_block_detects_clipping() -> None:
    analyzer = AudioAnalyzer(clipping_threshold=0.98)
    block = np.array([0.99, -0.99, 0.1], dtype=np.float32)

    metrics = analyzer.analyze_block(block, sample_rate=16_000)

    assert metrics.is_clipping
    assert metrics.clipped_samples == 2


def test_analyze_block_flags_silence() -> None:
    analyzer = AudioAnalyzer(silence_threshold_dbfs=-50.0)
    block = np.zeros(800, dtype=np.float32)

    metrics = analyzer.analyze_block(block, sample_rate=16_000)

    assert metrics.is_silent


def test_analyze_block_computes_peak_and_rms() -> None:
    analyzer = AudioAnalyzer()
    block = np.array([0.5, -0.5, 0.5, -0.5], dtype=np.float32)

    metrics = analyzer.analyze_block(block, sample_rate=16_000)

    assert metrics.peak == 0.5
    assert abs(metrics.rms - 0.5) < 1e-6


def test_session_accumulates_across_blocks() -> None:
    analyzer = AudioAnalyzer()
    block = np.full(1600, 0.5, dtype=np.float32)

    analyzer.analyze_block(block, sample_rate=16_000)
    analyzer.analyze_block(block, sample_rate=16_000)

    assert analyzer.session.total_samples == 3200
    assert analyzer.session.peak == 0.5


def test_session_tracks_max_consecutive_silence() -> None:
    analyzer = AudioAnalyzer(silence_threshold_dbfs=-50.0)
    silent_block = np.zeros(16_000, dtype=np.float32)  # 1 segundo de silencio
    loud_block = np.full(16_000, 0.5, dtype=np.float32)

    analyzer.analyze_block(silent_block, sample_rate=16_000)
    analyzer.analyze_block(silent_block, sample_rate=16_000)
    analyzer.analyze_block(loud_block, sample_rate=16_000)
    analyzer.analyze_block(silent_block, sample_rate=16_000)

    assert analyzer.session.max_consecutive_silence == 2.0


def test_reset_clears_session_metrics() -> None:
    analyzer = AudioAnalyzer()
    analyzer.analyze_block(np.full(100, 0.5, dtype=np.float32), sample_rate=16_000)

    analyzer.reset()

    assert analyzer.session.total_samples == 0
    assert analyzer.session.peak == 0.0


def test_quality_level_emoji_mapping() -> None:
    assert QualityLevel.EXCELLENT.emoji == "🟢"
    assert QualityLevel.GOOD.emoji == "🟡"
    assert QualityLevel.FAIR.emoji == "🟠"
    assert QualityLevel.POOR.emoji == "🔴"
