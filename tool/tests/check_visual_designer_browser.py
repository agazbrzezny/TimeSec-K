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

            load("segment_shape")
            page.locator("#graphPanel > summary").click()
            assert page.locator("#protocolGraph .step-arrow").count() == 6
            assert (
                "translation unavailable" in page.locator("#backendScope").inner_text()
            )
            select(2)
            assert (
                page.locator("#slotBinding").input_value() == "N#1"
                and page.locator("#slotEnd").input_value() == "3"
            )
            page.locator("#graphPanel").scroll_into_view_if_needed()
            page.locator("#messageTable > summary").click()
            page.locator("#graphPanel .designer-grid").screenshot(
                path=str(a.output / "sequence_designer.png")
            )
            original = read_source()
            page.locator("#removeStep").click()
            wait("designerNotice", "Remove the binding declaration")
            assert page.locator("#protocolGraph .step-arrow").count() == 6
            page.locator("#slotRule").select_option("session_nonce")
            assert page.locator("#verify").is_disabled()
            assert read_source() == original
            select(5)
            page.locator("#slotRule").select_option("session_nonce")
            apply()
            p = read_source()
            assert p["key_policy"]["receiver_checks"] == {
                "1:2": "session_nonce",
                "1:5": "session_nonce",
            }
            assert (
                p["key_policy"]["binding_ends"]
                == original["key_policy"]["binding_ends"]
            )
            query("EF(p11 & p12)", "UNSAT")
            query("EF(p1)", "SAT")
            load("independent_shape")
            page.locator("#graphSession").select_option("2")
            select(2)
            page.locator("#slotDeadline").fill("3")
            apply()
            p = read_source()
            assert p["key_policy"]["receiver_deadlines"] == {"1:2": 5, "2:2": 3}
            select(1)
            page.locator("#insertStep").click()
            assert page.locator("#protocolGraph .step-arrow").count() == 4
            apply()
            p = read_source()
            assert set(p["key_policy"]["receiver_bindings"]) == {"1:3", "2:3"}
            assert p["key_policy"]["receiver_deadlines"] == {"1:3": 5, "2:3": 3}
            assert "2. B -> A : B" in p["ab"]
            query("EF(p1)", "SAT")
            select(2)
            page.locator("#removeStep").click()
            apply()
            p = read_source()
            assert set(p["key_policy"]["receiver_bindings"]) == {"1:2", "2:2"}
            select(3)
            page.locator("#insertStep").click()
            wait("designerNotice", "implicit final step")
            assert page.locator("#protocolGraph .step-arrow").count() == 3
            # A rejected draft remains editable and never changes the committed model.
            select(3)
            page.locator("#graphTerm").fill("{Unknown}KA")
            page.locator("#applySteps").click()
            wait("sourceStatus", "UNKNOWN")
            assert read_source() == p
            assert page.locator("#verify").is_disabled()
            page.locator("#discardDraft").click()
            assert page.locator("#verify").is_enabled()
            # New draft, insert/reorder/remove and inventory editing without JSON.
            page.locator("#newDraft").click()
            assert page.locator("#draftState").inner_text() == "Unvalidated draft"
            assert page.locator("#protocolGraph .step-arrow").count() == 2
            page.locator("#insertStep").click()
            page.locator("#moveDown").click()
            assert page.locator("#graphTerm").input_value() == "B"
            page.locator("#moveUp").click()
            page.locator("#removeStep").click()
            assert page.locator("#protocolGraph .step-arrow").count() == 2
            select(2)
            page.locator("#insertStep").click()
            page.locator("#inventoryPanel > summary").click()
            pub = page.locator("#inventoryPublic")
            pub.fill(pub.input_value() + ", Greeting")
            page.locator("#graphTerm").fill("Greeting")
            apply()
            p = read_source()
            assert (
                "Greeting" in p["key_policy"]["public"]
                and "3. A -> B : Greeting" in p["ab"]
            )
            query("EF(p1)", "SAT")
            page.locator("#inventoryPanel > summary").click()
            page.locator("#graphPanel").scroll_into_view_if_needed()
            page.screenshot(path=str(a.output / "custom_protocol.png"))
            with page.expect_download() as dl:
                page.locator("#saveSource").click()
            dl.value.save_as(a.output / "custom_protocol.json")
            assert json.loads((a.output / "custom_protocol.json").read_text()) == p
            page.locator("#file").set_input_files(
                str(a.output / "custom_protocol.json")
            )
            wait("sourceStatus", "Imported source validated")
            assert read_source() == p
            # Invalid raw JSON cannot be queried and can be reverted.
            page.locator("#source").locator("..").locator("summary").click()
            page.locator("#source").fill("{bad")
            assert page.locator("#verify").is_disabled()
            page.locator("#vocab").click()
            wait("sourceStatus", "UNKNOWN")
            page.locator("#discardDraft").click()
            assert read_source() == p
            assert page.locator("#verify").is_enabled()
            page.set_viewport_size({"width": 390, "height": 844})
            assert page.evaluate(
                "document.documentElement.scrollWidth <= window.innerWidth+1"
            )
            select(2)
            page.locator("#messageInspector").scroll_into_view_if_needed()
            page.screenshot(path=str(a.output / "mobile_inspector.png"))
            assert not errors, errors
            browser.close()
            print(
                "PASS: graphical selection, policy edits SAT→UNSAT, session-specific deadline, structural insert/delete with slot remapping, binding safety, invalid draft rollback, new template, reorder, key inventory, query, export/import, raw draft rollback, mobile, no JS exceptions. Mode:",
                "actual HTTP bridge" if a.bridge else "direct HTTP",
            )
    finally:
        server.terminate()
        server.wait(timeout=10)
