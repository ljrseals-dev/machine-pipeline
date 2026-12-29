# Machine Thought appliance image. One image, two roles (ROLE=runner | gateway).
# FTLC is installed with the official installer as an unprivileged user. If its layout differs from
# what docker/install-ftlc.sh expects, or the smoke compile fails, the BUILD fails instead of shipping a broken image.
FROM debian:12-slim

RUN apt-get update \
 && apt-get install -y --no-install-recommends ca-certificates curl python3 \
 && rm -rf /var/lib/apt/lists/* \
 && useradd --uid 10001 --create-home --shell /usr/sbin/nologin mt

COPY docker/install-ftlc.sh /usr/local/share/install-ftlc.sh
USER mt
ENV HOME=/home/mt
RUN bash /usr/local/share/install-ftlc.sh
USER root
RUN ln -sf "$(cat /home/mt/.ftlc-path)" /usr/local/bin/ftlc
USER mt
RUN printf '#include <cstdio>\nint main(){ std::puts("ok"); return 42; }\n' > /tmp/smoke.cpp \
 && ftlc -o /tmp/smoke /tmp/smoke.cpp \
 && { /tmp/smoke; test $? -eq 42; } \
 && rm -f /tmp/smoke /tmp/smoke.cpp

COPY --chown=root:root app/ /app/
WORKDIR /app
ENV PYTHONUNBUFFERED=1 PYTHONDONTWRITEBYTECODE=1 \
    MACHINE_THOUGHT_CACHE=/cache XDG_CACHE_HOME=/tmp/xdg ROLE=gateway
EXPOSE 8787 8788
HEALTHCHECK --interval=15s --timeout=4s --retries=3 CMD \
  python3 -c "import os,urllib.request as u;u.urlopen('http://127.0.0.1:%s/health'%os.environ.get('PORT','8788' if os.environ.get('ROLE')=='runner' else '8787'),timeout=3)"
CMD ["python3", "/app/appliance.py"]
