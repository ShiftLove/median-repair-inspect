# Sandbox image for the median-repair task.
# Inspect builds this automatically because it sits next to task.py.
FROM python:3.12-slim

# pytest is needed by the scorer, which runs the hidden tests inside the sandbox.
RUN pip install --no-cache-dir pytest==9.1.1

# Sample files (textstats/...) are written relative to this directory.
WORKDIR /workspace
