"""Exercise the local launcher and live guided demo in Chromium.

--bridge is only for sandboxes that block Chromium loopback networking;
all API responses still come from the actual local service.
"""

import argparse, json, os, socket, subprocess, sys, time, urllib.request, urllib.error
import xml.etree.ElementTree as ET
from pathlib import Path
from playwright.sync_api import sync_playwright

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from version import VERSION


def main():
    p = argparse.ArgumentParser()
    p.add_argument("--output", required=True)
    p.add_argument("--bridge", action="store_true")
    a = p.parse_args()
    out = Path(a.output).resolve()
    out.mkdir(parents=True, exist_ok=True)
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        port = sock.getsockname()[1]
    url = f"http://127.0.0.1:{port}"
    log = (out / "server.log").open("w")
    server = subprocess.Popen(
        ["bash", str(ROOT / "run_aamas_demo.sh"), str(port)],
        cwd=ROOT,
        stdout=log,
        stderr=log,
    )
    checks = []
    errors = []
    calls = []

    def passed(name):
        checks.append(name)
        print("PASS " + name, flush=True)

    try:
        for _ in range(100):
            try:
                urllib.request.urlopen(url + "/demo", timeout=1).close()
                break
            except OSError:
                time.sleep(0.1)
        else:
            raise RuntimeError("Local launcher failed")
        with sync_playwright() as pw:
            browser = pw.chromium.launch(
                executable_path=os.environ.get("CHROMIUM_PATH", "/usr/bin/chromium"),
                headless=True,
                args=["--no-sandbox", "--disable-dev-shm-usage"],
            )
            page = browser.new_page(
                viewport={"width": 1400, "height": 1000},
                device_scale_factor=1,
                accept_downloads=True,
            )
            page.on("pageerror", lambda e: errors.append(str(e)))

            def local_api(path, body):
                if not path.startswith("/api/"):
                    raise ValueError("Only actual local API calls supported")
                try:
                    q = urllib.request.Request(
                        url + path,
                        method="POST" if body is not None else "GET",
                        data=body.encode() if body is not None else None,
                        headers={"Content-Type": "application/json"},
                    )
                    res = urllib.request.urlopen(q, timeout=60)
                except urllib.error.HTTPError as e:
                    res = e
                status = res.status
                raw = res.read().decode()
                res.close()
                calls.append(
                    {
                        "path": path,
                        "request": json.loads(body) if body else None,
                        "http_status": status,
                        "response": json.loads(raw),
                    }
                )
                return {"status": status, "body": raw}

            if a.bridge:
                page.expose_function("localApi", local_api)
                html = (
                    (ROOT / "web/demo.html")
                    .read_text()
                    .replace(
                        '<link rel="stylesheet" href="/demo.css">',
                        "<style>" + (ROOT / "web/demo.css").read_text() + "</style>",
                    )
                    .replace('<script src="/demo.js"></script>', "")
                )
                page.set_content(html, wait_until="domcontentloaded", timeout=15000)
                page.evaluate(
                    """() => {window.fetch=async (path,options={})=>{const r=await window.localApi(path,options.body??null);return {ok:r.status>=200&&r.status<300,status:r.status,json:async()=>JSON.parse(r.body)};};}"""
                )
                page.add_script_tag(content=(ROOT / "web/demo.js").read_text())
            else:

                def capture(r):
                    if "/api/" in r.url:
                        calls.append(
                            {
                                "path": r.url.removeprefix(url),
                                "request": (
                                    r.request.post_data_json
                                    if r.request.method == "POST"
                                    else None
                                ),
                                "http_status": r.status,
                                "response": r.json(),
                            }
                        )

                page.on("response", capture)
                page.goto(url + "/demo", wait_until="domcontentloaded", timeout=15000)
            assert (
                page.locator("#resultReplay").is_hidden()
                and page.locator("#resultKnowledge").is_hidden()
                and page.locator("#resultTiming").is_hidden()
                and page.locator("#exportDemo").is_disabled()
            )
            passed("No prerecorded verdicts on startup")
            page.screenshot(path=str(out / "landing.png"))

            def wait_status(id, text, timeout=60000):
                page.wait_for_function(
                    "([id,t])=>document.getElementById(id).textContent.includes(t)",
                    arg=[id, text],
                    timeout=timeout,
                )

            page.locator("#runReplay").click()
            wait_status("statusReplay", "Fresh comparison complete.")
            r = page.locator("#resultReplay")
            assert r.locator(":scope > .table-wrap tbody tr").count() == 4
            assert r.locator(":scope > .table-wrap tbody tr").nth(0).locator(
                ".tag"
            ).all_text_contents() == ["SAT", "UNSAT"]
            assert r.locator(":scope > .table-wrap tbody tr").nth(1).locator(
                ".tag"
            ).all_text_contents() == ["SAT", "SAT"]
            assert r.locator(":scope > .table-wrap tbody tr").nth(2).locator(
                ".tag"
            ).all_text_contents() == ["SAT", "SAT"]
            assert r.locator(":scope > .table-wrap tbody tr").nth(3).locator(
                ".tag"
            ).all_text_contents() == ["UNSAT", "SAT"]
            passed("Four live replay comparison results")
            assert r.get_by_text("Inspect the exact replay witness").count() == 1
            r.get_by_text("Inspect the exact replay witness").click()
            assert "Audit: validated" in r.inner_text()
            passed("Exact replay witness available")
            r.get_by_text("Inspect the exact replay witness").click()
            page.locator("#replay").screenshot(path=str(out / "replay.png"))
            page.locator("#runKnowledge").click()
            wait_status("statusKnowledge", "Fresh symbolic verification complete.")
            k = page.locator("#resultKnowledge")
            assert "162" in k.inner_text() and "2430" in k.inner_text()
            assert (
                k.locator(".world").count() == 3
                and k.locator(".world.false").count() == 1
                and k.locator(".edge").count() == 2
            )
            assert "A does not know that B knows" in k.inner_text()
            passed("Live common-knowledge counterexample with two links")
            page.locator("#knowledge").screenshot(path=str(out / "knowledge.png"))
            page.locator("#runTiming").click()
            wait_status("statusTiming", "Fresh synthesis complete.")
            t = page.locator("#resultTiming")
            assert t.locator("[data-cell]").count() == 77
            assert t.locator(".metric b").all_text_contents() == ["77", "16", "0"]
            passed("77 exact cells including boundaries; 16 meet goals")
            page.locator("#timing").screenshot(path=str(out / "timing.png"))
            # Select an exact cell through keyboard-accessible selector.
            choice = t.locator("#demoCell")
            choice.select_option(
                t.locator("#demoCell option").nth(4).get_attribute("value")
            )
            assert (
                "Representative selected" in page.locator("#statusPoint").inner_text()
            )
            passed("Cell selector populates exact point fields")
            summary = t.locator(".timing-summary").inner_text()
            assert "40 cells allow" in summary and "In 24 of these" in summary
            passed("40 feasible cells, 24 knowledge failures within those cells")
            for button, limit, counterexample, message in (
                ("#pointUncertain", "7/5", "SAT", "knowledge requirement fails"),
                ("#pointEqual", "3/2", "UNSAT", "Both requirements hold"),
            ):
                page.locator(button).click()
                wait_status("statusPoint", "Fresh point evaluation complete.")
                result = page.locator("#resultPoint")
                assert f"3/2, {limit}" in result.inner_text()
                assert result.locator("tbody .tag").all_text_contents()[:2] == [
                    "SAT",
                    counterexample,
                ]
                assert message in result.locator(".point-explanation").inner_text()
            passed("Only the knowledge counterexample changes at the lower boundary")
            page.locator("#pointBelow").click()
            wait_status("statusPoint", "Fresh point evaluation complete.")
            pt = page.locator("#resultPoint")
            assert (
                pt.locator(":scope > .table-wrap tbody tr")
                .nth(0)
                .locator(".tag")
                .inner_text()
                == "SAT"
            )
            assert "3/2, 12/5" in pt.inner_text()
            assert pt.get_by_text("Exact witness", exact=False).count() >= 1
            passed("SAT immediately below strict affine boundary")
            page.locator("#pointPanel").screenshot(path=str(out / "point_below.png"))
            page.locator("#pointBoundary").click()
            wait_status("statusPoint", "Fresh point evaluation complete.")
            assert (
                pt.locator(":scope > .table-wrap tbody tr")
                .nth(0)
                .locator(".tag")
                .inner_text()
                == "UNSAT"
            )
            assert "3/2, 5/2" in pt.inner_text()
            passed("UNSAT on strict affine boundary")
            page.locator("#pointPanel").screenshot(path=str(out / "point_boundary.png"))
            page.locator("#pointD").fill("1/0")
            assert pt.is_hidden()
            page.locator("#runPoint").click()
            wait_status("statusPoint", "No verdict")
            assert pt.is_hidden()
            passed("Invalid rational clears stale point verdict")
            with page.expect_download() as dl:
                page.locator("#exportDemo").click()
            data = json.loads(Path(dl.value.path()).read_text())
            assert (
                set(data["runs"]) == {"replay", "knowledge", "timing"}
                and len(data["points"]) == 4
                and len(data["prepared"]) == 3
            )
            assert len(data["runs"]["timing"]["response"]["cells"]) == 77
            assert all(
                v["source_certificate"]["status"] == "validated"
                for v in data["prepared"].values()
            )
            (out / "live_evidence.json").write_text(json.dumps(data, indent=2) + "\n")
            passed(
                "Export contains actual requests, responses, model hashes and point witnesses"
            )
            assert data["tool_version"] == VERSION
            passed("Export records the tool version")
            # A saved figure has to stand alone: no page classes, and the map without
            # the outline of the cell selected on the page.
            for where, shapes in (("#resultKnowledge", 3), ("#resultTiming", 77)):
                with page.expect_download() as dl:
                    page.locator(where + " .save-figure").click()
                fig = ET.parse(dl.value.path()).getroot()
                svg = "{http://www.w3.org/2000/svg}"
                assert (
                    fig.tag == svg + "svg" and fig.get("width") and fig.get("viewBox")
                )
                assert not any("class" in e.attrib for e in fig.iter())
                assert all(e.get("font-family") for e in fig.iter(svg + "text"))
                drawn = [
                    e
                    for e in fig.iter()
                    if e.tag in (svg + "polygon", svg + "polyline", svg + "circle")
                ]
                assert len(drawn) == shapes, (where, len(drawn))
            passed("Both figures saved as standalone SVG")
            # Mobile view should not overflow the page; table/path overflow is contained.
            page.evaluate("window.scrollTo(0,0)")
            for width in (1024, 768, 360, 390):
                page.set_viewport_size({"width": width, "height": 844})
                assert page.evaluate(
                    "document.documentElement.scrollWidth <= window.innerWidth+1"
                ), width
            page.screenshot(path=str(out / "mobile.png"))
            passed("Responsive mobile layout without page overflow")
            assert not errors, errors
            passed("No browser exceptions")
            browser.close()
        (out / "browser_report.json").write_text(
            json.dumps(
                {
                    "status": "passed",
                    "mode": (
                        "Chromium via real HTTP bridge"
                        if a.bridge
                        else "Chromium direct loopback HTTP"
                    ),
                    "checks": checks,
                    "browser_errors": errors,
                    "calls": len(calls),
                },
                indent=2,
            )
            + "\n"
        )
        (out / "api_calls.json").write_text(json.dumps(calls, indent=2) + "\n")
    finally:
        server.terminate()
        try:
            server.wait(5)
        except subprocess.TimeoutExpired:
            server.kill()
            server.wait()
        log.close()


if __name__ == "__main__":
    main()
