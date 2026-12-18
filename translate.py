import base64
import io
import json
import os
import re
import subprocess
import time
from PIL import Image
import requests

_sl = os.environ.get("KEY_SLICE", "")
API_KEYS = [
    k.strip()
    for k in os.environ.get("GEMINI_API_KEYS", "").split(",")
    if k.strip()
]
if ":" in _sl:
    _a, _b = [int(x) if x else None for x in _sl.split(":")]
    API_KEYS = API_KEYS[_a:_b]
if not API_KEYS:
  raise RuntimeError(
      "GEMINI_API_KEYS secret મળ્યું નથી! GitHub Codespaces secrets તપાસો."
  )

MODELS = ["gemini-3.5-flash", "gemini-3.5-flash-lite", "gemini-3.8-flash"]
API_BASE = "https"+chr(58)+chr(47)*2+"generativelanguage"+chr(46)+"googleapis"+chr(46)+"com"+chr(47)+"v1beta"+chr(47)+"models"
current_key_idx = 0
current_model_idx = 0


def get_current_key():
  return API_KEYS[current_key_idx % len(API_KEYS)]


def get_current_model():
  return MODELS[current_model_idx % len(MODELS)]


def rotate_resources(switch_model=False):
  global current_key_idx, current_model_idx
  current_key_idx = (current_key_idx + 1) % len(API_KEYS)
  if switch_model:
    current_model_idx = (current_model_idx + 1) % len(MODELS)
  print(
      f"   [Switch] Key #{current_key_idx + 1} | Model: {get_current_model()}",
      flush=True,
  )


pdf_files = sorted(f for f in os.listdir(".") if f.lower().endswith(".pdf"))
if not pdf_files:
  raise FileNotFoundError(
      "ફોલ્ડરમાં કોઈ PDF મળી નથી! પહેલા PDF અપલોડ કરો."
  )
PDF_PATH = pdf_files[0]

for folder in ("pages_img", "pages_txt", "pages_html", "diagrams"):
  os.makedirs(folder, exist_ok=True)

info = subprocess.check_output(["pdfinfo", PDF_PATH]).decode("utf-8")
total_pages = int(re.search(r"Pages:\s+(\d+)", info).group(1))
print(
    f"PDF તૈયાર: {PDF_PATH} | કુલ પેજ: {total_pages} | Keys: {len(API_KEYS)}",
    flush=True,
)

SYSTEM_PROMPT = (
    "You are an expert UPSC/GPSC Science and Technology translator and precision HTML"
    " layout designer.\nTranslate the provided English Science and Technology page (given as"
    " both a 250-DPI image and extracted digital text) into 100% accurate,"
    " formal administrative Gujarati while preserving the EXACT layout,"
    " headings, tables, callout boxes, and 1-to-1 single A4 page"
    " structure.\n\nSTRICT RULES:\n1. ZERO OMISSION & ZERO ADDITION: Translate"
    " EVERY SINGLE word, heading, bullet point, Constitutional Article,"
    " Amendment number, Supreme Court case name, committee name, year,"
    " percentage, and footnote. Do NOT summarize or skip anything.\n2. ENGLISH"
    " SCI-TECH KEYWORDS IN BRACKETS: Write the exact English term in brackets"
    " right next to important Gujarati terms. Examples: મૂળભૂત અધિકારો"
    " (Fundamental Rights), ન્યાયિક સમીક્ષા (Judicial Review), સંઘવાદ"
    " (Federalism), કેશવાનંદ ભારતી કેસ (Kesavananda Bharati Case, 1973).\n3."
    " ZERO HTML/SVG DIAGRAMS - AUTO CROP PLACEHOLDERS ONLY:\n   - NEVER draw or"
    " code any flowchart, mind-map, hub-and-spoke, pyramid, or infographic"
    " using HTML/CSS/SVG.\n   - Translate normal text tables into clean HTML"
    " table tags.\n   - Completely IGNORE and SKIP all visual diagrams, flowcharts, watermarks (Dr. Amit Academy), and images. Do NOT place any"
    " [[DIAGRAM]] tags and do NOT output"
    " end of your response output normalized 0-1000 coordinates [ymin, xmin,"
    " ymax, xmax] in JSON:\n     DIAGRAM_BOXES: {"
    '"DIAGRAM_1": [120, 80, 450, 920]}\n     (If no diagrams: DIAGRAM_BOXES:'
    " {})\n4. CLEAN A4 FIT (NO INNER STYLE TAGS):\n   - Output ONLY inner HTML"
    " for the page content. Do NOT include html, head, body, style tags, or"
    " markdown fences.\n   - Keep text compact (font-size: 8.5pt; line-height:"
    " 1.3;) using simple inline flex where needed so everything fits cleanly"
    " on ONE A4 page without cutting off the top index or bottom line.\n"
)


