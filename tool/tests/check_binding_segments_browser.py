"""Chromium smoke test for generator, editor, segment witnesses and synthesis."""

import argparse, json, os, subprocess, sys, time
from pathlib import Path
from urllib.request import urlopen, Request
from urllib.error import HTTPError
from playwright.sync_api import sync_playwright

HERE = Path(__file__).resolve().parents[1]
ap = argparse.ArgumentParser()
ap.add_argument("--output", type=Path, required=True)
ap.add_argument("--port", type=int, default=8893)
ap.add_argument("--bridge", action="store_true")
a = ap.parse_args()
a.output.mkdir(parents=True, exist_ok=True)
base = f"http://127.0.0.1:{a.port}"
with (a.output / "server.log").open("w") as log:
    server = subprocess.Popen(
        [sys.executable, "app.py", "--port", str(a.port)],
        cwd=HERE,
        stdout=log,
        stderr=log,
    )
    try:
        for _ in range(100):
            try:
                urlopen(base + "/timed-lab", timeout=1).close()
                break
            except OSError:
                if server.poll() is not None:
                    raise RuntimeError("Server exited")
                time.sleep(0.1)
        else:
            raise RuntimeError("Server did not start")

        def read(path):
            with urlopen(base + path, timeout=60) as r:
                return r.read().decode()

        def local_api(path, body):
            if not path.startswith("/api/timed-lab"):
                raise ValueError("Only actual lab API calls supported")
            try:
                r = urlopen(
                    Request(
                        base + path,
                        data=body.encode() if body is not None else None,
                        headers={"Content-Type": "application/json"},
                    ),
                    timeout=60,
                )
            except HTTPError as exc:
                r = exc
            with r:
                return {"status": r.status, "body": r.read().decode()}

        with sync_playwright() as pw:
            browser = pw.chromium.launch(
                executable_path=os.environ.get("CHROMIUM_PATH", "/usr/bin/chromium"),
                headless=True,
                args=["--no-sandbox"],
            )
            page = browser.new_page(
                viewport={"width": 1360, "height": 1000}, accept_downloads=True
            )
            errors = []
            page.on("pageerror", lambda e: errors.append(str(e)))
            if a.bridge:
                assert 'href="/timed-lab"' in read("/demo")
                page.expose_function("localApi", local_api)
                html = (
                    read("/timed-lab")
                    .replace(
                        '<link rel="stylesheet" href="/demo.css">',
                        "<style>" + read("/demo.css") + "</style>",
                    )
                    .replace(
                        '<link rel="stylesheet" href="/timed_lab.css">',
                        "<style>" + read("/timed_lab.css") + "</style>",
                    )
                    .replace('<script src="/timed_lab.js"></script>', "")
                )
                page.set_content(html)
                page.evaluate(
                    """() => {window.fetch=async (path,options={})=>{const r=await window.localApi(path,options.body??null);return {ok:r.status>=200&&r.status<300,status:r.status,json:async()=>JSON.parse(r.body)};};}"""
                )
                page.add_script_tag(content=read("/timed_lab.js"))
            else:
                page.goto(base + "/timed-lab")

            def wait(id, text):
                page.wait_for_function(
                    "(args)=>document.getElementById(args[0]).textContent.includes(args[1])",
                    arg=[id, text],
                    timeout=30000,
                )

            wait("sourceStatus", "validated")
            page.locator("#preset").select_option("segment_shape")
            page.locator("#load").click()
            page.wait_for_function(
                "document.querySelector('#formula').value==='EF(p11 & p12)'"
            )
            page.locator("#verify").click()
            wait("queryStatus", "SAT")
            w = page.locator("#queryResult").inner_text()
            assert (
                "1:2:binding" in w and "1:5:binding" in w and "X#1" in w and "Y#1" in w
            )
            page.locator("#queryResult").scroll_into_view_if_needed()
            page.screenshot(path=str(a.output / "segment_witness.png"))
            page.locator("#synthesize").click()
            wait("ndStatus", "43 regions")
            page.get_by_role("button", name="Draw section").click()
            wait("ndStatus", "Section complete")
            page.locator("#inspect").click()
            wait("pointStatus", "independently validated")
            with page.expect_download() as dl:
                page.locator("#export").click()
            dl.value.save_as(a.output / "segment_evidence.json")
            assert (
                json.loads((a.output / "segment_evidence.json").read_text())[
                    "evidence"
                ]["point"]["result"]["region_agreement"]
                == "validated"
            )
            page.locator("#preset").select_option("segment_nonce")
            page.locator("#load").click()
            wait("sourceStatus", "validated")
            page.locator("#verify").click()
            wait("queryStatus", "UNSAT")
            page.get_by_text("Generate a bounded protocol family", exact=True).click()
            page.locator("#genSessions").fill("2")
            page.locator("#genActive").fill("2")
            page.locator("#generate").click()
            wait("sourceStatus", "Generated source validated")
            p = json.loads(page.locator("#source").input_value())
            assert p["sessions"] == 2 and len(p["key_policy"]["binding_ends"]) == 4
            page.locator("#verify").click()
            wait("queryStatus", "SAT")
            assert "2:5:binding" in page.locator("#queryResult").inner_text()
            page.get_by_text("Visual message editor", exact=True).click()
            assert page.locator(".step-edit-row").count() == 6
            page.locator("#stepEditor").scroll_into_view_if_needed()
            page.screenshot(path=str(a.output / "generator_editor.png"))
            page.get_by_label("Message step 6", exact=True).fill("{Invalid}KA")
            page.locator("#applySteps").click()
            wait("sourceStatus", "UNKNOWN")
            assert json.loads(page.locator("#source").input_value()) == p
            page.get_by_label("Message step 6", exact=True).fill("{M}KA")
            page.locator("#applySteps").click()
            wait("sourceStatus", "Messages validated")
            assert page.locator("#formula").input_value() == ""
            with page.expect_download() as dl:
                page.locator("#saveSource").click()
            dl.value.save_as(a.output / "generated_source.json")
            assert (
                json.loads((a.output / "generated_source.json").read_text())["sessions"]
                == 2
            )
            page.locator("#file").set_input_files(
                str(a.output / "generated_source.json")
            )
            wait("sourceStatus", "Imported source validated")
            assert page.locator(".step-edit-row").count() == 6
            page.set_viewport_size({"width": 390, "height": 844})
            assert page.evaluate(
                "document.documentElement.scrollWidth <= window.innerWidth+1"
            )
            assert not errors, errors
            browser.close()
            print(
                "PASS: segment SAT/UNSAT, 43-region synthesis, exact section/point, evidence export, generator four bindings, invalid edit rejected, valid edit applied, source export/import, mobile width, no JS exceptions. Mode:",
                "actual HTTP bridge" if a.bridge else "direct HTTP",
            )
    finally:
        server.terminate()
        server.wait(timeout=10)
