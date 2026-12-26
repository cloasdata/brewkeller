from __future__ import annotations

from datetime import datetime

from sqlalchemy import Boolean, DateTime, Integer, String, Text
from sqlalchemy.orm import Mapped, mapped_column

from brewkeller.db.base import Base, TimestampMixin


class BackupConfig(TimestampMixin, Base):
    """Persistent in-app backup configuration (singleton row)."""

    __tablename__ = "backup_config"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)

    # Schedule & retention
    schedule_mode: Mapped[str] = mapped_column(String(20), nullable=False, default="disabled")
    schedule_hour: Mapped[int] = mapped_column(Integer, nullable=False, default=3)
    schedule_minute: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    schedule_weekday: Mapped[int] = mapped_column(Integer, nullable=False, default=6)
    retention_count: Mapped[int] = mapped_column(Integer, nullable=False, default=14)
    last_scheduled_run_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))

    # Method 1: Local directory / server volume
    local_enabled: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)
    local_path: Mapped[str] = mapped_column(String(500), nullable=False, default="./backups")

    # Method 2: WebDAV (Nextcloud, ownCloud, Hetzner Storage Box, NAS, etc.)
    webdav_enabled: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    webdav_url: Mapped[str] = mapped_column(String(500), nullable=False, default="")
    webdav_username: Mapped[str] = mapped_column(String(200), nullable=False, default="")
    webdav_password_enc: Mapped[str] = mapped_column(Text, nullable=False, default="")
    webdav_remote_path: Mapped[str] = mapped_column(String(300), nullable=False, default="")

    # Method 3: S3-compatible object storage (R2, B2, Hetzner, MinIO, AWS S3, Wasabi)
    s3_enabled: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    s3_endpoint_url: Mapped[str] = mapped_column(String(500), nullable=False, default="")
    s3_bucket: Mapped[str] = mapped_column(String(200), nullable=False, default="")
    s3_region: Mapped[str] = mapped_column(String(80), nullable=False, default="auto")
    s3_prefix: Mapped[str] = mapped_column(
        String(300), nullable=False, default="brewkeller-backups/"
    )
    s3_access_key_id: Mapped[str] = mapped_column(String(200), nullable=False, default="")
    s3_secret_access_key_enc: Mapped[str] = mapped_column(Text, nullable=False, default="")
    s3_path_style: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)


class BackupRun(Base):
    """Audit trail of executed backup and restore runs."""

    __tablename__ = "backup_runs"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    started_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    finished_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    trigger: Mapped[str] = mapped_column(String(24), nullable=False, default="manual")
    status: Mapped[str] = mapped_column(String(24), nullable=False, default="success")
    filename: Mapped[str] = mapped_column(String(200), nullable=False, default="")
    size_bytes: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    targets_json: Mapped[str] = mapped_column(Text, nullable=False, default="[]")
    error_message: Mapped[str] = mapped_column(Text, nullable=False, default="")
