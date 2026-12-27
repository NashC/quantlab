"""Local interactive exploration. Only explicit saved-run IDs cross the browser boundary."""

import base64
import hashlib
from decimal import Decimal
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
from pathlib import Path
import re
import secrets
import threading

import duckdb

from quantlab import explore_inputs, explore_workspace, world_clean_dataset, world_quality, world_trade_dates
from quantlab.codec import digest, json_bytes
from quantlab.historian import require
from quantlab.history_sources import _unique

ASSETS = Path(__file__).parent
MAX_REQUEST = 64 * 1024
DEFAULT_ROOT = Path.home() / ".quantlab/history/exploration-p17"


def catalog(*, database=None, quality=None, bundle=None, handoff_sha256=None):
    """Display addressable US ETFs. Eligibility remains specific to a selected period."""
    if bundle is not None:
        dataset, _ = explore_inputs.read_bundle(bundle, handoff_sha256)
        instruments = []
        for h in dataset["histories"]:
            listing = h["listing"]
            if h["market"] != "US" or listing["asset_class"] != "ETF":
                continue
            days = [bar["session"] for bar in h["prices"] if bar["session"] and bar["close_price"]
                    and Decimal(bar["close_price"]) > 0]
            instruments.append(dict(code=h["code"], name=listing["name"], venue=listing["venue"],
                                    first_close=min(days, default=None), last_close=max(days, default=None),
                                    screen=h["screen_status"]))
        return dataset["checkpoint"], instruments
    report = world_quality.read_snapshot(quality)["report"]
    require(report["report_version"] == world_quality.VERSION and report["research_authorized"] is False,
            "Unsupported quality snapshot")
    with duckdb.connect(str(database), read_only=True, config=world_clean_dataset.CONFIG) as db:
        db.begin()
        checkpoint = world_trade_dates.verified_checkpoint(db, report)
        lineage, _ = world_quality.receipt_lineage(db, through=checkpoint["responses"])
        require(lineage == report["checkpoint"]["receipt_lineage_sha256"], "Different receipt history")
        checkpoint["receipt_lineage_sha256"] = lineage
        instruments = world_quality.rows(db, """
            WITH bounds AS (
                SELECT code, min(session)::VARCHAR AS first_close, max(session)::VARCHAR AS last_close
                FROM world_prices WHERE market='US' AND close_price > 0 GROUP BY code
            ), funds AS (
                SELECT code, any_value(name) AS name, any_value(venue) AS venue
                FROM listings WHERE market='US' AND addressable
                GROUP BY code HAVING count(*)=1 AND any_value(asset_class)='ETF'
            )
            SELECT f.*, b.first_close, b.last_close, c.screen_status AS screen
            FROM funds f JOIN coverage c USING (code) LEFT JOIN bounds b USING (code)
            WHERE c.market='US' ORDER BY f.code
        """)
    return checkpoint, instruments


def prepare_root(root, bundle=None):
    root = explore_inputs.private_output(root.expanduser())
    resolved = root.resolve()
    require(not root.is_symlink() and not any((p / ".git").exists() for p in (resolved, *resolved.parents))
            and not resolved.is_relative_to(Path.home() / ".quantlab/recovery")
            and (bundle is None or not resolved.is_relative_to(bundle.resolve())),
            "Choose a private folder outside Git, recovery and the input bundle")
    root.mkdir(mode=0o700, parents=True, exist_ok=True)
    for directory in (resolved, resolved / "pins", resolved / "runs"):
        require(not directory.is_symlink() and (not directory.exists() or
                directory.is_dir() and directory.stat().st_mode & 0o077 == 0), "Use a private studio directory")
    return resolved


