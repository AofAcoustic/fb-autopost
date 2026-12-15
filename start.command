#!/bin/bash
# ดับเบิลคลิกเพื่อเปิดหน้า fb-autopost (Mac)
cd "$(dirname "$0")" || exit 1

command -v git >/dev/null && git pull --ff-only -q

if [ ! -x .venv/bin/python ]; then
  echo "[fb-autopost] ครั้งแรก: กำลังติดตั้ง รอสักครู่..."
  if ! python3 -m venv .venv; then
    echo "ไม่พบ Python ติดตั้งได้ที่ https://www.python.org/downloads/"
    read -r -p "กด Enter เพื่อปิด"
    exit 1
  fi
fi

.venv/bin/python -m pip install -q --disable-pip-version-check -r requirements.txt
.venv/bin/python -m streamlit run ui.py
