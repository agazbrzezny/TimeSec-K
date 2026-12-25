"""Chromium integration test for the graphical protocol designer."""

import argparse, json, os, subprocess, sys, time
from pathlib import Path
from urllib.request import urlopen, Request
from urllib.error import HTTPError
from playwright.sync_api import sync_playwright

HERE = Path(__file__).resolve().parents[1]
ap = argparse.ArgumentParser()
ap.add_argument("--output", type=Path, required=True)
ap.add_argument("--port", type=int, default=8894)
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

            load("independent_shape")
            page.locator("#ntaMode").select_option("compositional")
            page.locator("#compileNta").click()
            wait("ntaStatus", "Generated")
            assert "34 execution locations" in page.locator("#ntaStatus").inner_text()
            component = page.locator('select[aria-label="Automaton component"]')
            assert component.locator("option").all_text_contents() == [
                "Session 1 execution",
                "Session 2 execution",
                "Agent A observation",
                "Agent B observation",
                "Agent I observation",
            ]
            component.select_option("1")
            page.locator('select[aria-label="Automaton location"]').select_option("5")
            assert "Foreign binding steps" in page.locator("#ntaResult").inner_text()
            page.locator("#ntaResult").screenshot(
                path=str(a.output / "session_automaton.png")
            )
            component.select_option("2")
            assert "Private memory:" in page.locator("#ntaResult").inner_text()
            page.locator("#ntaResult").screenshot(
                path=str(a.output / "observation_automaton.png")
            )
            with page.expect_download() as dl:
                page.locator("#downloadNtaMap").click()
            dl.value.save_as(a.output / "bridge_metadata.json")
            assert (
                json.loads((a.output / "bridge_metadata.json").read_text())[
                    "session_count"
                ]
                == 2
            )
            page.locator("#formula").fill("EF(p10 & p11)")
            page.locator("#cut").fill("16")
            page.locator("#compareNative").click()
            wait("queryStatus", "Agreement · SAT")
            assert "validated" in page.locator("#queryResult").inner_text()
            page.locator("#queryResult").screenshot(
                path=str(a.output / "native_comparison.png")
            )
            page.locator("#ntaMode").select_option("product")
            assert (
                page.locator("#downloadNta").is_disabled()
                and page.locator("#ntaResult").is_hidden()
            )
            page.locator("#compileNta").click()
            wait("ntaStatus", "Generated")
            assert "247 execution locations" in page.locator("#ntaStatus").inner_text()
            page.locator("#ntaMode").select_option("compositional")
            load("fresh")
            page.locator("#formula").fill("EF(p1)")
            page.locator("#cut").fill("8")
            page.locator("#compareNative").click()
            wait("queryStatus", "Agreement · SAT")
            page.locator("#cut").fill("0")
            page.locator("#compareNative").click()
            wait("queryStatus", "Agreement · UNSAT")
            page.locator("#compileNta").click()
            wait("ntaStatus", "Generated")
            page.set_viewport_size({"width": 390, "height": 844})
            assert page.evaluate(
                "document.documentElement.scrollWidth <= window.innerWidth+1"
            )
            assert not errors, errors
            browser.close()
            print(
                "PASS: factorised export, session and agent inspection, export metadata, actual C++ SAT/UNSAT with rewritten p1, mode invalidation, product fallback, mobile. Mode:",
                "actual HTTP bridge" if a.bridge else "direct HTTP",
            )
    finally:
        server.terminate()
        server.wait(timeout=10)
