"""Inventory research inputs and install immutable, checksummed private snapshots."""
import argparse
from collections import Counter
from datetime import datetime, timezone
import hashlib
import json
import os
from pathlib import Path
import re
import shutil
import sqlite3
import stat
from tempfile import TemporaryDirectory

from quantlab import world_quality, world_trade_dates
from quantlab.codec import digest, json_bytes
from quantlab.explore_variants import _folder
from quantlab.historian import require

HOME = Path.home()/".quantlab"
MARKET = Path.home()/"Library/Application Support/QuantLab/Market"
STORE = HOME/"history/quality-releases"
INPUTS = ("attribution.json","attribution.sqlite","eligibility-2021-25.json","eligibility-2021-25.sqlite",
          "exposure-study.json","exposure-study.sqlite","survivorship-audit.json",
          "registry.sqlite","lifecycle.sqlite","source-check.json")
OUTPUTS = ("inventory.sqlite","baseline.json","replay.json","replay.sqlite","qualification.sqlite",
           "dashboard.html","summary.json")


def sha(path):
    before = path.lstat()
    require(stat.S_ISREG(before.st_mode),"Expected a regular file")
    with path.open("rb") as f:
        result = hashlib.file_digest(f,"sha256").hexdigest()
    after = path.lstat()
    require((before.st_ino,before.st_size,before.st_mtime_ns)==
            (after.st_ino,after.st_size,after.st_mtime_ns),"Input changed during hashing")
    return result


def scan(db,roots):
    db.execute("""CREATE TABLE files(root TEXT,path TEXT,bytes INTEGER,modified_ns INTEGER,
                sha256 TEXT,status TEXT,PRIMARY KEY(root,path)) WITHOUT ROWID""")
    sizes,counts,skips = Counter(),Counter(),Counter()
    def failed(error):
        raise error
    for label,root in roots.items():
        require(root.is_dir() and not root.is_symlink(),"Missing inventory root "+label)
        for parent,dirs,files in os.walk(root,onerror=failed):
            base = Path(parent)
            for name in sorted(dirs.copy()):
                path = base/name
                if path.is_symlink() or path==STORE or name in {".git","__pycache__",".venv"}:
                    dirs.remove(name)
                    skips["excluded_directory"] += 1
            for name in sorted(files):
                path = base/name
                if re.search(r"credential|password|secret|token|\.pem$|\.key$|^\.env|\.lock$|\.DS_Store",name,re.I):
                    skips["private_or_transient"] += 1
                    continue
                info = path.lstat()
                if not stat.S_ISREG(info.st_mode):
                    skips["non_regular"] += 1
                    continue
                rel = path.relative_to(root)
                group = label+"/"+(rel.parts[0] if len(rel.parts)>1 else "(root)")
                value = sha(path)
                db.execute("INSERT INTO files VALUES(?,?,?,?,?,?)",
                           (label,str(rel),info.st_size,info.st_mtime_ns,value,"hashed"))
                counts[group] += 1
                sizes[group] += info.st_size
    return dict(files=sum(counts.values()),bytes=sum(sizes.values()),excluded=skips,
                roots=list(roots),groups={g:dict(count=n,bytes=sizes[g]) for g,n in counts.items()})


def inventory(dest):
    _folder(dest)
    with TemporaryDirectory(dir=dest) as temp:
        path = Path(temp)/"inventory.sqlite"
        path.touch(mode=0o600)
        db = sqlite3.connect(path)
        try:
            with db:
                result = scan(db,{"research":HOME,"market":MARKET})
                report = world_quality.read_snapshot(world_trade_dates.DEFAULT_QUALITY)["report"]
                result.update(created=datetime.now(timezone.utc).isoformat(),
                              checkpoint=report["checkpoint"],database_state=report["database_state"],
                              proof_state=report["proof_state"],projection_verified=report["projection_verified"])
                for field in ("coverage","screen_findings"):
                    entries = report["directory"]["coverage"] if field=="coverage" else report[field]
                    db.execute(f"CREATE TABLE {field}(details TEXT)")
                    db.executemany(f"INSERT INTO {field} VALUES(?)",((json.dumps(r,sort_keys=True),) for r in entries))
                result["us_etfs"] = [r for r in report["directory"]["coverage"]
                                     if r["market"]=="US" and r["asset_class"]=="ETF"]
                result["zero_bars"] = {k:v for k,v in report["all_zero_price_bars"].items()
                                       if k in ("addresses","dates_left_missing","actions_on_missing_dates")}
        finally:
            db.close()
        result["inventory_sha256"] = sha(path)
        os.link(path,dest/path.name)
        with (dest/"baseline.json").open("xb") as stream:
            stream.write(json_bytes(result))
    return result


