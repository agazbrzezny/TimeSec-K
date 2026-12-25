"""Chromium integration test for exact rational native point audit."""

import argparse, json, os, subprocess, sys, time
from pathlib import Path
from urllib.request import urlopen, Request
from urllib.error import HTTPError
from playwright.sync_api import sync_playwright

HERE = Path(__file__).resolve().parents[1]
ap = argparse.ArgumentParser()
ap.add_argument("--output", type=Path, required=True)
ap.add_argument("--port", type=int, default=8895)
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
            page.set_default_timeout(12000)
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
                    timeout=12000,
                )

            wait("sourceStatus", "validated")
            print("loaded", flush=True)

            def load(name):
                page.locator("#preset").select_option(name)
                page.locator("#load").click()
                wait("sourceStatus", "Reference source validated")

            def select(st):
                page.locator(f'#protocolGraph [data-step="{st}"]').click()

            def read_source():
                return json.loads(page.locator("#source").input_value())

            def apply():
                page.locator("#applySteps").click()
                wait("sourceStatus", "Messages validated")

            def query(f, expected):
                page.locator("#formula").fill(f)
                page.locator("#verify").click()
                wait("queryStatus", expected + " ·")
                assert (
                    page.locator("#queryStatus")
                    .inner_text()
                    .startswith(expected + " ·")
                )

            load("five")
            page.locator("#ntaMode").select_option("factored")
            print("five loaded", flush=True)
            page.locator("#config").evaluate('(e)=>e.closest("details").open=true')
            q = json.loads(page.locator("#config").input_value())
            q["queries"] = {"normal": "EF(p1)", "first": "EF(p4)"}
            q["goals"] = {"normal": {"normal": "sat"}, "first": {"first": "sat"}}
            page.locator("#config").fill(json.dumps(q))
            page.locator("#synthesize").click()
            wait("ndStatus", "Complete")
            print("synthesis complete", flush=True)
            page.locator("#nativePointQuery").select_option("normal")
            page.locator("#nativePointCut").fill("0")
            page.locator("#nativePoint").click()
            wait("nativePointStatus", "complete")
            assert "Different scopes" in page.locator("#nativePointResult").inner_text()
            assert (
                "SAT" in page.locator("#nativePointResult").inner_text()
                and "UNSAT" in page.locator("#nativePointResult").inner_text()
            )
            page.locator("#nativePointResult").screenshot(
                path=str(a.output / "different_scopes.png")
            )
            page.locator("#nativePointCut").fill("5")
            assert page.locator("#nativePointResult").is_hidden()
            page.locator("#reclassifyCut").click()
            wait("ndStatus", "Complete")
            print("synthesis complete", flush=True)
            assert page.locator("#nativePointCut").input_value() == "5"
            assert page.locator("#nativePointCut").get_attribute("readonly") is not None
            page.locator("#nativePointQuery").select_option("first")
            for k, v in {
                "d1": "1/2",
                "d2": "1/3",
                "d3": "1",
                "f1": "3/4",
                "f2": "1/5",
            }.items():
                page.locator(f'#coordinates input[data-parameter="{k}"]').fill(v)
            page.locator("#nativePoint").click()
            wait("nativePointStatus", "complete")
            text = page.locator("#nativePointResult").inner_text()
            assert (
                "scopes match" in text
                and "×60" in text
                and "Time (original units)" in text
            )
            page.locator("#nativePointResult").screenshot(
                path=str(a.output / "rational_point.png")
            )
            page.locator('#coordinates input[data-parameter="d1"]').fill("0")
            assert page.locator("#nativePointResult").is_hidden()
            page.locator("#nativePoint").click()
            wait("nativePointStatus", "complete")
            assert page.locator("#nativePointResult").inner_text().count("UNSAT") == 4
            page.locator("#nativePointResult").screenshot(
                path=str(a.output / "boundary_point.png")
            )
            page.locator('#coordinates input[data-parameter="d1"]').fill("1/10001")
            page.locator("#nativePoint").click()
            wait("nativePointStatus", "PARTIAL")
            assert "UNKNOWN" in page.locator("#nativePointResult").inner_text()
            assert "integer scaling" in page.locator("#nativePointResult").inner_text()
            with page.expect_download() as download:
                page.locator("#export").click()
            path = a.output / "export.json"
            download.value.save_as(path)
            out = json.loads(path.read_text())
            assert (
                out["evidence"]["native_point"]["result"]["native_status"] == "unknown"
            )
            page.set_viewport_size({"width": 390, "height": 844})
            assert page.evaluate(
                "document.documentElement.scrollWidth <= window.innerWidth+1"
            )
            assert not errors, errors
            browser.close()
            print(
                "PASS: all vs exact scope, reclassification, rational SAT witness, zero boundary UNSAT, partial result, stale invalidation, export, responsive. Mode:",
                "actual HTTP bridge" if a.bridge else "direct HTTP",
            )
    finally:
        server.terminate()
        server.wait(timeout=10)
