#!/usr/bin/env bash
# Xuất báo cáo .docx sang PDF (LibreOffice trong Docker), có cập nhật mục lục; PDF nằm cạnh file .docx.
# Cách dùng: bash scripts/export_pdf.sh [FILE.docx]   (mặc định deliverables/BaoCao_TransferDSS.docx)
set -euo pipefail

ROOT="$(cd "$(dirname "$0")/.." && pwd)"
cd "$ROOT"
INPUT="${1:-deliverables/BaoCao_TransferDSS.docx}"
[ -f "$INPUT" ] || { echo "Không thấy $INPUT" >&2; exit 2; }
# Chỉ thư mục repo được mount vào container, nên đường dẫn phải tính tương đối với repo.
INPUT="$(realpath --relative-to="$ROOT" "$INPUT")"
case "$INPUT" in
    ../*) echo "File phải nằm trong repo: $INPUT" >&2; exit 2 ;;
esac
OUTPUT="${INPUT%.*}.pdf"

IMAGE=transfer-dss-libreoffice
if ! docker image inspect "$IMAGE" >/dev/null 2>&1; then
    echo "Chưa có image $IMAGE, đang build (cần mạng cho apt)..." >&2
    docker build -t "$IMAGE" - < scripts/libreoffice.Dockerfile
fi

# Xoá bản cũ để kiểm tra bên dưới không nhầm một PDF cũ là kết quả của lần chạy này.
rm -f "$OUTPUT"
# --user giữ quyền sở hữu file đầu ra; profile LibreOffice đặt tường minh vì UID này không có home trong container.
docker run --rm --user "$(id -u):$(id -g)" -e HOME=/tmp -v "$PWD":/work -w /work "$IMAGE" \
    python3 scripts/lo_export_pdf.py "$INPUT" "$OUTPUT" >&2

[ -f "$OUTPUT" ] || { echo "LibreOffice không tạo được $OUTPUT" >&2; exit 1; }
echo "$OUTPUT"
