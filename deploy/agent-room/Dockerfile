# Sala de trabalho de um agente (decisão 28). Tudo vem do Debian, menos o python-pptx, que ele não tem:
# esse vem do PyPI, com versão e conteúdo fixos em requisitos.txt.
FROM debian:trixie-slim AS pacotes
RUN apt-get update && apt-get install -y --no-install-recommends python3-pip
COPY requisitos.txt /
RUN pip install --no-cache-dir --no-deps --only-binary :all: --require-hashes --target /pacotes -r /requisitos.txt

FROM debian:trixie-slim
RUN apt-get update \
 && apt-get install -y --no-install-recommends \
      openssh-server socat ca-certificates \
      libreoffice-impress-nogui libreoffice-writer-nogui libreoffice-calc-nogui poppler-utils \
      fonts-dejavu-core fonts-liberation fonts-crosextra-carlito fonts-crosextra-caladea fonts-noto-core fonts-noto-color-emoji \
      python3 python3-lxml python3-xlsxwriter python3-typing-extensions python3-docx python3-openpyxl python3-reportlab python3-matplotlib python3-pil python3-pypdf weasyprint \
 && rm -rf /var/lib/apt/lists/* /etc/ssh/ssh_host_* \
 && useradd --uid 10999 --no-create-home --home-dir /home/sala --shell /usr/local/bin/sala-shell sala \
 && mkdir -p /home/sala /run/sala /etc/sala
COPY --from=pacotes /pacotes /usr/local/lib/python3.13/dist-packages
COPY sshd_config /etc/ssh/sala.conf
COPY entrar.sh /usr/local/bin/entrar
COPY shell.sh /usr/local/bin/sala-shell
RUN chmod 0755 /usr/local/bin/entrar /usr/local/bin/sala-shell && chmod 0644 /etc/ssh/sala.conf
USER 10999
WORKDIR /home/sala
ENTRYPOINT ["/usr/local/bin/entrar"]
