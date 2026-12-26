import { useEffect, useRef, useState } from "react";
import {
  AlertTriangle,
  Check,
  Clock,
  Cloud,
  Download,
  FolderArchive,
  HardDrive,
  Play,
  PlugZap,
  RotateCcw,
  Save,
  ShieldCheck,
  Upload,
} from "lucide-react";
import {
  downloadBackupBlob,
  useBackupConfig,
  useBackupHistory,
  useLocalBackupFiles,
  useRestoreLocalBackup,
  useRestoreUploadedBackup,
  useRunBackupNow,
  useTestBackupTarget,
  useUpdateBackupConfig,
} from "../api/hooks";
import type { BackupScheduleMode, BackupTargetKind, BackupTestResponse } from "../api/types";
import { ApiError } from "../api/client";
import { useI18n } from "../context/I18nContext";
import { Button, Card, CardHeader, Field, Input, Select } from "./ui/primitives";

function formatBytes(bytes: number): string {
  if (bytes < 1024) return `${bytes} B`;
  if (bytes < 1024 * 1024) return `${(bytes / 1024).toFixed(1)} KB`;
  return `${(bytes / (1024 * 1024)).toFixed(2)} MB`;
}

export function BackupSettingsPanel() {
  const { lang, tr } = useI18n();
  const { data: config, isLoading } = useBackupConfig(true);
  const { data: history = [] } = useBackupHistory(true);
  const { data: localFiles = [] } = useLocalBackupFiles(true);

  const updateConfig = useUpdateBackupConfig();
  const testTarget = useTestBackupTarget();
  const runNow = useRunBackupNow();
  const restoreLocal = useRestoreLocalBackup();
  const restoreUpload = useRestoreUploadedBackup();

  const fileInputRef = useRef<HTMLInputElement | null>(null);

  const [scheduleMode, setScheduleMode] = useState<BackupScheduleMode>("disabled");
  const [scheduleHour, setScheduleHour] = useState(3);
  const [scheduleMinute, setScheduleMinute] = useState(0);
  const [scheduleWeekday, setScheduleWeekday] = useState(6);
  const [retentionCount, setRetentionCount] = useState(14);

  const [localEnabled, setLocalEnabled] = useState(true);
  const [localPath, setLocalPath] = useState("./backups");

  const [webdavEnabled, setWebdavEnabled] = useState(false);
  const [webdavUrl, setWebdavUrl] = useState("");
  const [webdavUsername, setWebdavUsername] = useState("");
  const [webdavPassword, setWebdavPassword] = useState("");
  const [clearWebdavPassword, setClearWebdavPassword] = useState(false);
  const [webdavRemotePath, setWebdavRemotePath] = useState("");

  const [s3Enabled, setS3Enabled] = useState(false);
  const [s3EndpointUrl, setS3EndpointUrl] = useState("");
  const [s3Bucket, setS3Bucket] = useState("");
  const [s3Region, setS3Region] = useState("auto");
  const [s3Prefix, setS3Prefix] = useState("brewkeller-backups/");
  const [s3AccessKeyId, setS3AccessKeyId] = useState("");
  const [s3SecretKey, setS3SecretKey] = useState("");
  const [clearS3Secret, setClearS3Secret] = useState(false);
  const [s3PathStyle, setS3PathStyle] = useState(true);

  const [saveFeedback, setSaveFeedback] = useState<{ ok: boolean; msg: string } | null>(null);
  const [actionFeedback, setActionFeedback] = useState<{ ok: boolean; msg: string } | null>(null);
  const [testResults, setTestResults] = useState<
    Partial<Record<BackupTargetKind, BackupTestResponse>>
  >({});
  const [downloading, setDownloading] = useState(false);

  useEffect(() => {
    if (!config) return;
    setScheduleMode(config.schedule_mode);
    setScheduleHour(config.schedule_hour);
    setScheduleMinute(config.schedule_minute);
    setScheduleWeekday(config.schedule_weekday);
    setRetentionCount(config.retention_count);

    setLocalEnabled(config.local_enabled);
    setLocalPath(config.local_path);

    setWebdavEnabled(config.webdav_enabled);
    setWebdavUrl(config.webdav_url);
    setWebdavUsername(config.webdav_username);
    setWebdavPassword("");
    setClearWebdavPassword(false);
    setWebdavRemotePath(config.webdav_remote_path);

    setS3Enabled(config.s3_enabled);
    setS3EndpointUrl(config.s3_endpoint_url);
    setS3Bucket(config.s3_bucket);
    setS3Region(config.s3_region);
    setS3Prefix(config.s3_prefix);
    setS3AccessKeyId(config.s3_access_key_id);
    setS3SecretKey("");
    setClearS3Secret(false);
    setS3PathStyle(config.s3_path_style);
  }, [config]);

  const locale = lang === "en" ? "en-US" : "de-DE";
  const fmtDateTime = (iso: string | null | undefined) =>
    iso
      ? new Date(iso).toLocaleString(locale, {
          dateStyle: "short",
          timeStyle: "short",
        })
      : "–";

  const timeValue = `${String(scheduleHour).padStart(2, "0")}:${String(scheduleMinute).padStart(2, "0")}`;

  async function handleSave() {
    setSaveFeedback(null);
    try {
      await updateConfig.mutateAsync({
        schedule_mode: scheduleMode,
        schedule_hour: scheduleHour,
        schedule_minute: scheduleMinute,
        schedule_weekday: scheduleWeekday,
        retention_count: Math.max(1, Math.min(365, retentionCount || 14)),
        local_enabled: localEnabled,
        local_path: localPath.trim() || "./backups",
        webdav_enabled: webdavEnabled,
        webdav_url: webdavUrl.trim(),
        webdav_username: webdavUsername.trim(),
        ...(webdavPassword ? { webdav_password: webdavPassword } : {}),
        clear_webdav_password: clearWebdavPassword,
        webdav_remote_path: webdavRemotePath.trim(),
        s3_enabled: s3Enabled,
        s3_endpoint_url: s3EndpointUrl.trim(),
        s3_bucket: s3Bucket.trim(),
        s3_region: s3Region.trim() || "auto",
        s3_prefix: s3Prefix.trim(),
        s3_access_key_id: s3AccessKeyId.trim(),
        ...(s3SecretKey ? { s3_secret_access_key: s3SecretKey } : {}),
        clear_s3_secret_access_key: clearS3Secret,
        s3_path_style: s3PathStyle,
      });
      setWebdavPassword("");
      setS3SecretKey("");
      setClearWebdavPassword(false);
      setClearS3Secret(false);
      setSaveFeedback({
        ok: true,
        msg: tr("Backup-Konfiguration gespeichert.", "Backup configuration saved."),
      });
    } catch (err) {
      setSaveFeedback({
        ok: false,
        msg:
          err instanceof ApiError
            ? err.detail
            : tr("Speichern fehlgeschlagen.", "Failed to save configuration."),
      });
    }
  }

  async function handleTest(target: BackupTargetKind) {
    try {
      const res = await testTarget.mutateAsync({
        target,
        payload:
          target === "local"
            ? { local_path: localPath.trim() }
            : target === "webdav"
              ? {
                  webdav_url: webdavUrl.trim(),
                  webdav_username: webdavUsername.trim(),
                  ...(webdavPassword ? { webdav_password: webdavPassword } : {}),
                  webdav_remote_path: webdavRemotePath.trim(),
                }
              : {
                  s3_endpoint_url: s3EndpointUrl.trim(),
                  s3_bucket: s3Bucket.trim(),
                  s3_region: s3Region.trim() || "auto",
                  s3_prefix: s3Prefix.trim(),
                  s3_access_key_id: s3AccessKeyId.trim(),
                  ...(s3SecretKey ? { s3_secret_access_key: s3SecretKey } : {}),
                  s3_path_style: s3PathStyle,
                },
      });
      setTestResults((prev) => ({ ...prev, [target]: res }));
    } catch (err) {
      setTestResults((prev) => ({
        ...prev,
        [target]: {
          target,
          ok: false,
          message:
            err instanceof ApiError
              ? err.detail
              : tr("Verbindungstest fehlgeschlagen.", "Connection test failed."),
        },
      }));
    }
  }

  async function handleRunNow() {
    setActionFeedback(null);
    try {
      const run = await runNow.mutateAsync(undefined);
      if (run.status === "success") {
        setActionFeedback({
          ok: true,
          msg: tr(
            `Backup erstellt (${run.filename}, ${formatBytes(run.size_bytes)}).`,
            `Backup created (${run.filename}, ${formatBytes(run.size_bytes)}).`
          ),
        });
      } else {
        setActionFeedback({
          ok: false,
          msg:
            run.error_message ||
            tr("Backup mit Fehlern beendet.", "Backup finished with errors."),
        });
      }
    } catch (err) {
      setActionFeedback({
        ok: false,
        msg:
          err instanceof ApiError
            ? err.detail
            : tr("Backup konnte nicht gestartet werden.", "Could not start backup."),
      });
    }
  }

  async function handleDownloadSnapshot() {
    setActionFeedback(null);
    setDownloading(true);
    try {
      await downloadBackupBlob("/api/system/backup/download", "brewkeller_backup.json.gz");
    } catch (err) {
      setActionFeedback({
        ok: false,
        msg:
          err instanceof ApiError
            ? err.detail
            : tr("Download fehlgeschlagen.", "Download failed."),
      });
    } finally {
      setDownloading(false);
    }
  }

  async function handleRestoreUpload(file: File | undefined) {
    if (!file) return;
    const confirmed = window.confirm(
      tr(
        `Die Wiederherstellung aus „${file.name}“ überschreibt alle aktuellen Rezepte, Sude, Rohstoffe, Anlagen, Verkostungen und Benutzerdaten. Möchtest du fortfahren?`,
        `Restoring from "${file.name}" replaces all current recipes, brews, ingredients, equipment, tastings, and users. Continue?`
      )
    );
    if (!confirmed) return;
    setActionFeedback(null);
    try {
      const res = await restoreUpload.mutateAsync(file);
      setActionFeedback({ ok: true, msg: res.message });
    } catch (err) {
      setActionFeedback({
        ok: false,
        msg:
          err instanceof ApiError
            ? err.detail
            : tr("Wiederherstellung fehlgeschlagen.", "Restore failed."),
      });
    }
  }

  async function handleRestoreLocal(filename: string) {
    const confirmed = window.confirm(
      tr(
        `Lokales Backup „${filename}“ wiederherstellen? Dies überschreibt alle aktuellen Daten.`,
        `Restore local backup "${filename}"? This replaces all current data.`
      )
    );
    if (!confirmed) return;
    setActionFeedback(null);
    try {
      const res = await restoreLocal.mutateAsync(filename);
      setActionFeedback({ ok: true, msg: res.message });
    } catch (err) {
      setActionFeedback({
        ok: false,
        msg:
          err instanceof ApiError
            ? err.detail
            : tr("Wiederherstellung fehlgeschlagen.", "Restore failed."),
      });
    }
  }

  const weekdays = [
    { val: 0, label: tr("Montag", "Monday") },
    { val: 1, label: tr("Dienstag", "Tuesday") },
    { val: 2, label: tr("Mittwoch", "Wednesday") },
    { val: 3, label: tr("Donnerstag", "Thursday") },
    { val: 4, label: tr("Freitag", "Friday") },
    { val: 5, label: tr("Samstag", "Saturday") },
    { val: 6, label: tr("Sonntag", "Sunday") },
  ];

  if (isLoading) {
    return (
      <Card>
        <div className="p-6 text-sm text-stone-500 dark:text-stone-400">
          {tr("Lade Backup-Einstellungen…", "Loading backup settings…")}
        </div>
      </Card>
    );
  }

  return (
    <div className="space-y-6">
      {/* Header & Schedule Card */}
      <Card>
        <CardHeader
          title={tr("Automatisches Backup & Wiederherstellung", "Automated Backup & Restore")}
          subtitle={tr(
            "Datenbank-unabhängige Voll-Snapshots (.json.gz) für SQLite, PostgreSQL und MariaDB, direkt in BrewKeller geplant",
            "Database-agnostic full snapshots (.json.gz) for SQLite, PostgreSQL, and MariaDB, scheduled in BrewKeller"
          )}
          action={
            <div className="flex flex-wrap items-center gap-2">
              <Button
                type="button"
                size="sm"
                variant="secondary"
                disabled={downloading}
                onClick={handleDownloadSnapshot}
              >
                <Download className="h-4 w-4" />
                {tr("Snapshot laden", "Download Snapshot")}
              </Button>
              <Button
                type="button"
                size="sm"
                variant="secondary"
                disabled={restoreUpload.isPending}
                onClick={() => fileInputRef.current?.click()}
              >
                <Upload className="h-4 w-4" />
                {tr("Aus Datei wiederherstellen", "Restore from File")}
              </Button>
              <input
                ref={fileInputRef}
                type="file"
                accept=".gz,.json,application/gzip,application/json"
                className="hidden"
                onChange={(e) => {
                  const file = e.target.files?.[0];
                  e.target.value = "";
                  void handleRestoreUpload(file);
                }}
              />
              <Button
                type="button"
                size="sm"
                disabled={runNow.isPending}
                onClick={handleRunNow}
              >
                <Play className="h-4 w-4" />
                {runNow.isPending
                  ? tr("Sichere…", "Backing up…")
                  : tr("Jetzt sichern", "Backup Now")}
              </Button>
            </div>
          }
        />

        <div className="p-5 space-y-5">
          {actionFeedback && (
            <div
              className={`rounded-xl border px-3.5 py-2.5 text-xs font-medium ${
                actionFeedback.ok
                  ? "border-emerald-200 dark:border-emerald-800 bg-emerald-50 dark:bg-emerald-950/40 text-emerald-800 dark:text-emerald-300"
                  : "border-rose-200 dark:border-rose-800 bg-rose-50 dark:bg-rose-950/40 text-rose-800 dark:text-rose-300"
              }`}
            >
              {actionFeedback.msg}
            </div>
          )}

          {/* Schedule & Retention Controls */}
          <div className="grid grid-cols-1 md:grid-cols-4 gap-4">
            <Field label={tr("Zeitplan", "Schedule")}>
              <Select
                value={scheduleMode}
                onChange={(e) => setScheduleMode(e.target.value as BackupScheduleMode)}
              >
                <option value="disabled">{tr("Deaktiviert (nur manuell)", "Disabled (manual only)")}</option>
                <option value="daily">{tr("Täglich", "Daily")}</option>
                <option value="weekly">{tr("Wöchentlich", "Weekly")}</option>
              </Select>
            </Field>

            {scheduleMode === "weekly" && (
              <Field label={tr("Wochentag", "Weekday")}>
                <Select
                  value={String(scheduleWeekday)}
                  onChange={(e) => setScheduleWeekday(Number(e.target.value))}
                >
                  {weekdays.map((w) => (
                    <option key={w.val} value={w.val}>
                      {w.label}
                    </option>
                  ))}
                </Select>
              </Field>
            )}

            <Field label={tr("Uhrzeit (Serverzeit)", "Time (Server Time)")}>
              <Input
                type="time"
                disabled={scheduleMode === "disabled"}
                value={timeValue}
                onChange={(e) => {
                  const [hh, mm] = e.target.value.split(":").map(Number);
                  if (!Number.isNaN(hh)) setScheduleHour(hh);
                  if (!Number.isNaN(mm)) setScheduleMinute(mm);
                }}
              />
            </Field>

            <Field
              label={tr("Aufbewahrung (Anzahl)", "Retention (Count)")}
              hint={tr("Ältere Backups werden automatisch gelöscht", "Older backups are pruned automatically")}
            >
              <Input
                type="number"
                min={1}
                max={365}
                value={retentionCount}
                onChange={(e) => setRetentionCount(Number(e.target.value))}
              />
            </Field>
          </div>

          <div className="flex flex-wrap items-center justify-between gap-3 rounded-xl border border-stone-200 dark:border-stone-800 bg-stone-50 dark:bg-stone-800/50 px-4 py-2.5 text-xs text-stone-600 dark:text-stone-300">
            <div className="flex flex-wrap items-center gap-4">
              <span className="inline-flex items-center gap-1.5">
                <Clock className="h-3.5 w-3.5 text-amber-600 dark:text-amber-400" />
                <strong>{tr("Nächster Lauf:", "Next run:")}</strong>{" "}
                {config?.next_scheduled_run_at
                  ? fmtDateTime(config.next_scheduled_run_at)
                  : tr("Kein Zeitplan aktiv", "No schedule active")}
              </span>
              <span>
                <strong>{tr("Letzter geplanter Lauf:", "Last scheduled:")}</strong>{" "}
                {fmtDateTime(config?.last_scheduled_run_at)}
              </span>
            </div>
            <span className="inline-flex items-center gap-1 text-stone-500 dark:text-stone-400">
              <ShieldCheck className="h-3.5 w-3.5 text-emerald-600 dark:text-emerald-400" />
              {tr(
                "Zugangsdaten werden verschlüsselt gespeichert & nicht in Backups exportiert.",
                "Credentials are stored encrypted & excluded from exported backup files."
              )}
            </span>
          </div>

          {/* Three Backup Methods */}
          <div className="grid grid-cols-1 xl:grid-cols-3 gap-4">
            {/* Method 1: Local Directory */}
            <div className="rounded-xl border border-stone-200 dark:border-stone-800 bg-white dark:bg-stone-900 p-4 flex flex-col justify-between gap-4">
              <div className="space-y-3">
                <div className="flex items-start justify-between gap-2">
                  <div className="flex items-center gap-2">
                    <HardDrive className="h-5 w-5 text-amber-600 dark:text-amber-400 shrink-0" />
                    <div>
                      <div className="font-semibold text-sm text-stone-900 dark:text-stone-100">
                        {tr("1. Lokaler Ordner", "1. Local Directory")}
                      </div>
                      <div className="text-[11px] text-stone-500 dark:text-stone-400">
                        {tr("Server-Ordner / Docker-Volume", "Server folder / Docker volume")}
                      </div>
                    </div>
                  </div>
                  <label className="inline-flex items-center gap-1.5 text-xs font-medium text-stone-700 dark:text-stone-200 cursor-pointer">
                    <input
                      type="checkbox"
                      checked={localEnabled}
                      onChange={(e) => setLocalEnabled(e.target.checked)}
                      className="rounded border-stone-300"
                    />
                    {tr("Aktiv", "Enabled")}
                  </label>
                </div>

                <Field
                  label={tr("Zielpfad", "Target Path")}
                  hint={tr("z. B. ./backups oder /data/backups", "e.g. ./backups or /data/backups")}
                >
                  <Input
                    value={localPath}
                    onChange={(e) => setLocalPath(e.target.value)}
                    placeholder="./backups"
                  />
                </Field>
              </div>

              <div className="space-y-2">
                {testResults.local && (
                  <div
                    className={`rounded-lg px-2.5 py-1.5 text-[11px] ${
                      testResults.local.ok
                        ? "bg-emerald-50 dark:bg-emerald-950/40 text-emerald-800 dark:text-emerald-300"
                        : "bg-rose-50 dark:bg-rose-950/40 text-rose-800 dark:text-rose-300"
                    }`}
                  >
                    {testResults.local.message}
                  </div>
                )}
                <Button
                  type="button"
                  size="sm"
                  variant="secondary"
                  className="w-full"
                  disabled={testTarget.isPending}
                  onClick={() => handleTest("local")}
                >
                  <PlugZap className="h-3.5 w-3.5" />
                  {tr("Ordner testen", "Test Directory")}
                </Button>
              </div>
            </div>

            {/* Method 2: WebDAV */}
            <div className="rounded-xl border border-stone-200 dark:border-stone-800 bg-white dark:bg-stone-900 p-4 flex flex-col justify-between gap-4">
              <div className="space-y-3">
                <div className="flex items-start justify-between gap-2">
                  <div className="flex items-center gap-2">
                    <Cloud className="h-5 w-5 text-sky-600 dark:text-sky-400 shrink-0" />
                    <div>
                      <div className="font-semibold text-sm text-stone-900 dark:text-stone-100">
                        2. WebDAV
                      </div>
                      <div className="text-[11px] text-stone-500 dark:text-stone-400">
                        Nextcloud, Hetzner Storage Box, NAS
                      </div>
                    </div>
                  </div>
                  <label className="inline-flex items-center gap-1.5 text-xs font-medium text-stone-700 dark:text-stone-200 cursor-pointer">
                    <input
                      type="checkbox"
                      checked={webdavEnabled}
                      onChange={(e) => setWebdavEnabled(e.target.checked)}
                      className="rounded border-stone-300"
                    />
                    {tr("Aktiv", "Enabled")}
                  </label>
                </div>

                <Field label="WebDAV URL">
                  <Input
                    value={webdavUrl}
                    onChange={(e) => setWebdavUrl(e.target.value)}
                    placeholder="https://cloud.example.com/remote.php/dav/files/user"
                  />
                </Field>

                <div className="grid grid-cols-2 gap-2">
                  <Field label={tr("Benutzername", "Username")}>
                    <Input
                      value={webdavUsername}
                      onChange={(e) => setWebdavUsername(e.target.value)}
                      autoComplete="off"
                    />
                  </Field>
                  <Field label={tr("Passwort / App-Token", "Password / App Token")}>
                    <Input
                      type="password"
                      value={webdavPassword}
                      onChange={(e) => {
                        setWebdavPassword(e.target.value);
                        if (e.target.value) setClearWebdavPassword(false);
                      }}
                      placeholder={
                        config?.webdav_password_set && !clearWebdavPassword
                          ? tr("•••••••• (gespeichert)", "•••••••• (saved)")
                          : ""
                      }
                      autoComplete="new-password"
                    />
                  </Field>
                </div>

                {config?.webdav_password_set && !clearWebdavPassword && (
                  <button
                    type="button"
                    className="text-[11px] text-rose-600 dark:text-rose-400 hover:underline"
                    onClick={() => {
                      setClearWebdavPassword(true);
                      setWebdavPassword("");
                    }}
                  >
                    {tr("Gespeichertes Passwort entfernen", "Clear stored password")}
                  </button>
                )}

                <Field
                  label={tr("Unterordner (optional)", "Subfolder (optional)")}
                  hint={tr("z. B. BrewKeller/Backups", "Example: BrewKeller/Backups")}
                >
                  <Input
                    value={webdavRemotePath}
                    onChange={(e) => setWebdavRemotePath(e.target.value)}
                    placeholder="BrewKeller/Backups"
                  />
                </Field>
              </div>

              <div className="space-y-2">
                {testResults.webdav && (
                  <div
                    className={`rounded-lg px-2.5 py-1.5 text-[11px] break-words ${
                      testResults.webdav.ok
                        ? "bg-emerald-50 dark:bg-emerald-950/40 text-emerald-800 dark:text-emerald-300"
                        : "bg-rose-50 dark:bg-rose-950/40 text-rose-800 dark:text-rose-300"
                    }`}
                  >
                    {testResults.webdav.message}
                  </div>
                )}
                <Button
                  type="button"
                  size="sm"
                  variant="secondary"
                  className="w-full"
                  disabled={testTarget.isPending}
                  onClick={() => handleTest("webdav")}
                >
                  <PlugZap className="h-3.5 w-3.5" />
                  {tr("WebDAV testen", "Test WebDAV")}
                </Button>
              </div>
            </div>

            {/* Method 3: S3-Compatible */}
            <div className="rounded-xl border border-stone-200 dark:border-stone-800 bg-white dark:bg-stone-900 p-4 flex flex-col justify-between gap-4">
              <div className="space-y-3">
                <div className="flex items-start justify-between gap-2">
                  <div className="flex items-center gap-2">
                    <FolderArchive className="h-5 w-5 text-violet-600 dark:text-violet-400 shrink-0" />
                    <div>
                      <div className="font-semibold text-sm text-stone-900 dark:text-stone-100">
                        {tr("3. S3-Speicher", "3. S3 Object Storage")}
                      </div>
                      <div className="text-[11px] text-stone-500 dark:text-stone-400">
                        Cloudflare R2, Backblaze B2, Hetzner, MinIO, AWS
                      </div>
                    </div>
                  </div>
                  <label className="inline-flex items-center gap-1.5 text-xs font-medium text-stone-700 dark:text-stone-200 cursor-pointer">
                    <input
                      type="checkbox"
                      checked={s3Enabled}
                      onChange={(e) => setS3Enabled(e.target.checked)}
                      className="rounded border-stone-300"
                    />
                    {tr("Aktiv", "Enabled")}
                  </label>
                </div>

                <Field label="Endpoint URL">
                  <Input
                    value={s3EndpointUrl}
                    onChange={(e) => setS3EndpointUrl(e.target.value)}
                    placeholder="https://<id>.r2.cloudflarestorage.com"
                  />
                </Field>

                <div className="grid grid-cols-2 gap-2">
                  <Field label="Bucket">
                    <Input
                      value={s3Bucket}
                      onChange={(e) => setS3Bucket(e.target.value)}
                      placeholder="brewkeller-backups"
                    />
                  </Field>
                  <Field label="Region">
                    <Input
                      value={s3Region}
                      onChange={(e) => setS3Region(e.target.value)}
                      placeholder="auto / eu-central-1"
                    />
                  </Field>
                </div>

                <div className="grid grid-cols-2 gap-2">
                  <Field label="Access Key ID">
                    <Input
                      value={s3AccessKeyId}
                      onChange={(e) => setS3AccessKeyId(e.target.value)}
                      autoComplete="off"
                    />
                  </Field>
                  <Field label="Secret Access Key">
                    <Input
                      type="password"
                      value={s3SecretKey}
                      onChange={(e) => {
                        setS3SecretKey(e.target.value);
                        if (e.target.value) setClearS3Secret(false);
                      }}
                      placeholder={
                        config?.s3_secret_access_key_set && !clearS3Secret
                          ? tr("•••••••• (gespeichert)", "•••••••• (saved)")
                          : ""
                      }
                      autoComplete="new-password"
                    />
                  </Field>
                </div>

                {config?.s3_secret_access_key_set && !clearS3Secret && (
                  <button
                    type="button"
                    className="text-[11px] text-rose-600 dark:text-rose-400 hover:underline"
                    onClick={() => {
                      setClearS3Secret(true);
                      setS3SecretKey("");
                    }}
                  >
                    {tr("Gespeicherten Secret Key entfernen", "Clear stored secret key")}
                  </button>
                )}

                <div className="grid grid-cols-2 gap-2 items-end">
                  <Field label="Prefix">
                    <Input
                      value={s3Prefix}
                      onChange={(e) => setS3Prefix(e.target.value)}
                      placeholder="brewkeller-backups/"
                    />
                  </Field>
                  <label className="inline-flex items-center gap-1.5 pb-2 text-xs text-stone-700 dark:text-stone-300 cursor-pointer">
                    <input
                      type="checkbox"
                      checked={s3PathStyle}
                      onChange={(e) => setS3PathStyle(e.target.checked)}
                      className="rounded border-stone-300"
                    />
                    Path-Style URLs
                  </label>
                </div>
              </div>

              <div className="space-y-2">
                {testResults.s3 && (
                  <div
                    className={`rounded-lg px-2.5 py-1.5 text-[11px] break-words ${
                      testResults.s3.ok
                        ? "bg-emerald-50 dark:bg-emerald-950/40 text-emerald-800 dark:text-emerald-300"
                        : "bg-rose-50 dark:bg-rose-950/40 text-rose-800 dark:text-rose-300"
                    }`}
                  >
                    {testResults.s3.message}
                  </div>
                )}
                <Button
                  type="button"
                  size="sm"
                  variant="secondary"
                  className="w-full"
                  disabled={testTarget.isPending}
                  onClick={() => handleTest("s3")}
                >
                  <PlugZap className="h-3.5 w-3.5" />
                  {tr("S3 testen", "Test S3")}
                </Button>
              </div>
            </div>
          </div>

          {/* Save Footer */}
          <div className="flex flex-wrap items-center justify-between gap-3 pt-1">
            <div>
              {saveFeedback && (
                <span
                  className={`inline-flex items-center gap-1.5 text-xs font-medium ${
                    saveFeedback.ok
                      ? "text-emerald-700 dark:text-emerald-400"
                      : "text-rose-700 dark:text-rose-400"
                  }`}
                >
                  {saveFeedback.ok ? (
                    <Check className="h-4 w-4" />
                  ) : (
                    <AlertTriangle className="h-4 w-4" />
                  )}
                  {saveFeedback.msg}
                </span>
              )}
            </div>
            <Button type="button" disabled={updateConfig.isPending} onClick={handleSave}>
              <Save className="h-4 w-4" />
              {tr("Backup-Einstellungen speichern", "Save Backup Settings")}
            </Button>
          </div>
        </div>
      </Card>

      {/* Local Backup Files & History */}
      <div className="grid grid-cols-1 lg:grid-cols-2 gap-6">
        <Card>
          <CardHeader
            title={tr("Lokale Backup-Dateien", "Local Backup Files")}
            subtitle={tr(
              `Vorhandene Snapshots in ${config?.local_path || "./backups"}`,
              `Available snapshots in ${config?.local_path || "./backups"}`
            )}
          />
          <div className="p-4">
            {localFiles.length === 0 ? (
              <p className="text-xs text-stone-500 dark:text-stone-400 py-3">
                {tr(
                  "Noch keine lokalen Backups vorhanden. Klicke oben auf „Jetzt sichern“.",
                  "No local backups yet. Click \"Backup Now\" above."
                )}
              </p>
            ) : (
              <div className="divide-y divide-stone-100 dark:divide-stone-800 max-h-72 overflow-y-auto">
                {localFiles.map((f) => (
                  <div
                    key={f.filename}
                    className="py-2.5 flex items-center justify-between gap-3 text-xs"
                  >
                    <div className="min-w-0">
                      <div className="font-mono font-medium text-stone-900 dark:text-stone-100 truncate">
                        {f.filename}
                      </div>
                      <div className="text-stone-500 dark:text-stone-400">
                        {formatBytes(f.size_bytes)} · {fmtDateTime(f.modified_at)}
                      </div>
                    </div>
                    <div className="flex items-center gap-1.5 shrink-0">
                      <Button
                        type="button"
                        size="sm"
                        variant="ghost"
                        title={tr("Herunterladen", "Download")}
                        onClick={() =>
                          downloadBackupBlob(
                            `/api/system/backup/local-files/${encodeURIComponent(f.filename)}/download`,
                            f.filename
                          )
                        }
                      >
                        <Download className="h-3.5 w-3.5" />
                      </Button>
                      <Button
                        type="button"
                        size="sm"
                        variant="secondary"
                        disabled={restoreLocal.isPending}
                        onClick={() => handleRestoreLocal(f.filename)}
                      >
                        <RotateCcw className="h-3.5 w-3.5" />
                        {tr("Wiederherstellen", "Restore")}
                      </Button>
                    </div>
                  </div>
                ))}
              </div>
            )}
          </div>
        </Card>

        <Card>
          <CardHeader
            title={tr("Backup-Verlauf", "Backup History")}
            subtitle={tr("Letzte 20 Ausführungen & Wiederherstellungen", "Last 20 runs & restores")}
          />
          <div className="p-4">
            {history.length === 0 ? (
              <p className="text-xs text-stone-500 dark:text-stone-400 py-3">
                {tr("Noch keine Backup-Läufe protokolliert.", "No backup runs logged yet.")}
              </p>
            ) : (
              <div className="divide-y divide-stone-100 dark:divide-stone-800 max-h-72 overflow-y-auto">
                {history.map((run) => {
                  const statusClass =
                    run.status === "success"
                      ? "bg-emerald-100 dark:bg-emerald-950 text-emerald-800 dark:text-emerald-300"
                      : run.status === "partial"
                        ? "bg-amber-100 dark:bg-amber-950 text-amber-800 dark:text-amber-300"
                        : "bg-rose-100 dark:bg-rose-950 text-rose-800 dark:text-rose-300";
                  const statusLabel =
                    run.status === "success"
                      ? tr("Erfolgreich", "Success")
                      : run.status === "partial"
                        ? tr("Teilweise", "Partial")
                        : tr("Fehlgeschlagen", "Failed");
                  const triggerLabel =
                    run.trigger === "manual"
                      ? tr("Manuell", "Manual")
                      : run.trigger === "scheduled"
                        ? tr("Geplant", "Scheduled")
                        : run.trigger === "restore"
                          ? tr("Wiederherstellung", "Restore")
                          : run.trigger;
                  return (
                    <div key={run.id} className="py-2.5 space-y-1 text-xs">
                      <div className="flex items-center justify-between gap-2">
                        <div className="flex items-center gap-2 min-w-0">
                          <span
                            className={`rounded-full px-2 py-0.5 text-[10px] font-bold uppercase ${statusClass}`}
                          >
                            {statusLabel}
                          </span>
                          <span className="rounded bg-stone-100 dark:bg-stone-800 px-1.5 py-0.5 text-[10px] text-stone-600 dark:text-stone-300">
                            {triggerLabel}
                          </span>
                          <span className="font-mono text-stone-700 dark:text-stone-200 truncate">
                            {run.filename || "–"}
                          </span>
                        </div>
                        <span className="text-stone-400 shrink-0">
                          {fmtDateTime(run.started_at)}
                        </span>
                      </div>
                      <div className="flex flex-wrap items-center gap-2 text-[11px] text-stone-500 dark:text-stone-400">
                        <span>{formatBytes(run.size_bytes)}</span>
                        {run.targets.map((t) => (
                          <span
                            key={t.target}
                            className={
                              t.status === "success"
                                ? "text-emerald-700 dark:text-emerald-400"
                                : "text-rose-600 dark:text-rose-400"
                            }
                          >
                            {t.target === "local" ? tr("Lokal", "Local") : t.target}:{" "}
                            {t.status === "success"
                              ? tr("OK", "OK")
                              : t.status === "failed"
                                ? tr("Fehler", "Failed")
                                : tr("Übersprungen", "Skipped")}
                            {t.pruned > 0 ? ` (-${t.pruned})` : ""}
                          </span>
                        ))}
                      </div>
                      {run.error_message && (
                        <div className="text-[11px] text-rose-600 dark:text-rose-400 break-words">
                          {run.error_message}
                        </div>
                      )}
                    </div>
                  );
                })}
              </div>
            )}
          </div>
        </Card>
      </div>
    </div>
  );
}
