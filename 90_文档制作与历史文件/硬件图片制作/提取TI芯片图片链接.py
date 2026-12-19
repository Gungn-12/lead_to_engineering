import re
import requests

for part in ("ADS1294IPAGR", "PCA9306DCUR"):
    product = "ADS1294" if part.startswith("ADS") else "PCA9306"
    url = f"https://www.ti.com/product/{product}/part-details/{part}"
    text = requests.get(url, headers={"User-Agent": "Mozilla/5.0"}, timeout=25).text
    print("\nPAGE", url)
    patterns = [r'https?[^"\'<> ]+?\.(?:png|jpg|jpeg|webp)', r'[^"\'<> ]*(?:package|PAG|DCU)[^"\'<> ]*\.(?:png|jpg|jpeg|webp)']
    found = []
    for pattern in patterns:
        for match in re.findall(pattern, text, flags=re.I):
            match = match.replace("\\/", "/")
            if match not in found:
                found.append(match)
    for match in found:
        print(match)
    for token in (("pag0064a.png",) if product == "ADS1294" else ("dcu0008a.png",)):
        start = 0
        while True:
            index = text.find(token, start)
            if index < 0:
                break
            print("CONTEXT", text[max(0, index - 700):index + len(token) + 300])
            start = index + len(token)
