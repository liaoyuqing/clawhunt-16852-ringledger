# SPDX-License-Identifier: Apache-2.0
# Pinned offline base image: python:3.11-slim @ sha256 digest (see sbom/sbom.json).
FROM python:3.11-slim@sha256:460ebf263e489b10d56154d7e3f4380623a3dbbb28c1c71d49a0a9766864801d
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1 PYTHONHASHSEED=0
RUN groupadd --gid 10001 ring && useradd --uid 10001 --gid 10001 --create-home --shell /usr/sbin/nologin ring
WORKDIR /opt/ringledger
COPY harbor/ringledger/instruction.md /opt/ringledger/instruction.md
COPY harbor/ringledger/task.toml /opt/ringledger/task.toml
COPY harbor/ringledger/environment/ringledger/ /opt/ringledger/ringledger/
COPY harbor/ringledger/environment/data/ /opt/ringledger/data/
COPY harbor/ringledger/tests/ /opt/ringledger/tests/
COPY harbor/tools/coldboot_inner.py /opt/ringledger/tools/coldboot_inner.py
COPY harbor/tools/probe_runner.py /opt/ringledger/tools/probe_runner.py
COPY harbor/tools/trial_runner.py /opt/ringledger/tools/trial_runner.py
USER 10001:10001
CMD ["python3", "/opt/ringledger/tools/coldboot_inner.py"]
