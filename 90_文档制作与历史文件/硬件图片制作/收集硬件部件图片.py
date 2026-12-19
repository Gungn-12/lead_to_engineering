from pathlib import Path
import json
import shutil
import requests
from PIL import Image

ROOT = Path(__file__).resolve().parents[2]
OUT = ROOT / "03_硬件资料与开发指南/硬件部件高清图片"
OUT.mkdir(parents=True, exist_ok=True)

items = [
    {
        "file": "00_项目采集板_实物.jpg",
        "name": "SmartMuscle 项目采集板整板实物",
        "category": "项目实物",
        "kind": "项目实拍",
        "local": ROOT / "03_硬件资料与开发指南/智慧增肌_采集板实物原图.jpg",
        "source_page": "项目本地文件：03_硬件资料与开发指南/智慧增肌_采集板实物原图.jpg",
        "note": "项目现有实物照片，可见 WS63 模组、ADS1294、USB-C、MX1.25 连接器及外置天线。",
    },
    {
        "file": "01_WS63_HH-SPARK-WS63_官方产品图.png",
        "name": "WS63 / HH-SPARK-WS63 星闪模组",
        "category": "主控与射频",
        "kind": "对应型号官方图",
        "url": "http://www.hihope.org/attached/upload/image/20240618/6385429878811630315785016.png",
        "source_page": "http://www.hihope.org/pro/pro1.aspx?mtt=68",
        "note": "HiHope 官方产品页图片。",
    },
    {
        "file": "02_WS63_HH-SPARK-WS63_官方手册近照.jpg",
        "name": "WS63 / HH-SPARK-WS63 模组近照",
        "category": "主控与射频",
        "kind": "官方手册产品图",
        "local": ROOT / "90_文档制作与历史文件/硬件图片制作" / "HH-M01_extracted-002.jpg",
        "source_page": "https://gitee.com/hihopeorg_group/near-link/tree/master/document/HH-M01",
        "note": "提取自润和 HH-M01 产品说明书第 3 页；图片本体丝印为 HH-SPARK-WS63。项目资料中的 HH-M01 与此丝印差异请保留说明。",
    },
    {
        "file": "03_ADS1294IPAGR_TI官方封装图.png",
        "name": "ADS1294IPAGR 四通道 24 位生物电 ADC",
        "category": "传感与采集",
        "kind": "对应封装原厂图",
        "url": "https://dam.ti.com/transform/c3b8e024-96a1-4c3f-8369-9a0ab2ea71b0/pag0064a-png",
        "source_page": "https://www.ti.com/product/ADS1294/part-details/ADS1294IPAGR",
        "note": "TI 官方 TQFP-64（PAG）封装图，用于表示本项目 U6。",
    },
    {
        "file": "04_ICM-20948_产品图.jpg",
        "name": "ICM-20948 九轴 IMU",
        "category": "传感与采集",
        "kind": "对应型号产品图",
        "url": "https://assets.lcsc.com/images/lcsc/900x900/20241207_TDK-InvenSense-ICM-20948_C726001_front.jpg",
        "source_page": "https://www.lcsc.com/product-detail/C726001.html",
        "note": "TDK InvenSense ICM-20948，QFN-24 产品图。",
    },
    {
        "file": "05_PCA9306DCUR_TI官方封装图.png",
        "name": "PCA9306DCUR 双向 I²C 电平转换器",
        "category": "主控与接口",
        "kind": "对应封装原厂图",
        "url": "https://dam.ti.com/transform/053719cb-b830-47bb-86b2-5a9c8a58524c/dcu0008a-png",
        "source_page": "https://www.ti.com/product/PCA9306/part-details/PCA9306DCUR",
        "note": "TI 官方 VSSOP-8（DCU）封装图，用于表示本项目 U8。",
    },
    {
        "file": "06_CH340K_产品图.jpg",
        "name": "CH340K USB 转串口芯片",
        "category": "主控与接口",
        "kind": "对应型号产品图",
        "url": "https://assets.lcsc.com/images/lcsc/900x900/20230131_WCH-Jiangsu-Qin-Heng-CH340K_C968586_front.jpg",
        "source_page": "https://www.lcsc.com/product-detail/C968586.html",
        "note": "WCH CH340K，ESSOP-10 产品图。",
    },
    {
        "file": "07_AP5056_产品图.jpg",
        "name": "AP5056 单节锂电池充电管理芯片",
        "category": "供电",
        "kind": "对应型号产品图",
        "url": "https://assets.lcsc.com/images/lcsc/900x900/20221231_Wuxi-Chipown-Micro-electronics-AP5056_C81910_front.jpg",
        "source_page": "https://www.lcsc.com/product-detail/C81910.html",
        "note": "Chipown AP5056，SOP-8-EP 产品图。",
    },
    {
        "file": "08_ME6217C33M5G_产品图.jpg",
        "name": "ME6217C33M5G 3.3 V LDO",
        "category": "供电",
        "kind": "对应型号产品图",
        "url": "https://assets.lcsc.com/images/lcsc/900x900/20230108_MICRONE-Nanjing-Micro-One-Elec-ME6217C33M5G_C427602_front.jpg",
        "source_page": "https://www.lcsc.com/product-detail/C427602.html",
        "note": "MICRONE ME6217C33M5G，SOT-23-5 产品图。",
    },
    {
        "file": "09_ME6212C18M5G_产品图.jpg",
        "name": "ME6212C18M5G 1.8 V LDO",
        "category": "供电",
        "kind": "对应型号产品图",
        "url": "https://assets.lcsc.com/images/lcsc/900x900/20180914_MICRONE-Nanjing-Micro-One-Elec-ME6212C18M5G_C236669_front.jpg",
        "source_page": "https://www.lcsc.com/product-detail/C236669.html",
        "note": "MICRONE ME6212C18M5G，SOT-23-5 产品图。",
    },
    {
        "file": "10_表面EMG电极片_同类产品.jpg",
        "name": "一次性表面 EMG/ECG 电极片",
        "category": "传感器与电极",
        "kind": "同类产品示意图",
        "url": "https://www.sparkfun.com/media/catalog/product/1/2/12969-00.jpg",
        "source_page": "https://www.sparkfun.com/disposable-surface-emg-ecg-ekg-electrode-24mm-10-pack.html",
        "note": "SparkFun SEN-12969，24 mm Ag/AgCl 电极。项目未指定实际采购型号，不能当作项目已用电极的实拍。",
    },
    {
        "file": "11_柔性拉伸传感器_同类产品.jpg",
        "name": "导电橡胶绳式柔性拉伸传感器",
        "category": "传感器与电极",
        "kind": "同类产品示意图",
        "url": "https://cdn-shop.adafruit.com/970x728/519-05.jpg",
        "source_page": "https://www.adafruit.com/product/519",
        "note": "Adafruit 519。与项目所述两线可变长度电阻的工作原理相近；项目具体传感器型号未确认。",
    },
    {
        "file": "12_锂聚合物电池_同类产品.jpg",
        "name": "3.7 V 锂聚合物电池（充满 4.2 V）",
        "category": "供电",
        "kind": "同类产品示意图",
        "url": "https://cdn-shop.adafruit.com/970x728/258-02.jpg",
        "source_page": "https://www.adafruit.com/product/258",
        "note": "Adafruit 258，1200 mAh 示例。项目只明确单节锂聚合物电池，容量与外形未确认。",
    },
    {
        "file": "13_USB-C_16Pin_产品图.jpg",
        "name": "USB-C 16 Pin 贴片母座",
        "category": "连接器",
        "kind": "同类规格产品图",
        "url": "https://assets.lcsc.com/images/lcsc/900x900/20260525_Korean-Hroparts-Elec-TYPE-C-31-M-12_C165948_front.jpg",
        "source_page": "https://www.lcsc.com/product-detail/C165948.html",
        "note": "TYPE-C-31-M-12，16P 贴片母座；项目图纸未注明连接器厂商料号。",
    },
    {
        "file": "14_MX1.25-10P_产品图.jpg",
        "name": "MX1.25-10P 卧式贴片连接器",
        "category": "连接器",
        "kind": "同类规格产品图",
        "url": "https://www.szholy.cn/uploadfiles/pictures/396dzx/20231023140033_6544.jpg",
        "source_page": "https://www.szholy.cn/Product/mx12510pws.html",
        "note": "1.25 mm 间距、10P、卧式贴片产品图，与项目所述白色 10Pin 插座规格相符；厂商料号未确认。",
    },
    {
        "file": "15_2.4GHz_IPEX_PCB天线_同类产品.jpg",
        "name": "2.4 GHz IPEX/U.FL 外置 PCB 天线",
        "category": "主控与射频",
        "kind": "同类产品示意图",
        "url": "https://www.passion-radio.com/2474-large_default/pcb-wifi-ipex.jpg",
        "source_page": "https://www.passion-radio.com/wifi-antennas-/pcb-wifi-ipex-885.html",
        "note": "2.4 GHz、IPEX/U.FL 接口示例；项目实际天线外观可同时参考 00 号整板实拍。",
    },
    {
        "file": "16_ESD05V14T-LC_产品图.jpg",
        "name": "ESD05V14T-LC USB 静电保护器件",
        "category": "保护器件",
        "kind": "对应型号产品图",
        "url": "https://assets.lcsc.com/images/lcsc/900x900/20240407_GOODWORK-ESD05V14T-LC_C21713976_front.jpg",
        "source_page": "https://www.lcsc.com/product-detail/C21713976.html",
        "note": "GOODWORK ESD05V14T-LC，SOT-143 产品图；项目图纸未注明生产厂商。",
    },
    {
        "file": "17_120欧姆磁珠_同类产品.jpg",
        "name": "120 Ω 贴片磁珠（0603 示例）",
        "category": "保护器件",
        "kind": "同类规格产品图",
        "url": "https://assets.lcsc.com/images/lcsc/900x900/20250812_muRata-BLM18AG121SN1D_C76892_front.jpg",
        "source_page": "https://www.lcsc.com/product-detail/C76892.html",
        "note": "Murata BLM18AG121SN1D，120 Ω@100 MHz、0603、800 mA 示例；项目未注明磁珠具体料号与封装。",
    },
]

