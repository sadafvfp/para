# Stage 1: Build
FROM docker.arvancloud.ir/python:3.11-alpine AS build-stage

ENV PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1 \
    PIP_DISABLE_PIP_VERSION_CHECK=1 \
    PIP_DEFAULT_TIMEOUT=100
RUN echo https://mirror.arvancloud.ir/alpine/v3.23/main > /etc/apk/repositories && echo https://mirror.arvancloud.ir/alpine/v3.23/community >> /etc/apk/repositories
RUN apk add --no-cache \
    gcc \
    musl-dev \
    libffi-dev \
    openssl-dev \
    build-base \
    postgresql-dev \
    mariadb-dev \
    python3-dev \
    pkgconfig \
    file  

WORKDIR /app
COPY ./requirements.txt /app/
RUN pip install  -i https://mirror-pypi.runflare.com/simple -r requirements.txt

# Stage 2: Final
FROM docker.arvancloud.ir/python:3.11-alpine
ENV PYTHONUNBUFFERED=1
RUN echo https://mirror.arvancloud.ir/alpine/v3.23/main > /etc/apk/repositories && echo https://mirror.arvancloud.ir/alpine/v3.23/community >> /etc/apk/repositories
RUN apk add --no-cache file

WORKDIR /app
#RUN mkdir -p /app/logs /app/static /app/media

COPY --from=build-stage /usr/local /usr/local
COPY . .
RUN mkdir /app/serverlog && touch /app/serverlog/api_app.log

CMD ["gunicorn", "paraPayesh.wsgi:application", "-w", "2", "-k", "gthread", "--threads", "4", "--timeout", "120", "--keep-alive", "5", "--graceful-timeout", "30", "-b", "0.0.0.0:8000"]

