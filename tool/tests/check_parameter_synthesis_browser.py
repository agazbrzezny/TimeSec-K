"""Chromium workflow for exact synthesis and the preserved sampled grid."""

import os
import argparse, json, subprocess, sys, time, urllib.request, urllib.error, shutil, socket
from pathlib import Path
from playwright.sync_api import sync_playwright

ROOT = Path(__file__).resolve().parents[1]
PROJECTS = ROOT / "sstis_library/user_projects"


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
        [sys.executable, str(ROOT / "app.py"), "--port", str(port)],
        cwd=ROOT,
        stdout=log,
        stderr=log,
    )
    created = []
    errors = []
    results = {}
    checks = []

    def passed(name):
        checks.append(name)
        print("PASS " + name, flush=True)

    try:
        for _ in range(60):
            try:
                urllib.request.urlopen(url + "/api/config", timeout=1).close()
                break
            except OSError:
                time.sleep(0.1)
        else:
            raise RuntimeError("Actual local server unavailable")
        with sync_playwright() as pw:
            browser = pw.chromium.launch(
                executable_path=os.environ.get("CHROMIUM_PATH", "/usr/bin/chromium"),
                headless=True,
                args=["--no-sandbox", "--disable-dev-shm-usage"],
            )
            page = browser.new_page(
                viewport={"width": 1500, "height": 1400},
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
                if path == "/api/import" and status == 201:
                    created.append(json.loads(raw)["model"])
                if path in ("/api/synthesis", "/api/sweep"):
                    results[str(len(results) + 1)] = dict(
                        request=json.loads(body),
                        response=json.loads(raw),
                        http_status=status,
                    )
                return {"status": status, "body": raw}

            if a.bridge:
                page.expose_function("localApi", local_api)
                html = (
                    (ROOT / "web/index.html")
                    .read_text()
                    .replace(
                        '<link rel="stylesheet" href="/style.css">',
                        "<style>" + (ROOT / "web/style.css").read_text() + "</style>",
                    )
                )
                scripts = (
                    "formula_builder",
                    "variant_comparison",
                    "parameter_sweep",
                    "dbm",
                    "app",
                    "automata",
                    "knowledge",
                    "protocol_editor",
                )
                for name in scripts:
                    html = html.replace(f'<script src="/{name}.js"></script>', "")
                page.set_content(html, wait_until="domcontentloaded", timeout=15000)
                page.evaluate(
                    """() => {window.fetch=async (path,options={})=>{const r=await window.localApi(path,options.body??null);return {ok:r.status>=200&&r.status<300,status:r.status,json:async()=>JSON.parse(r.body),text:async()=>r.body};};}"""
                )
                for name in (
                    "formula_builder",
                    "variant_comparison",
                    "parameter_sweep",
                    "dbm",
                    "app",
                    "protocol_editor",
                ):
                    page.add_script_tag(
                        content=(ROOT / "web" / f"{name}.js").read_text()
                    )
            else:

                def capture(r):
                    if r.url.endswith("/api/import") and r.status == 201:
                        created.append(r.json()["model"])
                    if r.url.endswith(("/api/sweep", "/api/synthesis")):
                        results[str(len(results) + 1)] = dict(
                            request=r.request.post_data_json,
                            response=r.json(),
                            http_status=r.status,
                        )

                page.on("response", capture)
                page.goto(url, wait_until="domcontentloaded", timeout=15000)
            page.wait_for_function(
                "!document.getElementById('importBtn').disabled", timeout=15000
            )
            assert page.locator("#psRun").is_disabled()
            passed("unsupported model disables timing analysis")

            def load_preset(button):
                page.locator("#importBtn").click()
                page.locator("#knowledgeMode").select_option("active")
                page.locator("#" + button).click()
                page.locator("#buildBtn").click()
                page.wait_for_function(
                    "document.getElementById('modelSelect').value.startsWith('sstis_user_') && !document.getElementById('importBtn').disabled && !document.getElementById('importDialog').open",
                    timeout=30000,
                )
                page.locator("[data-tab=dbm]").click()
                return page.locator("#modelSelect").input_value()

            base = load_preset("timingBothExample")
            assert page.locator("#psSlot").input_value() == "2:2"
            page.locator("#psMethod").select_option("synthesis")
            assert page.locator("#psAxes").is_hidden()
            assert page.locator("#psGoalPanel").is_visible()
            passed("exact synthesis mode with real compiled slot")
            page.locator("#psQueries").fill("EF(p9)\nEF(p26)\nEF(p26 & ~K[A](p26))")
            assert page.locator("#psRun").is_disabled()
            page.get_by_role(
                "combobox", name="Required outcome for query 1"
            ).select_option("sat")
            page.locator("#psQueries").fill(
                "EF(p9)\nEF(p26)\nEF(p26 & ~K[A](p26))\nEF(p17)"
            )
            assert (
                page.get_by_role(
                    "combobox", name="Required outcome for query 1"
                ).input_value()
                == ""
            )
            assert page.locator("#psRun").is_disabled()
            passed("edited suite invalidates goal selections")
            for i, v in enumerate(["sat", "sat", "unsat"], 1):
                page.get_by_role(
                    "combobox", name=f"Required outcome for query {i}"
                ).select_option(v)
            page.locator("#psGoalPanel").screenshot(
                path=str(out / "synthesis_goals.png")
            )
            page.locator("#psRun").click()
            page.wait_for_function(
                "document.getElementById('psFeedback').textContent==='Synthesis finished.'",
                timeout=20000,
            )
            assert page.locator("#psStatus").inner_text() == "COMPLETE"
            assert page.locator("#psBody tr").count() == 6
            assert "2 meet the goal" in page.locator("#psSummary").inner_text()
            assert "4 violate" in page.locator("#psSummary").inner_text()
            passed("six exact regions and two nonvacuous knowledge regions")
            page.locator("#psFormula").select_option("2")
            assert (
                page.get_by_role(
                    "button", name="d > 0, f > 0, 0 < d/f < 1: unsat", exact=True
                ).count()
                == 1
            )
            page.get_by_role(
                "button", name="d > 0, f > 0, 1 < d/f: sat", exact=True
            ).click()
            assert (
                "Typed structural correspondence: validated"
                in page.locator("#psCell").inner_text()
            )
            assert "Root audit: validated" in page.locator("#psCell").inner_text()
            passed("strict boundary and representative witness")
            page.locator("#psResults").screenshot(path=str(out / "exact_synthesis.png"))
            with page.expect_download() as dl:
                page.locator("#psExport").click()
            d = json.loads(Path(dl.value.path()).read_text())
            assert len(d["response"]["regions"]) == 6
            assert d["response"]["counts"]["unknown"] == 0
            assert d["response"]["certificate"]["occurrence_bounds"]["deadline"] == 1
            assert len(d["response"]["goals"]["target"]["meets"]) == 2
            passed("export certificate, goals, and audited evidence")
            page.locator("#psScope").select_option("exact")
            page.locator("#psDepth").fill("19")
            page.locator("#psRun").click()
            page.wait_for_function(
                "document.getElementById('psFeedback').textContent==='Synthesis finished.'",
                timeout=20000,
            )
            assert "Exact k=19" in page.locator("#psResultNote").inner_text()
            passed("exact odd cut")
            page.locator(".ps-panel .dbm-advanced summary").click()
            page.locator("#psZoneCap").fill("1")
            page.locator("#psRun").click()
            page.wait_for_function(
                "document.getElementById('psFeedback').textContent==='Synthesis finished.'",
                timeout=20000,
            )
            assert page.locator("#psStatus").inner_text() == "PARTIAL"
            assert "6 unknown" in page.locator("#psSummary").inner_text()
            assert "UNKNOWN" in page.locator("#psBody").inner_text()
            passed("exhaustion shown as UNKNOWN, never VIOLATES")
            page.locator("#psZoneCap").fill("20000")
            page.locator("#psMethod").select_option("grid")
            assert page.locator("#psAxes").is_visible()
            assert page.locator("#psGoalPanel").is_hidden()
            page.locator("#psDeadlines").fill("1")
            page.locator("#psAges").fill("1")
            page.locator("#psRun").click()
            page.wait_for_function(
                "document.getElementById('psFeedback').textContent==='Sweep finished.'",
                timeout=20000,
            )
            assert page.locator("#psBody tr").count() == 1
            assert "1 sampled points" in page.locator("#psSummary").inner_text()
            passed("sampled grid preserved")
            page.locator("#psMethod").select_option("synthesis")
            page.locator("#modelSelect").select_option("sstis_sp2sp")
            page.wait_for_function(
                "!document.getElementById('importBtn').disabled", timeout=30000
            )
            assert page.locator("#psQueries").input_value() == ""
            assert page.locator("#psRun").is_disabled()
            assert page.locator("#psGoals select").count() == 0
            assert page.locator("#psExport").is_enabled()
            passed("model change clears goals and preserves labeled evidence")
            with urllib.request.urlopen(url + "/parameter_sweep.js", timeout=5) as r:
                assert "/api/synthesis" in r.read().decode()
            assert not errors, errors
            passed("actual static endpoint and no page exceptions")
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
                },
                indent=2,
            )
            + "\n"
        )
        (out / "browser_results.json").write_text(json.dumps(results, indent=2) + "\n")
    finally:
        server.terminate()
        try:
            server.wait(5)
        except subprocess.TimeoutExpired:
            server.kill()
            server.wait()
        log.close()
        for k in created:
            shutil.rmtree(PROJECTS / k, ignore_errors=True)


if __name__ == "__main__":
    main()
