# fb-autopost — ลงภาพ AI จากโฟลเดอร์ในเครื่อง (หรือ Google Drive) พร้อมแคปชันจาก AI แล้วเรียนรู้จากยอดไลก์/คอมเมนต์

## ทำงานยังไง
ทุกครั้งที่กด ▶️ รันประจำวัน ใน UI (หรือ `python autopost.py daily`) ระบบจะ:
1. **collect**: ดึงยอด reaction / คอมเมนต์ / แชร์ ของโพสต์ 14 วันล่าสุด
2. **analyze** (สัปดาห์ละครั้ง): Claude อ่านยอด แท็กภาพ และคอมเมนต์ แล้วเขียน `insights.md`
   - บอกว่าภาพแบบไหนได้ผลดี คนดูพูดถึงอะไร และควรสร้างภาพแบบไหนต่อ
   - แคปชันรอบต่อไปจะใช้ข้อมูลนี้ด้วย
3. **schedule**: เลือกเวลาโพสต์ล่วงหน้าตาม `SCHEDULE_DAYS` (ค่าเริ่มต้น 1 วัน วันละ 5 โพสต์)
   - หยิบรูปเก่าสุดจากโฟลเดอร์ Inbox (ค่าเริ่มต้นคือ `images/inbox` ในโฟลเดอร์โปรเจกต์)
   - Claude ดูรูปแล้วเขียนแคปชันและติดแท็กลักษณะภาพ (ชุด ฉาก อารมณ์ มุมกล้อง ลุค)
   - ตั้งเวลาโพสต์ไว้ใน Facebook ให้ Facebook โพสต์เองตรงเวลา
   - ย้ายรูปไปโฟลเดอร์ Archive

**การเลือกเวลา:**
- ช่วงแรกใช้ช่วงพีคทั่วไปของคนไทย 08:00, 12:00, 17:30, 20:00, 22:00
- เมื่อมีโพสต์ที่ยอดนิ่งแล้ว (เกิน 48 ชม.) ครบ 15 โพสต์ ระบบจะเลือกชั่วโมงจาก engagement จริงของเพจ
  - engagement = reactions + 2×comments + 3×shares
  - ผลแต่ละโพสต์เทียบกับโพสต์อื่นในสัปดาห์เดียวกัน
- บางวันจะลองชั่วโมงใหม่ 1 ช่อง เผื่อเจอเวลาที่ดีกว่า

ดูเวลาที่ระบบเลือกและคะแนนแต่ละชั่วโมงได้ด้วย `python autopost.py plan`

## หน้าควบคุม (UI)
**ดับเบิลคลิก** `start.bat` (Windows) หรือ `start.command` (Mac) แล้วเบราว์เซอร์จะเปิดหน้า http://localhost:8501
- ครั้งแรกจะติดตั้งให้เอง (ใช้เวลา 1-2 นาที)
- ทุกครั้งที่เปิดจะดึงข้อมูลล่าสุดจาก GitHub ให้
- ปิดได้โดยปิดหน้าต่าง Terminal ที่เด้งขึ้นมา

หน้าควบคุมมีแท็บ:
- **ภาพรวม**: คิวที่ตั้งไว้แล้ว และเวลาที่ระบบจะเลือกรอบถัดไป
- **ทดลองแคปชัน**: ดูรูปใน Inbox แล้วกดให้ AI เขียนแคปชัน
- **ผลโพสต์**: กราฟ engagement ตามชั่วโมงที่โพสต์และตามลักษณะภาพ
- **สไตล์**: แก้ `style.md`
- **สิ่งที่คนดูชอบ**: อ่าน `insights.md`
- **ตั้งค่า**: เช็กว่าตั้งค่าครบหรือยัง

แถบซ้ายมีปุ่มรันคำสั่ง daily, schedule, collect, analyze (ค่าเริ่มต้นเปิดโหมดทดลองไว้)