def extract_numbers(text):
  return set(re.findall(r"\d+(?:\.\d+)?", text))


def call_gemini_api(img_path, prompt_text):
  url = f"{API_BASE}/{get_current_model()}:generateContent"
  headers = {
      "Content-Type": "application/json",
      "x-goog-api-key": get_current_key(),
  }
  with open(img_path, "rb") as img_file:
    b64_img = base64.b64encode(img_file.read()).decode("utf-8")
  payload = {
      "systemInstruction": {"parts": [{"text": SYSTEM_PROMPT}]},
      "contents": [{
          "parts": [
              {"inlineData": {"mimeType": "image/png", "data": b64_img}},
              {"text": prompt_text},
          ]
      }],
      "generationConfig": {"temperature": 0.0},
  }
  resp = requests.post(url, headers=headers, json=payload, timeout=150)
  if resp.status_code == 429:
    raise Exception("RATE_LIMIT_429")
  if resp.status_code != 200:
    raise Exception(f"HTTP {resp.status_code}: {resp.text[:180]}")
  return resp.json()["candidates"][0]["content"]["parts"][0]["text"]


def embed_cropped_diagrams(html_text, raw_response, img_path, page_num):
  boxes = {}
  match = re.search(r"DIAGRAM_BOXES:\s*(\{.*\})", raw_response)
  if match:
    try:
      boxes = json.loads(match.group(1))
    except Exception as e:
      print(
          f"   [Warning] JSON parse error on page {page_num}: {e}", flush=True
      )
  clean_html = re.sub(r"DIAGRAM_BOXES:\s*\{.*\}", "", html_text).strip()
  if not boxes:
    return clean_html
  img = Image.open(img_path)
  w, h = img.size
  for diag_id, coords in boxes.items():
    if isinstance(coords, list) and len(coords) == 4:
      ymin, xmin, ymax, xmax = coords
      left = max(0, int((xmin / 1000.0) * w) - int(w * 0.01))
      top = max(0, int((ymin / 1000.0) * h) - int(h * 0.008))
      right = min(w, int((xmax / 1000.0) * w) + int(w * 0.01))
      bottom = min(h, int((ymax / 1000.0) * h) + int(h * 0.008))
      if right > left + 20 and bottom > top + 20:
        cropped = img.crop((left, top, right, bottom))
        cropped.save(
            f"diagrams/p{page_num:03d}_{diag_id}.png",
            format="PNG",
            optimize=True,
        )
        buf = io.BytesIO()
        cropped.save(buf, format="PNG", optimize=True)
        b64_diag = base64.b64encode(buf.getvalue()).decode("utf-8")
        img_tag = (
            '<div style="text-align:center; margin:6px 0;">'
            f'<img src="data:image/png;base64,{b64_diag}" '
            'style="max-width:100%; max-height:115mm; height:auto; '
            'border:1px solid #d0d7de; border-radius:4px;" />'
            "</div>"
        )
        clean_html = clean_html.replace(f"[[{diag_id}]]", img_tag)
        print(f"   [Diagram Cropped] Page {page_num} -> {diag_id}", flush=True)
  return clean_html


