# Copilot source documents

Drop your framework source documents here and the Policy Copilot will index them
automatically (no restart needed — the index rebuilds when files change).

Supported: **.pdf**, **.txt**, **.md**

Typical files to add:
- Your State Geospatial Policy Framework PDF
- India's National Geospatial Policy, 2022 (PDF)
- Any guidance notes you want the Copilot to answer from

PDF text extraction needs `pypdf` (already in requirements.txt). You can also
upload files from inside the app: **Policy Copilot → Knowledge base → Add a
framework document**.

The structured framework content in `core/framework_content.py` is always indexed,
so the Copilot works even before you add any PDF.