## เลือก AI: Claude หรือ Grok
- ตั้ง `AI_PROVIDER=claude` หรือ `AI_PROVIDER=grok` ใน `.env` หรือเลือกในแท็บ ⚙️ ตั้งค่า ของ UI
- Grok ใช้คีย์จาก https://console.x.ai (`XAI_API_KEY`) และต้องใส่ชื่อรุ่นที่ดูรูปได้ใน `GROK_MODEL`
- แท็บ ✍️ ทดลองแคปชัน ลองเทียบสองเจ้ากับรูปเดียวกันได้
- บน GitHub Actions: ใส่ Secret `XAI_API_KEY` แล้วตั้ง Variable `AI_PROVIDER` เป็น `grok` (ถ้าชื่อรุ่นไม่ใช่ `grok-4` ให้ตั้ง Variable `GROK_MODEL` ด้วย)

## ติดตั้ง
```bash
pip install -r requirements.txt
cp .env.example .env   # แล้วกรอกค่า
```

### 1. ที่เก็บรูป
**แบบง่าย (ค่าเริ่มต้น): โฟลเดอร์ในเครื่อง**
- ใส่รูปไว้ใน `images/inbox` ในโฟลเดอร์โปรเจกต์ หรือกด 📂 เปิดโฟลเดอร์ Inbox ในแท็บ ⚙️ ตั้งค่า
- เปลี่ยนเป็นโฟลเดอร์อื่นได้ที่ `LOCAL_INBOX_DIR` และ `LOCAL_ARCHIVE_DIR`
- ต้องเปิดโปรแกรมบนคอมเพื่อกดตั้งโพสต์ ตั้ง `SCHEDULE_DAYS=7` เพื่อตั้งครั้งเดียวได้โพสต์ครบ 7 วัน (Facebook ตั้งล่วงหน้าได้ถึง 30 วัน)

**แบบ Google Drive** (ตั้ง `IMAGE_SOURCE=drive`) ใช้เมื่ออยากให้ GitHub Actions รันเองโดยไม่ต้องเปิดคอม
1. สร้างโฟลเดอร์ 2 อันใน Drive คือ `Inbox` (ลงรูปรอโพสต์) และ `Archive`
   - คัดลอก ID ของแต่ละโฟลเดอร์จากลิงก์ `drive.google.com/drive/folders/<ID>`
2. ตั้งค่าใน https://console.cloud.google.com
   - สร้างโปรเจกต์ แล้วเปิด **Google Drive API**
   - ตั้ง OAuth consent screen แบบ External ใส่อีเมลตัวเองเป็น test user
   - กด **Publish app** (ถ้าค้างไว้ที่โหมด Testing token จะหมดอายุทุก 7 วัน)
3. สร้าง Credentials → OAuth client ID → ประเภท **Desktop app**
   - ดาวน์โหลดไฟล์ JSON มาเก็บเป็น `client_secret.json`
4. รัน `python autopost.py drive-login` แล้วล็อกอินในเบราว์เซอร์ จะได้ไฟล์ `token.json`

### 2. Facebook Page token
- ใน Graph API Explorer ขอสิทธิ์ `pages_show_list`, `pages_manage_posts`, `pages_read_engagement`, `pages_read_user_content`
- จากนั้นเอา Page Access Token แบบ long-lived ด้วยวิธีเดียวกับที่เขียนไว้ด้านล่าง

วิธีเอา Page Access Token แบบ long-lived:
1. กด Get User Token
2. ใช้ Access Token Debugger กด "Extend Access Token"
3. เรียก `GET /me/accounts` แล้วคัดลอก `access_token` และ `id` ของเพจ

### 3. ทดลอง
```bash
python autopost.py schedule --dry-run   # ดูแคปชันที่ AI เขียนจากรูปจริง ไม่โพสต์ ไม่ย้ายไฟล์
python autopost.py daily
```

## สร้างภาพด้วย ComfyUI

