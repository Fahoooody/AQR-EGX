# The daily collection job's image.
#
# Deliberately small: the collector is standard library only, and the market build needs pydantic and nothing else from
# the application's dependency set. pandas, numpy, streamlit, scipy and the rest are not installed here, because a job
# that only reads the collector's files and assembles one JSON document does not need them.
#
# The application source is copied rather than pip-installed so that `egxlab.config.ROOT` resolves to /app, which is
# where `config/mubasher_units.json` lives. Installing the wheel would move ROOT into site-packages and silently drop
# the unit determination from the build.
FROM python:3.12-slim

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PYTHONPATH=/app/src \
    PIP_NO_CACHE_DIR=1 \
    PIP_DISABLE_PIP_VERSION_CHECK=1

# tzdata is not guaranteed in the slim image, and collect.py refuses to run without the Africa/Cairo database rather
# than guessing an offset. ca-certificates is needed for the HTTPS calls to the sources.
RUN apt-get update \
 && apt-get install -y --no-install-recommends ca-certificates tzdata \
 && rm -rf /var/lib/apt/lists/*

WORKDIR /app

COPY cloud/requirements.txt /app/cloud/requirements.txt
RUN pip install --no-cache-dir -r /app/cloud/requirements.txt

COPY src /app/src
COPY config/mubasher_units.json /app/config/mubasher_units.json
COPY cloud /app/cloud

# The entry point is executed directly, so it needs the executable bit inside the image. Setting it here rather than
# relying on the build context keeps the image correct whatever mode the file has on the machine that builds it — a
# Windows checkout has no Unix modes at all, and ENTRYPOINT would fail with "permission denied" at run time.
RUN chmod 0755 /app/cloud/entrypoint.sh

# A non-root user owns the working state. /state is the container's local disk: the durable copy lives in the bucket and
# is restored into /state at the start of every execution.
RUN useradd --system --uid 10001 --create-home aqr \
 && mkdir -p /state \
 && chown -R aqr:aqr /state /app

USER aqr

ENTRYPOINT ["/app/cloud/entrypoint.sh"]