class Studio:
    def __init__(self, root, *, database=None, quality=None, bundle=None, handoff_sha256=None):
        require(bundle is None or database is quality is None, "Use a bundle or an archive, not both")
        require(handoff_sha256 is None or bundle is not None, "A D5 digest needs a bundle")
        self.root = prepare_root(root, bundle)
        self.source = (dict(bundle=bundle, handoff_sha256=handoff_sha256) if bundle is not None else
                       dict(database=database or world_trade_dates.DEFAULT_DATABASE,
                            quality=quality or world_trade_dates.DEFAULT_QUALITY))
        self.checkpoint = None
        from quantlab.studio_jobs import SweepJob
        self.sweep_job = SweepJob()
        self.archive_keys = set()
        self.archive_job = None
        self.startup_provenance = None

    def call(self, path, request, catalog_id=None):
        from quantlab import explore_variants

        from quantlab import explore_batch
        require(isinstance(request, dict), "Expected an object")
        if path == "/api/etf-lab":
            from quantlab.etf_lab import dispatch
            return dispatch(self,request)
        if path == "/api/stock-study":
            from quantlab.stock_multiyear import dispatch
            return dispatch(self,request)
        if path == "/api/stock-cohorts":
            from quantlab.stock_cohort_studio import dispatch
            return dispatch(self, request)
        if path == "/api/archive":
            from quantlab.archive_matrix import dispatch
            return dispatch(self, request)
        if path == "/api/experiments":
            from quantlab.experiment_library import library
            require(not request, "Library takes no parameters")
            return library(self.root)
        if path == "/api/portfolio":
            if request.get("action") in ("job-start","job-pause","job-status"):
                return self.sweep_job.call(self, request)
            from quantlab.studio_sweep import browser
            return browser(self, request)
        if path == "/api/strategy":
            from quantlab.explore_studio_rule import browser
            return browser(self, request)
        if path == "/api/catalog":
            require(not request, "Catalog takes no parameters")
            saved = explore_variants.saved(self.root)
            batches = explore_batch.saved(self.root)
            self.checkpoint = None
            try:
                checkpoint, instruments = catalog(**self.source)
            except (duckdb.Error, OSError, ValueError, TypeError, KeyError):
                return dict(saved=saved, batches=batches, instruments=[], catalog_id="", source="Unavailable",
                            vintage=None, responses=0, warning="Cannot verify the current inputs. Check the bundle "
                            "or reload after archive maintenance. You can still reopen saved comparisons.")
            self.checkpoint = checkpoint
            return dict(saved=saved, batches=batches, instruments=instruments, catalog_id=digest(json_bytes(checkpoint)),
                        source="Pinned bundle" if "bundle" in self.source else "Local archive",
                        vintage=checkpoint["vintage"], responses=checkpoint["responses"])
        if path in ("/api/coverage", "/api/eligibility"):
            require(self.checkpoint is not None and catalog_id == digest(json_bytes(self.checkpoint)),
                    "Archive changed. Reload the ETF list before checking.")
            if path == "/api/coverage":
                from quantlab.studio_coverage import screen
                return screen(request, self.checkpoint, **self.source)
            from quantlab.batch_plan import eligibility
            return eligibility(self.root, request, self.checkpoint, **self.source)
        if path in ("/api/batch-run", "/api/batch-preview", "/api/batch-open"):
            from quantlab import batch_plan, batch_report
            if path == "/api/batch-open":
                require(request.keys() == {"id"}, "Expected a saved batch ID")
                result = explore_batch.reopen(self.root, request["id"])
            else:
                require(self.checkpoint is not None and catalog_id == digest(json_bytes(self.checkpoint)),
                        "Archive changed. Reload the ETF list before running.")
                if path == "/api/batch-preview":
                    return batch_plan.preview(self.root, request, self.checkpoint, **self.source)
                result = explore_batch.run(self.root, request, expected_checkpoint=self.checkpoint,
                                           expected_provenance=self.startup_provenance, **self.source)
            identifier, plan, reports = result
            return dict(id=identifier, plan=plan, state=reports[0]["state"],
                        html=batch_report.render(identifier, plan, reports))
        if path == "/api/run":
            require(self.checkpoint is not None and catalog_id == digest(json_bytes(self.checkpoint)),
                    "Archive changed. Reload the ETF list before running.")
            report = explore_variants.run(self.root, request, expected_checkpoint=self.checkpoint,
                                          expected_provenance=self.startup_provenance, **self.source)
        else:
            require(path == "/api/open" and request.keys() == {"id"}, "Expected a saved comparison ID")
            report = explore_variants.reopen(self.root, request["id"])
        identifier = explore_variants.identifier(report)
        listings = {key.removeprefix("US:"): item["listing"]["name"] for key, item in report["instruments"].items()}
        return dict(id=identifier, checkpoint=report["checkpoint"]["responses"], listings=listings, name=report["variant"]["name"], variant=report["variant"],
                    start=report["start"], through=report["through"], state=report["state"],
                    html=explore_workspace.render(report, identifier))


