ARG PY311_BASE_IMAGE=python:3.11-slim-bookworm

FROM node:22-bookworm-slim AS frontend-build
ARG NPM_CONFIG_REGISTRY=https://registry.npmmirror.com/
WORKDIR /build
COPY frontend/package.json frontend/package-lock.json ./
RUN npm ci --include=dev --no-audit --no-fund
COPY frontend/ ./
RUN npm run build

FROM node:22-bookworm-slim AS dsh-plugins-build
ARG NPM_CONFIG_REGISTRY=https://registry.npmmirror.com/
WORKDIR /build
COPY --from=frontend-build /build/package.json /build/frontend/package.json
COPY --from=frontend-build /build/node_modules/ /build/frontend/node_modules/
COPY dsh-plugins/ ./dsh-plugins/
COPY deploy/build-builtin-plugins.sh deploy/build-builtin-plugins.mjs ./deploy/
RUN sh deploy/build-builtin-plugins.sh /out/builtin-plugins

FROM ${PY311_BASE_IMAGE} AS backend-deps
ARG PIP_INDEX_URL=https://mirrors.aliyun.com/pypi/simple/
USER root
WORKDIR /build
COPY backend/requirements.txt ./requirements.txt
RUN python -c "import sys; assert sys.version_info[:2] == (3, 11)" \
    && python -m pip install --no-cache-dir --default-timeout=120 --target /deps -r requirements.txt

FROM busybox:1.37.0
COPY --from=backend-deps /deps/ /payload/deps/
COPY --from=frontend-build /build/dist/ /payload/frontend/
COPY --from=dsh-plugins-build /out/builtin-plugins/ /payload/builtin-plugins/
COPY backend/__init__.py /payload/backend/__init__.py
COPY backend/app/ /payload/backend/app/
COPY deploy/publish-app.sh /publish-app.sh
RUN set -o pipefail; tar -cf - -C /payload . | sha256sum | cut -d ' ' -f 1 > /payload-id
ENTRYPOINT ["/bin/sh", "/publish-app.sh"]