def fileset(folder):
    entries = {}
    for p in sorted(folder.iterdir()):
        if p.name=="manifest.json":
            continue
        require(re.fullmatch(r"[a-zA-Z0-9][a-zA-Z0-9._-]*",p.name) and not p.is_symlink()
                and p.is_file() and not p.stat().st_mode & 0o077,"Unsafe snapshot member")
        entries[p.name] = sha(p)
    return entries


def verify(folder,key):
    require(re.fullmatch("[0-9a-f]{64}",key) and not folder.is_symlink(),"Invalid snapshot")
    _folder(folder)
    path = folder/"manifest.json"
    require(not path.is_symlink() and path.is_file(),"Invalid manifest")
    raw = path.read_bytes()
    require(digest(raw)==key,"Wrong manifest")
    manifest = json.loads(raw)
    require(manifest["schema"]==1 and manifest["members"]==fileset(folder),"Snapshot mismatch")
    return manifest


def destination(root):
    # Resolve the system /tmp alias on macOS, but reject redirection into synced storage.
    root = Path(root)
    require(not root.is_symlink(),"Use a physical private folder")
    resolved = root.resolve()
    for part in (*root.parts,*resolved.parts):
        require(not part.casefold().startswith((".git","dropbox","cloudstorage","mobile documents",
                                                 "onedrive","google drive","icloud drive")),
                "Choose private local storage")
    require(not any((p/".git").exists() for p in (resolved,*resolved.parents)),
            "Keep private reports outside a checkout")
    return _folder(resolved,create=True)


def install(source,key,root=STORE):
    manifest = verify(source,key)
    root = destination(root)
    target = root/key
    if target.exists():
        verify(target,key)
        return target
    with TemporaryDirectory(dir=root) as temp:
        stage = Path(temp)/"copy"
        stage.mkdir(mode=0o700)
        for name in [*manifest["members"],"manifest.json"]:
            with (source/name).open("rb") as src,(stage/name).open("xb") as dst:
                os.fchmod(dst.fileno(),0o600)
                shutil.copyfileobj(src,dst)
                dst.flush()
                os.fsync(dst.fileno())
        verify(stage,key)
        stage.rename(target)
    verify(target,key)
    return target


def package(source,catalog,work,root):
    root = destination(root)
    audit = json.loads((source/"survivorship-audit.json").read_bytes())
    history = json.loads((source/"eligibility-2021-25.json").read_bytes())["history"]
    require(all(isinstance(k,str) and re.fullmatch("[a-f0-9]{64}",k)
                for k in (audit["catalog"],history)),"Invalid input digest")
    with TemporaryDirectory(dir=root) as temp:
        stage = Path(temp)/"snapshot"
        stage.mkdir(mode=0o700)
        paths = [source/s for s in INPUTS]+[work/s for s in OUTPUTS]
        paths.extend([catalog/(audit["catalog"]+".sqlite"),catalog/(history+".mandates.sqlite")])
        for p in paths:
            require(p.is_file() and not p.is_symlink() and not p.stat().st_mode & 0o077,
                    "Unsafe or missing input "+p.name)
            shutil.copyfile(p,stage/p.name)
            (stage/p.name).chmod(0o600)
        members = fileset(stage)
        for p in paths[-2:]:
            require(members[p.name]==p.name.split(".")[0],"Catalog or mandate digest mismatch")
        summary = json.loads((stage/"summary.json").read_bytes())
        require(members["dashboard.html"]==summary["dashboard_sha256"] and
                members["qualification.sqlite"]==summary["qualification_sha256"],"Report changed")
        require(set(summary["inputs"])==set(INPUTS+OUTPUTS[:4])
                and summary["checkpoint"]==audit["checkpoint"],"Incomplete input lineage")
        for name,value in summary["inputs"].items():
            require(members[name]==value,"Input changed after qualification")
        raw = json_bytes(dict(schema=1,members=members,checkpoint=audit["checkpoint"],
                              research_authorized=False))
        key = digest(raw)
        (stage/"manifest.json").write_bytes(raw)
        (stage/"manifest.json").chmod(0o600)
        verify(stage,key)
        if not (root/key).exists():
            stage.rename(root/key)
        verify(root/key,key)
    return key


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    subs = parser.add_subparsers(dest="action",required=True)
    subs.add_parser("inventory").add_argument("work",type=Path)
    bundle = subs.add_parser("package")
    for s in ("source","catalog","work","root"):
        bundle.add_argument(s,type=Path)
    for action in ("verify","install"):
        cmd = subs.add_parser(action)
        cmd.add_argument("source",type=Path)
        cmd.add_argument("key")
    args = parser.parse_args()
    if args.action=="inventory":
        print(inventory(args.work)["files"])
    elif args.action=="package":
        print(package(args.source,args.catalog,args.work,args.root))
    elif args.action=="verify":
        print(len(verify(args.source,args.key)["members"]))
    else:
        print(install(args.source,args.key))


if __name__=="__main__":
    main()
