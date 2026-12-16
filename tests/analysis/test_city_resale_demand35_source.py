"""Optional check against the original PDFs. No OCR outside the selected cells."""

import io
import itertools
import os
import subprocess
from hashlib import sha256
from pathlib import Path

import pytest

from tests.analysis.test_city_resale_demand35_replay import CAT, SOURCE, tables

cities = [
    "北京",
    "-",
    "天津",
    "重庆",
    "深圳",
    "广州",
    "杭州",
    "南京",
    "武汉",
    "成都",
    "-",
    "大连",
    "厦门",
    "西安",
    "长沙",
    "宁波",
    "-",
    "无锡",
    "福州",
    "沈阳",
    "青岛",
    "济南",
    "南昌",
    "合肥",
    "郑州",
    "石家庄",
    "长春",
    "哈尔滨",
    "南宁",
    "贵阳",
    "-",
    "-",
    "-",
    "惠州",
    "-",
]
edges = [
    [122, 230, 338, 446],
    [122, 239, 347, 455],
    [122, 239, 355, 463],
    [122, 239, 355, 463],
    [122, 239, 355, 463],
    [122, 280, 438, 596],
]


def ocr(img, edges, scale=3, threshold=155):
    from PIL import Image

    gray = img.convert("L")
    canvas = Image.new("L", (480, 36 * sum(k != "-" for k in cities)), 255)
    i = 0
    for j, k in enumerate(cities):
        if k == "-":
            continue
        for idx, (a, b) in enumerate(itertools.pairwise(edges)):
            y = next(
                i
                for i in range(76 + j * 26, 89 + j * 26)
                if sum(gray.getpixel((w, i)) < 100 for w in range(5, 450)) > 400
            )
            canvas.paste(
                gray.crop((a + 4, y + 3, b - 4, y + 25)), (idx * 160 + 15, i * 36 + 6)
            )
        i += 1
    tmp = io.BytesIO()
    canvas.resize((480 * scale, i * 36 * scale)).point(
        lambda x: 255 if x >= threshold else 0
    ).save(tmp, format="PNG")
    return (
        subprocess.run(
            [
                "tesseract",
                "stdin",
                "stdout",
                "--psm",
                "6",
                "-l",
                "eng",
                "-c",
                "tessedit_char_whitelist=0123456789 ",
            ],
            input=tmp.getvalue(),
            timeout=30,
            capture_output=True,
            check=True,
        )
        .stdout.decode()
        .splitlines()
    )


@pytest.mark.skipif(
    not os.getenv("CROW_DEMAND35_CACHE"),
    reason="requires pypdf, Tesseract and six original PDFs",
)
def test_appendix():
    from pypdf import PdfReader

    cache = Path(os.environ["CROW_DEMAND35_CACHE"])
    selected = [k for k in cities if k != "-"]
    for j, r in enumerate(tables(CAT)[-6:]):
        pdf = cache / (r["code"] + ".pdf")
        assert sha256(pdf.read_bytes()).hexdigest() == r["sha256"]
        reader = PdfReader(pdf)
        page = reader.pages[-3]
        assert "35城市成交套数预测详表" in "".join(page.extract_text().split())
        (picture,) = [
            x for x in page.images if x.image.width > 500 and x.image.height >= 900
        ]
        batch = [v for v in tables(SOURCE) if v["period"] == r["observation_month"]]
        assert [v["city"] for v in batch] == selected
        assert {int(v["page"]) for v in batch} == {len(reader.pages) - 2}
        assert {v["jpeg_sha256"] for v in batch} == {sha256(picture.data).hexdigest()}
        versions = [
            ocr(picture.image, edges[j], a, b)
            for a, b in [(3, 155), (4, 120), (3, 180), (2, 135)]
        ]
        for i, v in enumerate(batch):
            expected = " ".join(v[k] for k in ("first", "second", "third"))
            assert any(len(z) == len(batch) and z[i] == expected for z in versions), (
                v["period"],
                v["city"],
            )
