"""Chromium workflow against the actual local HTTP server; --bridge for restricted loopback."""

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
                if path == "/api/affine":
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
                    "affine_workbench",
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
                    "affine_workbench",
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
                    if r.url.endswith("/api/affine"):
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
            assert page.locator("#afRun").is_disabled()
            passed("unsupported model disables affine analysis")
            page.locator("#importBtn").click()
            page.locator("#knowledgeMode").select_option("active")
            page.locator("#affineCrossExample").click()
            page.locator("#buildBtn").click()
            page.wait_for_function(
                "document.getElementById('modelSelect').value.startsWith('sstis_user_') && !document.getElementById('importBtn').disabled && !document.getElementById('importDialog').open",
                timeout=30000,
            )
            page.locator("[data-tab=dbm]").click()
            assert page.locator("#afAssignments select").count() == 4
            passed("real reciprocal-replay model import and four typed checks")
            page.get_by_role(
                "combobox", name="Deadline 2:2 assignment", exact=True
            ).select_option("d")
            page.get_by_role(
                "combobox", name="Maximum age 2:2 assignment", exact=True
            ).select_option("f")
            page.locator("#afQueries").fill(
                "EF(p34 & p36)\nEF(p36 & ~K[A](p36))\nEF(p20 & p36)"
            )
            assert page.locator("#afRun").is_disabled()
            page.get_by_role(
                "combobox", name="Affine required outcome for query 1"
            ).select_option("sat")
            page.get_by_role(
                "combobox", name="Affine required outcome for query 2"
            ).select_option("unsat")
            assert page.locator("#afRun").is_enabled()
            passed("explicit parameter assignments and nonempty goals")
            page.locator("#afRun").click()
            page.wait_for_function(
                "document.getElementById('afFeedback').textContent==='Affine synthesis finished.'",
                timeout=20000,
            )
            assert page.locator("#afStatus").inner_text() == "COMPLETE"
            assert page.locator("#afMap [data-cell]").count() == 77
            assert (
                "18 areas / 38 segments / 21 points"
                in page.locator("#afSummary").inner_text()
            )
            passed("77 exact cells including boundaries")
            page.locator("#afColour").select_option("0")
            assert "SAT" in page.locator("#afLegend").inner_text()
            page.locator("#afQuery").select_option("2")
            page.locator("#afCellSelect").select_option("cell_0039")
            assert page.locator("#afPointD").input_value() == "3/2"
            assert page.locator("#afPointF").input_value() == "5/2"
            assert "1D relative interior" in page.locator("#afCellDetail").inner_text()
            passed("exact cell menu and representative evidence")
            page.locator("#afMap [data-cell=cell_0039]").click(force=True)
            assert page.locator("#afCellSelect").input_value() == "cell_0039"
            passed("interactive SVG cell selection")

            def inspect(d, f):
                page.locator("#afPointD").fill(d)
                page.locator("#afPointF").fill(f)
                page.locator("#afInspect").click()
                page.wait_for_function(
                    "['Point inspection finished.','No point verdict.','Point request rejected or failed.'].includes(document.getElementById('afPointFeedback').textContent)",
                    timeout=20000,
                )

            inspect("1.5", "2.5")
            assert (
                "Selected exact point (3/2, 5/2)"
                in page.locator("#afPointResult").inner_text()
            )
            assert "SAT" in page.locator("#afPointResult").inner_text()
            assert (
                "Selected exact point only"
                in page.locator("#afPointResult").inner_text()
            )
            page.locator("#afQuery").select_option("0")
            assert "UNSAT" in page.locator("#afPointResult").inner_text()
            passed("exact affine boundary and fresh point witness")
            page.locator("#afColour").select_option("goal")
            page.locator("#afResults").screenshot(path=str(out / "affine_map.png"))
            page.locator("#afQuery").select_option("2")
            page.locator("#afPointResult").screenshot(
                path=str(out / "point_witness.png")
            )
            inspect("3/2", "12/5")
            page.locator("#afQuery").select_option("0")
            assert "2D" in page.locator("#afPointResult").inner_text()
            assert "SAT" in page.locator("#afPointResult").inner_text()
            assert "UNSAT" not in page.locator("#afPointResult").inner_text()
            passed("point just below strict boundary is SAT")
            with page.expect_download() as dl:
                page.locator("#afExport").click()
            data = json.loads(Path(dl.value.path()).read_text())
            assert len(data["response"]["cells"]) == 77
            assert data["point_evidence"]["response"]["point"] == ["3/2", "12/5"]
            assert (
                data["point_evidence"]["response"]["representative_agreement"]
                == "validated"
            )
            passed("export geometry and fresh point evidence")
            inspect("1/0", "1")
            assert "UNKNOWN" in page.locator("#afPointResult").inner_text()
            passed("invalid point has no verdict")
            page.locator(".affine-panel .dbm-advanced summary").click()
            page.locator("#afCellCap").fill("1")
            page.locator("#afRun").click()
            page.wait_for_function(
                "document.getElementById('afFeedback').textContent==='Analysis ended without a verdict.'",
                timeout=20000,
            )
            assert page.locator("#afStatus").inner_text() == "UNKNOWN"
            assert page.locator("#afComplete").is_hidden()
            assert page.locator("#afExport").is_disabled()
            passed("resource exhaustion fail closed")
            page.locator("#afCellCap").fill("1000")
            page.get_by_role(
                "combobox", name="Deadline 1:2 assignment", exact=True
            ).select_option("d")
            page.get_by_role(
                "combobox", name="Maximum age 1:2 assignment", exact=True
            ).select_option("f")
            page.locator("#afRun").click()
            page.wait_for_function(
                "document.getElementById('afFeedback').textContent==='Affine synthesis finished.'",
                timeout=20000,
            )
            assert page.locator("#afMap [data-cell]").count() == 15
            assert "0 meet the goal" in page.locator("#afSummary").inner_text()
            passed("shared parameters produce different exact partition")
            page.locator("#modelSelect").select_option("sstis_sp2sp")
            page.wait_for_function(
                "!document.getElementById('importBtn').disabled", timeout=30000
            )
            assert page.locator("#afQueries").input_value() == ""
            assert page.locator("#afInspect").is_disabled()
            assert page.locator("#afExport").is_enabled()
            assert page.locator("#afRun").is_disabled()
            passed("model switch clears suite and locks old point inspection")
            with urllib.request.urlopen(url + "/affine_workbench.js", timeout=5) as r:
                assert "/api/affine" in r.read().decode()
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
