from bs4 import BeautifulSoup
from urllib.parse import urljoin
import requests

urls = [
    "http://www.hihope.org/download/download.aspx?mtt=1",
    "https://www.yineng-gz.cn/CommunicationModule/list.aspx",
    "https://www.adafruit.com/product/519",
    "https://www.sparkfun.com/disposable-surface-emg-ecg-ekg-electrode-24mm-10-pack.html",
    "https://www.lcsc.com/product-detail/C165948.html",
    "https://www.lcsc.com/product-detail/C21713976.html",
]
headers = {"User-Agent": "Mozilla/5.0"}
for url in urls:
    print("\nPAGE", url)
    try:
        response = requests.get(url, headers=headers, timeout=25)
        print("STATUS", response.status_code, "BYTES", len(response.content))
        soup = BeautifulSoup(response.text, "html.parser")
        for meta in soup.select('meta[property="og:image"], meta[name="twitter:image"]'):
            print("META", urljoin(url, meta.get("content", "")))
        seen = set()
        for img in soup.find_all("img"):
            candidates = [img.get(key) for key in ("src", "data-src", "data-original", "data-zoom-image")]
            for src in candidates:
                if src and not src.startswith("data:"):
                    src = urljoin(url, src)
                    if src not in seen:
                        seen.add(src)
                        alt = img.get("alt", "")
                        print("IMG", src, "ALT", alt[:100])
        for anchor in soup.find_all("a", href=True):
            href = urljoin(url, anchor["href"])
            text = anchor.get_text(" ", strip=True)
            if "WS63" in text or "WS63" in href:
                print("LINK", href, "TEXT", text[:100])
    except Exception as exc:
        print("ERROR", repr(exc))
