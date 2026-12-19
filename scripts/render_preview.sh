#!/usr/bin/env bash
# Xem trước file .docx/.pptx: LibreOffice (Docker) → PDF, rồi pymupdf → PNG từng trang và số trang.
# Cách dùng: bash scripts/render_preview.sh deliverables/BaoCao_TransferDSS.docx
set -euo pipefail

if [ $# -ne 1 ] || [ ! -f "$1" ]; then
    echo "Cách dùng: $0 FILE (.docx hoặc .pptx nằm trong repo)" >&2
    exit 2
fi

ROOT="$(cd "$(dirname "$0")/.." && pwd)"
# Chỉ thư mục repo được mount vào container, nên đường dẫn phải tính tương đối với repo.
INPUT="$(realpath --relative-to="$ROOT" "$1")"
case "$INPUT" in
    ../*) echo "File phải nằm trong repo: $1" >&2; exit 2 ;;
esac
cd "$ROOT"

IMAGE=transfer-dss-render
OUT=report/build/preview
NAME="$(basename "${INPUT%.*}")"
mkdir -p "$OUT"

if ! docker image inspect "$IMAGE" >/dev/null 2>&1; then
    echo "Chưa có image $IMAGE, đang build (cần mạng cho apt)..." >&2
    # libreoffice-math không đi kèm writer/impress khi dùng --no-install-recommends; thiếu nó thì mọi công thức
    # OMML (m:oMath) bị bỏ trống khi chuyển sang PDF.
    docker build -t "$IMAGE" - <<'DOCKERFILE'
FROM debian:bookworm-slim
RUN apt-get update \
    && apt-get install -y --no-install-recommends libreoffice-writer libreoffice-impress libreoffice-math \
       fonts-liberation fonts-dejavu-core \
    && rm -rf /var/lib/apt/lists/*
DOCKERFILE
fi

# --user giữ quyền sở hữu file đầu ra cho người dùng hiện tại. UID này không có trong /etc/passwd của
# container nên soffice không tự tìm được thư mục home (dù đã đặt HOME) và dừng với lỗi 77
# "User installation could not be completed"; vì vậy chỉ định profile một cách tường minh.
docker run --rm --user "$(id -u):$(id -g)" -e HOME=/tmp -v "$PWD":/work -w /work "$IMAGE" \
    soffice -env:UserInstallation=file:///tmp/lo-profile --headless --convert-to pdf --outdir "$OUT" "$INPUT" >&2

PDF="$OUT/$NAME.pdf"
[ -f "$PDF" ] || { echo "LibreOffice không tạo được $PDF" >&2; exit 1; }

# Xoá ảnh của lần chạy trước để không sót trang thừa khi tài liệu ngắn đi.
rm -f "$OUT/$NAME"-p*.png

export PATH="$HOME/.local/bin:$PATH"
uv run python - "$PDF" <<'PY'
import sys
from pathlib import Path

import pymupdf

pdf = Path(sys.argv[1])
doc = pymupdf.open(pdf)
for i, page in enumerate(doc, start=1):
    page.get_pixmap(dpi=60).save(pdf.with_name(f"{pdf.stem}-p{i:02d}.png"))
print(f"{pdf}: {doc.page_count} trang")
PY
