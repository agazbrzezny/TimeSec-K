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
            page.locator("#ntaMode").select_option("factored")
            page.locator("#compileNta").click()
            wait("ntaStatus", "Generated")
            assert "34 execution locations" in page.locator("#ntaStatus").inner_text()
            component = page.locator('select[aria-label="Automaton component"]')
            names = component.locator("option").all_text_contents()
            assert len(names) == 18 and names[:2] == [
                "Session 1 execution",
                "Session 2 execution",
            ]
            component.select_option("2")
            assert "Local observation factor" in page.locator("#ntaResult").inner_text()
            assert "Fixed terms known to A" in page.locator("#ntaResult").inner_text()
            page.locator("#ntaResult").screenshot(
                path=str(a.output / "observer_factor.png")
            )
            idx = next(i for i, n in enumerate(names) if "binding" in n)
            component.select_option(str(idx))
            assert "memory" in page.locator("#ntaResult").inner_text()
            page.locator("#ntaResult").screenshot(
                path=str(a.output / "memory_factor.png")
            )
            with page.expect_download() as dl:
                page.locator("#downloadObs").click()
            dl.value.save_as(a.output / "views.obs")
            assert len((a.output / "views.obs").read_text().splitlines()[0].split()) > 2
            with page.expect_download() as dl:
                page.locator("#downloadNtaMap").click()
            dl.value.save_as(a.output / "bridge_metadata.json")
            assert json.loads((a.output / "bridge_metadata.json").read_text())[
                "observer_factorisation"
            ]
            load("fresh")
            page.locator("#formula").fill("EF(p1)")
            page.locator("#cut").fill("8")
            page.locator("#compareNative").click()
            wait("queryStatus", "Agreement · SAT")
            assert "validated" in page.locator("#queryResult").inner_text()
            page.locator("#queryResult").screenshot(
                path=str(a.output / "native_comparison.png")
            )
            page.locator("#formula").fill("EF(D[A,B](p1))")
            page.locator("#compareNative").click()
            wait("queryStatus", "Agreement · UNSAT")
            page.locator("#queryResult").screenshot(
                path=str(a.output / "native_distributed.png")
            )
            page.locator("#ntaMode").select_option("product")
            assert (
                page.locator("#downloadNta").is_disabled()
                and page.locator("#ntaResult").is_hidden()
            )
            page.locator("#compileNta").click()
            wait("ntaStatus", "Generated")
            page.locator("#ntaMode").select_option("compositional")
            page.locator("#compileNta").click()
            wait("ntaStatus", "Generated")
            assert (
                len(
                    page.locator(
                        'select[aria-label="Automaton component"] option'
                    ).all_text_contents()
                )
                == 5
            )
            page.locator("#ntaMode").select_option("factored")
            page.locator("#compileNta").click()
            wait("ntaStatus", "Generated")
            page.set_viewport_size({"width": 390, "height": 844})
            assert page.evaluate(
                "document.documentElement.scrollWidth <= window.innerWidth+1"
            )
            assert not errors, errors
            browser.close()
            print(
                "PASS: dependency factors, fixed term inspection, memory factor, exports, actual native SAT and D UNSAT, both older modes, mobile. Mode:",
                "actual HTTP bridge" if a.bridge else "direct HTTP",
            )
    finally:
        server.terminate()
        server.wait(timeout=10)
