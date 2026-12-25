"""Live Chromium end-to-end check; requires optional Playwright and Chromium."""

import argparse, json, os, subprocess, sys, time
from pathlib import Path
from urllib.request import urlopen, Request
from urllib.error import HTTPError
from playwright.sync_api import sync_playwright

HERE = Path(__file__).resolve().parents[1]
p = argparse.ArgumentParser()
p.add_argument("--output", type=Path, required=True)
p.add_argument("--port", type=int, default=8876)
p.add_argument("--bridge", action="store_true")
a = p.parse_args()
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
        for i in range(100):
            try:
                urlopen(base + "/timed-lab", timeout=1).close()
                break
            except OSError:
                if server.poll() is not None:
                    raise RuntimeError("Server exited")
                time.sleep(0.1)
        else:
            raise RuntimeError("Server did not start")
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

            def lab():
                if not a.bridge:
                    page.goto(base + "/timed-lab")
                    return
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

            if a.bridge:
                assert 'href="/timed-lab"' in read("/demo")
                page.expose_function("localApi", local_api)
                lab()
            else:
                page.goto(base + "/demo")
                page.get_by_role("link", name="Timed epistemic lab", exact=True).click()
            page.wait_for_function(
                "document.querySelector('#sourceStatus').textContent.includes('validated')"
            )
            page.locator("#verify").click()
            page.wait_for_function(
                "document.querySelector('#queryStatus').textContent.startsWith('SAT')",
                timeout=30000,
            )
            assert (
                page.locator("#queryResult").inner_text().find("Alternative path") >= 0
            )
            assert "schedule verified" in page.locator("#queryResult").inner_text()
            page.locator("#queryResult").scroll_into_view_if_needed()
            page.screenshot(path=str(a.output / "witness.png"))
            page.locator("#formula").fill("EF(K[A](p0) & ~p0)")
            page.locator("#verify").click()
            page.wait_for_function(
                "document.querySelector('#queryStatus').textContent.startsWith('UNSAT')"
            )
            assert "No eligible root" in page.locator("#queryResult").inner_text()
            page.locator("#formula").fill("EF(p999)")
            page.locator("#verify").click()
            page.wait_for_function(
                "document.querySelector('#queryStatus').textContent.startsWith('UNKNOWN')"
            )
            assert not page.locator("#queryResult").is_visible()
            page.locator("#synthesize").click()
            page.wait_for_function(
                "document.querySelector('#ndStatus').textContent.includes('1057 regions')",
                timeout=60000,
            )
            page.get_by_label("Region dimension").select_option("4")
            assert "74 regions" in page.locator(".region-controls").inner_text()
            page.locator(".region-scroll button").first.click()
            page.locator("#ndResult").scroll_into_view_if_needed()
            page.screenshot(path=str(a.output / "regions.png"))
            for k, v in {"d": "3/2", "f": "5/2", "g": "1", "h": "2"}.items():
                page.locator(f"[data-parameter={k}]").fill(v)
            page.locator("#inspect").click()
            page.wait_for_function(
                "document.querySelector('#pointStatus').textContent.includes('independently validated')",
                timeout=30000,
            )
            assert (
                "region and DBM agreement validated"
                in page.locator("#pointResult").inner_text()
            )
            page.locator("#pointResult").scroll_into_view_if_needed()
            page.screenshot(path=str(a.output / "point.png"))
            page.get_by_role("button", name="Draw section").click()
            page.wait_for_function(
                "document.querySelector('#ndStatus').textContent.includes('Section complete')"
            )
            assert page.locator(".section-svg [role=button]").count() > 0
            page.locator(".section-panel").scroll_into_view_if_needed()
            page.screenshot(path=str(a.output / "four_dimensional_section.png"))
            with page.expect_download() as dl:
                page.locator("#export").click()
            dl.value.save_as(a.output / "live_browser_evidence.json")
            ev = json.loads((a.output / "live_browser_evidence.json").read_text())
            assert ev["evidence"]["point"]["result"]["region_agreement"] == "validated"
            page.locator("#preset").select_option("five")
            page.locator("#load").click()
            page.wait_for_function(
                "document.querySelector('#ab').textContent.includes('N3')"
            )
            page.locator("#synthesize").click()
            page.wait_for_function(
                "document.querySelector('#ndStatus').textContent.includes('363 regions')",
                timeout=30000,
            )
            page.locator("#file").set_input_files(
                str(HERE.parent / "examples/kp_source_lazy/fresh_2.json")
            )
            page.wait_for_function(
                "document.querySelector('#sourceStatus').textContent.includes('Imported source validated')"
            )
            page.locator("#formula").fill("EF(p1)")
            page.locator("#verify").click()
            page.wait_for_function(
                "document.querySelector('#queryStatus').textContent.startsWith('SAT')"
            )
            page.locator("#preset").select_option("binding")
            page.locator("#load").click()
            page.wait_for_function(
                "document.querySelector('#formula').value.includes('p6')"
            )
            page.locator("#verify").click()
            page.wait_for_function(
                "document.querySelector('#queryStatus').textContent.startsWith('SAT')"
            )
            assert page.locator(".world-node").count() > 0
            assert "Nonce#1" in page.locator("#queryResult").inner_text()
            page.locator(".world-node").last.click()
            page.locator(".epistemic-paths").scroll_into_view_if_needed()
            page.screenshot(path=str(a.output / "binding_paths.png"))
            page.locator("#synthesize").click()
            page.wait_for_function(
                "document.querySelector('#ndStatus').textContent.includes('11 regions')"
            )
            page.get_by_role("button", name="Draw section").click()
            page.wait_for_function(
                "document.querySelector('#ndStatus').textContent.includes('Section complete')"
            )
            assert page.locator(".section-svg [role=button]").count() == 11
            assert (
                page.get_by_label("Section goal").input_value()
                == "wrong_completion_possible"
            )
            page.locator(".section-svg circle").first.focus()
            page.keyboard.press("Enter")
            assert "section 0D" in page.locator("#pointStatus").inner_text()
            page.locator(".section-panel").scroll_into_view_if_needed()
            page.screenshot(path=str(a.output / "binding_section.png"))
            page.locator("#inspect").click()
            page.wait_for_function(
                "document.querySelector('#pointStatus').textContent.includes('independently validated')"
            )
            with page.expect_download() as dl:
                page.locator("#export").click()
            dl.value.save_as(a.output / "unified_browser_evidence.json")
            ev = json.loads((a.output / "unified_browser_evidence.json").read_text())
            assert len(ev["evidence"]["section"]["result"]["cells"]) == 11
            page.locator("#preset").select_option("binding_nonce")
            page.locator("#load").click()
            page.wait_for_function(
                "document.querySelector('#formula').value==='EF(p6)'"
            )
            page.locator("#verify").click()
            page.wait_for_function(
                "document.querySelector('#queryStatus').textContent.startsWith('UNSAT')"
            )
            page.locator("#preset").select_option("independent_shape")
            page.locator("#load").click()
            page.wait_for_function(
                "document.querySelector('#formula').value==='EF(p10 & p11)'"
            )
            page.locator("#verify").click()
            page.wait_for_function(
                "document.querySelector('#queryStatus').textContent.startsWith('SAT')"
            )
            assert "1:2:binding" in page.locator("#queryResult").inner_text()
            assert "2:2:binding" in page.locator("#queryResult").inner_text()
            page.locator("#queryResult").scroll_into_view_if_needed()
            page.screenshot(path=str(a.output / "independent_bindings.png"))
            page.locator("#synthesize").click()
            page.wait_for_function(
                "document.querySelector('#ndStatus').textContent.includes('799 regions')",
                timeout=60000,
            )
            page.get_by_role("button", name="Draw section").click()
            page.wait_for_function(
                "document.querySelector('#ndStatus').textContent.includes('Section complete')"
            )
            page.locator(".section-panel").scroll_into_view_if_needed()
            page.screenshot(path=str(a.output / "independent_section.png"))
            page.locator("#inspect").click()
            page.wait_for_function(
                "document.querySelector('#pointStatus').textContent.includes('independently validated')",
                timeout=30000,
            )
            with page.expect_download() as dl:
                page.locator("#export").click()
            dl.value.save_as(a.output / "independent_browser_evidence.json")
            ev = json.loads(
                (a.output / "independent_browser_evidence.json").read_text()
            )
            assert ev["evidence"]["point"]["result"]["region_agreement"] == "validated"
            page.locator("#preset").select_option("independent_nonce")
            page.locator("#load").click()
            page.wait_for_function(
                "document.querySelector('#sourceStatus').textContent.includes('validated')"
            )
            page.locator("#verify").click()
            page.wait_for_function(
                "document.querySelector('#queryStatus').textContent.startsWith('UNSAT')"
            )
            page.locator("#synthesize").click()
            page.wait_for_function(
                "document.querySelector('#ndStatus').textContent.includes('663 regions')",
                timeout=60000,
            )
            # The first section comes with the regions, cut where a goal changes.
            assert page.locator(".section-svg [role=button]").count() > 0
            assert (
                "cut through a boundary of normal_without_wrong"
                in page.locator(".section-panel .run-status").inner_text()
            )
            # A source without a synthesis configuration says so.
            page.locator("#preset").select_option("fresh")
            page.wait_for_function(
                "document.querySelector('#config').value === '' && !document.querySelector('#synthesize').disabled"
            )
            page.locator("#synthesize").click()
            assert (
                "has no synthesis configuration"
                in page.locator("#ndStatus").inner_text()
            )
            assert not errors, errors
            page.set_viewport_size({"width": 390, "height": 844})
            page.goto("about:blank")
            lab()
            page.wait_for_function(
                "document.querySelector('#sourceStatus').textContent.includes('validated')"
            )
            assert page.evaluate(
                "document.documentElement.scrollWidth <= window.innerWidth+1"
            )
            page.screenshot(path=str(a.output / "mobile.png"))
            browser.close()
            print(
                "Mode: "
                + (
                    "Chromium with actual HTTP bridge (direct loopback blocked)"
                    if a.bridge
                    else "direct HTTP"
                )
            )
            print(
                "PASS: navigation link, SAT/UNSAT/UNKNOWN, rational witness, 4D synthesis/filter, exact boundary point, export, 5D synthesis, own JSON import, binding SAT/nonce UNSAT, epistemic paths, exact section, selected vertex, independent concurrent bindings SAT/nonce UNSAT and 799/663 regions, mobile width, no JS exceptions"
            )
    finally:
        server.terminate()
        server.wait(timeout=10)
