#!/bin/bash
# ดับเบิลคลิกเพื่อเปิดหน้า fb-autopost (Mac)
cd "$(dirname "$0")" || exit 1

if command -v git >/dev/null; then
  # style.md ที่แก้ในเครื่องจะทำให้ดึงอัปเดตไม่ได้: สำรองไว้แล้วคืนค่าก่อน
  if ! git diff --quiet -- style.md 2>/dev/null; then
    cp style.md style.backup.md && git checkout -- style.md
    echo "[fb-autopost] style.md เดิมสำรองไว้ที่ style.backup.md"
  fi
  git pull --ff-only -q
fi

if [ ! -x .venv/bin/python ]; then
  echo "[fb-autopost] ครั้งแรก: กำลังติดตั้ง รอสักครู่..."
  if ! python3 -m venv .venv; then
    echo "ไม่พบ Python ติดตั้งได้ที่ https://www.python.org/downloads/"
    read -r -p "กด Enter เพื่อปิด"
    exit 1
  fi
fi

.venv/bin/python -m pip install -q --disable-pip-version-check -r requirements.txt
.venv/bin/python -m streamlit run app.py
