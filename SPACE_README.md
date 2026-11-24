---
title: Invoice Extractor Demo
emoji: 🧾
colorFrom: blue
colorTo: gray
sdk: gradio
sdk_version: 6.32.0
python_version: "3.12"
app_file: app.py
pinned: false
---

Invoice PDF or image to JSON, then checks on totals, date and duplicates, with a needs-review flag.

Sample mode works with no key. Live mode turns on only if the Space has a secret named `GEMINI_API_KEY`. Limits: PDF/PNG/JPG, 5 MB, 5 runs per session, 10 per minute overall. Uploads are not stored.

To deploy, copy this file over `README.md` in the Space repo (Spaces read the front-matter from `README.md`).

The live Gemini path has not been run with a live key.
