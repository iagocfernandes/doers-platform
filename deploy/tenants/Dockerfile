FROM debian:trixie-slim
ARG TENANT_UID=22001
ARG TENANT_GID=987
ARG TENANT_USER=doers-gustavo
RUN apt-get update && apt-get install -y --no-install-recommends ca-certificates libsqlite3-0 libssl3t64 libstdc++6 libgcc-s1 libffi8 zlib1g libbz2-1.0 liblzma5 libreadline8t64 libncursesw6 libtinfo6 python3-qrcode python3-png && rm -rf /var/lib/apt/lists/*
COPY runtime/source /opt/hermes
COPY runtime/site-packages /opt/dependencies
COPY runtime/tools /opt/tools
COPY runtime/os-libs /opt/os-libs
COPY release/backend /opt/platform/backend
COPY release/deploy/tenants /opt/platform/deploy/tenants
RUN printf '%s:x:%s:%s::/tenant/linux-home:/usr/sbin/nologin\n' "${TENANT_USER}" "${TENANT_UID}" "${TENANT_GID}" >> /etc/passwd && printf 'doers-sockets:x:%s:\n' "${TENANT_GID}" >> /etc/group && /usr/bin/python3 /opt/platform/deploy/tenants/bridge_overlay.py && /opt/tools/python/bin/python3 -m venv --without-pip /opt/tenant-venv && printf '/opt/dependencies\n/opt/hermes\n' > /opt/tenant-venv/lib/python3.14/site-packages/doers-runtime.pth && PYTHONPATH=/opt/hermes:/opt/dependencies:/usr/lib/python3/dist-packages /opt/tenant-venv/bin/python3 -S /opt/platform/deploy/tenants/native_messages_overlay.py && PYTHONPATH=/opt/hermes:/opt/dependencies:/usr/lib/python3/dist-packages /opt/tenant-venv/bin/python3 -S /opt/platform/deploy/tenants/whatsapp_access_overlay.py && DOERS_IMAGE_BUILD=1 PYTHONPATH=/opt/hermes:/opt/dependencies:/usr/lib/python3/dist-packages HERMES_RUNTIME_DIR=/opt/tools /opt/tenant-venv/bin/python3 -S /opt/platform/deploy/tenants/record_tool_facts.py
ENV HOME=/tenant/linux-home HERMES_HOME=/tenant/home HERMES_WRITE_SAFE_ROOT=/tenant/home HERMES_DISABLE_LAZY_INSTALLS=1 PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1 TZ=America/Sao_Paulo HERMES_RUNTIME_DIR=/opt/tools
ENV PYTHONPATH=/opt/platform:/opt/hermes:/opt/dependencies:/usr/lib/python3/dist-packages PATH=/opt/tools/node/bin:/opt/tools/python/bin:/usr/bin:/bin LD_LIBRARY_PATH=/opt/os-libs/usr/lib/x86_64-linux-gnu
RUN /opt/tenant-venv/bin/python3 -S /opt/platform/deploy/tenants/office_calendar_overlay.py
RUN /opt/tenant-venv/bin/python3 -S /opt/platform/deploy/tenants/whatsapp_native_private_overlay.py
RUN /opt/tenant-venv/bin/python3 -S /opt/platform/deploy/tenants/whatsapp_agenda_voice_overlay.py
RUN /opt/tenant-venv/bin/python3 -S /opt/platform/deploy/tenants/whatsapp_native_durable_overlay.py
RUN /opt/tenant-venv/bin/python3 -S /opt/platform/deploy/tenants/whatsapp_native_cron_overlay.py
RUN /opt/tenant-venv/bin/python3 -S /opt/platform/deploy/tenants/whatsapp_clickup_routing_overlay.py
RUN /opt/tenant-venv/bin/python3 -S /opt/platform/deploy/tenants/whatsapp_outbound_media_overlay.py
USER ${TENANT_UID}:${TENANT_GID}
WORKDIR /opt/hermes
ENTRYPOINT ["/opt/tools/python/bin/python3", "-S", "/opt/platform/deploy/tenants/supervise.py"]
