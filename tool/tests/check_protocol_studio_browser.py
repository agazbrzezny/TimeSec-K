"""Exercise the Protocol Studio using Chromium and actual local HTTP responses."""

import argparse, json, os, subprocess, sys, time
from pathlib import Path
from urllib.request import urlopen, Request
from urllib.error import HTTPError
from playwright.sync_api import sync_playwright

HERE = Path(__file__).resolve().parents[1]
ap = argparse.ArgumentParser()
ap.add_argument("--output", type=Path, required=True)
ap.add_argument("--port", type=int, default=18935)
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
                urlopen(base + "/studio", timeout=1).close()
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

            def inline(path, css, js, setup=None):
                html = read(path).replace('<script src="/' + js + '"></script>', "")
                for name in ["demo.css", css]:
                    html = html.replace(
                        '<link rel="stylesheet" href="/' + name + '">',
                        "<style>" + read("/" + name) + "</style>",
                    )
                page.set_content(html)
                page.evaluate(
                    """() => {window.fetch=async (path,options={})=>{const r=await window.localApi(path,options.body??null);return {ok:r.status>=200&&r.status<300,status:r.status,json:async()=>JSON.parse(r.body)};};}"""
                )
                if setup:
                    setup()
                page.add_script_tag(content=read("/" + js))

            if a.bridge:
                page.expose_function("localApi", local_api)

                def storage():
                    page.evaluate(
                        """() => {const m=new Map();Object.defineProperty(window,'sessionStorage',{configurable:true,value:{setItem:(k,v)=>m.set(k,v),getItem:k=>m.get(k)??null,removeItem:k=>m.delete(k)}})}"""
                    )

                inline("/studio", "studio.css", "studio.js", storage)
            else:
                page.goto(
                    base + "/studio", wait_until="domcontentloaded", timeout=12000
                )

            def wait(id, text):
                page.wait_for_function(
                    "(args)=>document.getElementById(args[0]).textContent.includes(args[1])",
                    arg=[id, text],
                    timeout=12000,
                )

            def query(expected):
                page.locator("#runStudio").click()
                wait("resultStatus", "Verification complete · " + expected)
                assert page.locator("#studioResult .tag").inner_text() == expected

            wait("modelStatus", "Validated source")
            assert page.locator("#propertyStudio").input_value() == "10"
            assert page.locator("#formulaStudio").input_value() == "EF(p10)"
            query("SAT")
            assert "Timed execution" in page.locator("#studioResult").inner_text()
            page.screenshot(path=str(a.output / "studio_sat.png"), full_page=True)
            page.locator("#policyDetail").evaluate("(e)=>e.open=true")
            page.locator("#policies select").nth(0).select_option("session_nonce")
            assert page.locator("#studioResult").is_hidden()
            assert page.locator("#runStudio").is_disabled()
            page.locator("#policies select").nth(1).select_option("session_nonce")
            page.locator("#applyPolicy").click()
            wait("modelStatus", "Validated source")
            query("UNSAT")
            page.screenshot(path=str(a.output / "studio_unsat.png"), full_page=True)
            page.locator("#propertyStudio").select_option("1")
            query("SAT")
            page.locator("#scopeStudio").select_option("exact")
            page.locator("#cutStudio").fill("0")
            query("UNSAT")
            assert "Exact cut 0" in page.locator("#studioResult").inner_text()
            page.locator("#modeStudio").select_option("custom")
            page.locator("#formulaStudio").fill("EF(p999)")
            page.locator("#runStudio").click()
            wait("resultStatus", "UNKNOWN")
            assert "No conclusive verdict" in page.locator("#studioResult").inner_text()
            with page.expect_download() as download:
                page.locator("#exportStudio").click()
            path = a.output / "unknown_evidence.json"
            download.value.save_as(path)
            obj = json.loads(path.read_text())
            assert obj["response"]["status"] == "unknown"
            page.locator("#presetStudio").select_option("nested_one")
            # The status reads the same as for the previous model, so wait for
            # the formula that this preset installs.
            page.wait_for_function(
                "document.getElementById('formulaStudio').value.includes('K[B]')",
                timeout=12000,
            )
            wait("modelStatus", "Validated source")
            query("SAT")
            assert (
                "Indistinguishable alternatives"
                in page.locator("#studioResult").inner_text()
            )
            page.screenshot(path=str(a.output / "studio_knowledge.png"), full_page=True)
            # Imported valid source and invalid source cannot reuse a stale result.
            file = HERE.parent / "examples/kp_binding_segments/shape_request.json"
            page.locator("#importStudio").set_input_files(file)
            wait("modelStatus", "Validated source")
            query("SAT")
            with page.expect_download() as download:
                page.locator("#exportStudio").click()
            path = a.output / "sat_evidence.json"
            download.value.save_as(path)
            obj = json.loads(path.read_text())
            assert obj["response"]["source_sha256"] == obj["source_sha256"]
            expected = obj["request"]["source"]
            page.locator("#importStudio").set_input_files(
                {
                    "name": "invalid.json",
                    "mimeType": "application/json",
                    "buffer": b'{"ab":"bad"}',
                }
            )
            wait("modelStatus", "Source rejected")
            assert page.locator("#studioResult").is_hidden()
            assert not page.locator("#exportStudio").is_enabled()
            page.set_viewport_size({"width": 390, "height": 844})
            assert page.evaluate(
                "document.documentElement.scrollWidth <= window.innerWidth+1"
            )
            page.screenshot(path=str(a.output / "studio_mobile.png"), full_page=True)
            page.set_viewport_size({"width": 1360, "height": 1000})
            page.locator("#editStudio").click()
            if a.bridge:
                # Navigation blocked by sandbox. Validate the actual serialized
                # handoff payload in the destination UI, using a storage shim.
                payload = page.evaluate(
                    "sessionStorage.getItem('timesec-studio-handoff-v1')"
                )
                assert json.loads(payload)["source"] == expected
                # New document removes previous global declarations.
                page.reload(wait_until="domcontentloaded")

                def transfer():
                    storage()
                    page.evaluate(
                        "v=>sessionStorage.setItem('timesec-studio-handoff-v1',v)",
                        payload,
                    )

                inline("/timed-lab", "timed_lab.css", "timed_lab.js", transfer)
                page.locator("#graphPanel").evaluate("(e)=>e.open=true")
            else:
                page.wait_for_url("**/timed-lab#graphPanel")
            wait("sourceStatus", "Studio source revalidated")
            assert json.loads(page.locator("#source").input_value()) == expected
            assert page.locator("#queryResult").is_hidden()
            assert page.locator("#graphPanel").evaluate("(e)=>e.open")
            page.screenshot(path=str(a.output / "studio_handoff.png"), full_page=False)
            assert not errors, errors
            browser.close()
            print(
                "PASS: SAT, policy draft gate, policy repair UNSAT, normal completion SAT, cut-zero UNSAT, unknown export, nested epistemic alternative, import, invalid import retention, responsive and same-source designer handoff. Mode:",
                (
                    "actual HTTP response bridge + storage shim (navigation not tested)"
                    if a.bridge
                    else "direct HTTP"
                ),
            )
    finally:
        server.terminate()
        server.wait(timeout=10)