session = requests.Session()
session.headers.update({"User-Agent": "Mozilla/5.0"})
manifest = []
for item in items:
    target = OUT / item["file"]
    if item.get("local"):
        shutil.copy2(item["local"], target)
    else:
        response = session.get(item["url"], timeout=45)
        response.raise_for_status()
        target.write_bytes(response.content)
    with Image.open(target) as image:
        image.verify()
    with Image.open(target) as image:
        width, height = image.size
        fmt = image.format
    record = {k: v for k, v in item.items() if k != "local"}
    record.update({"width": width, "height": height, "bytes": target.stat().st_size, "format": fmt})
    manifest.append(record)
    print(f"OK {item['file']} | {width}x{height} | {target.stat().st_size} bytes")

(OUT / "manifest.json").write_text(json.dumps(manifest, ensure_ascii=False, indent=2), encoding="utf-8")
lines = [
    "# SmartMuscle 硬件部件图片清单与来源",
    "",
    "说明：标注为“同类产品示意图”或“同类规格产品图”的图片，只用于外观展示，不代表项目已经采购或验证该具体型号。芯片产品图也可能因批次、丝印和生产厂商不同而略有差异。",
    "",
    "| 文件 | 部件 | 分类 | 图片性质 | 分辨率 | 来源页 | 备注 |",
    "|---|---|---|---|---|---|---|",
]
for record in manifest:
    source = record["source_page"]
    source_md = f"[打开来源]({source})" if source.startswith("http") else source
    note = record["note"].replace("|", "｜")
    lines.append(
        f"| {record['file']} | {record['name']} | {record['category']} | {record['kind']} | "
        f"{record['width']} × {record['height']} | {source_md} | {note} |"
    )
(OUT / "图片清单与来源.md").write_text("\n".join(lines) + "\n", encoding="utf-8")
print(f"DONE {len(manifest)} images")