class Handler(BaseHTTPRequestHandler):
    # No request logging. Paths, variants and dataset details stay local.
    def log_message(self, *args):
        pass

    def setup(self):
        super().setup()
        self.connection.settimeout(15)

    def send_body(self, status, body, mime="application/json"):
        self.send_response(status)
        self.send_header("Content-Type", mime + "; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.send_header("Referrer-Policy", "no-referrer")
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("Cross-Origin-Resource-Policy", "same-origin")
        self.send_header("Content-Security-Policy", self.server.csp)
        self.end_headers()
        self.wfile.write(body)

    def error(self, status, message):
        self.send_body(status, json_bytes(dict(error=message)))

    def local(self):
        return self.headers.get_all("Host") == [self.server.authority]

    def do_GET(self):
        if not self.local():
            return self.error(403, "Local requests only")
        if self.path not in self.server.assets:
            return self.error(404, "Not found")
        if self.path in ("/data-quality","/coverage-report.js","/data-quality-version"):
            from quantlab.gold_workspace import refresh
            try:
                with self.server.lock:
                    asset = refresh(self.server.studio)[self.path]
            except (ValueError,OSError,KeyError,TypeError,duckdb.Error):
                return self.error(503,"Cannot validate dashboard delivery. Check approved files.")
            return self.send_body(200,*asset)
        self.send_body(200, *self.server.assets[self.path])

    def do_POST(self):
        if (not self.local() or self.headers.get_all("Origin") != [self.server.url]
                or self.headers.get_all("X-QuantLab-Token") != [self.server.token]):
            return self.error(403, "Reload the local studio before continuing")
        if self.path not in ("/api/etf-lab", "/api/stock-study", "/api/stock-cohorts", "/api/archive", "/api/portfolio", "/api/experiments", "/api/strategy", "/api/catalog", "/api/run", "/api/open", "/api/coverage", "/api/eligibility", "/api/batch-preview", "/api/batch-run", "/api/batch-open"):
            return self.error(404, "Not found")
        limit = 6*1024*1024 if self.path in ("/api/archive","/api/etf-lab") else MAX_REQUEST
        lengths = self.headers.get_all("Content-Length", [])
        if (self.headers.get_content_type() != "application/json" or "Transfer-Encoding" in self.headers
                or len(lengths) != 1 or not lengths[0].isascii() or not lengths[0].isdigit()
                or len(lengths[0]) > len(str(limit)) or int(lengths[0]) > limit):
            return self.error(400, "Expected a small JSON request")
        try:
            data = self.rfile.read(int(lengths[0]))
            require(len(data) == int(lengths[0]), "Incomplete request")
            request = json.loads(data.decode("utf-8"), object_pairs_hook=_unique)
            with self.server.lock:
                response = self.server.studio.call(self.path, request, self.headers.get("X-QuantLab-Catalog"))
            self.send_body(200, json_bytes(response))
        except (ValueError, ArithmeticError, KeyError, TypeError, AttributeError, RecursionError) as exc:
            message = str(exc) if isinstance(exc, ValueError) else ""
            if not message or "/" in message or len(message) > 300:
                message = "Invalid request or saved evidence. Check the settings and original input files."
            self.error(400, message)
        except (duckdb.Error, OSError):
            self.error(503, "Storage unavailable. Check the saved inputs and retry after archive maintenance.")


def server(studio, port=0):
    from quantlab import explore_variants
    require(0 <= port <= 65535, "Invalid local port")
    # Bind new runs to the code loaded at startup, even after a Git switch.
    studio.startup_provenance = explore_variants._provenance()
    token = secrets.token_hex(32)
    assets = {"/": ((ASSETS / "explore_studio.html").read_text().replace("__SESSION_TOKEN__", token).encode(),
                    "text/html"),
              "/studio.js": ((ASSETS / "explore_studio.js").read_bytes(), "text/javascript"),
              "/studio.css": ((ASSETS / "explore_studio.css").read_bytes(), "text/css")}
    # A sandboxed srcdoc inherits this policy as well as the standalone report's CSP.
    from quantlab import studio_builder
    builder = studio_builder.render(token=token)
    assets["/strategy-builder"] = (builder.encode(), "text/html")
    assets["/stock-study"] = ((ASSETS / "stock_study.html").read_text().replace("__SESSION_TOKEN__", token).encode(), "text/html")
    assets["/stock_study.js"] = ((ASSETS / "stock_study.js").read_bytes(), "application/javascript")
    assets["/stock-cohorts"] = ((ASSETS / "stock_cohorts.html").read_text().replace("__SESSION_TOKEN__", token).encode(), "text/html")
    assets["/stock_cohorts.js"] = ((ASSETS / "stock_cohorts.js").read_bytes(), "application/javascript")
    # Deliver the Lab in one request so a dropped module cannot leave a partial UI.
    lab = (ASSETS / "etf_lab.html").read_text().replace("__SESSION_TOKEN__", token)
    if getattr(studio,"endpoint_grid",None) is not None:
        lab = lab.replace('id="endpoints" hidden', 'id="endpoints"')
    tags = re.findall(r'<script defer src="/(etf_[a-z_]+[.]js)"></script>', lab)
    require(tags and tags[-1] == "etf_lab.js" and len(tags) == len(set(tags)), "Invalid Lab scripts")
    for name in tags:
        assets["/" + name] = ((ASSETS / name).read_bytes(), "application/javascript")
        lab = lab.replace(f'<script defer src="/{name}"></script>', "")
    bundle = b"\n;\n".join(assets["/" + name][0] for name in tags)
    assets["/etf_bundle.js"] = (bundle, "application/javascript")
    lab = lab.replace("</head>", '<script defer src="/etf_bundle.js"></script></head>')
    assets["/etf-lab"] = (lab.encode(), "text/html")
    assets["/archive"] = ((ASSETS / "archive.html").read_text().replace("__SESSION_TOKEN__",token).encode(), "text/html")
    for script_name in ("archive.js","archive_dashboard.js"):
        assets["/"+script_name] = ((ASSETS / script_name).read_bytes(), "text/javascript")
    assets["/rotation"] = ((ASSETS / "rotation.html").read_text().replace("__SESSION_TOKEN__", token).encode(), "text/html")
    assets["/rotation.js"] = ((ASSETS / "rotation.js").read_bytes(), "text/javascript")
    assets["/experiments"] = ((ASSETS / "experiment_library.html").read_text().replace("__SESSION_TOKEN__", token).encode(), "text/html")
    assets["/experiment_library.js"] = ((ASSETS / "experiment_library.js").read_bytes(), "text/javascript")
    if getattr(studio,"gold_research",None):
        from quantlab.gold_studio_research import attach
        attach(assets,studio.gold_folder,studio.gold_research)
    builder_sha = studio_builder.script_hash()
    script = (ASSETS / "explore_workspace.js").read_text().encode()
    sha = base64.b64encode(hashlib.sha256(script).digest()).decode()
    http = ThreadingHTTPServer(("127.0.0.1", port), Handler)
    http.authority = f"127.0.0.1:{http.server_port}"
    http.url = "http://" + http.authority
    http.token, http.assets, http.studio, http.lock = token, assets, studio, threading.Lock()
    http.csp = (f"default-src 'none'; script-src 'self' 'sha256-{sha}' 'sha256-{builder_sha}'; style-src 'self' 'unsafe-inline'; "
                "connect-src 'self'; frame-src 'self' about:; frame-ancestors 'none'; base-uri 'none'; form-action 'none'")
    return http


def serve(args):
    studio = Studio(args.out or DEFAULT_ROOT, database=args.database, quality=args.quality_snapshot,
                    bundle=args.bundle, handoff_sha256=args.handoff_sha256)
    with server(studio, args.port) as http:
        print(f"QuantLab studio at {http.url}/  (Ctrl+C to stop)", flush=True)
        if args.open_browser:
            import webbrowser
            webbrowser.open(http.url + "/")
        try:
            http.serve_forever()
        except KeyboardInterrupt:
            pass
