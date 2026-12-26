from __future__ import annotations

from datetime import datetime
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field

BackupScheduleMode = Literal["disabled", "daily", "weekly"]
BackupTargetKind = Literal["local", "webdav", "s3"]
BackupTrigger = Literal["manual", "scheduled", "restore"]
BackupStatus = Literal["success", "partial", "failed"]


class BackupConfigRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    schedule_mode: BackupScheduleMode = "disabled"
    schedule_hour: int = 3
    schedule_minute: int = 0
    schedule_weekday: int = 6
    retention_count: int = 14
    last_scheduled_run_at: datetime | None = None
    next_scheduled_run_at: datetime | None = None

    local_enabled: bool = True
    local_path: str = "./backups"

    webdav_enabled: bool = False
    webdav_url: str = ""
    webdav_username: str = ""
    webdav_password_set: bool = False
    webdav_remote_path: str = ""

    s3_enabled: bool = False
    s3_endpoint_url: str = ""
    s3_bucket: str = ""
    s3_region: str = "auto"
    s3_prefix: str = "brewkeller-backups/"
    s3_access_key_id: str = ""
    s3_secret_access_key_set: bool = False
    s3_path_style: bool = True


class BackupConfigUpdate(BaseModel):
    schedule_mode: BackupScheduleMode | None = None
    schedule_hour: int | None = Field(default=None, ge=0, le=23)
    schedule_minute: int | None = Field(default=None, ge=0, le=59)
    schedule_weekday: int | None = Field(default=None, ge=0, le=6)
    retention_count: int | None = Field(default=None, ge=1, le=365)

    local_enabled: bool | None = None
    local_path: str | None = Field(default=None, max_length=500)

    webdav_enabled: bool | None = None
    webdav_url: str | None = Field(default=None, max_length=500)
    webdav_username: str | None = Field(default=None, max_length=200)
    webdav_password: str | None = Field(default=None, max_length=500)
    clear_webdav_password: bool = False
    webdav_remote_path: str | None = Field(default=None, max_length=300)

    s3_enabled: bool | None = None
    s3_endpoint_url: str | None = Field(default=None, max_length=500)
    s3_bucket: str | None = Field(default=None, max_length=200)
    s3_region: str | None = Field(default=None, max_length=80)
    s3_prefix: str | None = Field(default=None, max_length=300)
    s3_access_key_id: str | None = Field(default=None, max_length=200)
    s3_secret_access_key: str | None = Field(default=None, max_length=500)
    clear_s3_secret_access_key: bool = False
    s3_path_style: bool | None = None


class BackupTargetResult(BaseModel):
    target: BackupTargetKind
    status: Literal["success", "failed", "skipped"]
    message: str = ""
    location: str = ""
    pruned: int = 0


class BackupRunRead(BaseModel):
    id: int
    started_at: datetime
    finished_at: datetime | None = None
    trigger: str
    status: str
    filename: str
    size_bytes: int
    targets: list[BackupTargetResult] = Field(default_factory=list)
    error_message: str = ""


class BackupRunRequest(BaseModel):
    targets: list[BackupTargetKind] | None = None


class BackupTestRequest(BaseModel):
    local_path: str | None = None
    webdav_url: str | None = None
    webdav_username: str | None = None
    webdav_password: str | None = None
    webdav_remote_path: str | None = None
    s3_endpoint_url: str | None = None
    s3_bucket: str | None = None
    s3_region: str | None = None
    s3_prefix: str | None = None
    s3_access_key_id: str | None = None
    s3_secret_access_key: str | None = None
    s3_path_style: bool | None = None


class BackupTestResponse(BaseModel):
    target: BackupTargetKind
    ok: bool
    message: str


class LocalBackupFileRead(BaseModel):
    filename: str
    size_bytes: int
    modified_at: datetime


class BackupRestoreResponse(BaseModel):
    ok: bool
    tables_restored: int
    rows_restored: int
    source_dialect: str = ""
    created_at: str = ""
    message: str = ""
