"""이상 탐지 오토인코더와 멀티태스크 TCN (SPEC 7.1, 7.2).

두 모델 모두 입력은 정규화 전 (B, W, 57) 윈도우이며, 정규화는 모델 안의 ``Normalizer``가
한다. 그래서 ONNX로 내보내도 서빙 쪽은 원시 값을 그대로 넣으면 된다.
"""

from __future__ import annotations

import torch
from torch import nn

from shared.channels import N_MODEL_CHANNELS, SUSPECT_JOINTS, WINDOW
from shared.classes import FAULT_CLASSES


class Normalizer(nn.Module):
    """채널별 평균·표준편차 정규화. 통계는 정상 train 윈도우에서 구한다."""

    def __init__(self, mean: torch.Tensor | None = None, std: torch.Tensor | None = None):
        """정규화 층을 만든다.

        Args:
            mean: (57,) 평균. None이면 0.
            std: (57,) 표준편차. None이면 1.
        """
        super().__init__()
        c = N_MODEL_CHANNELS
        self.register_buffer("mean", mean.float() if mean is not None else torch.zeros(c))
        self.register_buffer("std", std.float() if std is not None else torch.ones(c))

    def forward(self, x: torch.Tensor) -> torch.Tensor:
        """(B, W, C) → 정규화된 (B, W, C)."""
        return (x - self.mean) / self.std


class ConvAutoencoder(nn.Module):
    """1D-CNN 오토인코더. 64 → 32 → 16 → 8 프레임으로 줄였다가 되돌린다."""

    def __init__(self, channels: int = N_MODEL_CHANNELS, hidden: int = 64, latent: int = 32):
        """모델을 만든다.

        Args:
            channels: 입력 채널 수.
            hidden: 은닉 채널 수.
            latent: 가장 좁은 곳의 채널 수.
        """
        super().__init__()
        self.norm = Normalizer()
        self.encoder = nn.Sequential(
            nn.Conv1d(channels, hidden, 5, stride=2, padding=2),
            nn.GELU(),
            nn.Conv1d(hidden, hidden, 5, stride=2, padding=2),
            nn.GELU(),
            nn.Conv1d(hidden, latent, 5, stride=2, padding=2),
        )
        self.decoder = nn.Sequential(
            nn.ConvTranspose1d(latent, hidden, 4, stride=2, padding=1),
            nn.GELU(),
            nn.ConvTranspose1d(hidden, hidden, 4, stride=2, padding=1),
            nn.GELU(),
            nn.ConvTranspose1d(hidden, channels, 4, stride=2, padding=1),
        )

    def reconstruct(self, x: torch.Tensor) -> tuple[torch.Tensor, torch.Tensor]:
        """정규화된 입력과 복원값을 돌려준다.

        Args:
            x: (B, W, C) 원시 윈도우.

        Returns:
            (정규화 입력, 복원) 둘 다 (B, W, C).
        """
        z = self.norm(x)
        h = self.encoder(z.transpose(1, 2))
        return z, self.decoder(h).transpose(1, 2)

    def forward(self, x: torch.Tensor) -> tuple[torch.Tensor, torch.Tensor]:
        """이상 점수와 채널별 오차.

        Args:
            x: (B, W, C) 원시 윈도우.

        Returns:
            (점수 (B,), 채널별 평균 제곱 오차 (B, C)).
        """
        z, r = self.reconstruct(x)
        ch_err = ((z - r) ** 2).mean(dim=1)
        return ch_err.mean(dim=1), ch_err


class _TemporalBlock(nn.Module):
    """인과적 dilated 합성곱 2개와 잔차 연결."""

    def __init__(self, c_in: int, c_out: int, kernel: int, dilation: int, dropout: float):
        super().__init__()
        self.pad = (kernel - 1) * dilation
        self.conv1 = nn.Conv1d(c_in, c_out, kernel, dilation=dilation)
        self.conv2 = nn.Conv1d(c_out, c_out, kernel, dilation=dilation)
        self.drop = nn.Dropout(dropout)
        self.act = nn.ReLU()
        self.skip = nn.Conv1d(c_in, c_out, 1) if c_in != c_out else nn.Identity()

    def forward(self, x: torch.Tensor) -> torch.Tensor:
        h = self.drop(self.act(self.conv1(nn.functional.pad(x, (self.pad, 0)))))
        h = self.drop(self.act(self.conv2(nn.functional.pad(h, (self.pad, 0)))))
        return self.act(h + self.skip(x))


class MultiTaskTCN(nn.Module):
    """잔차 블록 4개(채널 64, 커널 5, dilation 1·2·4·8)와 헤드 3개."""

    def __init__(
        self,
        channels: int = N_MODEL_CHANNELS,
        hidden: int = 64,
        kernel: int = 5,
        dilations: tuple[int, ...] = (1, 2, 4, 8),
        dropout: float = 0.1,
    ):
        """모델을 만든다.

        Args:
            channels: 입력 채널 수.
            hidden: 블록 채널 수.
            kernel: 커널 크기.
            dilations: 블록별 dilation.
            dropout: 드롭아웃 비율.
        """
        super().__init__()
        self.norm = Normalizer()
        blocks, c = [], channels
        for d in dilations:
            blocks.append(_TemporalBlock(c, hidden, kernel, d, dropout))
            c = hidden
        self.tcn = nn.Sequential(*blocks)
        self.fault_head = nn.Linear(hidden, len(FAULT_CLASSES))
        self.joint_head = nn.Linear(hidden, len(SUSPECT_JOINTS))
        self.fall_head = nn.Linear(hidden, 1)

    def forward(self, x: torch.Tensor) -> tuple[torch.Tensor, torch.Tensor, torch.Tensor]:
        """세 헤드의 로짓.

        Args:
            x: (B, W, C) 원시 윈도우.

        Returns:
            (고장 로짓 (B, 5), 관절 로짓 (B, 8), 낙상 로짓 (B,)).
        """
        h = self.tcn(self.norm(x).transpose(1, 2))[:, :, -1]
        return self.fault_head(h), self.joint_head(h), self.fall_head(h).squeeze(-1)


class MonitorModel(nn.Module):
    """서빙용 묶음: 오토인코더 + TCN, 확률로 변환까지. ONNX로 내보내는 대상."""

    OUTPUTS = ("anomaly_score", "channel_error", "fault_probs", "joint_probs", "fall_prob")

    def __init__(self, ae: ConvAutoencoder, tcn: MultiTaskTCN):
        """두 모델을 묶는다."""
        super().__init__()
        self.ae = ae
        self.tcn = tcn

    def forward(self, x: torch.Tensor) -> tuple[torch.Tensor, ...]:
        """(B, W, 57) 원시 윈도우 → ``OUTPUTS`` 순서의 텐서들."""
        score, ch_err = self.ae(x)
        f, j, fall = self.tcn(x)
        return score, ch_err, f.softmax(-1), j.softmax(-1), torch.sigmoid(fall)


def example_input(batch: int = 4) -> torch.Tensor:
    """ONNX 변환과 테스트용 입력."""
    return torch.randn(batch, WINDOW, N_MODEL_CHANNELS)
