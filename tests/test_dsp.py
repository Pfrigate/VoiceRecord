"""Pruebas unitarias para las funciones puras de audio.dsp."""

from __future__ import annotations

import numpy as np
import pytest

from audio.dsp import compute_spectrogram, dbfs, float_to_int_pcm, rolling_window_rms, to_mono


def test_to_mono_averages_channels() -> None:
    stereo = np.array([[1.0, -1.0], [0.5, 0.5]], dtype=np.float32)
    result = to_mono(stereo)
    np.testing.assert_allclose(result, [0.0, 0.5])


def test_to_mono_passthrough_for_mono_input() -> None:
    mono = np.array([0.1, 0.2, 0.3], dtype=np.float32)
    result = to_mono(mono)
    np.testing.assert_array_equal(result, mono)


def test_float_to_int_pcm_16bit_full_scale() -> None:
    samples = np.array([1.0, -1.0, 0.0], dtype=np.float32)
    pcm = float_to_int_pcm(samples, 16)
    assert pcm.dtype == np.int16
    assert pcm[0] == 32_767
    assert pcm[2] == 0


def test_float_to_int_pcm_clips_out_of_range_values() -> None:
    samples = np.array([2.0, -2.0], dtype=np.float32)
    pcm = float_to_int_pcm(samples, 16)
    assert pcm[0] == 32_767
    assert pcm[1] == -32_767


def test_float_to_int_pcm_rejects_unsupported_depth() -> None:
    with pytest.raises(ValueError):
        float_to_int_pcm(np.zeros(4, dtype=np.float32), 8)


def test_dbfs_of_full_scale_is_zero() -> None:
    assert abs(dbfs(1.0)) < 1e-9


def test_dbfs_of_silence_is_very_negative() -> None:
    assert dbfs(0.0) < -100.0


def test_rolling_window_rms_shape_and_values() -> None:
    samples = np.ones(1000, dtype=np.float32)
    result = rolling_window_rms(samples, frame_size=100)
    assert result.shape == (10,)
    np.testing.assert_allclose(result, 1.0, atol=1e-6)


def test_rolling_window_rms_short_signal_returns_single_value() -> None:
    samples = np.ones(10, dtype=np.float32)
    result = rolling_window_rms(samples, frame_size=100)
    assert result.shape == (1,)


def test_compute_spectrogram_shapes_are_consistent() -> None:
    sample_rate = 16_000
    t = np.linspace(0, 1, sample_rate, endpoint=False)
    tone = np.sin(2 * np.pi * 440 * t).astype(np.float32)

    freqs, times, magnitude_db = compute_spectrogram(tone, sample_rate, window_size=512, hop_size=128)

    assert freqs.size == magnitude_db.shape[0]
    assert times.size == magnitude_db.shape[1]


def test_compute_spectrogram_pads_short_signals() -> None:
    short_signal = np.ones(10, dtype=np.float32)
    freqs, times, magnitude_db = compute_spectrogram(short_signal, 16_000, window_size=256, hop_size=64)
    assert magnitude_db.size > 0
