from bs4 import BeautifulSoup
import requests

urls = [
    "https://www.ti.com/product/ADS1294/part-details/ADS1294IPAGR",
    "https://www.ti.com/product/PCA9306/part-details/PCA9306DCUR",
    "https://www.lcsc.com/product-detail/C81910.html",
    "https://www.lcsc.com/product-detail/C968586.html",
    "https://www.lcsc.com/product-detail/C427602.html",
    "https://www.lcsc.com/product-detail/C236669.html",
    "https://www.lcsc.com/product-detail/C726001.html",
]
headers = {"User-Agent": "Mozilla/5.0"}
for url in urls:
    print("\nPAGE", url)
    try:
        response = requests.get(url, headers=headers, timeout=25)
        print("STATUS", response.status_code, "BYTES", len(response.content))
        soup = BeautifulSoup(response.text, "html.parser")
        for meta in soup.select('meta[property="og:image"], meta[name="twitter:image"]'):
            print("META", meta.get("content"))
        seen = set()
        for img in soup.find_all("img"):
            candidates = [img.get(key) for key in ("src", "data-src", "data-original", "data-zoom-image")]
            for src in candidates:
                if src and src not in seen and not src.startswith("data:"):
                    seen.add(src)
                    print("IMG", src)
                    if len(seen) >= 25:
                        break
            if len(seen) >= 25:
                break
    except Exception as exc:
        print("ERROR", repr(exc))