_sp = int(os.environ.get("START_PAGE", "1"))
_ep = int(os.environ.get("END_PAGE", str(total_pages)))
for page_num in range(_sp, min(_ep, total_pages) + 1):
  html_file = f"pages_html/page_{page_num:03d}.html"
  if os.path.exists(html_file) and os.path.getsize(html_file) > 500:
    print(f"[Page {page_num}/{total_pages}] પહેલેથી તૈયાર છે.", flush=True)
    continue

  print(f"[Page {page_num}/{total_pages}] પ્રોસેસ થઈ રહ્યું છે...", flush=True)
  img_prefix = f"pages_img/p_{page_num:03d}"
  subprocess.run(
      [
          "pdftoppm",
          "-png",
          "-r",
          "250",
          "-f",
          str(page_num),
          "-l",
          str(page_num),
          PDF_PATH,
          img_prefix,
      ],
      check=True,
  )
  img_files = sorted(
      f for f in os.listdir("pages_img") if f.startswith(f"p_{page_num:03d}")
  )
  img_path = os.path.join("pages_img", img_files[0])

  txt_path = f"pages_txt/p_{page_num:03d}.txt"
  subprocess.run(
      [
          "pdftotext",
          "-f",
          str(page_num),
          "-l",
          str(page_num),
          PDF_PATH,
          txt_path,
      ],
      check=True,
  )
  with open(txt_path, "r", encoding="utf-8") as tf:
    raw_text = tf.read()
  orig_nums = extract_numbers(raw_text)

  for attempt in range(1, 10):
    try:
      print(
          f"   [Attempt {attempt}] Key #{current_key_idx + 1}"
          f" ({get_current_model()})...",
          flush=True,
      )
      prompt = (
          f"Translate English Polity Page {page_num} into formal Gujarati HTML"
          " following all rules strictly.\n\nExtracted English Digital Text"
          f" for 100% accuracy reference:\n{raw_text}"
      )
      if attempt > 1:
        prompt += (
            "\n\nCRITICAL: Ensure EVERY SINGLE Article number, Amendment"
            " number, year, percentage, case name, and bullet point is included!"
        )
      raw_out = call_gemini_api(img_path, prompt).strip()
      clean_out = re.sub(r"^```html\s*", "", raw_out)
      clean_out = re.sub(r"\s*```$", "", clean_out)
      final_page_inner = embed_cropped_diagrams(
          clean_out, raw_out, img_path, page_num
      )

      missing_nums = orig_nums - extract_numbers(final_page_inner)
      if len(missing_nums) <= 1 or attempt >= 3:
        with open(html_file, "w", encoding="utf-8") as f:
          f.write(
              f'<div class="a4-page" id="page-{page_num}">\n'
              f'<div class="page-content">\n{final_page_inner}\n</div>\n</div>\n'
          )
        print(
            f"   -> Page {page_num} સેવ થયું! (Key #{current_key_idx + 1} |"
            f" {get_current_model()})",
            flush=True,
        )
        rotate_resources(switch_model=False)
        break
      print(f"   -> આંકડા ખૂટે છે ({missing_nums}), ફરી પ્રયાસ...", flush=True)
      time.sleep(2)
    except Exception as e:
      err_msg = str(e)
      print(f"   -> Error on Key #{current_key_idx + 1}: {err_msg}", flush=True)
      rotate_resources(switch_model=("429" in err_msg or "503" in err_msg))
      time.sleep(2)

  if page_num % 2 == 0:
      demo = "".join(open(f"pages_html/page_{n:03d}.html", encoding="utf-8").read() for n in range(1, page_num + 1) if os.path.exists(f"pages_html/page_{n:03d}.html"))
      open("Demo_Preview.html", "w", encoding="utf-8").write(demo)
      for cmd in (["git", "config", "user.name", "github-actions"], ["git", "config", "user.email", "actions@github.com"], ["git", "add", "pages_html", "diagrams", "Demo_Preview.html"], ["git", "commit", "-m", f"Progress {page_num}"], ["git", "pull", "--rebase", "--autostash"], ["git", "push"]):
          subprocess.run(cmd)
  if os.path.exists(img_path):
    os.remove(img_path)
  time.sleep(1)

