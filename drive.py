"""Google Drive: อ่านรูปจากโฟลเดอร์ Inbox แล้วย้ายไป Archive เมื่อตั้งโพสต์แล้ว"""

from __future__ import annotations

import io
import os
from pathlib import Path

from google.auth.transport.requests import Request
from google.oauth2.credentials import Credentials
from googleapiclient.discovery import build
from googleapiclient.http import MediaIoBaseDownload

SCOPES = ["https://www.googleapis.com/auth/drive"]
TOKEN_FILE = Path(os.getenv("GOOGLE_TOKEN_FILE", "token.json"))
CLIENT_SECRET_FILE = Path(os.getenv("GOOGLE_CLIENT_SECRET_FILE", "client_secret.json"))


def login() -> None:
    """ล็อกอิน Google ครั้งแรกผ่านเบราว์เซอร์ แล้วบันทึก token.json"""
    from google_auth_oauthlib.flow import InstalledAppFlow

    flow = InstalledAppFlow.from_client_secrets_file(str(CLIENT_SECRET_FILE), SCOPES)
    creds = flow.run_local_server(port=0)
    TOKEN_FILE.write_text(creds.to_json(), encoding="utf-8")
    print(f"บันทึก {TOKEN_FILE} แล้ว")


def _service():
    if not TOKEN_FILE.exists():
        raise SystemExit(f"ไม่พบ {TOKEN_FILE} — รัน `python autopost.py drive-login` ก่อน")
    creds = Credentials.from_authorized_user_file(str(TOKEN_FILE), SCOPES)
    if not creds.valid:
        creds.refresh(Request())
        TOKEN_FILE.write_text(creds.to_json(), encoding="utf-8")
    return build("drive", "v3", credentials=creds, cache_discovery=False)


def list_inbox_images(limit: int) -> list[dict]:
    """รูปในโฟลเดอร์ Inbox เรียงจากเก่าสุด"""
    folder = os.environ["DRIVE_INBOX_FOLDER_ID"]
    res = _service().files().list(
        q=f"'{folder}' in parents and mimeType contains 'image/' and trashed = false",
        orderBy="createdTime",
        pageSize=limit,
        fields="files(id, name, mimeType, size)",
    ).execute()
    return res.get("files", [])


def download(file_id: str) -> bytes:
    req = _service().files().get_media(fileId=file_id)
    buf = io.BytesIO()
    downloader = MediaIoBaseDownload(buf, req)
    done = False
    while not done:
        _, done = downloader.next_chunk()
    return buf.getvalue()


def move_to_archive(file_id: str) -> None:
    _service().files().update(
        fileId=file_id,
        addParents=os.environ["DRIVE_ARCHIVE_FOLDER_ID"],
        removeParents=os.environ["DRIVE_INBOX_FOLDER_ID"],
        fields="id",
    ).execute()
