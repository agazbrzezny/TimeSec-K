"""Chromium workflow, real local Workbench API, no fabricated solver output."""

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
    p.add_argument("--phase", choices=["all", "suite", "limits"], default="all")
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
                viewport={"width": 1500, "height": 1150},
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
                if path == "/api/compare":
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
                    if r.url.endswith("/api/compare"):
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
            assert page.locator("#vcRun").is_disabled()
            passed("unsupported model disables comparison")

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

            cand = load_preset("threeTimedNonceExample")
            base = load_preset("threeTimedShapeExample")
            assert cand != base
            page.locator("#vcCandidate").select_option(cand)
            page.wait_for_function(
                "document.getElementById('vcScenario').value==='honest'"
            )
            passed("select separately compiled candidate and actual runnable scenario")
            if a.phase in ("all", "suite"):
                page.locator("#dbmBuildFormula").click()
                page.locator("#fbPattern").select_option("reach")
                page.locator(
                    'select[aria-label="Proposition of interest"]'
                ).select_option("p36")
                page.locator("#fbApply").click()
                page.locator("#vcAdd").click()
                assert page.locator("#vcQueries").input_value() == "EF(p36)"
                passed("capture formula generated by model-scoped builder")
                page.locator("#vcQueries").fill(
                    "EF(p36)\nEF(p37)\nEF(p26)\nEF(p69 & ~K[A](p69))\nEF(E[A,B](p76) & ~C[A,B](p76))"
                )
                assert page.locator("#vcRun").is_enabled()
                page.locator("#vcRun").click()
                page.wait_for_function(
                    "document.getElementById('vcFeedback').textContent==='Comparison finished.'",
                    timeout=20000,
                )
                assert page.locator("#vcRows tr").count() == 5
                assert page.locator("#vcStatus").inner_text() == "PARTIAL"
                rows = page.locator("#vcRows tr")
                assert "SAT -> UNSAT" in rows.nth(0).inner_text()
                assert "UNSAT -> SAT" in rows.nth(1).inner_text()
                assert "SAT -> SAT" in rows.nth(2).inner_text()
                assert "p57" in rows.nth(3).inner_text()
                assert "UNMAPPED" in rows.nth(4).inner_text()
                passed(
                    "real DBM suite reports SAT/UNSAT changes, renumbering, UNMAPPED"
                )
                rows.nth(3).locator("summary").click()
                assert "A:decision:3:2:accept" in rows.nth(3).inner_text()
                page.locator("#vcResults").screenshot(
                    path=str(out / "variant_comparison.png")
                )
                passed("inspect explicit semantic correspondence")
                with page.expect_download() as dl:
                    page.locator("#vcExport").click()
                exported = Path(dl.value.path())
                d = json.loads(exported.read_text())
                assert len(d["response"]["rows"]) == 5
                assert (
                    d["response"]["rows"][0]["baseline"]["result"]["root_witness"][
                        "audit"
                    ]["status"]
                    == "validated"
                )
                assert d["response"]["rows"][4]["candidate"]["status"] == "unmapped"
                passed("export complete comparison and audited witnesses")
            if a.phase in ("all", "limits"):
                page.locator("#vcScope").select_option("exact")
                page.locator("#vcDepth").fill("27")
                page.locator("#vcQueries").fill("EF(p69)")
                page.locator("#vcRun").click()
                page.wait_for_function(
                    "document.getElementById('vcFeedback').textContent==='Comparison finished.'",
                    timeout=20000,
                )
                assert "Exact k=27" in page.locator("#vcResultNote").inner_text()
                assert "p57" in page.locator("#vcRows").inner_text()
                passed("exact odd cut uses same scope for both variants")
                page.locator(".vc-panel .dbm-advanced summary").click()
                page.locator("#vcZoneCap").fill("1")
                page.locator("#vcRun").click()
                page.wait_for_function(
                    "document.getElementById('vcFeedback').textContent==='Comparison finished.'",
                    timeout=20000,
                )
                assert "UNKNOWN" in page.locator("#vcRows").inner_text()
                assert "Not comparable" in page.locator("#vcRows").inner_text()
                passed("resource exhaustion is not a negative verdict")
                page.locator("#modelSelect").select_option(cand)
                page.wait_for_function(
                    "!document.getElementById('importBtn').disabled", timeout=30000
                )
                assert page.locator("#vcQueries").input_value() == ""
                assert page.locator("#vcRun").is_disabled()
                assert page.locator("#vcExport").is_enabled()
                passed(
                    "baseline change clears numeric suite, preserves labeled exported result"
                )
            with urllib.request.urlopen(url + "/variant_comparison.js", timeout=5) as r:
                assert "createVariantComparison" in r.read().decode()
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
