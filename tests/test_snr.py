"""Pruebas unitarias para audio.snr."""

from __future__ import annotations

from audio.snr import SNRCalculator


def _feed_noise_and_signal(calc: SNRCalculator, noise_rms: float, signal_rms: float):
    """Alimenta un 80%/20% de bloques de ruido/señal, como en voz real."""
    result = None
    for _ in range(80):
        result = calc.update(noise_rms)
    for _ in range(20):
        result = calc.update(signal_rms)
    return result


def test_snr_higher_with_larger_signal_noise_gap() -> None:
    result_small_gap = _feed_noise_and_signal(SNRCalculator(history_size=100), 0.001, 0.01)
    result_large_gap = _feed_noise_and_signal(SNRCalculator(history_size=100), 0.0005, 0.5)

    assert result_large_gap.snr_db > result_small_gap.snr_db


def test_snr_result_reports_noise_and_signal_levels() -> None:
    result = _feed_noise_and_signal(SNRCalculator(history_size=100), 0.001, 0.2)

    assert result.signal_level_dbfs > result.noise_floor_dbfs
    assert result.snr_db == result.signal_level_dbfs - result.noise_floor_dbfs


def test_reset_clears_history() -> None:
    calc = SNRCalculator(history_size=50)
    calc.update(0.5)
    calc.reset()
    assert len(calc._history) == 0
