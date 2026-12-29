FROM debian:bookworm-slim
# libreoffice-math không đi kèm writer/impress khi dùng --no-install-recommends; thiếu nó thì mọi công thức OMML
# (m:oMath) bị bỏ trống khi chuyển sang PDF. python3-uno để export_pdf.sh cập nhật mục lục qua UNO trước khi xuất.
RUN apt-get update \
    && apt-get install -y --no-install-recommends libreoffice-writer libreoffice-impress libreoffice-math \
       python3-uno fonts-liberation fonts-dejavu-core \
    && rm -rf /var/lib/apt/lists/*