แท็บ 🖼️ สร้างภาพ: เปิด ComfyUI ในเครื่องก่อน แล้วเลือกชุด prompt (ในโฟลเดอร์ `prompt_sets/` หรืออัปโหลด zip ที่ได้จาก Claude) → กด 🚀 ส่งเข้า ComfyUI → พอเสร็จกด 📥 ดึงภาพเข้า Inbox ภาพจะรอโพสต์ตามปกติ ไม่ชอบภาพไหนกด 🗑️
ถ้า ComfyUI ไม่ได้อยู่ที่ `http://127.0.0.1:8188` แก้ที่อยู่ได้ในแท็บเดียวกัน ชื่อโมเดลและ LoRA แก้ที่ `skills/page-dna-prompts/scripts/config.json`

## ลายน้ำ

ตั้งได้ที่ ⚙️ ตั้งค่า → 5. ลายน้ำ ใส่เป็นข้อความ (เช่น `@yourpage`) หรืออัปโหลดโลโก้ .png พื้นใสก็ได้ แล้วเลือกตำแหน่ง ความทึบ และขนาด มีภาพตัวอย่างให้ดูจากรูปใน Inbox
ลายน้ำจะใส่ตอนโพสต์เท่านั้น ภาพต้นฉบับในโฟลเดอร์ไม่ถูกแก้ และ AI จะอ่านภาพก่อนใส่ลายน้ำ (ตั้งค่าเองใน `.env` ได้ด้วย ดูตัวแปร `WATERMARK_*` ใน `.env.example`)

## รันอัตโนมัติด้วย GitHub Actions (เฉพาะแบบ Google Drive)
- ปิดไว้เป็นค่าเริ่มต้น เปิดโดยตั้ง Variable `ENABLE_GITHUB_AUTOPOST` เป็น `true`
- ใช้ **private repo** เพราะ `data/posts.json` เก็บคอมเมนต์ของคนดูไว้
- ใส่ Secrets ใน repo ดังนี้:
  - `ANTHROPIC_API_KEY`
  - `FB_PAGE_ID`
  - `FB_PAGE_TOKEN`
  - `DRIVE_INBOX_FOLDER_ID`
  - `DRIVE_ARCHIVE_FOLDER_ID`
  - `GOOGLE_TOKEN_JSON` (เนื้อหาทั้งหมดในไฟล์ `token.json`)
- ถ้าอยากเปลี่ยนจำนวนโพสต์ ใส่ Variable `POSTS_PER_DAY` (ค่าเริ่มต้น 5)
- workflow รันวันละ 2 รอบ (04:41 และ 16:41 เวลาไทย) แล้วบันทึก log กับ insights กลับเข้า repo

## ไฟล์
| ไฟล์ | หน้าที่ |
|---|---|
| `style.md` | สไตล์แคปชัน (แก้เองได้) |
| `insights.md` | สิ่งที่คนดูชอบ (ระบบเขียนให้ทุกสัปดาห์) |
| `data/posts.json` | ประวัติโพสต์ แท็ก และยอด |
| `timing.py` | การเลือกเวลาโพสต์ |

## ข้อควรระวัง (กฎของ Facebook)
- ภาพต้องไม่โป๊ ไม่เปลือย ไม่สื่อเพศ และตัวละครต้องเป็นผู้ใหญ่ชัดเจน ไม่เช่นนั้นเพจอาจโดนลดการมองเห็นหรือโดนปิด
- ห้ามสร้างภาพเลียนแบบคนจริงหรือคนดัง
- Meta กำหนดให้บอกว่าภาพสมจริงที่สร้างด้วย AI เป็นภาพจาก AI
  - ระบบเติม `#AIart #AIgenerated` ท้ายโพสต์ให้แล้ว
  - ปิดได้ที่ `AI_DISCLOSURE` แต่ไม่แนะนำ
- แคปชันถูกสั่งไม่ให้ใช้ engagement bait (เช่น "กดไลก์ถ้า...") เพราะ Facebook ลดการมองเห็นโพสต์แบบนั้น
