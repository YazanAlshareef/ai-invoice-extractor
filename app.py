"""Gradio demo. Run: python app.py"""
import json
import uuid

import gradio as gr
from dotenv import load_dotenv

load_dotenv(".env.local")  # same place the CLI reads the key from

from extractor import demo  # noqa: E402

LIMITER = demo.CallLimiter()
LIVE = demo.live_enabled()
TITLE = "Invoice extractor demo"


def badge(mode):
    text = {"sample": "SAMPLE MODE: cached fixture, no model called",
            "live": "LIVE MODE: Gemini was called"}[mode]
    return f'<div class="badge {mode}">{text}</div>'


def verdict(r):
    if r.status == "ok":
        return "### Passed all checks\nNo review needed."
    return "### NEEDS REVIEW\n" + "\n".join(f"- {x}" for x in r.reasons)


def table(r):
    mark = {True: "pass", False: "FAIL", None: "-"}
    return [[label, mark[ok], detail] for label, ok, detail in r.checks]


def show(r, image):
    return badge(r.mode), image, verdict(r), json.dumps(r.raw, indent=2) if r.raw else "{}", table(r)


def fail(msg):
    gr.Warning(msg)
    return "", None, f"### Error\n{msg}", "{}", []


def sample_handler(name):
    try:
        r = demo.run_sample(name)
        return show(r, demo.preview(demo.SAMPLES / name))
    except demo.DemoError as e:
        return fail(str(e))


def live_handler(path, request: gr.Request):
    try:
        demo.check_upload(path)
        image = demo.preview(path)
        # session_hash is per browser tab; fall back to a throwaway id if missing
        r = demo.run_live(path, getattr(request, "session_hash", None) or uuid.uuid4().hex, LIMITER)
        return show(r, image)
    except demo.DemoError as e:
        return fail(str(e))
    except Exception:  # unreadable image etc. Never show internals to visitors
        return fail("Could not read that file.")


CSS = ".badge{padding:6px 12px;border-radius:6px;font-weight:600;display:inline-block}" \
      ".badge.sample{background:#e0ecff;color:#123a7a}.badge.live{background:#ddf5e1;color:#0b5a1e}"


def outputs():
    b = gr.HTML()
    with gr.Row():
        img = gr.Image(label="Invoice preview", interactive=False, type="pil")
        with gr.Column():
            v = gr.Markdown()
            t = gr.Dataframe(headers=["Check", "Result", "Detail"], interactive=False, wrap=True)
    j = gr.Code(label="Extracted JSON", language="json", interactive=False)
    return [b, img, v, j, t]


with gr.Blocks(title=TITLE) as app:
    gr.Markdown(f"# {TITLE}\nInvoice PDF or image to JSON, then checks on totals, date and duplicates. "
                "Anything that fails a check is flagged for human review.")
    with gr.Tab("Sample mode"):
        gr.Markdown("Bundled synthetic invoices. Results come from cached extractions, so no API key is used. "
                    f"Dates are checked as if today were {demo.SAMPLE_TODAY}.")
        pick = gr.Dropdown(demo.sample_names(), value=demo.sample_names()[0], label="Sample invoice")
        go = gr.Button("Run on sample", variant="primary")
        out = outputs()
        go.click(sample_handler, pick, out)
    with gr.Tab("Live mode", visible=LIVE):
        gr.Markdown(f"Upload one PDF, PNG or JPG (max {demo.MAX_UPLOAD_BYTES // 1024 // 1024} MB). "
                    f"{demo.SESSION_CAP} extractions per session, {demo.GLOBAL_PER_MIN} per minute overall. "
                    "The file is sent to Gemini and deleted after the run.")
        up = gr.File(label="Invoice", file_types=[".pdf", ".png", ".jpg", ".jpeg"], type="filepath")
        go2 = gr.Button("Extract with Gemini", variant="primary")
        out2 = outputs()
        go2.click(live_handler, up, out2)
    if not LIVE:
        gr.Markdown("**Live mode is off.** It needs a `GEMINI_API_KEY` secret on the server, so only sample mode is available.")

if __name__ == "__main__":
    app.queue(default_concurrency_limit=2).launch(css=CSS)