css_text = (
    "@page { size: A4; margin: 0; }\n"
    "body { margin: 0; padding: 0; background: #e0e0e0;"
    " font-family: 'Noto Sans Gujarati', sans-serif;"
    " font-size: 8.5pt; line-height: 1.3;"
    " -webkit-print-color-adjust: exact !important;"
    " print-color-adjust: exact !important; }\n"
    ".a4-page { width: 210mm; height: 297mm; max-width: 100%;"
    " background: white; margin: 10px auto;"
    " padding: 8mm 25mm 8mm 10mm; box-sizing: border-box;"
    " box-shadow: 0 0 10px rgba(0,0,0,0.2); overflow: hidden;"
    " position: relative; page-break-after: always; break-after: page; }\n"
    ".page-content { width: 100%; padding-right: 3mm; box-sizing: border-box;"
    " border-right: 1px dashed #cbd5e1; transform-origin: top left; }\n"
    "h1, h2, h3, h4 { margin: 4px 0; color: #1a237e; }\n"
    "p, ul, ol { margin: 2px 0; padding-left: 16px; }\n"
    "table { border-collapse: collapse; width: 100%; margin: 5px 0; font-size: 8pt; }\n"
    "th, td { border: 1px solid #444; padding: 3px 5px; text-align: left; vertical-align: top; }\n"
    "th { background-color: #f0f4f8; font-weight: 700; }\n"
    "@media print { body { background: none; } .a4-page { margin: 0; box-shadow: none; } }\n"
)

js_text = (
    "window.onload = function() {\n"
    "  document.querySelectorAll('.a4-page').forEach(page => {\n"
    "    const content = page.querySelector('.page-content');\n"
    "    const maxHeight = page.clientHeight - 25;\n"
    "    let scale = 1.0;\n"
    "    while (content.scrollHeight * scale > maxHeight && scale > 0.50) { scale -= 0.015; }\n"
    "    if (scale < 1.0) {\n"
    "      content.style.transform = 'scale(' + scale + ')';\n"
    "      content.style.width = (100 / scale) + '%';\n"
    "    }\n"
    "  });\n"
    "};\n"
)

font_url = "https"+chr(58)+chr(47)*2+"fonts"+chr(46)+"googleapis"+chr(46)+"com"+chr(47)+"css2?family=Noto+Sans+Gujarati"+chr(58)+"wght@400;600;700&display=swap"
o, c = chr(60), chr(62)
doc = (
    f"{o}!DOCTYPE html{c}\n{o}html lang=\"gu\"{c}\n{o}head{c}\n"
    f"{o}meta charset=\"UTF-8\"{c}\n"
    f"{o}meta name=\"viewport\" content=\"width=850\"{c}\n"
    f"{o}title{c}Sarrthi IAS Polity Notes (ગુજરાતી){o}/title{c}\n"
    f"{o}link href=\"{font_url}\" rel=\"stylesheet\"{c}\n"
    f"{o}style{c}\n{css_text}{o}/style{c}\n{o}/head{c}\n{o}body{c}\n"
)
_sp = int(os.environ.get("START_PAGE", "1"))
_ep = int(os.environ.get("END_PAGE", str(total_pages)))
for page_num in range(_sp, min(_ep, total_pages) + 1):
    hf = f"pages_html/page_{page_num:03d}.html"
    if os.path.exists(hf):
        with open(hf, "r", encoding="utf-8") as pf:
            doc += pf.read()
doc += f"{o}script{c}\n{js_text}{o}/script{c}\n{o}/body{c}\n{o}/html{c}\n"

with open("Final_Polity_Gujarati.html", "w", encoding="utf-8") as f:
    f.write(doc)
print("કામ પૂર્ણ! Final_Polity_Gujarati.html તૈયાર છે.", flush=True)
