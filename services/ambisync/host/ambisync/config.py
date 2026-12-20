"""Config: dataclasses with defaults, loaded from TOML, overridden by CLI flags."""

from __future__ import annotations

import tomllib
from dataclasses import dataclass, field, fields, replace
from pathlib import Path
from typing import Any

from . import WLED_PORT
from .layout import Layout


@dataclass
class LayoutConfig:
    top: int = 36
    right: int = 20
    bottom: int = 36
    left: int = 20
    start: str = "bottom-left"
    direction: str = "cw"
    offset: int = 0
    bottom_gap: int = 0
    leds_per_zone: int = 1


@dataclass
class NetworkConfig:
    host: str = "ambisync.local"
    port: int = WLED_PORT
    timeout: int = 2


@dataclass
class CaptureConfig:
    source: str = "mss"  # "mss" | "synthetic"
    monitor: int = 1
    edge_depth: float = 0.08
    sample_width: int = 160


@dataclass
class ColorConfig:
    fps: float = 30.0
    smoothing: float = 0.12
    max_brightness: float = 0.8
    gamma: float = 2.2
    max_milliamps: float = 2500.0


@dataclass
class Config:
    layout: LayoutConfig = field(default_factory=LayoutConfig)
    network: NetworkConfig = field(default_factory=NetworkConfig)
    capture: CaptureConfig = field(default_factory=CaptureConfig)
    color: ColorConfig = field(default_factory=ColorConfig)

    def build_layout(self) -> Layout:
        lc = self.layout
        return Layout(top=lc.top, right=lc.right, bottom=lc.bottom, left=lc.left,
                      start=lc.start, direction=lc.direction, offset=lc.offset,
                      bottom_gap=lc.bottom_gap, depth=self.capture.edge_depth)


SECTIONS = {"layout": LayoutConfig, "network": NetworkConfig,
            "capture": CaptureConfig, "color": ColorConfig}


def from_dict(data: dict[str, Any]) -> Config:
    cfg = Config()
    for name, value in data.items():
        if name not in SECTIONS:
            raise ValueError(f"unknown config section [{name}]")
        if not isinstance(value, dict):
            raise ValueError(f"[{name}] must be a table")
        section = getattr(cfg, name)
        known = {f.name: f for f in fields(section)}
        for key, v in value.items():
            if key not in known:
                raise ValueError(f"unknown key {name}.{key}")
            default = getattr(section, key)
            if isinstance(default, float) and isinstance(v, int) and not isinstance(v, bool):
                v = float(v)
            if type(v) is not type(default):
                raise ValueError(f"{name}.{key} must be {type(default).__name__}, got {v!r}")
            setattr(section, key, v)
    return cfg


def load(path: str | Path | None) -> Config:
    """Load ``path``; if None, use ./ambisync.toml when it exists, else defaults."""
    if path is None:
        p = Path("ambisync.toml")
        if not p.exists():
            return Config()
    else:
        p = Path(path)
    with p.open("rb") as fh:
        return from_dict(tomllib.load(fh))


def override(cfg: Config, **overrides: Any) -> Config:
    """Apply ``section__key=value`` overrides, skipping None (flag not given)."""
    for k, v in overrides.items():
        if v is None:
            continue
        section_name, key = k.split("__", 1)
        section = getattr(cfg, section_name)
        setattr(cfg, section_name, replace(section, **{key: v}))
    return cfg
