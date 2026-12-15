import os
from playwright.sync_api import sync_playwright

files = sorted(f for f in os.listdir("pages_html") if f.endswith(".html"))
body = "".join(open(f"pages_html/{f}", encoding="utf-8").read() for f in files)
font = "https" + chr(58) + chr(47) * 2 + "fonts" + chr(46) + "googleapis" + chr(46) + "com" + chr(47) + "css2?family=Noto+Sans+Gujarati" + chr(58) + "wght@400;600;700&display=swap"

html = (
    f'<!DOCTYPE html><html lang="gu"><head><meta charset="UTF-8">'
    f'<link href="{font}" rel="stylesheet">'
    '<style>'
    '@page{size:210mm 297mm;margin:0}'
    '*{box-sizing:border-box}'
    'html,body{margin:0;padding:0;background:#fff;font-family:"Noto Sans Gujarati",sans-serif;font-size:9.5pt;line-height:1.35;-webkit-print-color-adjust:exact;print-color-adjust:exact}'
    '.a4-page{width:210mm;height:295mm;padding:7mm 25mm 7mm 10mm;overflow:hidden;position:relative;break-inside:avoid;break-after:page}'
    '.a4-page:last-child{break-after:auto}'
    '.page-content{width:100%;padding-right:3mm;border-right:1px dashed #cbd5e1}'
    'table{border-collapse:collapse;width:100%;margin:4px 0;font-size:8.8pt}'
    'th,td{border:1px solid #444;padding:3px 5px;text-align:left;vertical-align:top}'
    '</style></head><body>' + body +
    '<script>'
    'async function fitAll(){'
    'await document.fonts.ready;'
    'document.querySelectorAll(".a4-page").forEach(p=>{'
    'const c=p.querySelector(".page-content");'
    'const cs=getComputedStyle(p);'
    'const maxH=p.clientHeight-parseFloat(cs.paddingTop)-parseFloat(cs.paddingBottom)-4;'
    'let z=1;'
    'while(c.getBoundingClientRect().height>maxH&&z>0.35){z=+(z-0.02).toFixed(2);c.style.zoom=String(z);}'
    '});}'
    '</script></body></html>'
)
open("print_ready.html", "w", encoding="utf-8").write(html)

with sync_playwright() as pw:
    browser = pw.chromium.launch()
    page = browser.new_page(viewport={"width": 794, "height": 1123})
    page.goto("file://" + os.path.abspath("print_ready.html"), wait_until="networkidle")
    page.evaluate("fitAll()")
    page.pdf(
        path="Final_Polity_Gujarati_LargeFont.pdf",
        width="210mm",
        height="297mm",
        margin={"top": "0mm", "right": "0mm", "bottom": "0mm", "left": "0mm"},
        print_background=True,
        prefer_css_page_size=True,
    )
    browser.close()
print("PDF ready:", len(files), "pages")
