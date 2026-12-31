"""Chạy BÊN TRONG container LibreOffice (scripts/export_pdf.sh gọi): mở .docx, cập nhật mục lục, xuất PDF.

--convert-to pdf không cập nhật trường TOC, nên PDF sẽ chỉ có dòng nhắc "Update Field"; vì vậy phải điều khiển
LibreOffice qua UNO để cập nhật mục lục rồi mới xuất.
Cách dùng: python3 scripts/lo_export_pdf.py INPUT.docx OUTPUT.pdf
"""
import subprocess
import sys
import time
from pathlib import Path

import uno
from com.sun.star.beans import PropertyValue

PIPE = "transferdss"
CONNECT_TIMEOUT_S = 60


def prop(name: str, value) -> PropertyValue:
    p = PropertyValue()
    p.Name, p.Value = name, value
    return p


def connect(resolver):
    deadline = time.monotonic() + CONNECT_TIMEOUT_S
    while True:
        try:
            return resolver.resolve(f"uno:pipe,name={PIPE};urp;StarOffice.ComponentContext")
        except Exception:
            if time.monotonic() > deadline:
                raise SystemExit("Không kết nối được LibreOffice qua UNO")
            time.sleep(0.5)


def main() -> None:
    src, dst = (Path(a).resolve() for a in sys.argv[1:3])
    office = subprocess.Popen(["soffice", "-env:UserInstallation=file:///tmp/lo-profile", "--headless", "--invisible",
                               "--norestore", "--nologo", f"--accept=pipe,name={PIPE};urp;"])
    try:
        local = uno.getComponentContext()
        resolver = local.ServiceManager.createInstanceWithContext("com.sun.star.bridge.UnoUrlResolver", local)
        remote = connect(resolver)
        desktop = remote.ServiceManager.createInstanceWithContext("com.sun.star.frame.Desktop", remote)
        doc = desktop.loadComponentFromURL(uno.systemPathToFileUrl(str(src)), "_blank", 0, (prop("Hidden", True),))
        indexes = doc.getDocumentIndexes()
        if indexes.getCount() == 0:
            raise SystemExit(f"{src.name} không có mục lục để cập nhật")
        # Lần cập nhật đầu thay dòng nhắc bằng các mục, làm mục lục dài ra và đẩy các chương sang trang sau;
        # lần thứ hai lấy lại số trang sau khi bố cục đã ổn định.
        for _ in range(2):
            for i in range(indexes.getCount()):
                indexes.getByIndex(i).update()
        doc.storeToURL(uno.systemPathToFileUrl(str(dst)), (prop("FilterName", "writer_pdf_Export"),))
        doc.close(True)
        desktop.terminate()
    finally:
        try:
            office.wait(timeout=30)
        except subprocess.TimeoutExpired:
            office.kill()


if __name__ == "__main__":
    main()
