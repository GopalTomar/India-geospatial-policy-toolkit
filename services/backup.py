"""Full backup for admins (Supabase Free has no automatic backups).

A ZIP of every table as JSON and CSV, plus a storage manifest listing each evidence
file key with its SHA-256. Built in memory and streamed to the admin's browser;
never written to the repository, GitHub artifacts or any public place.
"""
from __future__ import annotations

import csv
import hashlib
import io
import json
import zipfile
from datetime import date, datetime

from sqlalchemy import select

import config
from core.database import session_scope
from core.models import BackupLog, Base, Evidence, utcnow
from services import authz, telemetry


def _jsonable(v):
    if isinstance(v, (datetime, date)):
        return v.isoformat()
    return v


def build_backup(actor) -> tuple[bytes, dict]:
    authz.require(actor, "backup.run")
    buf = io.BytesIO()
    counts = {}
    with session_scope() as s, zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as z:
        for table in Base.metadata.sorted_tables:
            rows = [{c: _jsonable(v) for c, v in r._mapping.items()}
                    for r in s.execute(select(table)).all()]
            counts[table.name] = len(rows)
            z.writestr(f"tables/{table.name}.json",
                       json.dumps(rows, ensure_ascii=False, indent=1, default=str))
            out = io.StringIO()
            w = csv.DictWriter(out, fieldnames=[c.name for c in table.columns])
            w.writeheader()
            for r in rows:
                w.writerow({k: (json.dumps(v, ensure_ascii=False)
                                if isinstance(v, (dict, list)) else v) for k, v in r.items()})
            z.writestr(f"tables/{table.name}.csv", out.getvalue())
        manifest = [{"file_key": e.file_key, "sha256": e.file_sha256, "size_bytes": e.size_bytes,
                     "mime": e.mime, "evidence_id": e.id}
                    for e in s.scalars(select(Evidence).where(Evidence.file_key.is_not(None)))]
        z.writestr("storage_manifest.json", json.dumps(manifest, indent=1))
        z.writestr("README.txt",
                   "State Geospatial Policy Toolkit backup\n"
                   f"App version: {config.__version__}\nCreated (UTC): {utcnow().isoformat()}\n"
                   "Contains personal data of toolkit users. Store it privately; never upload "
                   "it to a repository or public location.\n"
                   "Evidence files themselves are in the private storage bucket; "
                   "storage_manifest.json lists each key with its SHA-256.\n")
    data = buf.getvalue()
    digest = hashlib.sha256(data).hexdigest()
    with session_scope() as s:
        s.add(BackupLog(created_by=actor.user_id, sha256=digest, size_bytes=len(data),
                        table_counts=counts))
    telemetry.log_event(actor, "backup_downloaded", meta={"size_bytes": len(data)})
    return data, {"sha256": digest, "size_bytes": len(data), "table_counts": counts}
