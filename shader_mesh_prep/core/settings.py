"""Everything the user can choose. Lengths are in metres and angles in degrees."""

from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True)
class Settings:
    hard_angle: float = 30.0  # faces that meet at a sharper angle are separate sides
    corner_radius: float = 0.5  # reach of the corner gradient

    triangle_size: float = 0.5  # longest edge allowed in the base layer; 0 leaves it as it is

    use_shell: bool = True
    shell_offset: float = 0.02
    shell_sides_only: bool = False  # leave out faces that point up or down

    use_shards: bool = True
    shard_offset: float = 0.01
    shard_size: float = 0.5  # rough width of one shard

    seed: int = 0

    def problems(self) -> list[str]:
        """Reasons these settings can't be used, in words for the user."""
        found = []
        if not 0 < self.hard_angle < 180:
            found.append("Hard Angle must be between 0 and 180")
        if self.corner_radius <= 0:
            found.append("Corner Radius must be above 0")
        if self.triangle_size < 0:
            found.append("Triangle Size can't be negative")
        if self.use_shards and self.shard_size <= 0:
            found.append("Shard Size must be above 0")
        if self.use_shell and self.shell_offset <= 0:
            found.append("Shell Offset must be above 0")
        if self.use_shards and self.shard_offset <= 0:
            found.append("Shard Offset must be above 0")
        if self.use_shell and self.use_shards and self.shard_offset >= self.shell_offset:
            found.append("Shards must sit under the shell: lower Shard Offset")
        return found
